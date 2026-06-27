# src/test_post_persist.py
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.linkedin_client import post_text

urn = post_text("Pipeline visibility test — I'll delete this myself shortly.")
print("Posted URN:", urn)
print("Open this link:")
print(f"https://www.linkedin.com/feed/update/{urn}")
print("Also check: your Profile → Activity → Posts")