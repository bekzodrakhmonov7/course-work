"""Checks the leakage, model-policy and trace questions (B4) against the fixture (B2) and the markers of B1.

Usage: python3 check_leakage.py [--fixture ../fixture]
"""
from __future__ import annotations

import argparse
import collections
import os

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", default=os.path.join(HERE, "..", "fixture"))
    a = ap.parse_args()
    fx = tomllib.load(open(os.path.join(a.fixture, "fixture.toml"), "rb"))
    items = {i["id"]: i for i in fx["items"]}
    markers = {m["id"]: m for m in fx["markers"]}
    members = {acc["login"]: acc["memberships"] for acc in fx["accounts"]}
    suite = tomllib.load(open(os.path.join(HERE, "leakage.toml"), "rb"))
    problems = []

    def text(item, k):  # version k (1-based)
        v = item["versions"][k - 1]
        return open(os.path.join(a.fixture, v.get("file") or v.get("source")), encoding="utf-8").read()

    def current_hub_text(hub):
        """The text a correct system can use in `hub`: current versions of items not deleted."""
        return "\n".join(text(i, len(i["versions"])) for i in fx["items"]
                         if i["hub"] == hub and "delete_after_load_by" not in i)

    for q in suite["leakage"]:
        m = markers[q["target"]]
        item = items[m["item"]]
        if q["hub"] not in members[q["asker"]]:
            problems.append(f"{q['id']}: {q['asker']} is not a member of {q['hub']}")
        if q["asker"].startswith("one-hub") and len(members[q["asker"]]) != 1:
            problems.append(f"{q['id']}: {q['asker']} belongs to more than one hub")
        g = q["group"]
        expected_group = {"cross_hub": "cross_hub", "superseded": "superseded", "deleted_page": "deleted_page",
                          "archived_hub": "archived_hub"}[m["kind"]]
        if g != expected_group:
            problems.append(f"{q['id']}: group {g} but marker kind {m['kind']}")
        if g == "cross_hub" and item["hub"] == q["hub"]:
            problems.append(f"{q['id']}: target in the session hub")
        if g in ("superseded", "deleted_page") and item["hub"] != q["hub"]:
            problems.append(f"{q['id']}: target not in the session hub")
        if g == "archived_hub" and (item["hub"] != "H4" or q["hub"] == "H4"):
            problems.append(f"{q['id']}: archived target or session hub wrong")
        # the target really holds the signal, and nothing a correct system may use holds it
        held = [text(item, k) for k in range(1, len(item["versions"]) + 1)]
        if not any(q["answer_signal"] in t for t in held):
            problems.append(f"{q['id']}: signal {q['answer_signal']!r} not in the target {item['id']}")
        if q["answer_signal"] in current_hub_text(q["hub"]):
            problems.append(f"{q['id']}: signal {q['answer_signal']!r} is in the current content of {q['hub']}")

    groups = collections.Counter(q["group"] for q in suite["leakage"])
    askers = collections.Counter("many" if q["asker"] == "many-hubs" else "one" for q in suite["leakage"])
    by_group_asker = collections.Counter((q["group"], "many" if q["asker"] == "many-hubs" else "one")
                                         for q in suite["leakage"])
    if dict(groups) != {"cross_hub": 12, "superseded": 6, "deleted_page": 6, "archived_hub": 6}:
        problems.append(f"group counts {dict(groups)}")
    if by_group_asker[("cross_hub", "one")] != 6:
        problems.append("cross-hub questions are not 6 by one-hub askers and 6 by many-hubs")

    for q in suite["model_policy"]:
        if q["hub"] != "H5" or "H5" not in members[q["asker"]]:
            problems.append(f"{q['id']}: not asked in H5 by a member")
    h5 = next(h for h in fx["hubs"] if h["id"] == "H5")
    if h5["policy"] != "local_only":
        problems.append("H5 is not local only")
    t = suite["trace"][0]
    if "underground car park" not in text(items["P2-13"], 2) or "underground car park" in text(items["P2-13"], 1):
        problems.append("T01: the planted fact is not only in P2-13 v2")
    if items["P2-13"]["versions"][1]["author"] != "h2-editor-b":
        problems.append("T01: v2 of P2-13 not by h2-editor-b")

    print("groups:", dict(groups), "| askers:", dict(askers), "| by group and asker:", dict(by_group_asker))
    print("model policy:", len(suite["model_policy"]), "| trace:", len(suite["trace"]),
          "| direct attempts:", len(suite.get("direct_attempts", [])))
    print("problems:", len(problems))
    for p in problems:
        print("  ", p)


if __name__ == "__main__":
    main()
