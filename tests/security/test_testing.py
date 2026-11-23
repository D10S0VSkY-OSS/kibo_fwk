from __future__ import annotations

import pytest
from fastapi import FastAPI

from kibo_fwk.security import PublicSurface
from kibo_fwk.security.testing import assert_public_surface, route_table
from tests.security.conftest import PUBLIC


async def test_the_example_app_passes_the_public_surface_check(app: FastAPI) -> None:
    await assert_public_surface(app, PUBLIC, minimum_routes=5)
    assert ("GET", "/forgot-the-dependency") in route_table(app)


async def test_missing_or_extra_public_entries_fail(app: FastAPI) -> None:
    with pytest.raises(AssertionError, match="ya no existen"):
        await assert_public_surface(app, PUBLIC.as_set() | {("GET", "/ghost")})
    with pytest.raises(AssertionError, match="exigen credenciales"):
        await assert_public_surface(app, PUBLIC.as_set() | {("GET", "/me")})
    with pytest.raises(AssertionError, match="no responden 401"):
        await assert_public_surface(app, {("GET", "/health")})


async def test_an_app_without_guard_leaks_everything() -> None:
    app = FastAPI()

    @app.get("/open")
    def open_route() -> dict[str, bool]:
        return {"open": True}

    with pytest.raises(AssertionError, match="no responden 401"):
        await assert_public_surface(app, set())
    with pytest.raises(AssertionError, match="rutas"):
        await assert_public_surface(app, set(), minimum_routes=50)


def test_public_surface_object_or_set_are_both_accepted() -> None:
    surface = PublicSurface.declare({("GET", "/x"): "r"})
    assert surface.as_set() == {("GET", "/x")}


def test_route_table_expands_lazily_included_routers() -> None:
    class Context:
        path = "/lazy/{id}"
        methods = {"GET", "HEAD"}

    class Included:
        def effective_route_contexts(self):
            return [Context()]

    class App:
        routes = [Included()]

    assert route_table(App()) == [("GET", "/lazy/{id}")]  # type: ignore[arg-type]
