"""The ASVS checklist from the one-result-per-requirement files. No judgement: it checks and counts.

    python3 assemble.py worklist.json results/ <repository root> > asvs-checklist.md     (also writes verdict.toml)

A result whose file is missing or malformed, or whose evidence does not exist (a file, a file's line, a criterion
id of a report), is turned into `unchecked`, with the reason. Ratings are never raised.
"""
import glob, json, os, re, sys

RATINGS = ("fully met", "partially met", "not met", "not applicable", "unchecked")

def criterion_ids(root):
    found = set()
    for path in glob.glob(os.path.join(root, "evaluation/runs/V0*/verdict.toml")):
        found |= set(re.findall(r'^id\s*=\s*"(V\d\d-C\d+)"', open(path, encoding="utf-8").read(), re.M))
    return found

def problem(evidence, root, ids):
    """Why a piece of evidence does not exist, or None."""
    if re.fullmatch(r"V\d\d-C\d+", evidence):
        return None if evidence in ids else f"no criterion {evidence} in any report"
    path, _, line = evidence.partition(":")
    full = os.path.join(root, path)
    if not os.path.isfile(full):
        return f"no file {path}"
    if line.isdigit() and int(line) > sum(1 for _ in open(full, errors="replace")):
        return f"{path} has no line {line}"
    return None

def read(item, folder, root, ids):
    try:
        result = json.load(open(os.path.join(folder, item["id"] + ".json"), encoding="utf-8"))
        rating, evidence, reason = result["rating"], list(result["evidence"]), str(result["reason"])
        if result["id"] != item["id"] or rating not in RATINGS:
            raise ValueError("id or rating")
    except (OSError, ValueError, KeyError, TypeError) as error:
        return "unchecked", [], f"no usable result ({type(error).__name__})"
    problems = [p for p in (problem(e, root, ids) for e in evidence) if p]
    if rating in ("fully met", "partially met", "not met") and not evidence:
        problems.append("no evidence given")
    if problems:
        return "unchecked", evidence, f"was '{rating}'; " + "; ".join(problems)
    return rating, evidence, reason

def main(worklist, folder, root):
    ids = criterion_ids(root)
    rows = [(item, *read(item, folder, root, ids)) for item in json.load(open(worklist, encoding="utf-8"))]
    below = [r for r in rows if r[1] in ("partially met", "not met", "unchecked")]
    unnamed = [r[0]["id"] for r in below if r[0]["level"] == 2 and not r[0]["accepted_gap"]]
    every_rated = not any(r[1] == "unchecked" for r in rows)
    print("# ASVS 5.0.0 checklist\n")
    print(f"{len(rows)} requirements: " + ", ".join(f"{sum(r[1] == x for r in rows)} {x}" for x in RATINGS) + ".\n")
    print("Level 2 below fully met and not named in Section 2.12: " + (", ".join(unnamed) or "none") + ".")
    print("Level 1 below fully met: " + (", ".join(r[0]["id"] for r in below if r[0]["level"] == 1) or "none") + ".\n")
    chapter = None
    for item, rating, evidence, reason in rows:
        if item["chapter"] != chapter:
            chapter = item["chapter"]
            print(f"\n## {chapter}\n\n| ID | L | Requirement | Rating | Evidence | Reason |\n|---|---|---|---|---|---|")
        gap = " (Section 2.12)" if item["accepted_gap"] else ""
        cells = (item["id"], item["level"], item["text"], rating + gap, "<br>".join(evidence), reason)
        print("| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in cells) + " |")
    with open("verdict.toml", "w", encoding="utf-8") as out:
        for n, (met, text) in enumerate((
            (every_rated, "Each requirement reported as fully met, partially met or not met"),
            (every_rated and not unnamed, "the only Level 2 requirements not met or met only in part are those listed in Section 2.12"),
        ), 1):
            result = "met" if met else ("unchecked" if not every_rated else "not met")
            out.write(f'[[criterion]]\nid = "V09-C{n}"\nsr = []\nhard = false\nresult = "{result}"\n'
                      f'text = "{text}"\nevidence = "evaluation/verification/asvs/asvs-checklist.md"\n\n')

main(*sys.argv[1:])
