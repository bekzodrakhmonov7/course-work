"""The ASVS worklist, built from the official release file and the thesis's own citations. No judgement, no network.

    python3 build_worklist.py asvs-5.0.0.flat.json ../criteria.md > worklist.json

In: every Level 1 requirement of chapters V1-V8 and V11-V16 (Table 15), and every Level 2 requirement the thesis
cites, by its id (V11.4.2) or by its section, alone or in a range (V6.2-V6.5). Level 3 is never in.
"""
import json, re, sys

CHAPTERS = {f"V{n}" for n in (*range(1, 9), *range(11, 17))}
SHA256 = "8201b20eec2908c3380ac600c91c8ba746346fbb808859366abb232027532311"

def cited(text):
    """(requirement ids, section ids) the thesis names."""
    requirements, sections = set(), set()
    for first, last in re.findall(r"\b(V\d+\.\d+)[–-](V\d+\.\d+)\b(?!\.\d)", text):
        chapter, low = first.split("."); _, high = last.split(".")
        if last.startswith(chapter + "."):
            sections |= {f"{chapter}.{n}" for n in range(int(low), int(high) + 1)}
    for token in re.findall(r"\bV\d+\.\d+(?:\.\d+)?\b", text):
        (requirements if token.count(".") == 2 else sections).add(token)
    return requirements, sections

def main(release, criteria):
    import hashlib
    raw = open(release, "rb").read()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        sys.exit("the release file is not ASVS 5.0.0 as fetched on 16 December 2026")
    text = open(criteria, encoding="utf-8").read()
    constraints = text.split("## Section 2.12")[1]
    requirements, sections = cited(text)
    accepted, _ = cited(constraints)
    work = []
    for r in json.loads(raw)["requirements"]:
        level = int(r["L"])
        if r["chapter_id"] not in CHAPTERS or level == 3:
            continue
        by_thesis = r["req_id"] in requirements or r["section_id"] in sections
        if level == 1 or by_thesis:
            work.append({
                "id": r["req_id"], "level": level, "chapter": f'{r["chapter_id"]} {r["chapter_name"]}',
                "section": f'{r["section_id"]} {r["section_name"]}', "text": r["req_description"],
                "why": "level 1" if level == 1 else "level 2, cited by the thesis",
                "accepted_gap": r["req_id"] in accepted,
            })
    json.dump(work, sys.stdout, indent=1, ensure_ascii=False)

main(*sys.argv[1:])
