from __future__ import annotations

from starlette.requests import Request

from kibo_fwk.security.resolvers import InternalKeyResolver, ServiceKeyResolver


def _request(headers: dict[str, str]) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": raw})


async def test_internal_key_is_read_from_the_header_the_service_names() -> None:
    resolver = InternalKeyResolver(lambda: "k", header="X-Legacy-Internal-Key")
    principal = await resolver.resolve(_request({"X-Legacy-Internal-Key": "k"}))
    assert principal is not None and principal.kind == "internal"
    assert await resolver.resolve(_request({"X-Kibo-Internal-Key": "k"})) is None


async def test_service_key_and_on_behalf_of_use_the_named_headers() -> None:
    resolver = ServiceKeyResolver(
        lambda: {"billing": "s"}, header="X-Old-Key", on_behalf_of_header="X-Old-For"
    )
    alone = await resolver.resolve(_request({"X-Old-Key": "s"}))
    assert alone is not None and alone.kind == "service" and alone.service_name == "billing"
    person = await resolver.resolve(_request({"X-Old-Key": "s", "X-Old-For": "ana@example.com"}))
    assert person is not None and person.email == "ana@example.com"


async def test_a_renamed_header_is_still_accepted_through_also() -> None:
    resolver = InternalKeyResolver(lambda: "k", also=("X-Old-Internal-Key",))
    assert await resolver.resolve(_request({"X-Old-Internal-Key": "k"})) is not None
    assert await resolver.resolve(_request({"X-Kibo-Internal-Key": "k"})) is not None
