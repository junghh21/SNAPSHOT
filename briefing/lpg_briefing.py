import html
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import requests
from bs4 import BeautifulSoup

LPG_RSS_FEEDS = [
    {"source": "가스신문", "url": "https://www.gasnews.com/rss/allArticle.xml"},
    {"source": "i-gas저널", "url": "https://www.igasnet.com/rss/allArticle.xml"},
    {"source": "투데이에너지", "url": "https://www.todayenergy.kr/rss/allArticle.xml"},
    {"source": "에너지데일리", "url": "https://www.energydaily.co.kr/rss/allArticle.xml"},
    {"source": "에너지신문", "url": "https://www.energy-news.co.kr/rss/allArticle.xml"},
    {"source": "한국에너지신문", "url": "https://www.koenergy.co.kr/rss/allArticle.xml"},
]
KLPG_NEWS_URL = "https://www.klpg.or.kr/html/dh_board/lists/news01"

FEED_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; FeedFetcher/1.0)",
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}

LPG_CORE_KWS = ("lpg", "lp가스", "프로판", "부탄", "액화석유가스", "소형저장탱크", "벌크로리", "용기충전", "용기판매", "e1", "sk가스")
CAT_RULES = [
    ("LPG 안전", ("안전", "사고", "누출", "폭발", "화재", "점검", "가스안전공사", "kgs", "단속", "과징금", "법령", "예방", "검사")),
    ("LPG 용기", ("용기", "가스통", "재검사", "각인", "밸브", "이음부", "용기충전", "용기판매")),
    ("LPG 유통", ("유통", "판매소", "충전소", "벌크", "저장탱크", "가격", "공급가격", "cp", "배관망", "군단위", "e1", "sk가스", "물류", "판매점")),
]


def clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    no_tags = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(no_tags)).strip()


def classify_lpg_category(title: str, summary: str) -> str | None:
    low = f"{title} {summary}".lower()
    if not any(k in low for k in LPG_CORE_KWS):
        return None
    for cat, kws in CAT_RULES:
        if any(k in low for k in kws):
            return cat
    return "LPG 일반"


def fetch_lpg_news(per_feed: int = 30) -> list[dict]:
    items = []
    seen = set()
    for feed in LPG_RSS_FEEDS:
        src = feed["source"]
        url = feed["url"]
        try:
            r = requests.get(url, headers=FEED_HEADERS, timeout=12, allow_redirects=True)
            if not r.ok or not r.content:
                print(f"    ⚠️ RSS 실패({src}): {r.status_code}")
                continue
            r.encoding = r.apparent_encoding or r.encoding or "utf-8"
            root = ET.fromstring(r.text)
            count = 0
            for el in root.findall(".//item")[:per_feed]:
                title = clean_text(el.findtext("title"))
                link = (el.findtext("link") or "").strip()
                desc = clean_text(el.findtext("description"))
                pub = (el.findtext("pubDate") or "").strip()
                if not title or title in seen:
                    continue
                cat = classify_lpg_category(title, desc)
                if not cat:
                    continue
                seen.add(title)
                items.append({
                    "source": src,
                    "category": cat,
                    "title": title,
                    "link": link,
                    "summary": desc[:260],
                    "pub_date": pub[:25],
                })
                count += 1
            print(f"    ✓ {src}: LPG 기사 {count}건")
        except Exception as e:
            print(f"    ⚠️ RSS 예외({src}): {e}")

    try:
        r = requests.get(KLPG_NEWS_URL, headers={"User-Agent": FEED_HEADERS["User-Agent"]}, timeout=12, allow_redirects=True)
        if not r.ok or not r.content:
            print(f"    ⚠️ 대한LPG협회 실패: {r.status_code}")
        else:
            r.encoding = r.apparent_encoding or r.encoding or "utf-8"
            soup = BeautifulSoup(r.text, "html.parser")
            count = 0
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if "dh_board/views/" not in href:
                    continue
                title = clean_text(a.get_text(" ", strip=True))
                if not title or title in seen:
                    continue
                cat = classify_lpg_category(title, "")
                if not cat:
                    continue
                parent = a.find_parent(["li", "tr", "div"])
                ptxt = parent.get_text(" ", strip=True) if parent else ""
                m_dt = re.search(r"\d{4}-\d{2}-\d{2}", ptxt)
                seen.add(title)
                items.append({
                    "source": "대한LPG협회",
                    "category": cat,
                    "title": title,
                    "link": "https://www.klpg.or.kr" + href.rstrip("?"),
                    "summary": "",
                    "pub_date": m_dt.group(0) if m_dt else "",
                })
                count += 1
                if count >= per_feed:
                    break
            print(f"    ✓ 대한LPG협회: LPG 기사 {count}건")
    except Exception as e:
        print(f"    ⚠️ 대한LPG협회 예외: {e}")
    return items


def _prev_n_weeks(max_ww: str, n: int = 10) -> list[tuple[str, str, str, str]]:
    """Return n tuples of (year, month_2d, week_1d, label) ending at max_ww like '2026114'."""
    y = int(max_ww[:4])
    m = int(max_ww[4:6])
    w = int(max_ww[6:7])
    res = []
    for _ in range(n):
        res.append((f"{y}", f"{m:02d}", f"{w}", f"{str(y)[2:]}.{m:02d}.{w}주"))
        w -= 1
        if w < 1:
            m -= 1
            if m < 1:
                y -= 1
                m = 12
            w = 4
    res.reverse()
    return res


def fetch_opinet_lpg_10w() -> dict:
    url = "https://www.opinet.co.kr/user/dopcsavsel/dopCsAreaselSelect.do"
    hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": url}
    s = requests.Session()
    r0 = s.get(url, headers=hdr, timeout=15)
    r0.raise_for_status()
    soup0 = BeautifulSoup(r0.text, "html.parser")
    max_ww_el = soup0.find("input", {"name": "h_maxWW"})
    max_ww = max_ww_el["value"].strip() if max_ww_el and max_ww_el.get("value") else "2026114"
    weeks = _prev_n_weeks(max_ww, 10)

    def _to_float(val: str) -> float | None:
        try:
            return round(float(str(val).replace(",", "").strip()), 2)
        except Exception:
            return None

    series = []
    for y, m, w, label in weeks:
        payload = {
            "INIF_FLAG": "Y",
            "viewType": "EQUAL",
            "AREA_TOT_CNT": "18",
            "KNOC_PD_CD_TOT_CNT": "3",
            "KNOC_PD_CD_CNT": "2",
            "AREA_CNT": "1",
            "TERM": "W",
            "STA_Y": y, "STA_M": m, "STA_W": w,
            "END_Y": y, "END_M": m, "END_W": w,
            "OIL_CD_K021_P": "Y",
            "OIL_CD_K022_P": "Y",
            "AREA_CD_20": "Y",
        }
        r = s.post(url, data=payload, headers=hdr, timeout=15)
        soup = BeautifulSoup(r.text, "html.parser")
        jg = (None, None)
        for tr in soup.select("table tr"):
            cols = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(cols) >= 3 and "전남광주" in cols[0]:
                jg = (_to_float(cols[1]), _to_float(cols[2]))
                break
        series.append({
            "week": label,
            "propane": jg[0],
            "butane": jg[1],
        })

    return {
        "source_url": "https://www.opinet.co.kr/user/dopcsavsel/dopCsAvselSelect.do",
        "region": "전남광주",
        "unit": "원/kg",
        "latest_ww": max_ww,
        "weeks": series,
    }


def _select_top_lpg(articles: list[dict], limit: int = 5) -> list[dict]:
    prio = {"LPG 안전": 4, "LPG 유통": 3, "LPG 용기": 2, "LPG 일반": 1}
    ranked = sorted(articles, key=lambda a: prio.get(a.get("category", ""), 0), reverse=True)
    return ranked[:limit]


LLM_USED: list[dict] = []


def summarize_lpg_with_llm(articles: list[dict], opinet: dict) -> dict:
    top5 = _select_top_lpg(articles, 5)
    fallback_items = [
        {
            "index": i + 1,
            "category": a["category"],
            "source": a["source"],
            "title": a["title"],
            "link": a["link"],
            "meaning": a["summary"] or a["title"],
        }
        for i, a in enumerate(top5)
    ]
    fallback = {
        "headline": f"LPG 핵심 기사 {len(top5)}선 및 전남·광주 용기충전소 10주 가격 추이",
        "summary": "가스신문·i-gas저널·투데이에너지·에너지데일리·에너지신문·한국에너지신문에서 선별한 중요 LPG 이슈 5건입니다.",
        "top_articles": fallback_items,
    }
    api_key = (os.environ.get("LLM_API_KEY") or os.environ.get("GROQ_API_KEY") or "").strip()
    if not api_key or not articles:
        return fallback
    api_url = os.environ.get("LLM_API_URL", "https://api.groq.com/openai/v1/chat/completions").strip()
    model = os.environ.get("LLM_MODEL", "Qwen4-35B-A3B").strip()
    try:
        timeout_s = max(10, int(os.environ.get("LLM_TIMEOUT_S", "45")))
    except ValueError:
        timeout_s = 45
    try:
        extra_body = json.loads(os.environ.get("LLM_EXTRA_BODY", "") or "{}")
    except ValueError:
        extra_body = {}
    if not isinstance(extra_body, dict):
        extra_body = {}
    lines = [f"[{i+1}] ({a['category']} | {a['source']}) {a['title']} - {a['summary'][:140]}" for i, a in enumerate(articles[:12])]
    w_txt = ", ".join(f"{x['week']}: 프로판 {x['propane']} / 부탄 {x['butane']}" for x in opinet.get("weeks", []))
    prompt = (
        f"아래 [LPG 기사 후보] 중에서 업계·유통·용기·안전 관점으로 가장 중요한 기사 5개의 번호(index)를 고르고, 각 기사의 핵심 사실과 실질적 의미(meaning)를 1~2문장으로 요약하세요.\n"
        f"규칙:\n"
        f"1. top_articles의 각 항목은 반드시 [LPG 기사 후보]의 번호(1~{min(len(articles), 12)}) 중에서 중복 없이 5개만 고르세요.\n"
        f"2. 오피넷 가격 추이는 headline과 summary에만 반영하고, top_articles에는 절대 오피넷 내용을 넣지 마세요.\n"
        f"3. meaning은 반드시 선택한 index 기사의 내용만 근거로 작성하세요.\n\n"
        f"[오피넷 전남광주 10주 가격 (headline/summary 참고용)] {w_txt}\n\n"
        f"[LPG 기사 후보]\n" + "\n".join(lines) + "\n\n"
        f"다음 JSON 객체만 출력하세요:\n"
        f'{{"headline":"핵심 헤드라인 1문장","summary":"전체 요약 1~2문장","top_articles":[{{"index":1,"meaning":"해당 기사에서 무엇이 달라지며 현장·가격·안전에 어떤 의미가 있는지 1~2문장"}}]}}'
    )
    try:
        resp = requests.post(
            api_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": "당신은 국내 LPG 산업·유통·용기·안전 전문 애널리스트입니다. 반드시 후보 기사의 index와 해당 기사의 의미(meaning)만 순수 JSON으로 출력하세요."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.1,
                "max_tokens": 1100,
                "response_format": {"type": "json_object"},
                **extra_body,
            },
            timeout=timeout_s,
        )
        if resp.ok:
            txt = resp.json()["choices"][0]["message"]["content"].strip()
            txt = re.sub(r"<think>[\s\S]*?</think>", "", txt).strip()
            if "</think>" in txt:
                txt = txt.split("</think>")[-1].strip()
            m = re.search(r"\{.*\}", txt, flags=re.DOTALL)
            parsed = json.loads(m.group(0) if m else txt)
            if isinstance(parsed, dict) and parsed.get("headline"):
                LLM_USED.append({"purpose": "기사 선별·요약", "model": model, "via": os.environ.get("LLM_VIA", "remote")})
                out_top = []
                seen_idx: set[int] = set()
                for item in (parsed.get("top_articles") or []):
                    if not isinstance(item, dict):
                        continue
                    idx = item.get("index")
                    if not isinstance(idx, int) or idx < 1 or idx > len(articles) or idx in seen_idx:
                        continue
                    seen_idx.add(idx)
                    base = articles[idx - 1]
                    out_top.append({
                        "index": idx,
                        "category": base.get("category", "LPG 일반"),
                        "source": base.get("source", ""),
                        "title": base.get("title", ""),
                        "link": base.get("link", ""),
                        "meaning": str(item.get("meaning") or base.get("summary") or ""),
                    })
                    if len(out_top) >= 5:
                        break
                if len(out_top) < 5:
                    used_links = {x["link"] for x in out_top}
                    for fb in fallback_items:
                        if fb["link"] not in used_links:
                            out_top.append(fb)
                            used_links.add(fb["link"])
                        if len(out_top) >= 5:
                            break
                return {
                    "headline": str(parsed.get("headline", fallback["headline"])),
                    "summary": str(parsed.get("summary", fallback["summary"])),
                    "top_articles": out_top or fallback_items,
                }
    except Exception as e:
        print(f"    ⚠️ LPG LLM 요약 폴백({model}): {e}")
    return fallback


def build_lpg_html(payload: dict) -> str:
    safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LPG 브리핑 & 전남·광주 용기충전소 가격</title>
<style>
  :root {{ --bg:#0a0e14; --panel:#121a26; --panel2:#16202e; --line:#1f2b3a; --txt:#e6edf3; --mut:#8aa0b6; --accent:#37d39a; --blue:#3aa0ff; --amber:#f5b942; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--txt); font:15px/1.55 "Inter",-apple-system,"Segoe UI","Noto Sans KR",sans-serif; }}
  .wrap {{ max-width:1280px; margin:0 auto; padding:22px 20px 60px; }}
  .top {{ display:flex; align-items:center; gap:12px; flex-wrap:wrap; border-bottom:1px solid var(--line); padding-bottom:14px; margin-bottom:20px; }}
  .top h1 {{ margin:0; font-size:20px; }}
  .back {{ margin-left:auto; text-decoration:none; color:var(--blue); background:var(--panel2); border:1px solid var(--line); border-radius:8px; padding:6px 12px; font-size:13px; font-weight:600; }}
  .card {{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:16px 18px; margin-bottom:18px; }}
  .tabs {{ display:flex; gap:8px; flex-wrap:wrap; margin:12px 0 14px; }}
  .tab {{ cursor:pointer; background:var(--panel2); color:var(--mut); border:1px solid var(--line); border-radius:999px; padding:5px 12px; font-size:12px; font-weight:600; }}
  .tab.active {{ background:var(--accent); color:#06131d; border-color:var(--accent); }}
  .grid {{ display:grid; gap:12px; grid-template-columns:repeat(auto-fill,minmax(320px,1fr)); }}
  .item {{ background:#0f1620; border:1px solid var(--line); border-radius:10px; padding:12px 14px; }}
  .meta {{ display:flex; justify-content:space-between; font-size:11px; color:var(--mut); margin-bottom:5px; }}
  .badge {{ background:var(--panel2); border:1px solid var(--line); border-radius:4px; padding:1px 6px; color:var(--amber); font-weight:700; }}
  .item a {{ color:var(--txt); text-decoration:none; font-weight:600; font-size:14px; display:block; margin-bottom:6px; }}
  .item a:hover {{ color:var(--blue); }}
  .sum {{ font-size:12px; color:#9fb2c7; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; margin-top:10px; }}
  th, td {{ border-bottom:1px solid var(--line); padding:8px 10px; text-align:right; }}
  th:first-child, td:first-child {{ text-align:left; }}
  th {{ color:var(--mut); font-weight:600; }}
  .dash {{ display:grid; gap:14px; grid-template-columns:minmax(0,1fr) 280px; align-items:start; }}
  @media (max-width:860px) {{ .dash {{ grid-template-columns:1fr; }} }}
  .one-line {{ display:flex; align-items:center; gap:8px; padding:7px 10px; background:#0f1620; border:1px solid var(--line); border-radius:8px; text-decoration:none; color:var(--txt); font-size:13px; transition:border-color .15s, background .15s; }}
  .one-line:hover {{ border-color:var(--blue); background:#141e2c; }}
  .one-line .ol-txt {{ overflow:hidden; text-overflow:ellipsis; white-space:nowrap; min-width:0; flex:1; }}
  .one-line .ol-mean {{ color:#8aa0b6; font-size:12px; margin-left:6px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="top">
    <div>
      <h1>🔥 LPG 브리핑</h1>
      <span id="gen-at" style="font-size:11px;color:var(--mut);"></span>
    </div>
    <a class="back" href="../">← Market Snapshot</a>
  </div>

  <div class="card">
    <div id="headline" style="font-size:17px;font-weight:700;margin-bottom:4px;"></div>
    <div id="summary" style="font-size:13px;color:#9fb2c7;margin-bottom:14px;"></div>
    <div class="dash">
      <div>
        <div style="font-size:13px;font-weight:700;color:var(--txt);margin-bottom:8px;">📌 중요 LPG 기사 5선</div>
        <div id="top-articles" style="display:flex;flex-direction:column;gap:6px;"></div>
      </div>
      <div id="chart-box" style="background:#0f1620;border:1px solid var(--line);border-radius:10px;padding:12px 14px;"></div>
    </div>
  </div>

  <div class="card">
    <b style="font-size:14px;">📰 전체 필터링 기사 (<span id="art-cnt">0</span>건)</b>
    <div class="tabs" id="tabs"></div>
    <div class="grid" id="articles"></div>
  </div>
</div>
<script>
const DATA = {safe_json};
document.getElementById("gen-at").textContent = (DATA.generated_at || "") + ((DATA.llm_usage || []).length ? " · " + DATA.llm_usage.map(function (u) {{ return u.purpose + " " + u.model; }}).join(" · ") : "");
document.getElementById("headline").textContent = DATA.llm?.headline || "";
document.getElementById("summary").textContent = DATA.llm?.summary || "";

const topEl = document.getElementById("top-articles");
(DATA.llm?.top_articles || []).forEach((a, idx) => {{
  const el = document.createElement(a.link ? "a" : "div");
  el.className = "one-line";
  if (a.link) {{
    el.href = a.link;
    el.target = "_blank";
    el.rel = "noopener";
  }}
  el.title = (a.title || "") + (a.meaning ? " — " + a.meaning : "");
  el.innerHTML = `<span class="badge" style="flex-shrink:0;">${{a.category || "LPG"}}</span>` +
    `<span class="ol-txt"><b>${{a.title || ""}}</b><span class="ol-mean">— ${{a.meaning || ""}}</span></span>` +
    `<span style="color:var(--blue);font-size:11px;flex-shrink:0;">↗</span>`;
  topEl.appendChild(el);
}});

// Compact dashboard 10-week chart inside main card
const weeks = DATA.opinet?.weeks || [];
const chartBox = document.getElementById("chart-box");
if (weeks.length) {{
  const vals = weeks.flatMap(w => [w.propane, w.butane]).filter(v => typeof v === "number");
  const minV = Math.floor((Math.min(...vals) - 10) / 10) * 10;
  const maxV = Math.ceil((Math.max(...vals) + 10) / 10) * 10;
  const W = 250, H = 96, padL = 34, padR = 8, padT = 10, padB = 18;
  const xAt = i => padL + (weeks.length === 1 ? (W - padL - padR) / 2 : i * (W - padL - padR) / (weeks.length - 1));
  const yAt = v => padT + (maxV - v) * (H - padT - padB) / Math.max(1, maxV - minV);
  const pathFor = key => weeks.map((w, i) => w[key] != null ? `${{i===0?'M':'L'}}${{xAt(i).toFixed(1)}},${{yAt(w[key]).toFixed(1)}}` : "").join(" ");
  const dotsFor = (key, col) => weeks.map((w, i) => w[key] != null ? `<circle cx="${{xAt(i).toFixed(1)}}" cy="${{yAt(w[key]).toFixed(1)}}" r="2.2" fill="${{col}}"><title>${{w.week}}: ${{w[key]}}원</title></circle>` : "").join("");
  const grid = [0, 1].map(r => {{
    const v = minV + (maxV - minV) * r;
    const y = yAt(v);
    return `<line x1="${{padL}}" y1="${{y}}" x2="${{W-padR}}" y2="${{y}}" stroke="#1f2b3a" stroke-dasharray="2,2"/><text x="${{padL-4}}" y="${{y+3}}" text-anchor="end" fill="#8aa0b6" font-size="8">${{Math.round(v)}}</text>`;
  }}).join("");
  const labels = weeks.map((w, i) => (i === 0 || i === weeks.length - 1) ? `<text x="${{xAt(i).toFixed(1)}}" y="${{H-4}}" text-anchor="${{i===0?'start':'end'}}" fill="#8aa0b6" font-size="8">${{w.week}}</text>` : "").join("");
  const lastW = weeks[weeks.length - 1] || {{}};
  chartBox.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
    <b style="font-size:12px;">📊 전남·광주 10주 (원/kg)</b>
    <a href="https://www.opinet.co.kr/user/dopcsavsel/dopCsAvselSelect.do" target="_blank" rel="noopener" style="font-size:11px;color:var(--blue);text-decoration:none;">오피넷 ↗</a>
  </div>
  <svg viewBox="0 0 ${{W}} ${{H}}" style="width:100%;height:auto;display:block;">
    ${{grid}}${{labels}}
    <path d="${{pathFor('propane')}}" fill="none" stroke="#37d39a" stroke-width="2"/>
    <path d="${{pathFor('butane')}}" fill="none" stroke="#3aa0ff" stroke-width="2"/>
    ${{dotsFor('propane', '#37d39a')}}${{dotsFor('butane', '#3aa0ff')}}
  </svg>
  <div style="display:flex;justify-content:space-between;font-size:11px;margin-top:6px;color:#9fb2c7;">
    <span style="color:#37d39a;">● 프로판 ${{lastW.propane ?? '-'}}</span>
    <span style="color:#3aa0ff;">● 부탄 ${{lastW.butane ?? '-'}}</span>
  </div>`;
}}

const cats = ["전체", "LPG 일반", "LPG 유통", "LPG 용기", "LPG 안전"];
let activeCat = "전체";
const tabsEl = document.getElementById("tabs");
const artEl = document.getElementById("articles");
function renderArticles() {{
  const list = (DATA.articles || []).filter(a => activeCat === "전체" || a.category === activeCat);
  document.getElementById("art-cnt").textContent = list.length;
  artEl.innerHTML = list.map(a => `<div class="item">
    <div class="meta"><span>${{a.source}}</span><span class="badge">${{a.category}}</span></div>
    <a href="${{a.link}}" target="_blank" rel="noopener">${{a.title}}</a>
    <div class="sum">${{a.summary || ""}}</div>
  </div>`).join("") || '<div class="sum">해당 카테고리의 기사가 없습니다.</div>';
}}
cats.forEach(c => {{
  const b = document.createElement("button");
  b.className = "tab" + (c === activeCat ? " active" : "");
  b.textContent = c;
  b.onclick = () => {{
    activeCat = c;
    document.querySelectorAll(".tab").forEach(x => x.classList.toggle("active", x.textContent === c));
    renderArticles();
  }};
  tabsEl.appendChild(b);
}});
renderArticles();
</script>
</body>
</html>"""


def inject_lpg_corner_link(index_path: Path, rel_url: str = "./lpg/") -> bool:
    if not index_path.exists():
        return False
    raw = index_path.read_text(encoding="utf-8", errors="replace")
    start_m = "<!-- LPG_CORNER_LINK_START -->"
    end_m = "<!-- LPG_CORNER_LINK_END -->"
    link_html = (
        f'{start_m}<a href="{html.escape(rel_url)}" title="LPG 뉴스·전남광주 용기충전소 가격" '
        f'style="position:fixed;right:12px;bottom:10px;z-index:99;text-decoration:none;'
        f'background:#121a26cc;color:#8aa0b6;border:1px solid #1f2b3a;border-radius:999px;'
        f'padding:3px 9px;font-size:11px;backdrop-filter:blur(4px);">LPG</a>{end_m}'
    )
    if start_m in raw and end_m in raw:
        updated = re.sub(re.escape(start_m) + r"[\s\S]*?" + re.escape(end_m), lambda _: link_html, raw, count=1)
    elif "</body>" in raw:
        updated = raw.replace("</body>", link_html + "\n</body>", 1)
    else:
        updated = raw + "\n" + link_html
    index_path.write_text(updated, encoding="utf-8")
    print(f"✓ 스냅샷 구석 LPG 링크 반영 완료: {index_path}")
    return True


def main():
    out_dir = Path(os.environ.get("LPG_OUTPUT_DIR", "lpg"))
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")

    print(f"[{ts}] ⏳ LPG 전문매체 6곳 기사 수집 및 필터링 시작...")
    articles = fetch_lpg_news()
    print(f"✓ LPG 필터링 완료: 총 {len(articles)}건")

    print("⏳ 오피넷 전남·광주 최근 10주 LPG용기충전소 가격 수집 중...")
    opinet = fetch_opinet_lpg_10w()
    print("✓ 오피넷 10주 가격 수집 완료:", len(opinet.get("weeks", [])), "주")

    llm_res = summarize_lpg_with_llm(articles, opinet)
    payload = {
        "generated_at": ts,
        "llm": llm_res,
        "llm_usage": LLM_USED or [{"purpose": "기사 선별·요약", "model": "LLM 없음(규칙 폴백)", "via": "none"}],
        "opinet": opinet,
        "articles": articles,
    }
    (out_dir / "lpg_briefing.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "index.html").write_text(build_lpg_html(payload), encoding="utf-8")
    print(f"✓ LPG JSON/HTML 저장 완료: {out_dir.resolve()}")

    snap_index = os.environ.get("SNAPSHOT_INDEX_HTML", "").strip()
    if snap_index:
        inject_lpg_corner_link(Path(snap_index))


if __name__ == "__main__":
    main()
