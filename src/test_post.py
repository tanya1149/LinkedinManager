import time, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.linkedin_client import post_text, delete_post

urn = post_text("Pipeline test — please ignore. Auto-deletes in 30s.")
print("Posted:", urn)
print("Go check your LinkedIn feed now. Deleting in 30 seconds...")
time.sleep(90)
print("Delete status:", delete_post(urn))  # expect 204