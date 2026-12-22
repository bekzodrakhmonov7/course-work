"""N04, OpenAPI: where the document is published, its version fields, valid against the OpenAPI 3 schema."""
import json, os, sys
from pathlib import Path
import httpx
from evaluation.harness.api import Wiki

out = Path(sys.argv[1])
made = json.loads((out.parent / "setup.json").read_text())
ca = os.environ["CA"]
for url in ("https://localhost/api/openapi.json", "https://localhost/openapi.json", "https://localhost/api/docs", "https://localhost/api/redoc"):
    print("without a session", url, "->", httpx.get(url, verify=ca).status_code)
member = Wiki("https://localhost/api", verify=ca).sign_in(made["member"], made["member_password"])
document = member.get("/openapi.json")
(out / "openapi.json").write_text(json.dumps(document, indent=2))
print("signed in as a member https://localhost/api/openapi.json -> 200")
print("openapi:", document["openapi"], "| info:", json.dumps(document["info"]))
print("paths:", len(document["paths"]), "| operations:", sum(len([m for m in p if m in ("get", "post", "put", "patch", "delete")]) for p in document["paths"].values()),
      "| schemas:", len(document["components"]["schemas"]))
import course_work, tomllib
print("course_work.__version__:", course_work.__version__, "| pyproject version:", tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"])
snapshot = json.loads(Path("frontend/lib/api/openapi.json").read_text())
print("equal to the snapshot kept in the repository (frontend/lib/api/openapi.json):", snapshot == document)
from openapi_spec_validator import validate, OpenAPIV31SpecValidator
from openapi_spec_validator.versions import get_spec_version
import openapi_spec_validator
print("validator: openapi-spec-validator", openapi_spec_validator.__version__, "| detected:", get_spec_version(document))
errors = list(OpenAPIV31SpecValidator(document).iter_errors())
print("errors against the OpenAPI 3.1 schema:", len(errors))
for e in errors[:20]:
    print("  ", list(e.absolute_path), e.message[:200])
validate(document)
print("validate(): passed")
