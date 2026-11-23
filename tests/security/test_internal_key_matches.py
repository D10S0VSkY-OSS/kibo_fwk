"""The suite's internal key: constant time, stripped, never open when unset."""

from kibo_fwk.security.resolvers import internal_key_matches


def test_matching_keys_pass_even_with_surrounding_spaces():
    assert internal_key_matches(" secret ", "secret")


def test_a_wrong_or_missing_key_fails():
    assert not internal_key_matches("secret", "nope")
    assert not internal_key_matches("secret", None)


def test_an_unset_expected_key_never_matches():
    assert not internal_key_matches("", "")
    assert not internal_key_matches(None, "anything")
