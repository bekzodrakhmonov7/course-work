"""What the harness's commands that reach an installation share: its address and certificate, and the password of its
first system administrator."""

from __future__ import annotations

import getpass
import os
from pathlib import Path

from evaluation.harness.api import Wiki


def add_connection(parser, root: Path) -> None:
    """The options `--url` and `--ca-file` of a command."""
    parser.add_argument("--url", default="https://localhost/api", help="the API's address (default %(default)s)")
    parser.add_argument(
        "--ca-file",
        default=str(root / "wiki-root.crt"),
        help="the reverse proxy's root certificate, as `make trust` writes it (default %(default)s); "
        "the system's authorities when the file is missing",
    )


def wiki_of(args, *, url: str | None = None, **kwargs) -> Wiki:
    """The installation at `url` (`--url` when not given), trusted by `--ca-file` when the file is there."""
    ca = Path(args.ca_file)
    return Wiki(url or args.url, verify=str(ca) if ca.is_file() else True, **kwargs)


def admin_password(email: str) -> str:
    """WIKI_EVAL_ADMIN_PASSWORD, or asked."""
    return os.environ.get("WIKI_EVAL_ADMIN_PASSWORD") or getpass.getpass(f"Password of {email}: ")
