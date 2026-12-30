"""CSV that is safe to open in a spreadsheet."""

import csv
from collections.abc import Iterable, Mapping
from typing import Any, TextIO

#: A cell starting with one of these is run as a formula by Excel and its kind.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def cell(value: Any) -> Any:
    """Text that would run as a formula is quoted so that it stays text. Numbers are left alone."""
    if isinstance(value, str) and value.startswith(FORMULA_STARTS):
        return f"'{value}"
    return value


def write_csv(out: TextIO, columns: tuple[str, ...], rows: Iterable[Mapping[str, Any]]) -> None:
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows([cell(row[column]) for column in columns] for row in rows)
