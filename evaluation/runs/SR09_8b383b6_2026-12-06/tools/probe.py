"""Ticket 06 run: talks to an installation through its reverse proxy, as a browser would.

probe.py <https base> make <file>   sign in, add a page "SR-09 run" with <file> attached, print the attachment's SHA-256
probe.py <https base> check         sign in, list every page and attachment, download each, print its SHA-256 and ETag
"""

import hashlib
import json
import os
import ssl
import sys
import time
import urllib.parse
import urllib.request

BASE = sys.argv[1].rstrip("/") + "/api"
ORIGIN = "https://localhost"
CONTEXT = ssl.create_default_context()
CONTEXT.check_hostname = False
CONTEXT.verify_mode = ssl.CERT_NONE  # the proxy's internal authority, not trusted on this machine
cookies = {}


def call(method, path, body=None, content_type=None, raw=False):
    request = urllib.request.Request(BASE + path, data=body, method=method, headers={"Origin": ORIGIN})
    if cookies:
        request.add_header("Cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()))
    if content_type:
        request.add_header("Content-Type", content_type)
    with urllib.request.urlopen(request, context=CONTEXT) as answer:
        data = answer.read()
        for header in answer.headers.get_all("Set-Cookie") or []:
            name, _, rest = header.partition("=")
            cookies[name] = rest.split(";")[0]
        headers = answer.headers
    if raw:
        return data, headers
    return json.loads(data) if data else None


form = urllib.parse.urlencode({"username": "admin@example.com", "password": "Correct-Horse-Battery-9"}).encode()
call("POST", "/auth/token", form, "application/x-www-form-urlencoded")
print("signed in as", call("GET", "/auth/me").get("email"))
hub = call("GET", "/hubs")[0]
print("hub", hub["name"] if "name" in hub else hub["id"])
if sys.argv[2] == "make":
    path = sys.argv[3]
    content = open(path, "rb").read()
    page = call("POST", f"/hubs/{hub['id']}/pages",
                json.dumps({"title": "SR-09 run", "content": "A page with an attachment, for the SR-09 run."}).encode(),
                "application/json")
    boundary = "xxSR09BOUNDARYxx"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{os.path.basename(path)}\"\r\n"
            f"Content-Type: text/plain\r\n\r\n").encode() + content + f"\r\n--{boundary}--\r\n".encode()
    attachment = call("POST", f"/hubs/{hub['id']}/pages/{page['id']}/attachments", body,
                      f"multipart/form-data; boundary={boundary}")
    print("page", page["title"], "attachment", attachment.get("id"), "uploaded")
    print("plaintext sha256", hashlib.sha256(content).hexdigest(), "bytes", len(content))
else:
    for page in call("GET", f"/hubs/{hub['id']}/pages"):
        print("page", page["title"])
        for attachment in call("GET", f"/hubs/{hub['id']}/pages/{page['id']}/attachments"):
            started = time.monotonic()
            data, headers = call("GET", f"/hubs/{hub['id']}/pages/{page['id']}/attachments/{attachment['id']}/download",
                                 raw=True)
            print("  attachment", attachment.get("filename") or attachment.get("name"), "bytes", len(data),
                  "sha256", hashlib.sha256(data).hexdigest(), "etag", headers.get("ETag"),
                  "type", headers.get("Content-Type"))
