"""Cells a spreadsheet would run."""

from io import StringIO

import pytest

from infrastructure.common.csv_export import cell, write_csv


@pytest.mark.parametrize("text", ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1"])
def test_a_formula_is_kept_as_text(text: str) -> None:
    assert cell(text) == f"'{text}"


def test_numbers_and_plain_text_are_left_alone() -> None:
    out = StringIO()
    write_csv(out, ("a", "b"), [{"a": -5, "b": "x,y", "c": "not asked for"}])
    assert out.getvalue() == 'a,b\n-5,"x,y"\n'
