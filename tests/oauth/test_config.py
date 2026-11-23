"""Tests for kibo_fwk.oauth.config — OAuthConfig issuer() and obo_enabled()."""

from __future__ import annotations

from kibo_fwk.oauth.config import OAuthConfig, OAuthMode


def _cfg(**kw) -> OAuthConfig:
    return OAuthConfig.model_construct(**kw)


# ---------------------------------------------------------------------------
# issuer()
# ---------------------------------------------------------------------------


def test_issuer_from_tenant_id():
    cfg = _cfg(tenant_id="my-tenant")
    assert cfg.issuer() == "https://login.microsoftonline.com/my-tenant/v2.0"


def test_issuer_from_authority():
    cfg = _cfg(authority="https://custom.authority/v2.0/", tenant_id="ignored")
    assert cfg.issuer() == "https://custom.authority/v2.0"


def test_issuer_none_when_nothing_set():
    cfg = _cfg(tenant_id=None, authority=None)
    assert cfg.issuer() is None


def test_issuer_authority_takes_precedence():
    cfg = _cfg(authority="https://auth.example.com", tenant_id="t1")
    assert cfg.issuer() == "https://auth.example.com"


# ---------------------------------------------------------------------------
# obo_enabled()
# ---------------------------------------------------------------------------


def test_obo_enabled_true():
    cfg = _cfg(client_id="cid", client_secret="sec", tenant_id="t1")
    assert cfg.obo_enabled() is True


def test_obo_disabled_no_client_id():
    cfg = _cfg(client_id=None, client_secret="sec", tenant_id="t1")
    assert cfg.obo_enabled() is False


def test_obo_disabled_no_secret():
    cfg = _cfg(client_id="cid", client_secret=None, tenant_id="t1")
    assert cfg.obo_enabled() is False


def test_obo_disabled_no_issuer():
    cfg = _cfg(client_id="cid", client_secret="sec", tenant_id=None, authority=None)
    assert cfg.obo_enabled() is False


# ---------------------------------------------------------------------------
# OAuthMode constants
# ---------------------------------------------------------------------------


def test_oauth_mode_values():
    assert OAuthMode.AZURE == "azure"
    assert OAuthMode.LOCAL == "local"
