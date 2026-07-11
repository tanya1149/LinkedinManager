"""One-off test: re-post an existing carousel as a LinkedIn PDF *document* to
validate the new Documents API path.

This posts a REAL document to your LinkedIn feed, then prints the post URN and a
one-liner to delete it. It does NOT touch the item's state or the Published tab.

Prereqs:
  - The NEW src/render.py (with images_to_pdf) and src/linkedin_client.py
    (with post_document) must be in place locally.
  - LINKEDIN_ACCESS_TOKEN and LINKEDIN_PERSON_URN in your .env (nothing else).

Run from the repo root:  python test_document_post.py
"""
import sys, os, requests
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from src.render import images_to_pdf
from src.linkedin_client import post_document

# item b4ab3d4e625f — slides live in your public repo, so no token needed to fetch
RAW = "https://raw.githubusercontent.com/tanya1149/LinkedinManager/main"
VISUALS = [f"visuals/b4ab3d4e625f_{i}.png" for i in range(5)]
TITLE = "India's Fintech Market: $150 Billion by 2025"
CAPTION = ("$150 billion by 2025! Don't @ me. India's fintech market is booming, and I'm "
           "not just talking about the headlines. As someone who's been tracking this space, "
           "I can tell you that the growth is real - and it's driven by women and "
           "underrepresented groups leading the charge in adopting digital financial services. "
           "But what does this mean for us? For starters, it means 500,000+ new jobs in fintech, "
           "with a significant portion dedicated to roles that didn't exist five years ago. "
           "WION (Women in Online News) reports that this inclusivity wave is a game-changer. "
           "So, what's driving this growth? Let's break it down. Save this if you're tracking "
           "India's fintech boom!")


def main():
    os.makedirs("data/output", exist_ok=True)
    paths = []
    for i, v in enumerate(VISUALS):
        r = requests.get(f"{RAW}/{v}", timeout=30)
        r.raise_for_status()
        p = f"data/output/_doctest_{i}.png"
        open(p, "wb").write(r.content)
        paths.append(p)
    print(f"downloaded {len(paths)} slide images")

    pdf = images_to_pdf(paths, "data/output/_doctest.pdf")
    print("PDF built ->", pdf)

    urn = post_document(CAPTION, pdf, title=TITLE)
    print("\n✅ POSTED as document ->", urn)
    print("Open LinkedIn and confirm it renders as a swipeable carousel.")
    print("To delete it:")
    print(f'  python -c "from src.linkedin_client import delete_post; '
          f"print(delete_post('{urn}'))\"")


if __name__ == "__main__":
    main()