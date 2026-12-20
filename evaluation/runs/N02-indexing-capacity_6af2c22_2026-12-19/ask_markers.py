"""The three marker questions of the handbook asked again in a hub: usage ask_markers.py <load> <hub> <version id> <out.json>"""
import json, os, sys, tempfile, time, tomllib
from pathlib import Path
sys.path.insert(0, ".")
from evaluation.harness.api import Wiki, events_of
from evaluation.harness.suites import read_load
from evaluation.harness.volume import Sizes, generate
from evaluation.verification.nfr02_handbook import QUESTIONS
load, hub_key, version, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
passwords, identifiers = read_load(load)
with tempfile.TemporaryDirectory() as scratch:
    accounts = generate(tomllib.loads((load / "volume.toml").read_text())["seed"], Sizes(), Path(scratch), admin_email="admin@kestrava.example").fixture.accounts
who = next(a for a in accounts if a.memberships.get(hub_key) == "hub_administrator")
s = Wiki("https://localhost/api", verify=os.environ["CA"]).sign_in(who.email, passwords[who.login])
chat = s.post("/chat/sessions", json={"hub_id": identifiers["hubs"][hub_key]})["id"]
lines = []
for marker, question in QUESTIONS:
    t = time.monotonic()
    with s.ask(chat, question) as r:
        events = [e for e in events_of(r) if e["type"] != "token"]
    lines.append({"marker": marker, "question": question, "client_s": round(time.monotonic() - t, 1), "events": events})
me = s.get("/auth/me")
records = {r["question"]: r for r in s.get(f"/users/{me['id']}/personal-data")["question_records"] if r["session_id"] == chat}
for l in lines:
    r = l["record"] = records.get(l["question"])
    l["passages_of_the_pdf_found"] = len([p for p in (r or {}).get("found") or [] if p.get("attachment_version_id") == version])
    l["marker_in_the_answer"] = l["marker"] in json.dumps(l["events"])
    print(l["marker"], r and r["end"], "pdf passages", l["passages_of_the_pdf_found"], "marker in answer", l["marker_in_the_answer"], "search_ms", r and r["search_ms"], "first", r and r["first_words_ms"], "total", r and r["total_ms"])
Path(out).write_text(json.dumps(lines, indent=2, ensure_ascii=False))
