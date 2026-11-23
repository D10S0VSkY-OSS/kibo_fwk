"""Silencia los avisos de deprecación de Pydantic v1 que emiten librerías de
terceros (langchain-community, nemoguardrails…). Se importa el primero en
``kibo_fwk/__init__.py`` para que actúe antes que cualquier otro import."""

from __future__ import annotations

import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning, module=r"pydantic.*")

try:
    from pydantic.warnings import PydanticDeprecatedSince20

    warnings.filterwarnings("ignore", category=PydanticDeprecatedSince20)
except ImportError:
    pass
