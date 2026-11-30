"""Build the landing page as a static site for GitHub Pages.

The page is a Django template only so that `/` can serve it locally. This renders
the same file without Django: it resolves the one `{% static %}` tag, copies the
vendored Three.js beside it, and points the links that need a running project
(the API docs, the admin, GraphQL) at the documentation instead, since a static
host has none of those routes.

    python scripts/build_landing_site.py [output-dir]    # default: _site
"""

from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "src" / "templates" / "landing" / "index.html"
VENDOR = ROOT / "src" / "static" / "vendor"
REPO = "https://github.com/CtrlAltDevelop/django-ninja-starter"
DOCS = f"{REPO}/tree/main/docs"

# Routes that exist only in a running project, and where the static site sends them.
LINK_REWRITES = {
    "/": "./",
    "/api/docs": f"{DOCS}/README.md",
    "/api/redoc": f"{DOCS}/README.md",
    "/graphql": f"{DOCS}/README.md",
    "/admin/": f"{DOCS}/admin.md",
}

LOAD_STATIC = re.compile(r"\{%\s*load static\s*%\}")
STATIC_TAG = re.compile(r"\{%\s*static\s+'([^']+)'\s*%\}")
HREF = re.compile(r'href="([^"]*)"')


def render(source: str) -> str:
    html = LOAD_STATIC.sub("", source)
    html = STATIC_TAG.sub(lambda match: f"./{match.group(1)}", html)
    html = HREF.sub(
        lambda match: f'href="{LINK_REWRITES.get(match.group(1), match.group(1))}"', html
    )
    leftover = re.search(r"\{[%{#]", html)
    if leftover:
        raise SystemExit(
            f"Unrendered template syntax near: {html[leftover.start() : leftover.start() + 60]!r}"
        )
    return html


def build(output: Path) -> None:
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    (output / "index.html").write_text(
        render(TEMPLATE.read_text(encoding="utf-8")), encoding="utf-8"
    )
    shutil.copytree(VENDOR, output / "vendor")
    # Pages would otherwise run Jekyll over the output, which has no use here.
    (output / ".nojekyll").touch()


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site"
    build(target)
    print(f"Built {target}")
