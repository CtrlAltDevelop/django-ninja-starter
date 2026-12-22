"""The CSV statement."""

import csv
import io
from typing import Any

import pytest
from django.utils import timezone

from apps.wallet.errors import WalletError
from apps.wallet.models import WalletEntry
from apps.wallet.services import wallet_service


def _today() -> str:
    return timezone.localdate().isoformat()


def test_a_statement_holds_only_your_own_rows_and_defuses_formulas(
    funded: Any, alice: Any, bob: Any
) -> None:
    WalletEntry.objects.update(description="=1+1")

    rows = list(csv.DictReader(io.StringIO(wallet_service.export_csv(alice, _today(), _today()))))
    raw = wallet_service.export_csv(alice, _today(), _today())
    other = wallet_service.export_csv(bob, _today(), _today())

    assert rows and rows[0]["description"] == "'=1+1"
    assert len(other.splitlines()) == 1
    # A semicolon-locale spreadsheet splits unquoted cells into new formulas.
    assert all(line.startswith('"') and line.endswith('"') for line in raw.splitlines())


@pytest.mark.parametrize(
    ("since", "until"),
    [("nope", "2026-01-01"), ("2026-02-01", "2026-01-01"), ("2020-01-01", "2026-01-01")],
)
def test_a_bad_range_is_refused(alice: Any, since: str, until: str) -> None:
    with pytest.raises(WalletError):
        wallet_service.export_csv(alice, since, until)
