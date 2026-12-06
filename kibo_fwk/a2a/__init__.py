"""A2A bounded context for kibo_fwk.

Re-exports the full a2a-sdk surface so users can always import from
``kibo_fwk.a2a`` instead of ``a2a`` directly.

Submodules:
    - ``kibo_fwk.a2a.server``  — server classes (KiboFwkAgentA2A + all SDK server symbols)
    - ``kibo_fwk.a2a.gateway`` — A2A routes over an application's own tasks
    - ``kibo_fwk.a2a.client``  — client classes (KiboFwkA2AClient + all SDK client symbols)

SDK types and utilities are re-exported here for convenience::

    from kibo_fwk.a2a import AgentCard, AgentSkill, new_text_message
"""

# Config & schema are always importable (no SDK dependency)
from kibo_fwk.a2a.config import A2AClientConfig, A2AServerConfig
from kibo_fwk.a2a.schema import A2AServerParams

__all__ = [
    "A2AClientConfig",
    "A2AServerConfig",
    "A2AServerParams",
]

# Server/client need the a2a-sdk optional dependency
try:
    from kibo_fwk.a2a.server import KiboFwkAgentA2A
    from kibo_fwk.a2a.client import KiboFwkA2AClient

    __all__.extend(
        [
            "KiboFwkAgentA2A",
            "KiboFwkA2AClient",
        ]
    )
except ImportError:
    pass

try:
    from a2a.types import *  # noqa: F401, F403
    from a2a.utils import *  # noqa: F401, F403
    from a2a.helpers import *  # noqa: F401, F403

    # Extend __all__ with re-exported SDK symbols
    import a2a.types as _types
    import a2a.utils as _utils
    import a2a.helpers as _helpers

    __all__.extend(getattr(_types, "__all__", []))
    __all__.extend(getattr(_utils, "__all__", []))
    __all__.extend(getattr(_helpers, "__all__", []))
except ImportError:
    pass
