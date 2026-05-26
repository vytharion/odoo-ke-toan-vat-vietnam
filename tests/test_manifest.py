"""Smoke tests for the l10n_vn_vat_accounting addon scaffold."""

import ast
from pathlib import Path

import pytest

ADDON_NAME = "l10n_vn_vat_accounting"
ADDON_ROOT = Path(__file__).resolve().parent.parent / ADDON_NAME


def _load_manifest() -> dict:
    manifest_path = ADDON_ROOT / "__manifest__.py"
    return ast.literal_eval(manifest_path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def manifest() -> dict:
    return _load_manifest()


def test_addon_package_is_discoverable():
    assert ADDON_ROOT.is_dir(), f"missing addon directory: {ADDON_ROOT}"
    assert (ADDON_ROOT / "__init__.py").is_file()
    assert (ADDON_ROOT / "__manifest__.py").is_file()


def test_manifest_parses_as_literal_dict(manifest):
    assert isinstance(manifest, dict)
    assert manifest, "manifest dict must not be empty"


def test_manifest_declares_account_dependency(manifest):
    depends = manifest.get("depends", [])
    assert isinstance(depends, list)
    assert "account" in depends, (
        "addon must depend on the built-in 'account' module to extend "
        "Odoo Accounting for Vietnamese VAT requirements"
    )


def test_manifest_targets_odoo_16(manifest):
    version = manifest.get("version", "")
    assert version.startswith("16."), f"unexpected version: {version!r}"


def test_manifest_is_installable(manifest):
    assert manifest.get("installable") is True


def test_manifest_uses_lgpl3_license(manifest):
    assert manifest.get("license") == "LGPL-3"


def test_manifest_category_is_localization(manifest):
    assert manifest.get("category") == "Accounting/Localizations"


def test_models_subpackage_is_present():
    assert (ADDON_ROOT / "models" / "__init__.py").is_file()


def test_placeholder_subdirectories_exist():
    for subdir in ("views", "security"):
        assert (ADDON_ROOT / subdir).is_dir(), f"missing subdirectory: {subdir}"
