"""The example project is a test app, not a decoration.

``examples/build.py`` produces a project the way a reader would: the packaged
generator writes the tree, the example ``.env`` turns every app on, and the
project's own ``startapi`` registers a feature API at two versions. That makes
it the only place where the generator, the template, the settings contracts, the
registry and a feature app are exercised together, from outside, against the
defaults a user actually gets.

These are slow -- each one builds a project and runs a suite inside it -- and
they are the tests that notice when the package ships something the docs
promise and the template no longer has.
"""

import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

import pytest

from django_ninja_starter.cli import FEATURES

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))

import build  # noqa: E402

# One worker for the lot, or every worker builds a project of its own.
pytestmark = [pytest.mark.slow, pytest.mark.xdist_group("example")]

REPORTED_KEYS = (
    "methods",
    "factors",
    "providers",
    "token_mode",
    "versions",
    "cms",
    "notifications",
    "shop",
    "support",
    "wallet",
    "club",
    "flags",
    "socket",
)


@pytest.fixture(scope="module")
def example_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One built project for the whole module: building it is the slow part."""
    destination = tmp_path_factory.mktemp("example") / "example-api"
    destination.mkdir()
    (destination / "left-over.txt").write_text("from an earlier build")
    project = build.build(destination, rebuild=True)
    assert project == destination.resolve()
    return project


def _run(project: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *arguments],
        cwd=project,
        check=False,
        capture_output=True,
        text=True,
        env=build.pristine_environment(),
    )


def test_the_example_project_has_every_app_on(example_project: Path) -> None:
    """The .env next to the walkthrough is what installs them, so read it back."""
    result = _run(example_project, "manage.py", "shell", "-c", INSTALLED_REPORT)

    assert result.returncode == 0, result.stderr
    # `shell -c` prints the settings-contract warnings too; take only our lines.
    reported = dict(
        line.split("=", 1)
        for line in result.stdout.splitlines()
        if line.split("=", 1)[0] in REPORTED_KEYS
    )
    assert reported["methods"] == "password,email_code,sms_code,magic_link"
    assert reported["factors"] == "totp,sms,email,recovery"
    assert reported["providers"] == "google,apple,microsoft,github"
    assert reported["token_mode"] == "rotation"
    assert reported["versions"] == "v1,v2"
    assert reported["cms"] == "on"
    assert reported["notifications"] == "on"
    assert reported["shop"] == "on"
    assert reported["support"] == "on"
    assert reported["wallet"] == "on"
    assert reported["club"] == "on"
    assert reported["flags"] == "on"
    assert reported["socket"] == "/ws/notifications,/ws/support"


INSTALLED_REPORT = """
from django.conf import settings
from config.sockets import websocket_routes
from infrastructure.common.registry import load_api_registry

print("methods=" + ",".join(settings.AUTH_METHODS))
print("factors=" + ",".join(settings.AUTH_SECOND_FACTORS))
print("providers=" + ",".join(settings.OAUTH_PROVIDERS))
print("token_mode=" + settings.AUTH_TOKEN_MODE)
print("versions=" + ",".join(load_api_registry()))
print("cms=" + ("on" if settings.CMS_ENABLED else "off"))
print("notifications=" + ("on" if settings.NOTIFICATIONS_ENABLED else "off"))
print("shop=" + ("on" if settings.SHOP_ENABLED else "off"))
print("support=" + ("on" if settings.SUPPORT_ENABLED else "off"))
print("wallet=" + ("on" if settings.WALLET_ENABLED else "off"))
print("club=" + ("on" if settings.CLUB_ENABLED else "off"))
print("flags=" + ("on" if settings.FLAGS_ENABLED else "off"))
print("socket=" + ",".join(path for path, _ in websocket_routes()))
"""


def test_the_example_project_passes_its_own_checks(example_project: Path) -> None:
    """Warnings the example admits to -- no Redis, no carrier -- but never an error."""
    result = _run(example_project, "manage.py", "check")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ERRORS" not in result.stdout


def test_the_example_project_has_no_unmade_migrations(example_project: Path) -> None:
    """The notes migration is committed, so it has to still match its models."""
    result = _run(example_project, "manage.py", "makemigrations", "--check", "--dry-run")

    assert result.returncode == 0, result.stdout + result.stderr


#: The apps whose tests have to have run in there: the notes app exists nowhere
#: else, and the rest come from the template, so a suite that stopped collecting
#: one of them would mean the generator had stopped shipping it.
SUITES = (*sorted(FEATURES), "notes")


def test_the_example_project_passes_its_own_suite(example_project: Path, tmp_path: Path) -> None:
    """One run of everything, then a look at which apps it was made of.

    The report says what each app contributed, which is what running the suite
    again app by app would say, at the price of one run rather than of eight.
    """
    report = tmp_path / "report.xml"

    result = _run(example_project, "-m", "pytest", "-q", "--no-cov", f"--junitxml={report}")

    assert result.returncode == 0, result.stdout + result.stderr
    passed = Counter(
        case.get("classname", "").removeprefix("src.").split(".")[1]
        for case in ElementTree.parse(report).iter("testcase")
        if case.find("skipped") is None and ".apps." in f".{case.get('classname', '')}"
    )
    assert [app for app in SUITES if not passed[app]] == []


@pytest.fixture(scope="module")
def tour(example_project: Path) -> str:
    """What the walkthrough printed. It asserts its own status codes as it goes."""
    result = subprocess.run(
        [sys.executable, str(build.EXAMPLES / "walkthrough.py"), "--project", str(example_project)],
        check=False,
        capture_output=True,
        text=True,
        env=build.pristine_environment(),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_the_walkthrough_visits_every_app(tour: str) -> None:
    """The tour asserts its own status codes, so a zero exit is the assertion."""
    assert "Every installed app answered." in tour
    assert "/api/v2/notes/" in tour, "the feature app's second version was not toured"
    assert "/api/v1/cms/pages/home" in tour, "the content app was not toured"
    assert "/api/v1/notifications" in tour, "the notifications API was not toured"
    assert "/ws/notifications" in tour, "the notification socket was not toured"
    assert "/api/v1/shop/checkout" in tour, "the shop was not toured"
    assert "/api/v1/support" in tour, "the support desk was not toured"
    assert "/ws/support" in tour, "the support socket was not toured"
    assert "/api/v1/wallet/deposits" in tour, "the wallet was not toured"
    # The wallet section compares itself against the app's routers, as the
    # support one does, and prints the totals it found.
    wallet = re.search(r"toured (\d+) of (\d+) wallet endpoints", tour)
    assert wallet is not None, "the wallet section printed no coverage line"
    assert wallet.group(1) == wallet.group(2), tour
    assert "manage.py wallet_archive" in tour, "the archive job was not run"
    assert "/api/v1/club/join" in tour, "the club was not toured"
    club = re.search(r"toured (\d+) of (\d+) club endpoints", tour)
    assert club is not None, "the club section printed no coverage line"
    assert club.group(1) == club.group(2), tour
    flags = re.search(r"toured (\d+) of (\d+) flags endpoints", tour)
    assert flags is not None, "the flags section printed no coverage line"
    assert flags.group(1) == flags.group(2), tour
    assert "admin pages opened" in tour, "the admin was not toured"


def test_the_walkthrough_tours_the_whole_support_surface(tour: str) -> None:
    """The support tour checks itself against the app's registries and says so.

    Asserted on the printed totals rather than on a list of routes, for the
    reason the admin test is asserted on a count: the tour already compares
    itself against the router and the socket's command tuple, so naming them
    again here would be a third list to keep in step.
    """
    toured = re.search(
        r"toured (\d+) of (\d+) support endpoints and (\d+) of (\d+) socket commands",
        tour,
    )
    assert toured is not None, "the support section printed no coverage line"
    endpoints, all_endpoints, commands, all_commands = (int(part) for part in toured.groups())
    assert endpoints == all_endpoints, tour
    assert commands == all_commands, tour
    # A surface this small would mean the tour is checking itself against an
    # app that has stopped registering most of itself.
    assert all_endpoints > 20 and all_commands > 25, tour


def test_the_walkthrough_opens_every_registered_admin(tour: str) -> None:
    """The API is half the project; a broken changelist has to fail the tour too.

    Asserted on the count rather than on a list of screens: the tour walks
    Django's own registry, so naming the screens here would be a second list to
    keep in step with the first.
    """
    opened = re.search(r"(\d+) admin pages opened", tour)
    assert opened is not None, "the admin section printed no count"
    # One index, plus a changelist per registered model, plus the handful of
    # screens the tour opens on their own. Well over thirty with every app on;
    # a number this side of it means an app stopped registering its admin.
    assert int(opened.group(1)) > 30, tour
    assert "/admin/cms/page/" in tour, "the CMS content screen was not opened"
    assert "/admin/shop/order/" in tour, "the shop admin was not opened"
    assert "/admin/notifications/notification/add/" in tour


def test_building_twice_into_the_same_place_is_refused(example_project: Path) -> None:
    """Half-overwriting somebody's project is worse than making them say --rebuild."""
    with pytest.raises(FileExistsError):
        build.build(example_project)

    assert (example_project / "manage.py").is_file()


def test_a_rebuild_starts_from_an_empty_directory(example_project: Path) -> None:
    """The fixture built over a directory with something in it, which is gone."""
    assert not (example_project / "left-over.txt").exists()
