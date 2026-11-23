"""AG-UI bounded context for kibo_fwk.

Exposes a Kibo agent over the open AG-UI protocol (https://ag-ui.com) so any
AG-UI-compatible frontend — notably **CopilotKit** — can stream from it.

Install with: ``uv add "kibo_fwk[agui]"``.

Submodules:
    - ``kibo_fwk.agui.server``      — :class:`KiboFwkAgui` + ``mount_agui``
    - ``kibo_fwk.agui.translator``  — generic chunk → AG-UI event mapping

The ``ag_ui.core`` event types (``RunAgentInput``, ``EventType``,
``TextMessageContentEvent``, ``ToolCallChunkEvent``, …) are re-exported here so
handlers can emit passthrough events without importing ``ag_ui`` directly::

    from kibo_fwk.agui import KiboFwkAgui, AguiServerParams, ToolCallChunkEvent
"""

# Config & schema are always importable (no SDK dependency).
from kibo_fwk.agui.config import AguiServerConfig
from kibo_fwk.agui.schema import AguiServerParams

__all__ = [
    "AguiServerConfig",
    "AguiServerParams",
]

# Server + translator + mount helper need the ag-ui-protocol optional dependency.
try:
    from kibo_fwk.agui.server import (
        KiboFwkAgui,
        add_agui_route,
        mount_agui,
    )
    from kibo_fwk.agui.translator import extract_text, is_passthrough, translate_chunk

    __all__.extend(
        [
            "KiboFwkAgui",
            "add_agui_route",
            "mount_agui",
            "extract_text",
            "is_passthrough",
            "translate_chunk",
        ]
    )
except ImportError:
    pass

# Re-export the AG-UI SDK core symbols so users import everything from
# ``kibo_fwk.agui``. Explicit imports (not a dynamic loop) so IDEs and type
# checkers resolve them; ``import *`` then covers the long tail at runtime.
try:
    from ag_ui.core import (  # noqa: F401
        BaseEvent,
        CustomEvent,
        EventType,
        RunAgentInput,
        RunErrorEvent,
        RunFinishedEvent,
        RunStartedEvent,
        StateDeltaEvent,
        StateSnapshotEvent,
        TextMessageChunkEvent,
        TextMessageContentEvent,
        TextMessageEndEvent,
        TextMessageStartEvent,
        ToolCallArgsEvent,
        ToolCallChunkEvent,
        ToolCallEndEvent,
        ToolCallStartEvent,
    )

    __all__.extend(
        [
            "BaseEvent",
            "CustomEvent",
            "EventType",
            "RunAgentInput",
            "RunErrorEvent",
            "RunFinishedEvent",
            "RunStartedEvent",
            "StateDeltaEvent",
            "StateSnapshotEvent",
            "TextMessageChunkEvent",
            "TextMessageContentEvent",
            "TextMessageEndEvent",
            "TextMessageStartEvent",
            "ToolCallArgsEvent",
            "ToolCallChunkEvent",
            "ToolCallEndEvent",
            "ToolCallStartEvent",
        ]
    )

    # Long tail (other SDK symbols) — available at runtime.
    from ag_ui.core import *  # noqa: F401,F403
except ImportError:
    pass
