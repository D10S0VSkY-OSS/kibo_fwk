"""Tests for kibo_fwk.oauth.models — JwtClaims primary_email() priority."""

from __future__ import annotations

from kibo_fwk.oauth.models import JwtClaims


def test_primary_email_from_email():
    c = JwtClaims(email="a@b.com", upn="x@y.com")
    assert c.primary_email() == "a@b.com"


def test_primary_email_from_emails_list():
    c = JwtClaims(emails=["first@b.com", "second@b.com"])
    assert c.primary_email() == "first@b.com"


def test_primary_email_from_upn():
    c = JwtClaims(upn="upn@domain.com")
    assert c.primary_email() == "upn@domain.com"


def test_primary_email_from_preferred_username():
    c = JwtClaims(preferred_username="pref@domain.com")
    assert c.primary_email() == "pref@domain.com"


def test_primary_email_none_when_empty():
    c = JwtClaims()
    assert c.primary_email() is None


def test_extra_fields_preserved():
    c = JwtClaims.model_validate({"sub": "u1", "custom_claim": "value"})
    assert c.sub == "u1"
    assert c.model_extra is not None
    assert c.model_extra.get("custom_claim") == "value"


def test_primary_email_priority_chain():
    """email > emails[0] > upn > preferred_username."""
    c = JwtClaims(emails=["e@b.com"], upn="u@b.com", preferred_username="p@b.com")
    assert c.primary_email() == "e@b.com"

    c2 = JwtClaims(upn="u@b.com", preferred_username="p@b.com")
    assert c2.primary_email() == "u@b.com"
