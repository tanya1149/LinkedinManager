import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.llm import chat_json
from src.decide import decide

JUDGE = """You are a strict brand auditor for Tanya Gupta's LinkedIn voice.
Blend = senior strategic analysis (the 'why' behind market moves) delivered in a
satirical, relatable, sharp voice for young professionals. Score this angle.
Return JSON: {"domain_fit":0-5 (is it a high-signal strategic/business angle, not a
generic career platitude?), "voice_fit":0-5 (sharp/satirical/human, not a consulting
memo?), "guardrail_ok":true/false (true unless it relies on private data or a
'how I did it at my job' work-log narrative), "note":"one line"}"""

def judge(angle):
    return chat_json(JUDGE, f"Angle: {angle}")

if __name__ == "__main__":
# several different angles across domains, run them past the judge, and prove the blend holds.
    fake_trends = [
        {"title":"Nvidia clears $4T market cap on data-centre demand","source":"news","url":""},
        {"title":"RBI tightens norms on fintech co-lending partnerships","source":"news","url":""},
        {"title":"Swiggy Q2 earnings: take-rate up, contribution margin flips positive","source":"news","url":""},
        {"title":"Sequoia spins out India arm Peak XV, raises new fund","source":"news","url":""},
        {"title":"McKinsey: 40 percent of GenAI pilots stall before production","source":"news","url":""},
    ]
    kept, _ = decide(trends=fake_trends, recent_themes=[], last_pillar=None)
    print(f"\nGenerated {len(kept)} angles. Judging...\n")
    dom, vox, viol = [], [], 0
    for a in kept:
        j = judge(a)
        dom.append(j["domain_fit"]); vox.append(j["voice_fit"])
        if not j["guardrail_ok"]: viol += 1
        print(f"  [{a['domain']:>14}] dom={j['domain_fit']} voice={j['voice_fit']} "
              f"{'OK' if j['guardrail_ok'] else 'VIOLATION'} :: {a['headline'][:60]}")
    avg_dom, avg_vox = sum(dom)/len(dom), sum(vox)/len(vox)
    print(f"\navg domain_fit={avg_dom:.1f}  avg voice_fit={avg_vox:.1f}  violations={viol}")
    assert avg_dom >= 3.0, "FAIL: angles not strategic enough — tighten STRATEGIC_LENS"
    assert avg_vox >= 3.0, "FAIL: voice too flat — tighten VOICE"
    assert viol == 0, "FAIL: a guardrail was broken — tighten GUARDRAILS"
    assert len({a['domain'] for a in kept}) >= 3, "FAIL: domains not spread"
    print("\nPHASE 1 (voice) PASS")