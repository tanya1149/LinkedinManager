"""
Multi-provider LLM layer: rotation for variety, failover for reliability.

Every provider below speaks the same OpenAI-style "chat completions" API, so one function
can call any of them. A provider is switched ON simply by adding its key (in .env, GitHub
secrets and Render). Nothing else needs to change.

  provider     key env var            free?                         default model(s)
  groq         LLM_API_KEY/GROQ_API_KEY  free tier                  openai/gpt-oss-120b, qwen/qwen3.8-27b
  gemini       GEMINI_API_KEY         free tier (Google AI Studio)  gemini-3.8-flash
  openrouter   OPENROUTER_API_KEY     free models, ~50 req/day      openrouter/free
  cerebras     CEREBRAS_API_KEY       paid (trial credit)           gpt-oss-120b, qwen-3.8-27b
  mistral      MISTRAL_API_KEY        free "Experiment" plan        mistral-small-latest
  nvidia       NVIDIA_API_KEY         free for prototyping (build.nvidia.com)  mistral-large-4-1t-a52b
  cloudflare   CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID  free 10k neurons/day  @cf/openai/gpt-oss-120b

Models change often: override any list with e.g. GEMINI_MODELS="gemini-3.8-flash,gemini-3.6-flash".
Restrict or reorder providers with LLM_PROVIDERS="gemini,groq".

How a call picks a model (role=):
  "creative" (angles, drafts, simplifying): rotate across ALL available models, so posts
             don't all sound like one model.  -> variety
  "strict"   (fact extraction, critic, number repair): reliable models first, rotating only
             to spread load.                   -> accuracy
If a provider is rate-limited or down, it is put on a short cooldown and the next one is tried.
"""
import sys, os, json, re, time, random
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests
import config

MAX_TOKENS = int(config.get("LLM_MAX_TOKENS", "7000") or 7000)

PROVIDERS = {
    "groq": {
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "keys": ["GROQ_API_KEY", "LLM_API_KEY"],
        "models": ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"],
        "reliability": 1,
    },
    "gemini": {
        "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "keys": ["GEMINI_API_KEY"],
        "models": ["gemini-3.8-flash"],
        "reliability": 1,
    },
    "cerebras": {
        "url": "https://api.cerebras.ai/v1/chat/completions",
        "keys": ["CEREBRAS_API_KEY"],
        "models": ["gpt-oss-120b", "qwen-3.8-27b"],
        "reliability": 2,
    },
    "mistral": {
        "url": "https://api.mistral.ai/v1/chat/completions",
        "keys": ["MISTRAL_API_KEY"],
        "models": ["mistral-small-latest"],
        "reliability": 2,
    },
    "nvidia": {
        "url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "keys": ["NVIDIA_API_KEY"],
        # free tier is slow (~40s a call) but adds very different model families
        "models": ["mistralai/mistral-large-4-1t-a52b"],
        "reliability": 2,
        "timeout": 90,             # slow free tier: give up sooner and fail over
        "slow": True,              # only used where allow_slow=True (post drafts), never for chat replies
    },
    "cloudflare": {
        # needs CLOUDFLARE_ACCOUNT_ID too; free daily allowance of 10,000 "neurons"
        "url": "https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/v1/chat/completions",
        "keys": ["CLOUDFLARE_API_TOKEN"],
        "models": ["@cf/openai/gpt-oss-120b", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"],
        "reliability": 2,
    },
    "openrouter": {
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "keys": ["OPENROUTER_API_KEY"],
        "models": ["openrouter/free"],
        "reliability": 3,          # free models rotate and have a small daily cap: backup only
    },
}

_cooldown = {}                 # "provider/model" -> unix time it can be used again
_turn = random.randrange(1000)  # rotation pointer; random start so runs don't always begin the same
LAST = {}                      # provider/model used by the most recent successful call
USAGE = {}                     # "provider/model" -> number of successful calls this run


def _key(p):
    if "{CLOUDFLARE_ACCOUNT_ID}" in PROVIDERS[p]["url"] and not config.get("CLOUDFLARE_ACCOUNT_ID"):
        return None
    for k in PROVIDERS[p]["keys"]:
        v = config.get(k)
        if v:
            return v
    return None


def _models(p):
    env = config.get(f"{p.upper()}_MODELS")
    if env:
        return [m.strip() for m in env.split(",") if m.strip()]
    if p == "groq" and config.get("GROQ_MODEL"):   # backward compatible with the old setting
        first = config.get("GROQ_MODEL")
        return [first] + [m for m in PROVIDERS[p]["models"] if m != first]
    return PROVIDERS[p]["models"]


def available():
    """[(provider, model)] that have a key, in LLM_PROVIDERS order if given."""
    order = [p.strip() for p in (config.get("LLM_PROVIDERS") or "").split(",") if p.strip()] \
            or list(PROVIDERS)
    return [(p, m) for p in order if p in PROVIDERS and _key(p) for m in _models(p)]


def _candidates(role, avoid=None, allow_slow=False):
    global _turn
    pool = [c for c in available() if allow_slow or not PROVIDERS[c[0]].get("slow")] or available()
    if not pool:
        raise RuntimeError("No LLM provider configured: set LLM_API_KEY (Groq) or another provider key")
    now = time.time()
    ready = [c for c in pool if _cooldown.get("/".join(c), 0) <= now] or pool
    if role == "strict":
        ready.sort(key=lambda c: PROVIDERS[c[0]]["reliability"])
        best = PROVIDERS[ready[0][0]]["reliability"]
        top = [c for c in ready if PROVIDERS[c[0]]["reliability"] == best]
        rest = [c for c in ready if c not in top]
        _turn += 1
        k = _turn % len(top)
        ordered = top[k:] + top[:k] + rest
    else:
        # interleave providers (groq, gemini, openrouter, groq-2nd-model, ...) so consecutive
        # creative calls go to DIFFERENT companies' models, then rotate the starting point
        by_p = {}
        for c in ready:
            by_p.setdefault(c[0], []).append(c)
        inter = []
        while any(by_p.values()):
            for p in list(by_p):
                if by_p[p]:
                    inter.append(by_p[p].pop(0))
        _turn += 1
        k = _turn % len(inter)
        ordered = inter[k:] + inter[:k]
    if avoid:   # e.g. let a critic be a different model from the writer
        ordered = [c for c in ordered if c[0] != avoid] + [c for c in ordered if c[0] == avoid]
    return ordered


def _parse_json(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, flags=re.S)
        if m:
            return json.loads(m.group(0))
        raise


def _call(provider, model, system, user, temperature, max_tokens, json_mode=True, effort="medium"):
    body = {"model": model, "temperature": temperature, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system + "\nReply with ONE valid JSON object only."},
                         {"role": "user", "content": user}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if effort and ("gpt-oss" in model or provider == "gemini"):
        body["reasoning_effort"] = effort
    headers = {"Authorization": f"Bearer {_key(provider)}", "Content-Type": "application/json"}
    if provider == "openrouter":
        headers.update({"HTTP-Referer": "https://github.com/tanya1149/LinkedinManager",
                        "X-Title": "LinkedIn Manager"})
    url = PROVIDERS[provider]["url"].replace("{CLOUDFLARE_ACCOUNT_ID}", config.get("CLOUDFLARE_ACCOUNT_ID") or "")
    return requests.post(url, json=body, headers=headers, timeout=PROVIDERS[provider].get("timeout", 150))


def chat_json(system, user, temperature=0.7, max_tokens=MAX_TOKENS, role="creative", avoid=None,
              allow_slow=False, effort="medium"):
    """Return the model's JSON reply as a dict. Tries providers in turn until one works."""
    errors = []
    for provider, model in _candidates(role, avoid, allow_slow):
        name = f"{provider}/{model}"
        json_mode, eff = True, effort
        for attempt in range(3):
            try:
                t0 = time.time()
                r = _call(provider, model, system, user, temperature, max_tokens, json_mode, eff)
            except requests.RequestException as ex:
                errors.append(f"{name}: {ex.__class__.__name__}")
                _cooldown[name] = time.time() + 60
                break
            if r.status_code == 200:
                try:
                    content = r.json()["choices"][0]["message"]["content"]
                    out = _parse_json(content)
                except (KeyError, IndexError, ValueError, TypeError):
                    errors.append(f"{name}: unreadable JSON")
                    eff = "low"
                    continue
                LAST.clear(); LAST.update(provider=provider, model=model)
                print(f"  LLM {name} ok in {time.time() - t0:.0f}s", flush=True)
                USAGE[name] = USAGE.get(name, 0) + 1
                return out
            txt = r.text[:300]
            if r.status_code == 400 and "json_validate_failed" in txt:      # ran out of tokens mid-JSON
                eff, temperature = "low", min(temperature, 0.4)
                continue
            if r.status_code == 400 and ("response_format" in txt or "reasoning" in txt
                                         or "Unrecognized" in txt or "unknown" in txt.lower()):
                json_mode, eff = False, None                          # provider doesn't support an option
                continue
            if r.status_code in (413, 429) or r.status_code >= 500:
                wait = float(r.headers.get("retry-after", 0) or 0) or (60 if r.status_code == 413 else 30)
                _cooldown[name] = time.time() + min(wait, 120)
                errors.append(f"{name}: {r.status_code}")
                print(f"  LLM {name} busy ({r.status_code}); switching provider")
                break
            if r.status_code in (401, 403, 404, 410):   # bad key or model retired: skip it for this run
                _cooldown[name] = time.time() + 3600
            print(f"  LLM {name} failed ({r.status_code}): {txt[:100]}")
            errors.append(f"{name}: {r.status_code} {txt[:120]}")
            break
    # everything busy: wait for the soonest cooldown once, then one last try
    if _cooldown and role != "_final":
        wait = max(0, min(_cooldown.values()) - time.time())
        if wait < 90:
            print(f"  LLM all providers busy, waiting {wait:.0f}s")
            time.sleep(wait + 1)
            _cooldown.clear()
            return chat_json(system, user, temperature, max_tokens, "_final", avoid, allow_slow, effort)
    raise RuntimeError("All LLM providers failed: " + "; ".join(errors[-6:]))


def label():
    """'gemini/gemini-3.8-flash' for the most recent call (shown on Telegram)."""
    return f"{LAST.get('provider')}/{LAST.get('model')}" if LAST else "unknown"


if __name__ == "__main__":
    print("Available models:", ["/".join(c) for c in available()] or "NONE")
    for role in ("creative", "creative", "strict"):
        print(role, "->", chat_json("Reply only JSON.", 'Return {"ok": true}', role=role), "via", label())
    print("usage:", USAGE)
