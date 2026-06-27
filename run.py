import argparse
import logging
import os
from config import status

os.makedirs("logs", exist_ok=True)
os.makedirs("data", exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    handlers=[logging.FileHandler("logs/run.log"), logging.StreamHandler()],
)
log = logging.getLogger("pipeline")

def selftest():
    log.info("Running Phase 0 selftest...")
    print("\n  KEY                        PHASE     STATUS")
    print("  " + "-" * 48)
    for key, (phase, is_set) in status().items():
        print(f"  {key:<26} {phase:<8} {'SET' if is_set else 'missing'}")
    print()
    log.info("Skeleton OK: config loader works, logs/ and data/ ready.")
    print("OK")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="reserved for later phases")
    args = p.parse_args()
    
    if args.selftest:
        selftest()
    else:
        log.info("No command given. Try: python run.py --selftest")