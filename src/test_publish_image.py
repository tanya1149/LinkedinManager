import sys, os, glob
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.linkedin_client import _register_image

# 1. prove the upload-registration handshake works (no post yet)
url, asset = _register_image()
assert url.startswith("http") and asset.startswith("urn:li:image:"), "FAIL: register"
print("register upload OK ->", asset[:40])

# 2. confirm we have images to post
imgs = sorted(glob.glob("data/output/slide_*.png")) or sorted(glob.glob("data/output/*.png"))
assert imgs, "FAIL: no rendered images in data/output/ — run a render first"
print(f"found {len(imgs)} image(s) ready")
print("PHASE (publish-images) PASS  — run the live snippet below to post for real")