import sys, os, json, requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = config.get("GROQ_MODEL", "openai/gpt-oss-120b")

def chat_json(system, user, temperature=0.7):
    key = config.get("LLM_API_KEY")
    assert key, "Set LLM_API_KEY in .env (free key at console.groq.com)"
    r = requests.post(GROQ_URL,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"model": MODEL, "temperature": temperature,
              "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": system},
                           {"role": "user", "content": user}]}, timeout=60)
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    return json.loads(content)

if __name__ == "__main__":
    print(chat_json("Reply only JSON.", 'Return {"ok": true}'))