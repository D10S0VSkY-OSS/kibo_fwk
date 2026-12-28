"""The URL an Agent Card advertises, and where it comes from."""

from __future__ import annotations

import logging
import os
from ipaddress import ip_address

from kibo_fwk.a2a.config import A2AServerConfig

__all__ = ["CardUrl"]

# Written by run() so that worker processes, which import the app again, inherit the address.
DERIVED_URL_ENV = "KIBO_A2A_DERIVED_URL"


def _is_wildcard(host: str) -> bool:
    try:
        return not host or ip_address(host).is_unspecified
    except ValueError:  # a host name
        return False


class CardUrl:
    """What the user set wins: ``A2AServerParams.url``, then ``KIBO_A2A_RUN_URL``.

    Without either, the address ``run()`` listens on. ``mount_path`` is the path
    of the agent on a shared host; it is added unless the URL already ends with it.
    """

    def __init__(self, params_url: str | None) -> None:
        self._params_url = params_url
        self._listening = ""
        self.config: A2AServerConfig | None = None
        self.mount_path = ""

    def listen_on(self, scheme: str, host: str, port: int, logger: logging.Logger) -> None:
        """Record the address of ``run()``; warn if other machines cannot reach it."""
        name = "localhost" if _is_wildcard(host) or host == "127.0.0.1" else host
        self._listening = f"{scheme}://{f'[{name}]' if ':' in name else name}:{port}"
        os.environ[DERIVED_URL_ENV] = self._listening
        if _is_wildcard(host) and not self._params_url and not self._configured():
            logger.warning(
                "The Agent Card advertises %s, which other machines cannot reach. "
                "Set KIBO_A2A_RUN_URL to the public URL of this server.",
                self.resolve(),
            )

    def _configured(self) -> str:
        config = self.config or A2AServerConfig()
        return config.run_url if "run_url" in config.model_fields_set else ""

    def resolve(self) -> str:
        if self._params_url:
            return self._params_url
        listening = self._listening or os.environ.get(DERIVED_URL_ENV, "")
        base = self._configured() or listening or A2AServerConfig().run_url
        if not self.mount_path:
            return base
        base = base.rstrip("/")
        return f"{base}/" if base.endswith(self.mount_path) else f"{base}{self.mount_path}/"
