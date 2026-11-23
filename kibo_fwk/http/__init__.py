"""HTTP bounded context for kibo_fwk.

Layered export facade:
- domain: models, enums, ports, config
- infrastructure: adapters, streaming
- application: server orchestration, client
"""

from __future__ import annotations

# Public API (names)
__all__ = [
    # Layer facades
    "domain",
    "infrastructure",
    "application",
    # Back-compat surface
    "HttpClientConfig",
    "HttpServerParams",
    "ServerLimits",
    "KiboFwkRestApp",
    "KiboFwkAgentApp",
    "KiboFwkRestClient",
    "AsgiServer",
    "SseEventType",
    "WebSocketCloseCode",
    "BYTES_PER_MB",
    "LoggerPort",
    "TaskStorePort",
    "ContextFactoryPort",
    "UploadPolicyPort",
    "DefaultTaskStore",
    "DefaultContextFactory",
    "DefaultUploadPolicy",
]


def __getattr__(name: str):
    # Layer modules (first)
    if name in ("domain", "infrastructure", "application"):
        import importlib

        mod = importlib.import_module(f"kibo_fwk.http.{name}")
        globals()[name] = mod
        return mod

    # Back-compat map to new layered locations
    _lazy = {
        # Domain
        "HttpClientConfig": (
            "kibo_fwk.http.infrastructure.config",
            "HttpClientConfig",
        ),
        "ServerLimits": ("kibo_fwk.http.infrastructure.config", "ServerLimits"),
        "HttpServerParams": ("kibo_fwk.http.domain.schema", "HttpServerParams"),
        "AsgiServer": ("kibo_fwk.http.domain.enums", "AsgiServer"),
        "SseEventType": ("kibo_fwk.http.domain.enums", "SseEventType"),
        "WebSocketCloseCode": ("kibo_fwk.http.domain.enums", "WebSocketCloseCode"),
        "LoggerPort": ("kibo_fwk.http.domain.ports", "LoggerPort"),
        "TaskStorePort": ("kibo_fwk.http.domain.ports", "TaskStorePort"),
        "ContextFactoryPort": ("kibo_fwk.http.domain.ports", "ContextFactoryPort"),
        "UploadPolicyPort": ("kibo_fwk.http.domain.ports", "UploadPolicyPort"),
        # Infra
        "DefaultTaskStore": (
            "kibo_fwk.http.infrastructure.adapters",
            "DefaultTaskStore",
        ),
        "DefaultContextFactory": (
            "kibo_fwk.http.infrastructure.adapters",
            "DefaultContextFactory",
        ),
        "DefaultUploadPolicy": (
            "kibo_fwk.http.infrastructure.adapters",
            "DefaultUploadPolicy",
        ),
        "BYTES_PER_MB": ("kibo_fwk.http.domain.constants", "BYTES_PER_MB"),
        # App
        "KiboFwkRestApp": ("kibo_fwk.http.application.server", "KiboFwkRestApp"),
        "KiboFwkRestClient": (
            "kibo_fwk.http.application.client",
            "KiboFwkRestClient",
        ),
        "KiboFwkAgentApp": ("kibo_fwk.http.application.server", "KiboFwkRestApp"),
    }
    target = _lazy.get(name)
    if not target:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    mod = importlib.import_module(target[0])
    obj = getattr(mod, target[1])
    globals()[name] = obj
    return obj


def __dir__():
    return sorted(list(globals().keys()) + list(__all__))
