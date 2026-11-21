"""Loads content_direction.md (repo root) so the angle and writing prompts follow it.
Edit that markdown file to change direction; no code change needed."""
import os, re

_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "content_direction.md")
_cache = {}


def _sections():
    if _cache:
        return _cache
    try:
        text = open(_PATH, encoding="utf-8").read()
    except OSError:
        return {}
    parts = re.split(r"^## +", text, flags=re.M)
    for p in parts[1:]:
        title, _, body = p.partition("\n")
        _cache[title.strip().upper()] = body.strip()
    return _cache


def _standing(scope):
    try:
        from src.guidelines import as_text
        return as_text(scope)
    except Exception:
        return ""


def for_angles():
    return (_sections().get("FOR ANGLES", "") + "\n\n" + _standing("angles")).strip()


def for_writing():
    w = _sections().get("FOR WRITING", "")
    return (w + "\n\n" + _standing("writing") + "\n\n" + _standing("visuals")).strip()


if __name__ == "__main__":
    print(len(for_angles()), "chars of angle direction")
    print(len(for_writing()), "chars of writing direction")
    assert for_angles() and for_writing(), "FAIL: content_direction.md sections missing"
    print("PHASE (direction) PASS")
