"""Free-model LLM helper for the trading desk (stdlib only, no Grok quota).

Fallback chain (env keys read at CALL time, missing/invalid keys skipped, never printed):\n  0. LiteLLM     LITELLM_MASTER_KEY  http://127.0.0.1:4000  models: ana-model -> nemotron   (PC only; skipped when absent/down)
  1. Gemini      GEMINI_API_KEY      models: gemini-flash-latest -> gemini-3.1-flash-lite   (gemini-2.5-* were retired 2026-11)
  2. OpenRouter  OPENROUTER_API_KEY  models: nvidia/nemotron-3-ultra-550b-a55b:free -> google/gemma-4-31b-it:free
  3. Groq        GROQ_API_KEY        model : openai/gpt-oss-120b
Override lists with env FREE_LLM_GEMINI / FREE_LLM_OPENROUTER / FREE_LLM_GROQ (comma separated),
order with FREE_LLM_ORDER (default "gemini,openrouter,groq"). Total wall-clock budget FREE_LLM_DEADLINE (default 150 s).

API
  chat(system, user, max_tokens=900, temperature=0.3, facts=None, deadline=None) -> (text, "provider:model") | None
     facts: optional text; when given, every number in the answer must occur in `facts` (see numbers_ok) else the
     answer is rejected and the next model is tried. Returns None on total failure (callers use a deterministic text).
  numbers_ok(text, facts) -> (bool, [offending numbers])
  status() -> {provider: 'ok'|'no_key'|'invalid_key'|'error:..'}  (HTTP status only, never prints keys)
CLI: python3 free_llm.py --status | --ask "soru"
"""
import json, os, re, sys, time, urllib.error, urllib.request

UA = "trading-desk-freellm/1.0"
_NUM = re.compile(r"(?<![\w.,])[-+−]?\d[\d.,]*\d|(?<![\w.,])\d")


def _env_list(name, default):
    v = os.environ.get(name, "").strip()
    return [x.strip() for x in v.split(",") if x.strip()] if v else default


def _post(url, body, headers, timeout):
    data = json.dumps(body).encode("utf-8")
    h = {"Content-Type": "application/json", "User-Agent": UA}; h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _gemini(model, system, user, max_tokens, temperature, timeout):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise _Skip("no_key")
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens + 3000}}
    d = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", body,
              {"x-goog-api-key": key}, timeout)
    cand = d["candidates"][0]
    if cand.get("finishReason") not in (None, "STOP"):
        raise _Trunc(cand.get("finishReason"))
    parts = cand["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()


def _openai_like(url, keyenv, model, system, user, max_tokens, temperature, timeout, extra=None):
    key = os.environ.get(keyenv, "").strip()
    if not key:
        raise _Skip("no_key")
    body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens, "temperature": temperature}
    body.update(extra or {})
    d = _post(url, body, {"Authorization": "Bearer " + key}, timeout)
    if d["choices"][0].get("finish_reason") == "length":
        raise _Trunc("length")
    msg = d["choices"][0]["message"]
    return (msg.get("content") or "").strip()


class _Skip(Exception):
    pass


class _Trunc(Exception):
    pass


def _litellm(model, system, user, max_tokens, temperature, timeout):
    key = (os.environ.get("LITELLM_MASTER_KEY") or os.environ.get("LITELLM_KEY") or "").strip()
    if not key:
        raise _Skip("no_key")
    url = os.environ.get("LITELLM_URL", "http://127.0.0.1:4000").rstrip("/") + "/v1/chat/completions"
    body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens + 800, "temperature": temperature}
    d = _post(url, body, {"Authorization": "Bearer " + key}, timeout)
    if d["choices"][0].get("finish_reason") == "length":
        raise _Trunc("length")
    return (d["choices"][0]["message"].get("content") or "").strip()


PROVIDERS = {
    "litellm": (lambda: _env_list("FREE_LLM_LITELLM", ["ana-model", "nemotron"]),
                lambda m, s, u, mt, t, to: _litellm(m, s, u, mt, t, to), 50),
    "gemini": (lambda: _env_list("FREE_LLM_GEMINI", ["gemini-flash-latest", "gemini-3.1-flash-lite"]),
               lambda m, s, u, mt, t, to: _gemini(m, s, u, mt, t, to), 60),
    "openrouter": (lambda: _env_list("FREE_LLM_OPENROUTER", ["nvidia/nemotron-3-ultra-550b-a55b:free", "google/gemma-4-31b-it:free"]),
                   lambda m, s, u, mt, t, to: _openai_like("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY", m, s, u, mt, t, to), 60),
    "groq": (lambda: _env_list("FREE_LLM_GROQ", ["openai/gpt-oss-120b"]),
             lambda m, s, u, mt, t, to: _openai_like("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", m, s, u, mt, t, to,
                                                     {"reasoning_effort": "low"} if "gpt-oss" in m else None), 45),
}


def _tr_float(tok):
    """Turkish/plain number token -> float (3.870,5 / 3.870 / 1,0985 / 1.0985 / 12,5)."""
    s = tok.replace("−", "-").strip().lstrip("+")
    neg = s.startswith("-"); s = s.lstrip("-")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def numbers_of(text):
    out = []
    for m in _NUM.finditer(text or ""):
        v = _tr_float(m.group(0))
        if v is not None:
            out.append((m.group(0), v))
    return out


def numbers_ok(text, facts, rel_tol=0.0006):
    """Every number in `text` must (a) be a small integer <=60 or a year, or (b) match a number in `facts`
    (relative tolerance rel_tol, absolute 1e-9). Returns (ok, offending tokens)."""
    allowed = [abs(v) for _, v in numbers_of(facts)]
    bad = []
    for tok, v in numbers_of(text):
        a = abs(v)
        if float(a).is_integer() and (a <= 60 or 2020 <= a <= 2035):
            continue
        if any(abs(a - x) <= max(1e-9, rel_tol * max(a, x)) for x in allowed):
            continue
        bad.append(tok)
    return (not bad), bad


def chat(system, user, max_tokens=900, temperature=0.3, facts=None, deadline=None, log=None, order=None, must_contain=None):
    t0 = time.time()
    budget = float(deadline if deadline is not None else os.environ.get("FREE_LLM_DEADLINE", "150"))
    order = order or _env_list("FREE_LLM_ORDER", ["litellm", "gemini", "openrouter", "groq"])
    lg = log or (lambda m: None)
    for prov in order:
        if prov not in PROVIDERS:
            continue
        models, fn, tmo = PROVIDERS[prov]
        for model in models():
            left = budget - (time.time() - t0)
            if left < 8:
                lg("free_llm: deadline reached"); return None
            try:
                txt = fn(model, system, user, max_tokens, temperature, min(tmo, left))
            except _Skip as e:
                lg(f"free_llm: {prov} skipped ({e})"); break
            except urllib.error.HTTPError as e:
                lg(f"free_llm: {prov}:{model} HTTP {e.code}")
                if e.code in (401, 403):
                    break  # invalid key -> skip provider
                continue
            except _Trunc as e:
                lg(f"free_llm: {prov}:{model} truncated ({e})"); continue
            except Exception as e:
                lg(f"free_llm: {prov}:{model} {type(e).__name__}"); continue
            if not txt or len(txt) < 20:
                lg(f"free_llm: {prov}:{model} empty"); continue
            if must_contain and must_contain not in txt:
                lg(f"free_llm: {prov}:{model} missing '{must_contain}'"); continue
            if facts is not None:
                ok, bad = numbers_ok(txt, facts)
                if not ok:
                    lg(f"free_llm: {prov}:{model} rejected, numbers not in facts: {bad[:6]}"); continue
            return txt, f"{prov}:{model}"
    return None


def status():
    res = {}
    probes = {"litellm": ("LITELLM_MASTER_KEY", "litellm"), "gemini": ("GEMINI_API_KEY", "gemini"), "openrouter": ("OPENROUTER_API_KEY", "openrouter"), "groq": ("GROQ_API_KEY", "groq")}
    for prov, (env, _) in probes.items():
        if not os.environ.get(env, "").strip():
            res[prov] = "no_key"; continue
        models, fn, tmo = PROVIDERS[prov]
        last = "error"
        for m in models():
            try:
                fn(m, "Yalnızca 'tamam' yaz.", "tamam", 30, 0, 40); res[prov] = f"ok ({m})"; break
            except urllib.error.HTTPError as e:
                last = f"HTTP {e.code} ({m})"
                if e.code in (401, 403): res[prov] = "invalid_key"; break
            except Exception as e:
                last = f"{type(e).__name__} ({m})"
        else:
            res[prov] = "error: " + last
    return res


if __name__ == "__main__":
    if "--status" in sys.argv:
        print(json.dumps(status(), ensure_ascii=False, indent=1))
    elif "--ask" in sys.argv:
        r = chat("Kısa ve Türkçe cevap ver.", sys.argv[sys.argv.index("--ask") + 1], log=lambda m: print(m, file=sys.stderr))
        print(r if r else "NONE")
    else:
        print(__doc__)
