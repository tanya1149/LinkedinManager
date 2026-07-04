import sys, os, time, requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

API = "https://api.github.com"

def _headers():
    return {"Authorization": f"Bearer {config.get("GH_PAT")}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}

def trigger(job, item_id="", live=False, workflow="jobs.yml", ref="main"):
    """Fire a workflow_dispatch run. Returns when accepted (202), not when finished."""
    repo = config.get("GH_REPO")
    url = f"{API}/repos/{repo}/actions/workflows/{workflow}/dispatches"
    body = {"ref": ref, "inputs": {"job": job, "item_id": item_id,
                                   "live": "true" if live else "false"}}
    r = requests.post(url, headers=_headers(), json=body, timeout=30)
    if r.status_code != 204:
        raise RuntimeError(f"dispatch failed {r.status_code}: {r.text[:300]}")
    return True   # GitHub returns 204 No Content on success

def latest_run_status(workflow="jobs.yml"):
    """Convenience: peek at the most recent run's status/conclusion."""
    repo = config.get("GH_REPO")
    url = f"{API}/repos/{repo}/actions/workflows/{workflow}/runs?per_page=1"
    r = requests.get(url, headers=_headers(), timeout=30); r.raise_for_status()
    runs = r.json().get("workflow_runs", [])
    if not runs:
        return None
    run = runs[0]
    return {"status": run["status"], "conclusion": run["conclusion"],
            "url": run["html_url"]}

if __name__ == "__main__":
    print("Triggering job1 as a connectivity test...")
    trigger("job1")
    time.sleep(6)
    print("latest run:", latest_run_status())
    print("PHASE (gh-trigger) PASS")