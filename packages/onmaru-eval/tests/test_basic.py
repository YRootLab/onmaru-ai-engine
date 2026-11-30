"""Basic package tests for onmaru-eval."""

from onmaru_eval import __version__


def test_package_version() -> None:
    assert __version__ == "0.1.0"
