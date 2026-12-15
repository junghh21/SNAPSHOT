import json
import os
import re
import time

import requests

PRIMARY_MODEL = "qwen/qwen3.8-27b"
PRIMARY_URL = "https://api.groq.com/openai/v1/chat/completions"
FALLBACK_MODEL = "Qwen4-35B-A3B"

LAST = {"model": "", "via": ""}


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


def primary_key() -> str:
    return (os.environ.get("LLM_API_KEY") or os.environ.get("GROQ_API_KEY") or "").strip()


def fallback_url() -> str:
    return os.environ.get("LLM_FALLBACK_URL", "").strip()


def available() -> bool:
    return bool(primary_key() or fallback_url())


def primary_model() -> str:
    return os.environ.get("LLM_MODEL", PRIMARY_MODEL).strip()


def fallback_model() -> str:
    return os.environ.get("LLM_FALLBACK_MODEL", FALLBACK_MODEL).strip()


def _extra(name: str) -> dict:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _gap_path() -> str:
    return os.environ.get("LLM_GAP_FILE", "/tmp/llm_remote_last")


def _wait_gap() -> None:
    gap = _int_env("LLM_GAP_S", 180)
    try:
        last = float(open(_gap_path(), encoding="utf-8").read().strip())
    except (OSError, ValueError):
        last = 0.0
    left = last + gap - time.time()
    if left > 0:
        left = min(left, gap)
        print(f"    ⏳ 원격 LLM 호출 간격 {gap}초 — {int(left)}초 대기")
        time.sleep(left)


def _mark_gap() -> None:
    try:
        open(_gap_path(), "w", encoding="utf-8").write(str(time.time()))
    except OSError:
        pass


def _clean(text: str) -> str:
    text = re.sub(r"<think>[\s\S]*?</think>", "", text).strip()
    if "</think>" in text:
        text = text.split("</think>")[-1].strip()
    m = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", text, flags=re.IGNORECASE)
    if m:
        text = m.group(1).strip()
    return text


def _post(url: str, key: str, model: str, system: str, user: str, max_tokens: int, temperature: float, timeout: int, extra: dict, label: str) -> str:
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    for attempt in range(2):
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            **extra,
        }
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=timeout)
            if resp.status_code == 400 and "response_format" in resp.text:
                body.pop("response_format", None)
                resp = requests.post(url, headers=headers, json=body, timeout=timeout)
            if resp.status_code == 429 and attempt == 0:
                wait_s = min(int(float(resp.headers.get("retry-after", "15") or 15)), 45)
                print(f"    ⏳ {label} 429 ({model}), {wait_s}초 대기 후 재시도...")
                time.sleep(wait_s)
                continue
            if not resp.ok:
                print(f"    ⚠️ {label} HTTP {resp.status_code} ({model}): {resp.text[:200]}")
                return ""
            return _clean(resp.json()["choices"][0]["message"]["content"].strip())
        except Exception as e:
            print(f"    ⚠️ {label} 호출 실패({model}): {e}")
            return ""
    return ""


def _wait_fallback_ready(url: str) -> bool:
    health = url.split("/v1/")[0].rstrip("/") + "/health"
    deadline = time.time() + _int_env("LLM_FALLBACK_WAIT_S", 1500)
    announced = False
    while time.time() < deadline:
        try:
            if requests.get(health, timeout=3).ok:
                return True
        except Exception:
            pass
        if not announced:
            print("    ⏳ 러너 폴백 서버 준비 대기")
            announced = True
        time.sleep(5)
    return False


def chat(system: str, user: str, max_tokens: int = 1800, temperature: float = 0.1, accept=None) -> str:
    LAST["model"] = ""
    LAST["via"] = ""
    ok = accept or (lambda text: bool(text))
    key = primary_key()
    if key and os.environ.get("LLM_FORCE_FALLBACK", "0") != "1":
        _wait_gap()
        text = _post(
            os.environ.get("LLM_API_URL", PRIMARY_URL).strip(),
            key,
            primary_model(),
            system,
            user,
            max_tokens,
            temperature,
            _int_env("LLM_TIMEOUT_S", 60),
            _extra("LLM_EXTRA_BODY"),
            "원격 LLM",
        )
        _mark_gap()
        if text and ok(text):
            LAST["model"] = primary_model()
            LAST["via"] = "remote"
            return text
    url = fallback_url()
    if url and _wait_fallback_ready(url):
        for attempt in range(max(1, _int_env("LLM_FALLBACK_TRIES", 3))):
            text = _post(
                url,
                "",
                fallback_model(),
                system,
                user,
                max_tokens,
                min(0.6, temperature + 0.15 * attempt),
                _int_env("LLM_FALLBACK_TIMEOUT_S", 900),
                _extra("LLM_FALLBACK_EXTRA_BODY"),
                "러너 폴백 LLM",
            )
            if text and ok(text):
                LAST["model"] = fallback_model()
                LAST["via"] = "runner"
                return text
            preview = (text[:120] + " ... " + text[-80:]) if len(text) > 220 else text
            print(f"    ⚠️ 러너 폴백 응답이 형식에 맞지 않아 재시도 ({attempt + 1}, len={len(text)}): {preview!r}")
    return ""
