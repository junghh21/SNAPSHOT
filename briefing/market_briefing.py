# === FROM CELL 5 ===

import html
import json
import re
import os
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from pathlib import Path
import trafilatura

# =========================
# 1. 2단계 선행 필터형 대시보드 설정
# =========================
RSS_FEEDS = [
    # 국내 시장·경제 뉴스 (10선)
    {"source": "연합뉴스 경제", "url": "https://www.yna.co.kr/rss/economy.xml", "region": "kr"},
    {"source": "연합뉴스 마켓+", "url": "https://www.yna.co.kr/rss/market.xml", "region": "kr"},
    {"source": "한국경제 증권", "url": "https://www.hankyung.com/feed/finance", "region": "kr"},
    {"source": "한국경제 경제", "url": "https://www.hankyung.com/feed/economy", "region": "kr"},
    {"source": "매일경제 이코노미", "url": "https://www.mk.co.kr/rss/50000001/", "region": "kr"},
    {"source": "서울경제 마켓시그널", "url": "https://m.sedaily.com/rss/market", "region": "kr"},
    {"source": "서울경제 금융", "url": "https://m.sedaily.com/rss/finance", "region": "kr"},
    {"source": "이데일리 주식/펀드", "url": "http://rss.edaily.co.kr/stock_news.xml", "region": "kr"},
    {"source": "이데일리 경제/정책", "url": "http://rss.edaily.co.kr/economy_news.xml", "region": "kr"},
    {"source": "파이낸셜뉴스 속보", "url": "https://www.fnnews.com/rss/r20/fn_realnews_all.xml", "region": "kr"},
    # 미국 시장·경제 뉴스 (10선)
    {"source": "CNBC Economy", "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258", "region": "us"},
    {"source": "CNBC Finance", "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664", "region": "us"},
    {"source": "MarketWatch Real-time", "url": "https://feeds.content.dowjones.io/public/rss/mw_realtimeheadlines", "region": "us"},
    {"source": "MarketWatch MarketPulse", "url": "https://feeds.content.dowjones.io/public/rss/mw_marketpulse", "region": "us"},
    {"source": "WSJ US Business", "url": "https://feeds.content.dowjones.io/public/rss/WSJcomUSBusiness", "region": "us"},
    {"source": "Bloomberg Markets", "url": "https://feeds.bloomberg.com/markets/news.rss", "region": "us"},
    {"source": "Bloomberg Economics", "url": "https://feeds.bloomberg.com/economics/news.rss", "region": "us"},
    {"source": "Seeking Alpha Breaking", "url": "https://seekingalpha.com/market_currents.xml", "region": "us"},
    {"source": "Investing.com Stocks", "url": "https://www.investing.com/rss/news_25.rss", "region": "us"},
    {"source": "Nasdaq Stocks", "url": "https://www.nasdaq.com/feed/rssoutbound?category=Stocks", "region": "us"},
    # 글로벌 에너지·원유·천연가스·LNG 뉴스 (10선)
    {"source": "Oilprice.com", "url": "https://oilprice.com/rss/main", "region": "energy"},
    {"source": "Oil & Gas Journal", "url": "https://www.ogj.com/__rss/website-scheduled-content.xml", "region": "energy"},
    {"source": "RBN Energy", "url": "https://rbnenergy.com/rss.xml", "region": "energy"},
    {"source": "U.S. EIA Today in Energy", "url": "https://www.eia.gov/rss/todayinenergy.xml", "region": "energy"},
    {"source": "EIN Oil & Gas", "url": "https://oilandgas.einnews.com/all_rss", "region": "energy"},
    {"source": "EC Energy", "url": "https://energy.ec.europa.eu/node/2/rss_en", "region": "energy"},
    {"source": "EC Energy Publications", "url": "https://energy.ec.europa.eu/node/3/rss_en", "region": "energy"},
    {"source": "European Gas Hub", "url": "https://europeangashub.com/category/lng/feed", "region": "energy"},
    {"source": "LNG Industry", "url": "https://www.lngindustry.com/rss/lngindustry.xml", "region": "energy"},
    {"source": "Natural Gas Intel", "url": "https://www.naturalgasintel.com/feed/", "region": "energy"},
]

ITEMS_PER_FEED = 2          # RSS 피드당 수집 후보 수 (국내 10 + 미국 10 = 20개 피드)
MIN_KEEP_SCORE = 0.5        # 1차 선행 필터 통과 최소 임계치 점수
MAX_KEPT_ARTICLES = 12      # 본 분석으로 유동적으로 넘길 최대 기사 제한
MAX_BODY_CHARS = 1800       # LLM 컨텍스트 방어용 최대 기사 글자수
OUTPUT_DIR = Path(os.environ.get("OUTPUT_DIR", "."))
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_JSON_PATH = OUTPUT_DIR / "market_briefing.json"
OUTPUT_HTML_PATH = OUTPUT_DIR / "market_briefing.html"

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}

VALID_SENTIMENTS = {"bullish", "bearish", "neutral", "mixed"}
VALID_AXES = {"supply_flow", "policy_rates", "earnings", "sector_theme"}
VALID_HORIZONS = {"intraday", "swing", "structural"}
VALID_ACTORS = {"foreign", "institution", "retail", "policy_maker", "corporate"}

FILTER_SYSTEM_PROMPT = """당신은 시장·경제 뉴스 선행 필터링 분류기입니다.
제공된 기사의 제목과 요약문만 분석하여, 주식·채권·외환·거시경제·실적·정책 등의 관점에서 시장 영향력이 있거나 분석 가치가 있는 기사인지 판정하세요.
반드시 마크다운 코드 블록 등이 없는 순수한 하나의 JSON 객체만 출력하십시오."""

MULTI_VIEW_SYSTEM_PROMPT = """당신은 국내·미국·글로벌 에너지 시장 뉴스를 다중 뷰(View)·다중 축(Axis) 기반 인사이트 JSON으로 변환하는 수석 애널리스트입니다.
제공된 뉴스만 근거로 작성하고, 입력에 없는 수치·종목·원인을 지어내지 마세요.
'변동성이 확대된다', '리스크가 공존한다', '지켜볼 필요가 있다' 같은 상투적·모호한 표현을 금지하고, 반드시 [원인(Driver) → 자산/금리/환율/섹터 전이 경로 → 구체적 함의(So What)] 구조로 작성하세요.
영문 기사의 제목/내용도 모두 한국어로 요약·번역해 출력하고, 마크다운 포맷이 배제된 순수한 JSON 객체만 출력하십시오."""

DEFAULT_MULTI_VIEW_DATA = {
    "generated_at": "",
    "market_sentiment": "neutral",
    "sentiment_reason": "",
    "market_headline": "",
    "one_line_summary": "",
    "default_view": "executive",
    "available_views": ["executive", "flow_radar", "policy_rate", "earnings_watch"],
    "views": {
        "executive": {"title": "종합 브리핑", "lead": "", "focus_axis": "all"},
        "flow_radar": {"title": "수급·외국인/기관 뷰", "lead": "", "focus_axis": "supply_flow"},
        "policy_rate": {"title": "정책·금리·거시 뷰", "lead": "", "focus_axis": "policy_rates"},
        "earnings_watch": {"title": "실적·업황 모멘텀 뷰", "lead": "", "focus_axis": "earnings"},
    },
    "top_themes": [],
    "articles": [],
    "flows": {
        "sentiment": "neutral",
        "market_supply": "",
        "foreign": "",
        "institution": "",
        "supply_takeaway": "",
    },
    "policy_and_rates": {
        "sentiment": "neutral",
        "rates_and_fx": "",
        "policy_and_industry": "",
    },
    "earnings_momentum": {
        "sentiment": "neutral",
        "highlights": "",
    },
    "checkpoints": [],
}

# =========================
# 2. 크롤링 및 파싱 유틸리티 (Forbidden 우회 보완)
# =========================
def clean_html_text(raw: str | None) -> str:
    if not raw:
        return ""
    no_tags = re.sub(r"<[^>]+>", " ", raw)
    unescaped = html.unescape(no_tags)
    return re.sub(r"\s+", " ", unescaped).strip()

FEED_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; FeedFetcher/1.0)",
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}
PAYWALL_DOMAINS = ("bloomberg.com", "wsj.com", "seekingalpha.com", "ft.com", "barrons.com")

def fetch_rss_xml(url: str, timeout: int = 12) -> str:
    for hdr in (FEED_HEADERS, BROWSER_HEADERS):
        try:
            r = requests.get(url, headers=hdr, timeout=timeout, allow_redirects=True)
            if r.ok and r.content:
                r.encoding = r.apparent_encoding or r.encoding or "utf-8"
                return r.text
        except Exception:
            pass
    req = urllib.request.Request(url, headers=FEED_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="ignore")

def parse_rss_candidates(xml_text: str, source_name: str, limit: int = 3) -> list[dict]:
    items = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    candidates = root.findall(".//item")
    if not candidates:
        candidates = root.findall(".//{http://www.w3.org/2005/Atom}entry")

    for node in candidates[:limit]:
        title = clean_html_text(
            node.findtext("title") or node.findtext("{http://www.w3.org/2005/Atom}title")
        )
        link = clean_html_text(
            node.findtext("link") or node.findtext("{http://www.w3.org/2005/Atom}link")
        )
        if not link:
            link_el = node.find("{http://www.w3.org/2005/Atom}link")
            if link_el is not None:
                link = clean_html_text(link_el.attrib.get("href", ""))

        summary = clean_html_text(
            node.findtext("description")
            or node.findtext("summary")
            or node.findtext("{http://www.w3.org/2005/Atom}summary")
        )
        if title or link:
            items.append({
                "source": source_name,
                "title": title or "(제목 없음)",
                "link": link,
                "rss_summary": summary,
            })
    return items

def fetch_rss_candidates(feeds: list[dict], per_feed: int = 3) -> list[dict]:
    candidates = []
    seen_links = set()
    seen_titles = set()

    for feed in feeds:
        src = feed["source"]
        url = feed["url"]
        try:
            xml_text = fetch_rss_xml(url, timeout=12)
            parsed = parse_rss_candidates(xml_text, src, limit=per_feed)
        except Exception as exc:
            print(f"[RSS 수집 실패] {src}: {exc}")
            continue

        for item in parsed:
            item["region"] = feed.get("region", "kr")
            link = item["link"]
            title = item["title"]
            if (link and link in seen_links) or (title and title in seen_titles):
                continue
            if link:
                seen_links.add(link)
            if title:
                seen_titles.add(title)
            candidates.append(item)
    return candidates

# === FROM CELL 6 ===

# =========================================
# 3. LLM 데이터 정규화 및 선행 필터 구조 빌더
# =========================================
import json
import re

def normalize_sentiment(value: str | None) -> str:
    if not value:
        return "neutral"
    v = str(value).strip().lower()
    if v in VALID_SENTIMENTS:
        return v
    if any(k in v for k in ("bull", "pos", "호재", "긍정", "매수", "상승")):
        return "bullish"
    if any(k in v for k in ("bear", "neg", "악재", "부정", "매도", "하락", "우려")):
        return "bearish"
    if any(k in v for k in ("mix", "혼조", "엇갈", "양면")):
        return "mixed"
    return "neutral"

def normalize_axis(value: str | None) -> str:
    if not value:
        return "sector_theme"
    v = str(value).strip().lower()
    if v in VALID_AXES:
        return v
    if any(k in v for k in ("flow", "supply", "foreign", "inst", "수급", "외국인", "기관")):
        return "supply_flow"
    if any(k in v for k in ("policy", "rate", "fx", "macro", "정책", "금리", "환율", "거시", "한은")):
        return "policy_rates"
    if any(k in v for k in ("earn", "profit", "order", "실적", "영업이익", "수주", "가이던스")):
        return "earnings"
    return "sector_theme"

def normalize_horizon(value: str | None) -> str:
    if not value:
        return "swing"
    v = str(value).strip().lower()
    if v in VALID_HORIZONS:
        return v
    if any(k in v for k in ("intra", "day", "단기", "장중", "당일")):
        return "intraday"
    if any(k in v for k in ("struct", "long", "구조", "중장기", "정책")):
        return "structural"
    return "swing"

def normalize_actors(values) -> list[str]:
    if not isinstance(values, list):
        return []
    result = []
    for item in values:
        s = str(item).strip().lower()
        mapped = None
        if s in VALID_ACTORS:
            mapped = s
        elif any(k in s for k in ("foreign", "외국인")):
            mapped = "foreign"
        elif any(k in s for k in ("inst", "기관", "연기금", "투신")):
            mapped = "institution"
        elif any(k in s for k in ("retail", "개인")):
            mapped = "retail"
        elif any(k in s for k in ("policy", "gov", "bok", "정부", "당국", "한은", "정책")):
            mapped = "policy_maker"
        elif any(k in s for k in ("corp", "company", "기업", "실적")):
            mapped = "corporate"
        if mapped and mapped not in result:
            result.append(mapped)
    return result

def build_filter_prompt(candidate: dict) -> str:
    source = candidate.get("source", "출처미상")
    title = candidate.get("title", "")
    summary = (candidate.get("rss_summary") or "")[:600]
    return f"""다음 기사의 제목과 요약문만 보고, 증시·수급·정책·금리·거시·산업·실적 분석에 의미 있는지 판정해 JSON만 출력하세요.

[통과(keep=true)]
- 증시 수급동향, 기관/외국인 매매, 기준금리/환율 변동, 통화 재정 정책, 매크로 지표
- 주요 산업 트렌드, 기업 분기 실적 및 가이던스, 신규 대규모 수주, 투자 및 설비증설, 인수합병, 규제 및 공급망 이슈

[탈락(keep=false)]
- 인사 동정, 단순 부고, 시상식, 이벤트 안내, 시장 영향이 미미한 통상적 홍보 단신

[출력 JSON 형식]
{{
  "keep": true,
  "score": 0.0,
  "axis": "supply_flow|policy_rates|earnings|sector_theme|none",
  "reason": "판정 이유 15자 내외"
}}

[기사 정보]
출처: {source}
제목: {title}
요약문: {summary}
"""

def parse_filter_result(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    json_str = match.group(0) if match else cleaned
    try:
        data = json.loads(json_str)
    except Exception:
        data = {}

    keep = bool(data.get("keep", False))
    try:
        score = float(data.get("score", 0.6 if keep else 0.2))
    except (TypeError, ValueError):
        score = 0.6 if keep else 0.2
    score = max(0.0, min(1.0, score))
    return {
        "keep": keep,
        "score": round(score, 2),
        "axis": str(data.get("axis") or "none"),
        "reason": str(data.get("reason") or ""),
    }

def parse_multiview_json(raw_text: str, ts: str) -> dict:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    json_str = match.group(0) if match else cleaned
    try:
        parsed = json.loads(json_str)
    except Exception as e:
        print(f"⚠️ JSON 파싱 실패 ({e}). 기본 구조를 복원합니다.")
        parsed = {}

    merged = json.loads(json.dumps(DEFAULT_MULTI_VIEW_DATA))
    merged["generated_at"] = ts
    for k, v in parsed.items():
        if k in merged:
            if isinstance(merged[k], dict) and isinstance(v, dict):
                for sub_k, sub_v in v.items():
                    if sub_k in merged[k] and isinstance(merged[k][sub_k], dict) and isinstance(sub_v, dict):
                        merged[k][sub_k].update(sub_v)
                    else:
                        merged[k][sub_k] = sub_v
            else:
                merged[k] = v

    merged["market_sentiment"] = normalize_sentiment(merged.get("market_sentiment"))
    for sec_key in ("flows", "policy_and_rates", "earnings_momentum"):
        if isinstance(merged.get(sec_key), dict):
            merged[sec_key]["sentiment"] = normalize_sentiment(merged[sec_key].get("sentiment"))

    normalized_themes = []
    if isinstance(merged.get("top_themes"), list):
        for i, theme in enumerate(merged["top_themes"], start=1):
            if not isinstance(theme, dict):
                continue
            axes = theme.get("axes") if isinstance(theme.get("axes"), dict) else {}
            p_axis = normalize_axis(axes.get("primary_axis"))
            sec_axes = [normalize_axis(a) for a in (axes.get("secondary_axes") or []) if normalize_axis(a) != p_axis]
            normalized_themes.append({
                "id": str(theme.get("id") or f"theme_{i}"),
                "title": str(theme.get("title") or ""),
                "sentiment": normalize_sentiment(theme.get("sentiment")),
                "axes": {
                    "primary_axis": p_axis,
                    "secondary_axes": sec_axes,
                    "horizon": normalize_horizon(axes.get("horizon")),
                    "actors": normalize_actors(axes.get("actors")),
                    "markets": [str(m) for m in (axes.get("markets") or []) if str(m).strip()],
                    "sectors": [str(s) for s in (axes.get("sectors") or []) if str(s).strip()],
                    "tickers": [str(t) for t in (axes.get("tickers") or []) if str(t).strip()],
                },
                "fact": str(theme.get("fact") or ""),
                "insight": str(theme.get("insight") or ""),
                "sources": [str(src) for src in (theme.get("sources") or []) if str(src).strip()],
            })
    merged["top_themes"] = normalized_themes

    normalized_cps = []
    if isinstance(merged.get("checkpoints"), list):
        for cp in merged["checkpoints"]:
            if isinstance(cp, dict):
                normalized_cps.append({
                    "text": str(cp.get("text") or ""),
                    "axis": normalize_axis(cp.get("axis")),
                    "horizon": normalize_horizon(cp.get("horizon")),
                })
            elif isinstance(cp, str) and cp.strip():
                normalized_cps.append({
                    "text": cp.strip(),
                    "axis": "supply_flow",
                    "horizon": "swing",
                })
    merged["checkpoints"] = normalized_cps

    normalized_arts = []
    if isinstance(merged.get("articles"), list):
        for art in merged["articles"]:
            if not isinstance(art, dict):
                continue
            p_ax = normalize_axis(art.get("primary_axis") or (art.get("axes") or {}).get("primary_axis") if isinstance(art.get("axes"), dict) else art.get("axis"))
            normalized_arts.append({
                **art,
                "sentiment": normalize_sentiment(art.get("sentiment")),
                "primary_axis": p_ax,
                "horizon": normalize_horizon(art.get("horizon")),
                "actors": normalize_actors(art.get("actors")),
                "summary": str(art.get("summary") or art.get("insight") or art.get("impact") or ""),
            })
    merged["articles"] = normalized_arts
    return merged

# === FROM CELL 7 ===

# =========================================
# 4. 2단계 이중 추론 엔진 (로컬 DeepSeek-R1 연동)
# =========================================
import json
import urllib.request
import re

_LOCAL_LLMS: dict[str, object] = {}

LLM_USAGE: dict[str, dict] = {}


def note_llm(purpose: str, model: str, via: str) -> None:
    LLM_USAGE[purpose] = {"purpose": purpose, "model": model, "via": via}


def llm_usage_list() -> list[dict]:
    return list(LLM_USAGE.values())


def remote_model_name() -> str:
    return llm_chain.LAST["model"] or llm_chain.primary_model()


def local_model_name(path: str) -> str:
    return os.path.basename(path or "").replace(".gguf", "") or "local"


def load_local_llm(model_path: str | None = None, context_size: int = 8192):
    candidates = [
        model_path,
        os.environ.get("MAIN_MODEL_PATH", ""),
        "/models/DeepSeek-R1-Distill-Qwen-7B-Q4_K_M.gguf",
        "/content/DeepSeek-R1-Distill-Qwen-7B-Q4_K_M.gguf",
        "DeepSeek-R1-Distill-Qwen-7B-Q4_K_M.gguf",
    ]
    chosen = next((p for p in candidates if p and os.path.exists(p)), "")
    if not chosen:
        return None
    try:
        from llama_cpp import Llama
    except ImportError:
        return None

    cached = _LOCAL_LLMS.get(chosen)
    if cached is not None:
        try:
            if cached.n_ctx() >= context_size:
                return cached
        except Exception:
            pass

    n_gpu = int(os.environ.get("LLAMA_N_GPU_LAYERS", "0"))
    n_threads = max(1, os.cpu_count() or 4)
    print(f"    🔄 로컬 LLM 로드: {chosen} (n_ctx={context_size}, n_gpu={n_gpu}, threads={n_threads})")
    instance = Llama(model_path=chosen, n_ctx=context_size, n_gpu_layers=n_gpu, n_threads=n_threads, verbose=False)
    _LOCAL_LLMS[chosen] = instance
    return instance

def _infer_axis_and_score(title: str, summary: str, min_score: float = 0.5) -> dict:
    txt = f"{title} {summary}"
    low = txt.lower()
    neg_hits = sum(1 for k in ("인사", "부고", "별세", "화촉", "시상식", "이벤트", "모집", "채용", "공모전", "obituary", "webinar", "sponsored") if k in low)
    if neg_hits > 0:
        return {"keep": False, "score": 0.15, "axis": "none", "reason": "비시장성 단신 제외"}

    axis_kws = {
        "supply_flow": ("외국인", "기관", "수급", "순매수", "순매도", "공매도", "etf", "유입", "유출", "코스피", "코스닥", "inflow", "outflow", "rally", "selloff", "positioning", "nasdaq", "s&p", "dow"),
        "policy_rates": ("금리", "환율", "원/달러", "한은", "연준", "물가", "관세", "정책", "국채", "채권", "fed", "fomc", "cpi", "ppi", "payroll", "treasury", "yield", "inflation", "rate", "tariff", "opec", "eia", "storage", "pipeline", "sanction"),
        "earnings": ("실적", "영업이익", "매출", "수주", "가이던스", "배당", "자사주", "인수", "합병", "earnings", "revenue", "guidance", "profit", "margin", "dividend", "m&a", "capex"),
        "sector_theme": ("반도체", "ai", "이차전지", "배터리", "자동차", "조선", "방산", "바이오", "원유", "천연가스", "lng", "셰일", "정제", "oil", "crude", "brent", "wti", "natural gas", "shale", "refinery", "semiconductor"),
    }
    scores = {ax: sum(1 for k in kws if k in low) for ax, kws in axis_kws.items()}
    best_ax = max(scores, key=lambda ax: scores[ax]) if any(scores.values()) else "sector_theme"
    total_hits = sum(scores.values())
    score = min(1.0, 0.42 + total_hits * 0.12)
    return {
        "keep": total_hits >= 1 and score >= min_score,
        "score": round(score, 2),
        "axis": best_ax,
        "reason": f"축={best_ax}({total_hits})",
    }


def prefilter_candidates(candidates: list[dict], min_score: float = 0.5, max_kept: int = 12) -> tuple[list[dict], list[dict]]:

    kept = []
    rejected = []
    force_local = os.environ.get("FORCE_LOCAL_LLM", "0") in ("1", "true", "TRUE")
    has_remote = (not force_local) and llm_chain.available()
    filter_model = os.environ.get("FILTER_MODEL_PATH", "/models/qwen2.5-0.5b-instruct-q4_k_m.gguf")
    local_llm = None if has_remote else load_local_llm(filter_model if os.path.exists(filter_model) else None, context_size=2048)
    if has_remote:
        note_llm("선행 필터", "축별 키워드 점수(LLM 미사용)", "rules")
    elif local_llm:
        note_llm("선행 필터", local_model_name(filter_model), "local")
    else:
        note_llm("선행 필터", "기본 매칭(LLM 없음)", "none")

    kr_cands = [c for c in candidates if c.get("region", "kr") == "kr"]
    us_cands = [c for c in candidates if c.get("region") == "us"]
    en_cands = [c for c in candidates if c.get("region") == "energy"]
    interleaved = []
    max_len = max(len(kr_cands), len(us_cands), len(en_cands), 0)
    for idx_r in range(max_len):
        if idx_r < len(kr_cands): interleaved.append(kr_cands[idx_r])
        if idx_r < len(us_cands): interleaved.append(us_cands[idx_r])
        if idx_r < len(en_cands): interleaved.append(en_cands[idx_r])

    for i, cand in enumerate(interleaved):
        if len(kept) >= max_kept:
            rejected.append({**cand, "prefilter": {"keep": False, "score": 0.0, "axis": "none", "reason": "상한 초과"}})
            continue

        prompt_content = build_filter_prompt(cand)
        verdict_raw = ""

        # 0안: 원격 LLM API 시 ITPM 7000 절약을 위해 1차 선행 필터는 축별 휴리스틱 + 네거티브 필터 사용
        if has_remote:
            verdict_raw = json.dumps(_infer_axis_and_score(cand.get("title", ""), cand.get("rss_summary", ""), min_score=min_score), ensure_ascii=False)

        # 1안: 백그라운드 API 서버 호환 시도
        api_url = "http://localhost:8000/v1/generate"
        payload = json.dumps({
            "prompt": f"{FILTER_SYSTEM_PROMPT}\n\n{prompt_content}",
            "max_tokens": 150,
            "temperature": 0.0
        }).encode('utf-8')
        try:
            req = urllib.request.Request(api_url, data=payload, headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=5) as resp:
                res_data = json.loads(resp.read().decode('utf-8'))
                verdict_raw = res_data['text'].strip()
        except Exception:
            pass

        # 2안: 로컬 GGUF 추론
        if not verdict_raw and local_llm:
            formatted_prompt = f"<｜User｜>{FILTER_SYSTEM_PROMPT}\n\n{prompt_content}<｜Assistant｜>"
            response = local_llm(
                formatted_prompt,
                max_tokens=150,
                temperature=0.1,
                stop=["<｜User｜>", "<｜Assistant｜>"],
                echo=False
            )
            verdict_raw = response['choices'][0]['text'].strip()
            if "</think>" in verdict_raw:
                verdict_raw = verdict_raw.split("</think>")[-1].strip()

        if verdict_raw:
            verdict = parse_filter_result(verdict_raw)
        else:
            # 기본값 우회 완화
            verdict = {"keep": True, "score": 0.6, "axis": "sector_theme", "reason": "기본 매칭(폴백)"}

        enriched = {**cand, "prefilter": verdict}
        # 점수 기준이 지나치게 수동 판정 시 누락되는 경우를 방지하기 위해 느슨하게 적용
        if (verdict["keep"] and verdict["score"] >= min_score) or verdict["score"] >= 0.4:
            kept.append(enriched)
        else:
            rejected.append(enriched)

    # 만약 통과된 기사가 하나도 없다면, 상위 3개를 강제로 패스시킵니다 (시스템 백다운 방지)
    if not kept and candidates:
        print("    ⚠️ 필터링 기준 미달로 모든 기사가 탈락하여 완화 로직(상위 3개 자동 구제)을 실행합니다.")
        sorted_candidates = sorted(rejected, key=lambda x: x.get("prefilter", {}).get("score", 0), reverse=True)
        kept = sorted_candidates[:3]
        rejected = sorted_candidates[3:]
        for item in kept:
            item["prefilter"]["keep"] = True
            item["prefilter"]["score"] = max(0.5, item["prefilter"].get("score", 0.5))

    return kept, rejected

def enrich_with_trafilatura(passed_articles: list[dict], max_body_chars: int = 1800) -> list[dict]:
    import trafilatura
    enriched_list = []
    for art in passed_articles:
        link = art.get("link", "")
        body_text = art.get("rss_summary", "")
        extracted_ok = False
        is_paywall = any(d in link.lower() for d in PAYWALL_DOMAINS)
        if link and not is_paywall:
            try:
                downloaded = trafilatura.fetch_url(link)
                if downloaded:
                    extracted = trafilatura.extract(downloaded, include_comments=False, include_tables=True, favor_recall=True)
                    if extracted and len(extracted.strip()) > 80:
                        body_text = re.sub(r"\n{3,}", "\n\n", extracted.strip())
                        extracted_ok = True
            except Exception:
                pass
        if len(body_text) > max_body_chars:
            body_text = body_text[:max_body_chars] + " ..."

        enriched_list.append({
            "source": art.get("source", "출처미상"),
            "region": art.get("region", "kr"),
            "title": art.get("title", "(제목 없음)"),
            "link": link,
            "content": body_text,
            "body_extracted": extracted_ok,
            "prefilter": art.get("prefilter", {})
        })
    return enriched_list

def generate_multiview_json_local(articles: list[dict], ts: str) -> dict:

    shortened_articles = []
    for art in articles[:10]:
        content = art.get("content", "")
        if len(content) > 350:
            content = content[:350] + " ..."
        shortened_articles.append({
            "source": art.get("source", ""),
            "title": art.get("title", ""),
            "content": content
        })

    full_prompt = build_prompt(shortened_articles, ts)
    force_local = os.environ.get("FORCE_LOCAL_LLM", "0") in ("1", "true", "TRUE")
    json_raw = "" if force_local else call_remote_llm(MULTI_VIEW_SYSTEM_PROMPT, full_prompt, max_tokens=4096, temperature=0.1)
    if json_raw:
        note_llm("본 요약·다중 관점", remote_model_name(), llm_chain.LAST["via"] or "remote")

    api_url = "http://localhost:8000/v1/generate"
    payload = json.dumps({
        "prompt": f"{MULTI_VIEW_SYSTEM_PROMPT}\n\n{full_prompt}",
        "max_tokens": 1800,
        "temperature": 0.1
    }).encode('utf-8')
    try:
        req = urllib.request.Request(api_url, data=payload, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=30) as resp:
            res_data = json.loads(resp.read().decode('utf-8'))
            json_raw = res_data['text'].strip()
    except Exception:
        pass

    if not json_raw:
        local_llm = load_local_llm(context_size=16384)
        if local_llm:
            formatted_prompt = f"<｜User｜>{MULTI_VIEW_SYSTEM_PROMPT}\n\n{full_prompt}<｜Assistant｜>"
            response = local_llm(
                formatted_prompt,
                max_tokens=1800,
                temperature=0.1,
                stop=["<｜User｜>", "<｜Assistant｜>"],
                echo=False
            )
            json_raw = response['choices'][0]['text'].strip()
            note_llm("본 요약·다중 관점", local_model_name(os.environ.get("MAIN_MODEL_PATH", "") or "DeepSeek-R1-Distill-Qwen-7B-Q4_K_M"), "local")
            if "</think>" in json_raw:
                json_raw = json_raw.split("</think>")[-1].strip()
        else:
            note_llm("본 요약·다중 관점", "LLM 없음(RSS 폴백)", "none")
            print("    ⚠️ 원격/로컬 LLM을 모두 사용할 수 없어 RSS 기사 기반 폴백 대시보드를 생성합니다.")
            fallback = parse_multiview_json("", ts)
            fallback["market_headline"] = articles[0]["title"] if articles else "시장 브리핑"
            fallback["one_line_summary"] = f"총 {len(articles)}건의 경제 뉴스/첨부자료를 수집해 정리했습니다."
            return fallback

    return parse_multiview_json(json_raw, ts)

# === FROM CELL 8 ===

# =========================================
# 5. 프롬프트 정의 및 이중 필터링 HTML 대시보드 빌더
# =========================================
import json

def build_prompt(articles: list[dict], ts: str) -> str:
    blocks = []
    for i, art in enumerate(articles, start=1):
        blocks.append(f"[{i}] ({art['source']}) {art['title']}\n{art['content']}")
    news_text = "\n\n".join(blocks)
    return f"""아래 국내 및 미국 시장·경제 뉴스를 분석해 센티 태그와 뷰·축 메타데이터가 포함된 HTML 대시보드용 JSON만 출력하세요. (영문 기사도 모두 한국어로 요약)
기준 시각("generated_at"): "{ts}"

[허용 코드값]
- sentiment: "bullish" | "bearish" | "neutral" | "mixed"
- primary_axis / secondary_axes / axis: "supply_flow" | "policy_rates" | "earnings" | "sector_theme"
- horizon: "intraday" | "swing" | "structural"
- actors: "foreign" | "institution" | "retail" | "policy_maker" | "corporate"

[출력 JSON 스키마]
{{
  "generated_at": "{ts}",
  "market_sentiment": "bullish|bearish|neutral|mixed",
  "sentiment_reason": "오늘 시장 레짐(Risk-On/Off·금리·달러·에너지 방향)과 핵심 동인 1문장",
  "market_headline": "시장 핵심 동인을 압축한 헤드라인 1문장",
  "one_line_summary": "거시·수급·에너지·섹터 간 연결고리를 짚는 핵심 인사이트 1문장",
  "default_view": "executive",
  "available_views": ["executive", "flow_radar", "policy_rate", "earnings_watch"],
  "views": {{
    "executive": {{"title": "종합 브리핑", "lead": "핵심 원인→시장 전이 경로→대응 포인트 1문장", "focus_axis": "all"}},
    "flow_radar": {{"title": "수급·외국인/기관 뷰", "lead": "자금 이동 방향(위험자산/안전자산·국내/해외·섹터 로테이션) 인사이트 1문장", "focus_axis": "supply_flow"}},
    "policy_rate": {{"title": "정책·금리·거시 뷰", "lead": "고용/물가/금리·관세/제재·에너지 수급이 자산가격에 미치는 구체적 경로 1문장", "focus_axis": "policy_rates"}},
    "earnings_watch": {{"title": "실적·업황 모멘텀 뷰", "lead": "실적·Capex·업황 변화가 어느 업종 밸류에이션/마진에 유리·불리한지 1문장", "focus_axis": "earnings"}}
  }},
  "top_themes": [
    {{
      "id": "theme_1",
      "title": "테마명",
      "sentiment": "bullish|bearish|neutral|mixed",
      "axes": {{
        "primary_axis": "supply_flow|policy_rates|earnings|sector_theme",
        "secondary_axes": ["sector_theme"],
        "horizon": "intraday|swing|structural",
        "actors": ["foreign"],
        "markets": ["KOSPI"],
        "sectors": ["반도체"],
        "tickers": []
      }},
      "fact": "핵심 사실 1문장",
      "insight": "증시 수급·업종·주가 함의 1문장",
      "sources": ["언론사명"]
    }}
  ],
  "flows": {{
    "sentiment": "bullish|bearish|neutral|mixed",
    "market_supply": "증시 수급 및 지수·업종 쏠림 요약",
    "foreign": "외국인 매수/매도 및 대상 업종·환율 연계",
    "institution": "기관 매매 동향 및 특징",
    "supply_takeaway": "수급 시사점 1문장"
  }},
  "policy_and_rates": {{
    "sentiment": "bullish|bearish|neutral|mixed",
    "rates_and_fx": "기준금리·채권금리·환율 동향",
    "policy_and_industry": "정부 정책·규제·산업 지원 이슈"
  }},
  "earnings_momentum": {{
    "sentiment": "bullish|bearish|neutral|mixed",
    "highlights": "실적 발표·수주·업황 모멘텀 요약"
  }},
  "checkpoints": [
    {{
      "text": "확인할 지표·일정·리스크 1줄",
      "axis": "supply_flow|policy_rates|earnings|sector_theme",
      "horizon": "intraday|swing|structural"
    }}
  ],
  "articles": [
    {{
      "index": 1,
      "source": "매체명",
      "title": "한국어 제목 (영문 기사는 반드시 한국어로 번역)",
      "summary": "핵심 내용 한국어 1~2문장 요약",
      "sentiment": "bullish|bearish|neutral|mixed",
      "primary_axis": "supply_flow|policy_rates|earnings|sector_theme"
    }}
  ]
}}

[뉴스 목록]
{news_text}
"""

def build_html_dashboard(data: dict, kept_articles: list[dict], rejected_articles: list[dict]) -> str:
    safe_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    safe_kept = json.dumps(kept_articles, ensure_ascii=False).replace("</", "<\\/")
    safe_rejected = json.dumps(rejected_articles, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>국내 시장·경제 다중 뷰 브리핑</title>
<style>
  :root {{
    --bg: #0f172a; --panel: #1e293b; --panel-2: #162033;
    --text: #f1f5f9; --muted: #94a3b8; --border: #334155; --accent: #38bdf8;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans KR", sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
  }}
  .wrap {{ max-width: 1180px; margin: 0 auto; padding: 24px 16px 48px; }}
  .hero, .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 16px; margin-bottom: 14px; }}
  .badge {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
  .s-bullish {{ background: rgba(22,163,74,.18); color: #4ade80; }}
  .s-bearish {{ background: rgba(220,38,38,.18); color: #f87171; }}
  .s-mixed   {{ background: rgba(217,119,6,.18); color: #fbbf24; }}
  .s-neutral {{ background: rgba(100,116,139,.2); color: #cbd5e1; }}
  .tabs {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }}
  .tab-btn {{ background: var(--panel); color: var(--text); border: 1px solid var(--border); padding: 8px 14px; border-radius: 10px; cursor: pointer; font-weight: 600; }}
  .tab-btn.active {{ background: var(--accent); color: #082f49; border-color: var(--accent); }}
  .filters {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; margin-bottom: 16px; font-size: 12px; }}
  select, .chip {{ background: var(--panel); color: var(--text); border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; font-size: 12px; }}
  .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }}
  .tag {{ display: inline-block; font-size: 11px; padding: 2px 8px; border-radius: 6px; background: rgba(148,163,184,.15); color: #e2e8f0; margin-right: 6px; margin-top: 4px; }}
  .insight {{ margin-top: 8px; padding-left: 10px; border-left: 3px solid var(--accent); color: #e2e8f0; font-size: 13px; }}
  .muted {{ color: var(--muted); font-size: 12px; }}
  a {{ color: var(--accent); text-decoration: none; }}
</style>
</head>
<body>
<div class="wrap">
  <section class="hero">
    <div style="display:flex; justify-content:space-between; align-items:center;">
       <h2>이중 필터 기반 다중 뷰 대시보드</h2>
       <span id="market-sentiment-badge" class="badge s-neutral">NEUTRAL</span>
    </div>
    <p id="market-headline" style="font-size:18px; font-weight:bold; margin:10px 0;"></p>
    <p id="one-line-summary" style="color:var(--muted);"></p>
  </section>
  <nav class="tabs" id="view-tabs"></nav>
  <section class="grid-2" id="themes-container"></section>
</div>
<script id="briefing-json" type="application/json">{safe_json}</script>
<script>
  const data = JSON.parse(document.getElementById("briefing-json").textContent);
  document.getElementById("market-headline").textContent = data.market_headline || "대시보드 준비 완료";
  document.getElementById("one-line-summary").textContent = data.one_line_summary || "데이터 분석 대기 중";
  const badge = document.getElementById("market-sentiment-badge");
  badge.className = "badge s-" + (data.market_sentiment || "neutral");
  badge.textContent = (data.market_sentiment || "neutral").toUpperCase();
</script>
</body>
</html>"""

# =========================================
# 6. 원격 LLM(Groq/OpenAI 호환) + 첨부파일 입출력 + 액션러너 엔트리포인트
# =========================================
import requests
import llm_chain

def _json_object_ok(text: str) -> bool:
    found = re.search(r"\{[\s\S]*\}", text)
    try:
        data = json.loads(found.group(0) if found else text)
    except ValueError:
        return False
    return isinstance(data, dict) and bool(data)


def call_remote_llm(system_prompt: str, user_prompt: str, max_tokens: int = 1800, temperature: float = 0.1) -> str:
    return llm_chain.chat(system_prompt, user_prompt, max_tokens=max_tokens, temperature=temperature, accept=_json_object_ok)


def _extract_file_text(path: Path, max_chars: int = 4000) -> str:
    suf = path.suffix.lower()
    if suf == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        pages = [p.extract_text() or "" for p in reader.pages[:15]]
        return "\n".join(pages).strip()[:max_chars]
    raw = path.read_text(encoding="utf-8", errors="replace")
    if suf in (".html", ".htm"):
        extracted = trafilatura.extract(raw, include_comments=False, include_tables=True) or ""
        return (extracted or clean_html_text(raw))[:max_chars]
    return raw.strip()[:max_chars]


def load_attachments(max_chars: int = 4000) -> list[dict]:
    items = []
    raw_paths = os.environ.get("ATTACH_PATHS", "").replace("\n", ",")
    for p_str in [x.strip() for x in raw_paths.split(",") if x.strip()]:
        p = Path(p_str)
        if not p.exists() or not p.is_file():
            print(f"    ⚠️ 첨부파일 경로 없음: {p}")
            continue
        try:
            text = _extract_file_text(p, max_chars=max_chars)
            if text:
                items.append({
                    "source": "첨부파일",
                    "title": f"[첨부] {p.name}",
                    "link": "",
                    "content": text,
                    "rss_summary": text[:300],
                    "body_extracted": True,
                    "is_attachment": True,
                    "prefilter": {"keep": True, "score": 1.0, "axis": "sector_theme", "reason": "사용자 첨부파일"},
                })
        except Exception as e:
            print(f"    ⚠️ 첨부파일 읽기 실패({p.name}): {e}")

    raw_urls = os.environ.get("ATTACH_URLS", "").replace("\n", ",")
    for u in [x.strip() for x in raw_urls.split(",") if x.strip()]:
        try:
            downloaded = trafilatura.fetch_url(u)
            text = trafilatura.extract(downloaded, include_comments=False, include_tables=True) if downloaded else ""
            if not text:
                r = requests.get(u, headers=BROWSER_HEADERS, timeout=15)
                r.raise_for_status()
                text = clean_html_text(r.text)
            if text:
                items.append({
                    "source": "첨부URL",
                    "title": f"[첨부URL] {u[:80]}",
                    "link": u,
                    "content": text[:max_chars],
                    "rss_summary": text[:300],
                    "body_extracted": True,
                    "is_attachment": True,
                    "prefilter": {"keep": True, "score": 1.0, "axis": "sector_theme", "reason": "사용자 첨부URL"},
                })
        except Exception as e:
            print(f"    ⚠️ 첨부URL 읽기 실패({u}): {e}")
    return items


def send_telegram_attachments(briefing_data: dict, html_path: Path, json_path: Path) -> bool:
    if os.environ.get("SEND_TELEGRAM", "0") not in ("1", "true", "TRUE", "yes"):
        return False
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("    ⚠️ TELEGRAM_BOT_TOKEN 또는 TELEGRAM_CHAT_ID가 없어 첨부 전송을 건너뜁니다.")
        return False

    sentiment = str(briefing_data.get("market_sentiment", "neutral")).upper()
    headline = briefing_data.get("market_headline", "국내 시장 브리핑")
    summary = briefing_data.get("one_line_summary", "")
    snap_url = os.environ.get("SNAPSHOT_URL", "https://junghh21.github.io/SNAPSHOT/")
    caption = (
        f"📊 [Market Briefing] {briefing_data.get('generated_at', '')}\n"
        f"• 센티: {sentiment}\n"
        f"• {headline}\n"
        f"{summary}\n"
        f"🔗 Snapshot: {snap_url}"
    )[:1000]

    url = f"https://api.telegram.org/bot{token}/sendDocument"
    ok = True
    files_to_send = [html_path]
    if os.environ.get("ATTACH_JSON", "0") in ("1", "true", "TRUE", "yes"):
        files_to_send.append(json_path)

    for idx, fpath in enumerate(files_to_send):
        if not fpath.exists():
            continue
        with open(fpath, "rb") as fh:
            data = {"chat_id": chat_id}
            if idx == 0:
                data["caption"] = caption
            resp = requests.post(url, data=data, files={"document": (fpath.name, fh)}, timeout=30)
            if not resp.ok:
                print(f"    ⚠️ Telegram sendDocument 실패({fpath.name}): {resp.status_code} {resp.text[:200]}")
                ok = False
            else:
                print(f"✓ Telegram 첨부파일 전송 완료: {fpath.name}")
    return ok


def inject_snapshot_top(index_path: Path, data: dict, briefing_rel_url: str = "./briefing/market_briefing.html", articles: list[dict] | None = None) -> bool:
    if not index_path.exists():
        print(f"    ⚠️ 스냅샷 index.html 없음 (건너뜀): {index_path}")
        return False
    raw = index_path.read_text(encoding="utf-8", errors="replace")
    start_m = "<!-- MARKET_BRIEFING_TOP_START -->"
    end_m = "<!-- MARKET_BRIEFING_TOP_END -->"

    sent = str(data.get("market_sentiment", "neutral")).lower()
    badge_bg = {"bullish": "#163b2d", "bearish": "#3b1822", "mixed": "#3b3016"}.get(sent, "#1a2533")
    badge_fg = {"bullish": "#37d39a", "bearish": "#ff6b81", "mixed": "#f5b942"}.get(sent, "#8aa0b6")

    theme_rows = []
    for t in (data.get("top_themes") or [])[:3]:
        if not isinstance(t, dict):
            continue
        t_title = str(t.get("title") or t.get("name") or "").strip()
        t_ins = str(t.get("insight") or t.get("fact") or "").strip()
        t_sent = str(t.get("sentiment") or "neutral").lower()
        t_col = {"bullish": "#37d39a", "bearish": "#ff6b81", "mixed": "#f5b942"}.get(t_sent, "#8aa0b6")
        if t_title:
            theme_rows.append(
                f'<div style="background:#0f1620;border:1px solid #1f2b3a;border-left:3px solid {t_col};border-radius:8px;padding:7px 10px;font-size:12px;color:#c2d1e0;">'
                f'<b style="color:#e6edf3;margin-right:6px;">#{html.escape(t_title)}</b>{html.escape(t_ins)}</div>'
            )
    themes_html = f'<div style="display:grid;gap:6px;margin:8px 0;">{"".join(theme_rows)}</div>' if theme_rows else ""
    views_obj = data.get("views") if isinstance(data.get("views"), dict) else {}
    view_pills = []
    for vk, vlabel in (("flow_radar", "수급"), ("policy_rate", "정책·금리"), ("earnings_watch", "실적·업황")):
        v_lead = str((views_obj.get(vk) or {}).get("lead", "")).strip()
        if v_lead:
            view_pills.append(
                f'<div style="background:#0f1620;border:1px solid #1f2b3a;border-radius:8px;padding:7px 10px;font-size:12px;color:#c2d1e0;">'
                f'<b style="color:#3aa0ff;margin-right:6px;">[{vlabel}]</b>{html.escape(v_lead)}</div>'
            )
    views_html = f'<div style="display:grid;gap:6px;margin:8px 0;">{"".join(view_pills)}</div>' if view_pills else ""

    cps = [c.get("text", "") for c in (data.get("checkpoints") or [])[:3] if isinstance(c, dict) and c.get("text")]
    cps_html = "".join(f'<li style="margin:3px 0;color:#c2d1e0;font-size:13px;">{html.escape(c)}</li>' for c in cps)

    # 기사별 뉴스 요약 카드 (data["articles"] 우선, index 기반 원문 링크/region 매칭)
    art_map = {str(a.get("title", "")).strip(): a for a in (articles or []) if isinstance(a, dict)}
    summary_items = []
    for item in (data.get("articles") or [])[:8]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title", "")).strip()
        idx = item.get("index")
        base_art = articles[idx - 1] if (isinstance(idx, int) and articles and 1 <= idx <= len(articles)) else art_map.get(title, {})
        if not title:
            title = str(base_art.get("title", "")).strip()
        src = str(item.get("source", "") or base_art.get("source", "")).strip()
        link = str(item.get("link", "") or base_art.get("link", "")).strip()
        reg_val = str(base_art.get("region", "")).lower()
        summary = str(item.get("summary", "") or item.get("impact", "") or base_art.get("content", "")[:160]).strip()
        s_tag = str(item.get("sentiment", "neutral")).lower()
        ax_tag = str(item.get("primary_axis") or (base_art.get("prefilter") or {}).get("axis") or "sector_theme").lower()
        summary_items.append((src, title, summary, link, s_tag, ax_tag, reg_val))
    if not summary_items and articles:
        for a in articles[:6]:
            if not isinstance(a, dict):
                continue
            raw_c = re.sub(r"\s+", " ", str(a.get("content", "") or a.get("rss_summary", ""))).strip()
            ax_tag = str((a.get("prefilter") or {}).get("axis") or "sector_theme").lower()
            summary_items.append((str(a.get("source", "")), str(a.get("title", "")), raw_c[:160], str(a.get("link", "")), "neutral", ax_tag, str(a.get("region", "")).lower()))

    ax_labels = {"supply_flow": "수급", "policy_rates": "정책·금리", "earnings": "실적", "sector_theme": "업황·테마"}
    cards_html = ""
    if summary_items:
        cards = []
        for src, title, summ, link, s_tag, ax_tag, reg_val in summary_items:
            reg = reg_val
            low_sl = (src + " " + link).lower()
            if not reg:
                if any(k in low_sl for k in ("oilprice", "ogj.com", "rbnenergy", "eia.gov", "einnews", "energy.ec.europa", "europeangashub", "lngindustry", "naturalgasintel")):
                    reg = "energy"
                elif any(k in low_sl for k in ("cnbc", "marketwatch", "wsj", "bloomberg", "seekingalpha", "investing.com", "nasdaq", "dowjones.io")):
                    reg = "us"
                else:
                    reg = "kr"
            if reg == "energy":
                reg_badge = '<span style="background:#332412;color:#f5b942;border-radius:4px;padding:1px 5px;font-size:10px;font-weight:700;margin-right:4px;">ENERGY</span>'
            elif reg == "us":
                reg_badge = '<span style="background:#19283a;color:#6eb6ff;border-radius:4px;padding:1px 5px;font-size:10px;font-weight:700;margin-right:4px;">US</span>'
            else:
                reg_badge = '<span style="background:#172e28;color:#37d39a;border-radius:4px;padding:1px 5px;font-size:10px;font-weight:700;margin-right:4px;">KR</span>'
            ax_badge = f'<span style="background:#16202e;color:#9fb2c7;border:1px solid #27374a;border-radius:4px;padding:1px 5px;font-size:10px;margin-right:4px;">{html.escape(ax_labels.get(ax_tag, ax_tag))}</span>'
            t_el = f'<a href="{html.escape(link)}" target="_blank" rel="noopener" style="color:#e6edf3;text-decoration:none;font-weight:600;font-size:13px;">{html.escape(title)}</a>' if link else f'<span style="color:#e6edf3;font-weight:600;font-size:13px;">{html.escape(title)}</span>'
            cards.append(
                f'<div style="background:#0f1620;border:1px solid #1f2b3a;border-radius:10px;padding:10px 12px;">'
                f'<div style="display:flex;justify-content:space-between;gap:8px;margin-bottom:4px;font-size:11px;color:#8aa0b6;">'
                f'<span>{reg_badge}{html.escape(src)}</span><span>{ax_badge}{html.escape(s_tag.upper())}</span></div>'
                f'<div style="margin-bottom:5px;line-height:1.35;">{t_el}</div>'
                f'<div style="font-size:12px;color:#9fb2c7;line-height:1.45;">{html.escape(summ)}</div>'
                f'</div>'
            )
        cards_html = f'<div style="display:grid;gap:10px;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));margin-top:12px;">{"".join(cards)}</div>'

    usage_html = ""
    usage = [u for u in (data.get("llm_usage") or []) if isinstance(u, dict)]
    if usage:
        usage_html = '<div style="margin-top:10px;font-size:11px;color:#6b7f95;display:flex;flex-wrap:wrap;gap:4px 12px;">' + "".join(f'<span>{html.escape(str(u.get("purpose", "")))}: <b style="color:#8aa0b6;">{html.escape(str(u.get("model", "")))}</b></span>' for u in usage) + "</div>"
    block = f"""{start_m}
<section class="cat" id="news-briefing-top" style="margin:0 0 28px;">
  <style>
    #news-briefing-top h2 {{ flex-wrap:wrap; gap:6px 10px; }}
    @media (max-width:600px) {{
      #news-briefing-top h2 .nb-act {{ margin-left:0 !important; width:100%; justify-content:space-between; }}
      #news-briefing-top h2 .count {{ margin-left:0; }}
    }}
  </style>
  <h2>
    <span class="dot"></span>
    <span>NEWS BRIEFING</span>
    <span class="count">{html.escape(str(data.get("generated_at", "")))}</span>
    <span class="nb-act" style="margin-left:auto;display:flex;align-items:center;gap:8px;">
      <span style="background:{badge_bg};color:{badge_fg};border:1px solid #27374a;border-radius:999px;padding:2px 10px;font-size:11px;font-weight:700;letter-spacing:.4px;">{html.escape(sent.upper())}</span>
      <a href="{html.escape(briefing_rel_url)}" style="text-decoration:none;background:#16202e;color:#3aa0ff;border:1px solid #27374a;border-radius:8px;padding:4px 10px;font-size:12px;font-weight:600;">상세 대시보드 ↗</a>
    </span>
  </h2>
  <div style="background:#121a26;border:1px solid #1f2b3a;border-radius:14px;padding:16px 18px;box-shadow:0 8px 30px rgba(0,0,0,.35);">
    <div style="font-size:16px;font-weight:700;color:#e6edf3;margin-bottom:6px;">{html.escape(str(data.get("market_headline", "")))}</div>
    <div style="font-size:14px;color:#9fb2c7;margin-bottom:10px;">{html.escape(str(data.get("one_line_summary", "")))}</div>
    {f'<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;">{themes_html}</div>' if themes_html else ''}
    {views_html}
    {f'<ul style="margin:6px 0 0 18px;padding:0;">{cps_html}</ul>' if cps_html else ''}
    {usage_html}
  </div>
</section>
{end_m}"""

    if start_m in raw and end_m in raw:
        updated = re.sub(re.escape(start_m) + r"[\s\S]*?" + re.escape(end_m), lambda _: block, raw, count=1)
    elif "<main>" in raw:
        updated = raw.replace("<main>", "<main>\n" + block, 1)
    elif "<body" in raw:
        updated = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + "\n" + block, raw, count=1)
    else:
        updated = block + "\n" + raw

    index_path.write_text(updated, encoding="utf-8")
    print(f"✓ 스냅샷 상단 뉴스 요약 반영 완료: {index_path}")
    return True


TE_BRIEF_TARGETS = [
    ("te-gold", "Gold", "https://tradingeconomics.com/commodity/gold"),
    ("te-natural-gas", "Natural Gas (TE)", "https://tradingeconomics.com/commodity/natural-gas"),
    ("te-us-bond-yield", "US 10Y Bond Yield", "https://tradingeconomics.com/united-states/government-bond-yield"),
    ("te-us-stock-market", "US Stock Market", "https://tradingeconomics.com/united-states/stock-market"),
]


def update_te_briefings(index_path: Path) -> bool:
    """Fetch TradingEconomics #description for the 4 macro/commodity items,
    summarize via llm_chain into 3 Korean bullets each, update summaries.json,
    and update the Briefing strip in index.html."""
    import requests
    from bs4 import BeautifulSoup

    hdr = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    fetched: dict[str, tuple[str, str]] = {}
    for slug, title, url in TE_BRIEF_TARGETS:
        try:
            r = requests.get(url, headers=hdr, timeout=15)
            if not r.ok:
                print(f"    ⚠️ TE 수집 실패({slug}): HTTP {r.status_code}")
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            el = soup.select_one("#description")
            txt = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip() if el else ""
            if txt:
                fetched[slug] = (title, txt[:1500])
        except Exception as e:
            print(f"    ⚠️ TE 예외({slug}): {e}")

    sfile = index_path.parent / "summaries.json"
    merged: dict = {}
    try:
        if sfile.exists():
            merged = json.loads(sfile.read_text(encoding="utf-8"))
    except Exception:
        merged = {}

    if fetched and llm_chain.available():
        blocks = "\n\n".join(f"[{slug}] ({title})\n{txt}" for slug, (title, txt) in fetched.items())
        prompt = (
            "아래 4개 거시·원자재 항목의 영문 원문을 각각 한국어 3줄로 요약하세요.\n"
            "규칙:\n"
            "1. 각 줄은 50자 이내, 번호/불릿 기호 없이 순수 문장만 작성하세요.\n"
            "2. 원문에 없는 수치나 사실을 추가하지 마세요.\n\n"
            f"{blocks}\n\n"
            '다음 JSON 객체만 출력하세요:\n'
            '{"items":{"te-gold":["줄1","줄2","줄3"],"te-natural-gas":["줄1","줄2","줄3"],"te-us-bond-yield":["줄1","줄2","줄3"],"te-us-stock-market":["줄1","줄2","줄3"]}}'
        )
        sys_p = "당신은 글로벌 거시·원자재 시장 브리핑 요약기입니다. 반드시 순수 JSON만 출력하세요."

        def _ok(text: str) -> bool:
            try:
                m = re.search(r"\{.*\}", text, flags=re.DOTALL)
                d = json.loads(m.group(0) if m else text)
                return isinstance(d, dict) and isinstance(d.get("items"), dict)
            except ValueError:
                return False

        raw_llm = llm_chain.chat(sys_p, prompt, max_tokens=1200, temperature=0.2, accept=_ok)
        if raw_llm:
            try:
                m = re.search(r"\{.*\}", raw_llm, flags=re.DOTALL)
                parsed = json.loads(m.group(0) if m else raw_llm).get("items") or {}
                kst_ts = datetime.now(timezone(timedelta(hours=9))).strftime("%m-%d %H:%M")
                updated_cnt = 0
                for slug, (title, _) in fetched.items():
                    lines = parsed.get(slug)
                    if isinstance(lines, list):
                        clean_lines = [str(x).strip(" •-\t") for x in lines if str(x).strip()][:4]
                        if clean_lines:
                            merged[slug] = {"title": title, "lines": clean_lines, "ts": kst_ts}
                            updated_cnt += 1
                print(f"✓ TE 4종 요약 완료 ({updated_cnt}건, {llm_chain.LAST.get('model') or 'llm'})")
            except Exception as e:
                print(f"    ⚠️ TE 요약 파싱 실패: {e}")

    if not merged:
        return False

    try:
        sfile.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"    ⚠️ summaries.json 저장 실패: {e}")

    if not index_path.exists():
        return False

    briefs = []
    for slug in sorted(merged):
        s = merged[slug]
        lis = "".join(f"<li>{html.escape(str(x))}</li>" for x in s.get("lines", []))
        briefs.append(
            f'<article class="brief"><header><span class="bt">{html.escape(str(s.get("title", slug)))}</span>'
            f'<time>{html.escape(str(s.get("ts", "")))} KST</time></header><ul>{lis}</ul></article>'
        )
    sec_html = (
        f'<section class="cat" id="sec0"><h2><span class="dot brief-dot"></span>Briefing'
        f'<span class="count">{len(briefs)}</span></h2>'
        f'<div class="grid briefs">{"".join(briefs)}</div></section>'
    )
    raw = index_path.read_text(encoding="utf-8", errors="replace")
    pat = r'<section class="cat"(?:\s+id="sec0")?><h2><span class="dot brief-dot"></span>Briefing[\s\S]*?</section>'
    if re.search(pat, raw):
        updated = re.sub(pat, lambda _: sec_html, raw, count=1)
    elif "<!-- MARKET_BRIEFING_TOP_END -->" in raw:
        updated = raw.replace("<!-- MARKET_BRIEFING_TOP_END -->", "<!-- MARKET_BRIEFING_TOP_END -->\n" + sec_html, 1)
    else:
        return False
    index_path.write_text(updated, encoding="utf-8")
    print(f"✓ 스냅샷 Briefing(4종) 반영 완료: {index_path}")
    return True


def main():
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"[{ts}] ⏳ 1단계: 국내 주식시장 RSS + 첨부파일 수집 시작...")
    attachments = load_attachments(max_chars=MAX_BODY_CHARS)
    if attachments:
        print(f"✓ 첨부파일/URL {len(attachments)}건 로드 완료")

    candidates = fetch_rss_candidates(RSS_FEEDS, per_feed=ITEMS_PER_FEED)
    print(f"✓ RSS 후보 기사 수집 완료: 총 {len(candidates)}개")

    passed, rejected = prefilter_candidates(
        candidates,
        min_score=MIN_KEEP_SCORE,
        max_kept=max(1, MAX_KEPT_ARTICLES - len(attachments)),
    )
    print(f"✓ 선행 필터 완료: 통과 {len(passed)}개 / 제외 {len(rejected)}개")

    articles_with_body = attachments + enrich_with_trafilatura(passed, max_body_chars=MAX_BODY_CHARS)
    if not articles_with_body:
        raise RuntimeError("수집된 기사 및 첨부파일이 없습니다.")

    briefing_data = generate_multiview_json_local(articles_with_body, ts)
    briefing_data["snapshot_url"] = os.environ.get("SNAPSHOT_URL", "https://junghh21.github.io/SNAPSHOT/")
    briefing_data["attachment_count"] = len(attachments)
    briefing_data["llm_usage"] = llm_usage_list()

    OUTPUT_JSON_PATH.write_text(json.dumps(briefing_data, ensure_ascii=False, indent=2), encoding="utf-8")
    html_doc = build_html_dashboard(briefing_data, articles_with_body, rejected)
    OUTPUT_HTML_PATH.write_text(html_doc, encoding="utf-8")

    print(f"✓ JSON 저장 완료: {OUTPUT_JSON_PATH.resolve()}")
    print(f"✓ HTML 저장 완료: {OUTPUT_HTML_PATH.resolve()}")
    snap_index = os.environ.get("SNAPSHOT_INDEX_HTML", "").strip()
    if snap_index:
        inject_snapshot_top(Path(snap_index), briefing_data, articles=articles_with_body)
        update_te_briefings(Path(snap_index))
    send_telegram_attachments(briefing_data, OUTPUT_HTML_PATH, OUTPUT_JSON_PATH)


if __name__ == "__main__":
    main()
