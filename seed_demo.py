"""Provision isolated fictional users for the demo, printing their tokens once."""
import argparse
import json
from pathlib import Path
import secrets

from ride_store import RideStore


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,default=Path(__file__).resolve().parent/"data"/"rides.db")
    args=parser.parse_args()
    store=RideStore(args.db)
    store.initialize()
    suffix=f"{secrets.randbelow(10000000):07d}"
    passenger=store.provision("100"+suffix,"Demo passenger","passenger",balance=1000000)
    driver=store.provision("200"+suffix,"Demo driver","driver",plate="DEMO-"+suffix,model="Demo vehicle")
    print(json.dumps({"passenger":passenger,"driver":driver},indent=2))
    print("Keep tokens private; they grant access to the demo accounts.")


if __name__=="__main__":
    main()
