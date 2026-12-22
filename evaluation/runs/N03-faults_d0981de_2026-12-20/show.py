import json, sys
R = "evaluation/runs/N03-faults_d0981de_2026-12-20"
for key in sys.argv[1:]:
    r = json.load(open(f"{R}/fault-{key}/result.json"))
    print("FAULT", key)
    for k in ("when", "api_back_after_s", "client", "error_shown", "recorded", "chat_messages", "security_events_since_the_question"):
        print(" ", k, json.dumps(r[k], ensure_ascii=False)[:900])
    print("  record", {k: r["record"][k] for k in ("end", "reason", "answer", "total_ms", "search_ms", "first_words_ms", "model")} if r["record"] else None)
    n = r["no_data_lost"]
    print("  no data lost", n["met"], n["missing"], {k: len(v) for k, v in n["changed"].items()})
