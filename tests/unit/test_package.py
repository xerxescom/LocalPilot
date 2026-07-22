"""Tests for the initial LocalPilot package structure."""

import localpilot


def test_package_is_importable() -> None:
    """The src-layout package should be available to the test environment."""
    assert localpilot.__name__ == "localpilot"
