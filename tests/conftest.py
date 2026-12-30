"""Order for the repository's own run: the longest tests start first."""

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Started last, one long test keeps every other worker idle until it is done."""
    items.sort(key=lambda item: item.get_closest_marker("slow") is None)
