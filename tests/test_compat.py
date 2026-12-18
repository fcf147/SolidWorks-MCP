"""Pure unit tests for release detection (no SolidWorks needed)."""

import pytest

from solidworks_mcp import compat
from solidworks_mcp.errors import SolidWorksError


def test_release_detection():
    assert compat.release_major("27.5.0.0072") == 27
    assert compat.release_year("27.5.0.0072") == 2019
    assert compat.release_label("27.5.0.0072") == "SOLIDWORKS 2019 SP5"


def test_support_gate():
    assert compat.is_supported("27.5.0")
    assert not compat.is_supported("22.0.0")
    assert compat.require_supported("27.5.0") == 27
    with pytest.raises(SolidWorksError, match="2014"):
        compat.require_supported("22.0.0")


def test_legacy_signatures():
    assert compat.legacy_signatures("27.5.0")
    assert not compat.legacy_signatures("34.4.0")


def test_feature_gate():
    compat.require_feature("27.5.0", "modeled_thread")
    with pytest.raises(SolidWorksError, match="2025"):
        compat.require_feature("27.5.0", "z_up_templates")
