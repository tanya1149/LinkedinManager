import sys, os, base64, requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

API = "https://api.github.com"
def _h():
    return {"Authorization": f"Bearer {config.get('GH_PAT')}",
            "Accept": "application/vnd.github+json"}

def blob_upload(local_path, dest_name=None):
    """Commit an image into visuals/ in the repo. Returns the repo path (the 'id')."""
    repo = config.get("GH_REPO")
    dest = f"visuals/{dest_name or os.path.basename(local_path)}"
    with open(local_path, "rb") as f:
        content = base64.b64encode(f.read()).decode()
    url = f"{API}/repos/{repo}/contents/{dest}"
    # if file exists we need its sha to update; otherwise create
    sha = None
    r0 = requests.get(url, headers=_h(), params={"ref": "main"})
    if r0.status_code == 200:
        sha = r0.json()["sha"]
    body = {"message": f"visual {dest}", "content": content, "branch": "main"}
    if sha: body["sha"] = sha
    r = requests.put(url, headers=_h(), json=body)
    r.raise_for_status()
    return dest   # e.g. "visuals/stat_card.png"

def blob_download(repo_path, dest_local):
    """Fetch a committed image back to a local file."""
    repo = config.get("GH_REPO")
    url = f"{API}/repos/{repo}/contents/{repo_path}"
    r = requests.get(url, headers=_h(), params={"ref": "main"})
    r.raise_for_status()
    j = r.json()
    if j.get("content"):
        data = base64.b64decode(j["content"])
    else:                       # >1 MB (videos): ask for the raw bytes instead
        raw = requests.get(url, headers=dict(_h(), Accept="application/vnd.github.raw"),
                           params={"ref": "main"}, timeout=120)
        raw.raise_for_status()
        data = raw.content
    os.makedirs(os.path.dirname(dest_local) or ".", exist_ok=True)
    open(dest_local, "wb").write(data)
    return dest_local