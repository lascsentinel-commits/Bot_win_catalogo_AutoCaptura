"""Pruebas de regresión de seguridad para Bot_win_catalogo_AutoCaptura."""

from pathlib import Path
import pytest

from bot_core.catalog_client import CatalogClient
from bot_core.runner import _safe_filename


def test_catalog_client_rejects_unsafe_url_schemes():
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "ftp://example.com", ""):
        with pytest.raises(ValueError):
            CatalogClient(base_url=bad)


def test_catalog_client_accepts_http_urls():
    c = CatalogClient(base_url="http://127.0.0.1:8090/")
    assert c.base_url == "http://127.0.0.1:8090"


def test_safe_filename_neutralizes_path_traversal():
    cleaned = _safe_filename("../../Windows/System32/calc.exe:hack")
    assert "/" not in cleaned
    assert "\\" not in cleaned
    assert ".." not in cleaned
    assert ":" not in cleaned


def test_no_shell_true_in_bot_core():
    repo = Path(__file__).resolve().parent.parent
    for pyf in (repo / "bot_core").glob("*.py"):
        assert "shell=True" not in pyf.read_text(encoding="utf-8")
