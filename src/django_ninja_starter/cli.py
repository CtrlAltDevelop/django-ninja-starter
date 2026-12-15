"""Command-line interface for creating a Django Ninja Starter project."""

import argparse
import os
import re
import secrets
from collections.abc import Iterable
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Final

from django_ninja_starter import __version__

_VALID_PROJECT_NAME: Final = re.compile(r"^[A-Za-z][A-Za-z0-9._-]*$")
_RENAMED_PARTS: Final = {
    "_dockerignore": ".dockerignore",
    "_env.example": ".env.example",
    "_github": ".github",
    "_gitignore": ".gitignore",
}
_IGNORED_TEMPLATE_PARTS: Final = {
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
}

# The `DJANGO_<NAME>_ENABLED` switches and `DJANGO_AUTH_METHODS` values the template knows.
FEATURES: Final = (
    "cms",
    "notifications",
    "shop",
    "support",
    "wallet",
    "club",
    "webhooks",
    "files",
    "flags",
    "apikeys",
)
AUTH_METHODS: Final = ("password", "email_code", "sms_code", "magic_link")


def _project_title(name: str) -> str:
    return " ".join(part.capitalize() for part in re.split(r"[-_.]+", name))


def _output_path(relative_path: Path) -> Path:
    return Path(*(_RENAMED_PARTS.get(part, part) for part in relative_path.parts))


def _checked(kind: str, chosen: Iterable[str], allowed: tuple[str, ...]) -> list[str]:
    """Normalise a list of choices, refusing anything the template does not know."""
    values = list(dict.fromkeys(value.strip().lower() for value in chosen))
    bad = [value for value in values if value not in allowed]
    if bad:
        named = ", ".join(value or "(empty)" for value in bad)
        raise ValueError(f"unknown or empty {kind}: {named}; choose from {', '.join(allowed)}")
    return values


def write_env(target: Path, choices: dict[str, str]) -> None:
    """Write ``.env`` from the sample with fresh secrets. Never overwrites one."""
    values = {
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(50),
        "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
        # The sample's pair is public, and it is what vouches that money arrived.
        "DJANGO_WALLET_WEBHOOK_SECRETS": ",".join(
            f"{rail}:{secrets.token_urlsafe(32)}" for rail in ("card", "counter")
        ),
        **choices,
    }
    sample = target / ".env.example"
    content = sample.read_text(encoding="utf-8") if sample.exists() else ""
    for key, value in values.items():
        # Neither a token nor a validated choice holds a backslash, so this is literal.
        content = re.sub(rf"(?m)^{key}=.*$", f"{key}={value}", content)
    try:
        # Owner-only from the first byte: the file holds the secrets.
        descriptor = os.open(target / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(content)


def create_project(
    name: str,
    destination: Path | None = None,
    *,
    features: Iterable[str] = (),
    auth: Iterable[str] = (),
) -> Path:
    """Create a starter project and return its absolute destination."""
    if not _VALID_PROJECT_NAME.fullmatch(name):
        raise ValueError(
            "project name must start with a letter and contain only letters, "
            "numbers, dots, underscores, or hyphens"
        )

    features = _checked("feature", features, FEATURES)
    auth = _checked("login method", auth, AUTH_METHODS)

    target = (destination or Path(name)).expanduser().resolve()
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise FileExistsError(f"destination is not empty: {target}")

    target.mkdir(parents=True, exist_ok=True)
    replacements = {
        "{{ project_name }}": name.lower().replace("_", "-"),
        "{{ project_title }}": _project_title(name),
    }
    template_root = files("django_ninja_starter").joinpath("template")

    def copy_directory(source: Traversable, relative: Path = Path()) -> None:
        for item in source.iterdir():
            if item.name in _IGNORED_TEMPLATE_PARTS:
                continue
            item_relative = relative / item.name
            if item.is_dir():
                copy_directory(item, item_relative)
                continue

            output = target / _output_path(item_relative)
            output.parent.mkdir(parents=True, exist_ok=True)
            content = item.read_text(encoding="utf-8")
            for placeholder, value in replacements.items():
                content = content.replace(placeholder, value)
            output.write_text(content, encoding="utf-8")

    copy_directory(template_root)
    choices = {f"DJANGO_{feature.upper()}_ENABLED": "true" for feature in features}
    if auth:
        choices["DJANGO_AUTH_METHODS"] = ",".join(auth)
    write_env(target, choices)
    return target


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="django-ninja-starter",
        description="Create a production-oriented Django Ninja API project.",
    )
    parser.add_argument("project_name", help="project/distribution name, for example billing-api")
    parser.add_argument(
        "--directory",
        type=Path,
        help="output directory (defaults to ./PROJECT_NAME)",
    )
    parser.add_argument(
        "--with",
        dest="features",
        type=lambda value: value.split(","),
        default=[],
        help=f"feature apps to turn on in .env, comma-separated: {', '.join(FEATURES)}",
    )
    parser.add_argument(
        "--auth",
        type=lambda value: value.split(","),
        default=[],
        help=f"login methods to turn on in .env, comma-separated: {', '.join(AUTH_METHODS)}",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main() -> None:
    """Generate a project from command-line arguments."""
    parser = build_parser()
    args = parser.parse_args()
    try:
        target = create_project(
            args.project_name, args.directory, features=args.features, auth=args.auth
        )
    except (FileExistsError, ValueError) as error:
        parser.error(str(error))

    print(f"Created {args.project_name} in {target}")
    print(f"Next: cd {target} && python3 -m venv .venv && make install")
