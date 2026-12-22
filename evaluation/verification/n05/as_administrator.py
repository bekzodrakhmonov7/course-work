"""N05, part B: one request of the system administrator to the API, as the pages under Admin send it.
    WIKI_ADMIN_PASSWORD=... python3 as_administrator.py --ca root.crt --email <administrator> [--connect <address>] METHOD PATH [JSON]
e.g. PUT /admin/limits/relevance '{"limit": 0.0006}'. Needs nfr_n05_ask.py beside it."""
import argparse, json, os, sys
from urllib.parse import urlencode
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nfr_n05_ask import Client

parser = argparse.ArgumentParser()
parser.add_argument("--ca", required=True); parser.add_argument("--email", required=True)
parser.add_argument("--connect", default="127.0.0.1")
parser.add_argument("method"); parser.add_argument("path"); parser.add_argument("body", nargs="?")
args = parser.parse_args()
wiki = Client("localhost", args.connect, args.ca)
wiki.request("POST", "/auth/token", form=urlencode({"username": args.email, "password": os.environ["WIKI_ADMIN_PASSWORD"]}))
print(json.dumps(wiki.request(args.method, args.path, json_body=json.loads(args.body) if args.body else None))[:2000])
