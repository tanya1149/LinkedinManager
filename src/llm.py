import sys, os, json, time, requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = config.get("GROQ_MODEL", "openai/gpt-oss-120b")
MAX_TOKENS = int(config.get("LLM_MAX_TOKENS", "7000") or 7000)


def chat_json(system, user, temperature=0.7, max_tokens=MAX_TOKENS):
    """JSON-mode chat call. gpt-oss spends tokens on hidden reasoning before the JSON, so the
    completion budget must be generous; on a 'json_validate_failed' (ran out of tokens or
    malformed JSON) we retry once with lower temperature and less reasoning."""
    key = config.get("LLM_API_KEY")
    assert key, "Set LLM_API_KEY in .env (free key at console.groq.com)"
    body = {"model": MODEL, "temperature": temperature, "max_completion_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    if "gpt-oss" in MODEL:
        body["reasoning_effort"] = "medium"
    for attempt in range(4):
        r = requests.post(GROQ_URL, json=body, timeout=180,
                          headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        if r.status_code == 400 and "json_validate_failed" in r.text and attempt < 3:
            print("  WARN LLM JSON generation failed, retrying with less reasoning")
            body["temperature"] = min(body["temperature"], 0.4)
            if "gpt-oss" in MODEL:
                body["reasoning_effort"] = "low"
            continue
        if r.status_code in (413, 429) and attempt < 3:   # per-minute token limit: wait and retry
            wait = float(r.headers.get("retry-after", 0) or 0) or (60 if r.status_code == 413 else 10)
            print(f"  WARN LLM rate-limited ({r.status_code}), waiting {wait:.0f}s")
            time.sleep(min(wait, 65))
            body["max_completion_tokens"] = min(body["max_completion_tokens"], 6000)
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"LLM error {r.status_code}: {r.text[:400]}")
        content = r.json()["choices"][0]["message"]["content"]
        return json.loads(content)
    raise RuntimeError("LLM failed after retries")


if __name__ == "__main__":
    print(chat_json("Reply only JSON.", 'Return {"ok": true}'))
