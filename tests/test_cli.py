import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from django_ninja_starter.cli import FEATURES, create_project, main, write_env


def test_create_project_renders_complete_starter(tmp_path: Path) -> None:
    target = create_project("billing-api", tmp_path / "generated")

    assert target == (tmp_path / "generated").resolve()
    assert (target / ".env.example").is_file()
    assert (target / ".github/workflows/ci.yml").is_file()
    assert (target / "src/apps/__init__.py").is_file()
    assert (target / "src/infrastructure/common/rest/api.py").is_file()
    assert 'name = "billing-api"' in (target / "pyproject.toml").read_text()
    assert 'title="Billing Api API"' in (target / "src/config/api.py").read_text()

    generated_text = "\n".join(
        path.read_text()
        for path in target.rglob("*")
        if path.is_file() and path.suffix not in {".pyc"}
    )
    assert "{{ project_" not in generated_text


def _pristine_environment() -> dict[str, str]:
    """Return the environment stripped of this suite's own Django configuration.

    ``config.settings.test`` configures itself through ``os.environ.setdefault``,
    which mutates the real process environment. A subprocess would inherit it and
    the generated project would be checked against this repository's test setup
    rather than its own defaults.
    """
    return {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("DJANGO_", "GOOGLE_", "APPLE_", "MICROSOFT_", "GITHUB_"))
    }


def test_generated_project_passes_django_check(tmp_path: Path) -> None:
    target = create_project("smoke-test", tmp_path / "smoke-test")

    result = subprocess.run(
        [sys.executable, "manage.py", "check"],
        cwd=target,
        check=False,
        capture_output=True,
        text=True,
        env=_pristine_environment(),
    )

    assert result.returncode == 0, result.stderr
    assert "System check identified no issues" in result.stdout


@pytest.mark.slow
def test_generated_project_runs_its_own_tests(tmp_path: Path) -> None:
    """The starter is only useful if what it emits is green out of the box."""
    target = create_project("smoke-test", tmp_path / "smoke-test")

    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--no-cov"],
        cwd=target,
        check=False,
        capture_output=True,
        text=True,
        env=_pristine_environment(),
    )

    assert result.returncode == 0, result.stdout + result.stderr


def test_a_new_project_carries_no_optional_app(tmp_path: Path) -> None:
    """Nothing optional is installed by being shipped, the CMS included.

    A generated project runs the content app's migrations, publishes its routes
    and shows its admin only once somebody names it -- the same contract every
    login method and provider has.
    """
    target = create_project("bare", tmp_path / "bare")

    result = subprocess.run(
        [sys.executable, "manage.py", "shell", "-c", INSTALLED_REPORT],
        cwd=target,
        check=False,
        capture_output=True,
        text=True,
        env={**_pristine_environment(), "DJANGO_SETTINGS_MODULE": "config.settings.development"},
    )

    assert result.returncode == 0, result.stderr
    reported = dict(
        line.split("=", 1) for line in result.stdout.splitlines() if "=" in line.split(" ")[0]
    )
    assert reported["cms"] == "off"
    assert reported["cms_routes"] == "0"
    assert reported["methods"] == ""


INSTALLED_REPORT = """
from django.conf import settings

print("cms=" + ("on" if settings.CMS_ENABLED else "off"))
print("cms_routes=" + str(len(settings.CMS_ROUTERS)))
print("methods=" + ",".join(settings.AUTH_METHODS))
"""


@pytest.mark.parametrize("name", ["", "123-api", "spaces are invalid", "bad/name"])
def test_create_project_rejects_invalid_names(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="project name"):
        create_project(name, tmp_path / "output")


def test_create_project_refuses_nonempty_destination(tmp_path: Path) -> None:
    target = tmp_path / "existing"
    target.mkdir()
    (target / "keep.txt").write_text("user content")

    with pytest.raises(FileExistsError, match="destination is not empty"):
        create_project("valid-name", target)


def test_main_creates_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "custom-output"
    monkeypatch.setattr(
        sys,
        "argv",
        ["django-ninja-starter", "sample_api", "--directory", str(target)],
    )

    main()

    assert (target / "manage.py").is_file()


def _env(target: Path) -> dict[str, str]:
    lines = (target / ".env").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))


def test_generated_env_carries_a_random_secret_key(tmp_path: Path) -> None:
    first = _env(create_project("one", tmp_path / "one"))
    second = _env(create_project("two", tmp_path / "two"))

    assert len(first["DJANGO_SECRET_KEY"]) >= 50
    assert first["DJANGO_SECRET_KEY"] != second["DJANGO_SECRET_KEY"]
    sample = (tmp_path / "one" / ".env.example").read_text()
    assert first["DJANGO_SECRET_KEY"] not in sample
    assert (tmp_path / "one" / ".env").stat().st_mode & 0o077 == 0 or os.name == "nt"


def test_generated_env_replaces_the_published_wallet_webhook_secrets(tmp_path: Path) -> None:
    """The sample's secrets are public, and compose runs production off this file."""
    first = _env(create_project("one", tmp_path / "one", features=["wallet"]))
    second = _env(create_project("two", tmp_path / "two", features=["wallet"]))

    pairs = dict(p.split(":", 1) for p in first["DJANGO_WALLET_WEBHOOK_SECRETS"].split(","))
    assert set(pairs) == {"card", "counter"}
    assert not any("dev-only" in secret or len(secret) < 32 for secret in pairs.values())
    assert first["DJANGO_WALLET_WEBHOOK_SECRETS"] != second["DJANGO_WALLET_WEBHOOK_SECRETS"]


def test_an_existing_env_is_never_overwritten(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("DJANGO_SECRET_KEY=mine\n")

    write_env(tmp_path, {})

    assert env.read_text() == "DJANGO_SECRET_KEY=mine\n"


def test_with_and_auth_write_the_matching_env_choices(tmp_path: Path) -> None:
    target = create_project(
        "chosen", tmp_path / "chosen", features=["shop", "cms"], auth=["password"]
    )
    env = _env(target)

    assert env["DJANGO_SHOP_ENABLED"] == env["DJANGO_CMS_ENABLED"] == "true"
    assert env["DJANGO_WALLET_ENABLED"] == "false"
    assert env["DJANGO_AUTH_METHODS"] == "password"
    result = subprocess.run(
        [sys.executable, "manage.py", "check"],
        cwd=target,
        check=False,
        capture_output=True,
        text=True,
        env=_pristine_environment(),
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("option", "value"), [("features", "shopp"), ("auth", "passkey"), ("features", "")]
)
def test_unknown_choices_are_refused_before_anything_is_written(
    tmp_path: Path, option: str, value: str
) -> None:
    with pytest.raises(ValueError, match="unknown|empty"):
        create_project("nope", tmp_path / "nope", **{option: [value]})

    assert not (tmp_path / "nope").exists()


def test_main_accepts_comma_separated_choices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "cli"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "django-ninja-starter",
            "cli",
            "--directory",
            str(target),
            "--with",
            "shop,cms",
            "--auth",
            "password",
        ],
    )

    main()

    assert _env(target)["DJANGO_SHOP_ENABLED"] == "true"


def test_the_feature_choices_match_the_template_switches() -> None:
    sample = Path(__file__).resolve().parents[1] / "src/django_ninja_starter/template/_env.example"
    switches = re.findall(r"^DJANGO_(\w+)_ENABLED=", sample.read_text(), re.MULTILINE)

    assert set(FEATURES) == {name.lower() for name in switches} - {"graphql", "grpc"}


def test_generated_project_ships_docker_without_baked_in_secrets(tmp_path: Path) -> None:
    target = create_project("boxed", tmp_path / "boxed")
    env = _env(target)
    password = env["POSTGRES_PASSWORD"]

    assert len(password) >= 24
    for name in ("Dockerfile", "compose.yaml", ".dockerignore"):
        text = (target / name).read_text()
        assert password not in text and env["DJANGO_SECRET_KEY"] not in text
    assert ".env" in (target / ".dockerignore").read_text().splitlines()
    assert "postgres = [" in (target / "pyproject.toml").read_text()


@pytest.mark.skipif(shutil.which("docker") is None, reason="needs the docker CLI")
def test_compose_file_resolves_with_the_generated_env(tmp_path: Path) -> None:
    """`config` only parses and interpolates: nothing is pulled, built or started."""
    target = create_project("boxed", tmp_path / "boxed")

    result = subprocess.run(
        ["docker", "compose", "config"],
        cwd=target,
        check=False,
        capture_output=True,
        text=True,
        env=_pristine_environment(),
    )
    if "is not a docker command" in result.stderr:
        pytest.skip("needs the compose plugin")

    assert result.returncode == 0, result.stderr
    assert "config.settings.production" in result.stdout
