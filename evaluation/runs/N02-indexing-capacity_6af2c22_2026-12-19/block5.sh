until $C exec -T proxy test -s /data/caddy/pki/authorities/local/root.crt; do sleep 2; done
$C exec -T proxy cat /data/caddy/pki/authorities/local/root.crt > "$CA"
$C ps -a --format '{{.Service}} {{.Status}}'
curl -sS --cacert "$CA" -o /dev/null -w 'site %{http_code}\n' https://localhost/
curl -sS --cacert "$CA" -o /dev/null -w 'api %{http_code}\n' https://localhost/api/auth/me
curl -sS --cacert "$CA" -o /dev/null -w 'health from outside %{http_code}\n' https://localhost/api/health
$C exec -T api python -c "import ssl, urllib.request as u; print('health inside', u.urlopen('https://127.0.0.1:8000/health', context=ssl.create_default_context(cafile='/run/secrets/internal_ca')).read().decode())"
curl -sS -o /dev/null -w 'mail catcher %{http_code}\n' "$WIKI_EVAL_MAIL/"
.venv/bin/python - <<'EOF'
import json, os
from evaluation.harness.api import Wiki
wiki = Wiki("https://localhost/api", verify=os.environ["CA"])
admin = wiki.sign_in("admin@kestrava.example", os.environ["WIKI_EVAL_ADMIN_PASSWORD"])
print("providers:", json.dumps({p["name"]: p["address"] for p in admin.get("/admin/providers")}))
mail = admin.get("/admin/mail")
change = {k: v for k, v in mail.items() if k in ("timeout_seconds", "sender")}
change |= {"host": "mailpit", "port": 1025, "tls": "none", "username": None, "password": None}
print("mail:", json.dumps(admin.put("/admin/mail", json=change)))
print("test mail:", json.dumps(admin.post("/admin/mail/test-mail")))
limits = admin.get("/admin/usage-limits")
print("usage limits before:", json.dumps(limits))
print("usage limits after:", json.dumps(admin.put("/admin/usage-limits", json=limits | {"user_daily_tokens": 20_000_000})))
EOF
$H settings --relevance-limit 0.0006 --checking-limit 0.1543 --setting sentences_given=10 --setting neighbours_each_side=2 --out var/nfr-in-force.json --ca-file "$CA"
nvidia-smi --query-compute-apps=pid,name,used_memory --format=csv
