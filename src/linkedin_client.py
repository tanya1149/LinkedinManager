import requests, urllib.parse, os, sys, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

# LinkedIn API version (YYYYMM). 1 Jan 2027: 'previous month' (202612) was not live yet and every
# upload failed with 426 Upgrade Required, so no post went out. Now the newest version LinkedIn
# accepts is found by asking it (426 = not accepted), starting from last month and going back.
_VERSION = None


def _months_back(n):
    d = datetime.date.today().replace(day=1)
    out = []
    for _ in range(n):
        d = d - datetime.timedelta(days=1)
        out.append(d.strftime("%Y%m"))
        d = d.replace(day=1)
    return out


def version():
    global _VERSION
    if _VERSION:
        return _VERSION
    forced = config.get("LINKEDIN_VERSION")
    if forced:
        _VERSION = forced
        return _VERSION
    tok, urn = config.get("LINKEDIN_ACCESS_TOKEN"), config.get("LINKEDIN_PERSON_URN") or ""
    for v in _months_back(12):
        try:
            r = requests.get("https://api.linkedin.com/rest/posts", timeout=20,
                             params={"q": "author", "author": urn, "count": 1},
                             headers={"Authorization": f"Bearer {tok}", "X-Restli-Protocol-Version": "2.0.0",
                                      "Linkedin-Version": v})
        except Exception:
            continue
        if r.status_code != 426:
            _VERSION = v
            return v
    _VERSION = _months_back(3)[-1]
    return _VERSION

def _headers(json_body=True):
    h = {
        "Authorization": f"Bearer {config.get('LINKEDIN_ACCESS_TOKEN')}",
        "X-Restli-Protocol-Version": "2.0.0",
        "Linkedin-Version": version(),  # exact case required by LinkedIn gateway
    }
    if json_body:
        h["Content-Type"] = "application/json"
    return h

def token_ok():
    """True if LinkedIn still accepts the access token (they expire every 60 days)."""
    try:
        r = requests.get("https://api.linkedin.com/v2/userinfo",
                         headers={"Authorization": f"Bearer {config.get('LINKEDIN_ACCESS_TOKEN')}"}, timeout=20)
        return r.status_code != 401
    except requests.RequestException:
        return True          # network blip: don't block, the post call will tell


def get_person_urn():
    r = requests.get("https://api.linkedin.com/v2/userinfo", headers=_headers(False))
    r.raise_for_status()
    sub = r.json()["sub"]
    return f"urn:li:person:{sub}"

_RESERVED = set("\\|{}@[]()<>*_~")


def little_text(text):
    """LinkedIn's Posts API reads 'commentary' as 'little text': ( ) [ ] { } < > @ | * _ ~ \\
    are control characters, and an unescaped one can silently cut the post short (24 Nov:
    'SEBI (Securities…' was published as just 'SEBI'). Escape them all. '#' stays as-is when it
    starts a hashtag (#IPOInsights) so hashtags still work; a lone '#' is escaped."""
    out = []
    t = str(text or "")
    for i, ch in enumerate(t):
        if ch in _RESERVED:
            out.append("\\" + ch)
        elif ch == "#" and not (i + 1 < len(t) and (t[i + 1].isalnum())):
            out.append("\\#")
        else:
            out.append(ch)
    return "".join(out)


def post_text(text):
    urn = config.get("LINKEDIN_PERSON_URN")
    body = {
        "author": urn,
        "commentary": little_text(text),
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED",
                         "targetEntities": [], "thirdPartyDistributionChannels": []},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    r = requests.post("https://api.linkedin.com/rest/posts", headers=_headers(), json=body)
    r.raise_for_status()
    return r.headers.get("x-restli-id")  # the post URN

def post_poll(text, question, options, duration="SEVEN_DAYS"):
    """Text post with a LinkedIn poll (works with w_member_social). No image allowed."""
    body = {
        "author": config.get("LINKEDIN_PERSON_URN"),
        "commentary": little_text(text),
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED",
                         "targetEntities": [], "thirdPartyDistributionChannels": []},
        "content": {"poll": {"question": question[:140],
                             "options": [{"text": o[:30]} for o in options[:4]],
                             "settings": {"duration": duration}}},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    r = requests.post("https://api.linkedin.com/rest/posts", headers=_headers(), json=body)
    r.raise_for_status()
    return r.headers.get("x-restli-id")


def delete_post(post_urn):
    enc = urllib.parse.quote(post_urn, safe="")
    r = requests.delete(f"https://api.linkedin.com/rest/posts/{enc}", headers=_headers(False))
    return r.status_code  # 204 = deleted

def _register_image():
    """Step 1: ask LinkedIn for an upload URL + asset URN."""
    urn = config.get("LINKEDIN_PERSON_URN")
    body = {"initializeUploadRequest": {"owner": urn}}
    r = requests.post("https://api.linkedin.com/rest/images?action=initializeUpload",
                      headers=_headers(), json=body)
    r.raise_for_status()
    v = r.json()["value"]
    return v["uploadUrl"], v["image"]   # (where to PUT bytes, the asset urn)

def _upload_image_bytes(upload_url, path):
    """Step 2: PUT the raw image bytes to the returned URL."""
    with open(path, "rb") as f:
        # Note: image upload requires the raw Bearer token, not the standard headers
        r = requests.put(upload_url,
                         headers={"Authorization": f"Bearer {config.get('LINKEDIN_ACCESS_TOKEN')}"},
                         data=f.read())
    r.raise_for_status()

def upload_image(path):
    """Steps 1+2 combined -> returns the asset URN to attach to a post."""
    upload_url, asset = _register_image()
    _upload_image_bytes(upload_url, path)
    return asset

def post_images(text, image_paths):
    """Post caption + 1..N images. 1 image = single; 2-9 = carousel-style multi-image."""
    assert 1 <= len(image_paths) <= 9, "LinkedIn allows 1-9 images per post"
    urn = config.get("LINKEDIN_PERSON_URN")
    assets = [upload_image(p) for p in image_paths]
    
    if len(assets) == 1:
        content = {"media": {"id": assets[0]}}
    else:
        content = {"multiImage": {"images": [{"id": a} for a in assets]}}
        
    body = {
        "author": urn, "commentary": little_text(text), "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED",
                         "targetEntities": [], "thirdPartyDistributionChannels": []},
        "content": content,
        "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False,
    }
    r = requests.post("https://api.linkedin.com/rest/posts", headers=_headers(), json=body)
    r.raise_for_status()
    return r.headers.get("x-restli-id")


# ---- documents (LinkedIn organic "carousel" = a multi-page PDF document post) ----
def _register_document():
    """Step 1: register a document upload; returns (uploadUrl, document URN)."""
    urn = config.get("LINKEDIN_PERSON_URN")
    body = {"initializeUploadRequest": {"owner": urn}}
    r = requests.post("https://api.linkedin.com/rest/documents?action=initializeUpload",
                      headers=_headers(), json=body)
    r.raise_for_status()
    v = r.json()["value"]
    return v["uploadUrl"], v["document"]

def _upload_document_bytes(upload_url, path):
    """Step 2: PUT the raw PDF bytes to the returned upload URL (raw Bearer, like images)."""
    with open(path, "rb") as f:
        r = requests.put(upload_url,
                         headers={"Authorization": f"Bearer {config.get('LINKEDIN_ACCESS_TOKEN')}"},
                         data=f.read())
    r.raise_for_status()

def upload_document(path):
    """Steps 1+2 combined -> returns the document URN to attach to a post."""
    upload_url, doc = _register_document()
    _upload_document_bytes(upload_url, path)
    return doc

def post_document(text, pdf_path, title="Carousel"):
    """Publish caption + multi-page PDF. LinkedIn renders each page as a swipeable slide.
    (This is the ONLY supported organic carousel format since LinkedIn removed
    native multi-image carousels.)"""
    urn = config.get("LINKEDIN_PERSON_URN")
    doc = upload_document(pdf_path)
    body = {
        "author": urn, "commentary": little_text(text), "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED",
                         "targetEntities": [], "thirdPartyDistributionChannels": []},
        "content": {"media": {"id": doc, "title": title}},
        "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False,
    }
    r = requests.post("https://api.linkedin.com/rest/posts", headers=_headers(), json=body)
    r.raise_for_status()
    return r.headers.get("x-restli-id")


if __name__ == "__main__":
    print("Person URN:", get_person_urn())

def post_comment(post_urn, text, tries=4):
    """Add a comment to a post as the author (needs only w_member_social).
    A just-published post can take a few seconds to accept comments, so retry with backoff."""
    import time
    actor = config.get("LINKEDIN_PERSON_URN")
    # the /v2 endpoint works with the basic w_member_social permission; /rest needs a partner product
    url = f"https://api.linkedin.com/v2/socialActions/{urllib.parse.quote(post_urn, safe='')}/comments"
    body = {"actor": actor, "object": post_urn, "message": {"text": text}}
    last = None
    for attempt in range(tries):
        if attempt:
            time.sleep(10 * attempt)
        h = {k: v for k, v in _headers().items() if k != "Linkedin-Version"}
        r = requests.post(url, headers=h, json=body, timeout=30)
        if r.status_code in (200, 201):
            return r.headers.get("x-restli-id") or True
        last = f"{r.status_code} {r.text[:200]}"
        if r.status_code in (400, 401, 403):     # won't fix itself by waiting
            break
    raise RuntimeError(f"comment failed: {last}")


def update_commentary(post_urn, text):
    """Fix the text of an already-published post in place (keeps likes/impressions)."""
    from urllib.parse import quote
    enc = quote(post_urn, safe="")
    body = {"patch": {"$set": {"commentary": little_text(text)}}}
    h = dict(_headers(), **{"X-RestLi-Method": "PARTIAL_UPDATE"})
    r = requests.post(f"https://api.linkedin.com/rest/posts/{enc}", headers=h, json=body)
    r.raise_for_status()
    return r.status_code


# ---- video (EXPERIMENT: written from LinkedIn's Videos API docs, not yet tested live) ----
def upload_video(path):
    """Upload an MP4 with the Videos API (w_member_social is enough for a member's own video).
    Returns the video URN. LinkedIn limits: MP4, 3 s to 30 min, 75 KB to 500 MB."""
    import os
    owner = config.get("LINKEDIN_PERSON_URN")
    size = os.path.getsize(path)
    r = requests.post("https://api.linkedin.com/rest/videos?action=initializeUpload", headers=_headers(),
                      json={"initializeUploadRequest": {"owner": owner, "fileSizeBytes": size,
                                                        "uploadCaptions": False, "uploadThumbnail": False}})
    r.raise_for_status()
    v = r.json()["value"]
    etags = []
    with open(path, "rb") as f:
        data = f.read()
    for part in v["uploadInstructions"]:
        chunk = data[part["firstByte"]:part["lastByte"] + 1]
        up = requests.put(part["uploadUrl"], data=chunk, headers={"Content-Type": "application/octet-stream"})
        up.raise_for_status()
        etags.append(up.headers.get("etag", "").strip('"'))
    fin = requests.post("https://api.linkedin.com/rest/videos?action=finalizeUpload", headers=_headers(),
                        json={"finalizeUploadRequest": {"video": v["video"], "uploadToken": v.get("uploadToken", ""),
                                                        "uploadedPartIds": etags}})
    fin.raise_for_status()
    return v["video"]


def post_video(text, path, title="", wait_s=60):
    """Caption + one MP4. LinkedIn processes the video after upload, so retry the post briefly."""
    import time
    video = upload_video(path)
    body = {"author": config.get("LINKEDIN_PERSON_URN"), "commentary": little_text(text),
            "visibility": "PUBLIC",
            "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                             "thirdPartyDistributionChannels": []},
            "content": {"media": {"id": video, "title": title[:100]}},
            "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}
    last = None
    for _ in range(max(1, wait_s // 10)):
        r = requests.post("https://api.linkedin.com/rest/posts", headers=_headers(), json=body)
        if r.status_code in (200, 201):
            return r.headers.get("x-restli-id")
        last = f"{r.status_code} {r.text[:200]}"
        time.sleep(10)                      # still processing
    raise RuntimeError(f"video post failed: {last}")
