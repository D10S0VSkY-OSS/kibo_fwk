"""Prompt management helpers for kibo_fwk — powered by Langfuse.

Abstracts versioned prompt management so your handlers never hard-code
prompt text.  Prompts live in Langfuse (versioned, labeled, editable
by non-developers) and are fetched at runtime with local caching +
optional fallback.

Requires the ``langfuse`` optional dependency (already installed if
you use ``kibo_fwk[langfuse]``)::

    uv add "kibo_fwk[langfuse]"
    # or: uv sync --extra langfuse

Environment variables (same ones used by observability)::

    LANGFUSE_PUBLIC_KEY=pk-lf-...
    LANGFUSE_SECRET_KEY=sk-lf-...
    LANGFUSE_HOST=https://langfuse.example.com

Quick usage::

    from kibo_fwk.prompts import PromptManager

    pm = PromptManager()

    # Fetch a text prompt and compile with variables
    text = pm.get("kibo/rag-answer", question="What is Python?", context="...")

    # Fetch as LangChain prompt template
    lc_prompt = pm.get_langchain_prompt("kibo/rag-answer")

    # Register a local fallback (used if Langfuse is down)
    pm.register_fallback(
        "kibo/rag-answer",
        "Answer the question based on the context.\\n\\n"
        "Context: {{context}}\\n\\n"
        "Question: {{question}}\\n\\n"
        "Answer:",
    )
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional, Union

from kibo_fwk.prompts.config import PromptsConfig
from kibo_fwk.shared.logger import create_logger

logger = create_logger("kibo_fwk.prompts")

# ---------------------------------------------------------------------------
# Optional dependency detection
# ---------------------------------------------------------------------------

_LANGFUSE_AVAILABLE = False
try:
    from langfuse import Langfuse

    _LANGFUSE_AVAILABLE = True
except ModuleNotFoundError:
    pass


def _check_available() -> None:
    if not _LANGFUSE_AVAILABLE:
        raise ImportError(
            "Prompt management requires the 'langfuse' package. "
            'Install with: uv add "kibo_fwk[langfuse]" '
            "(or: uv sync --extra langfuse)."
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _compile_local(template: str, **variables: Any) -> str:
    """Compile a local template with ``{{variable}}`` placeholders."""
    result = template
    for key, value in variables.items():
        result = result.replace("{{" + key + "}}", str(value))
    return result


def _compile_local_chat(
    messages: List[Dict[str, str]],
    **variables: Any,
) -> List[Dict[str, str]]:
    """Compile a list of chat messages with ``{{variable}}`` placeholders."""
    compiled = []
    for msg in messages:
        compiled.append(
            {
                "role": msg["role"],
                "content": _compile_local(msg["content"], **variables),
            }
        )
    return compiled


# ---------------------------------------------------------------------------
# PromptManager
# ---------------------------------------------------------------------------


class PromptManager:
    """Central hub for fetching, compiling, and caching prompts.

    Connects to Langfuse on first use (lazy).  If Langfuse is not
    available or not configured, falls back to locally registered
    prompts.

    Args:
        host: Langfuse host URL.  Defaults to ``LANGFUSE_HOST`` env var.
        public_key: Langfuse public key.  Defaults to ``LANGFUSE_PUBLIC_KEY``.
        secret_key: Langfuse secret key.  Defaults to ``LANGFUSE_SECRET_KEY``.
        cache_ttl: TTL in seconds for prompt caching (avoids hitting
            Langfuse on every call).  Default 300 s (5 min).
        default_label: Default label to fetch (e.g. ``"production"``).
            If set, always fetches the prompt version with this label.

    Example::

        pm = PromptManager(
            host="https://langfuse.example.com",
            cache_ttl=600,
            default_label="production",
        )
    """

    def __init__(self, *, config: Optional[PromptsConfig] = None):
        cfg = config or PromptsConfig()
        self._host = cfg.host
        self._public_key = cfg.public_key
        self._secret_key = cfg.secret_key
        self._cache_ttl = cfg.cache_ttl
        self._default_label = cfg.default_label

        # Lazy Langfuse client
        self._client: Optional[Any] = None
        self._client_initialized = False

        # Local fallback prompts: name -> template (str or list[dict])
        self._fallbacks: Dict[str, Union[str, List[Dict[str, str]]]] = {}

    # -- Langfuse client (lazy) ------------------------------------------

    def _get_client(self) -> Optional[Any]:
        """Return the Langfuse client, initializing lazily.  None if unavailable."""
        if self._client_initialized:
            return self._client

        self._client_initialized = True

        if not _LANGFUSE_AVAILABLE:
            logger.debug("Langfuse SDK not installed — using local fallbacks only")
            return None

        if not self._public_key or not self._secret_key:
            logger.debug(
                "Langfuse credentials not set (LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY) "
                "— using local fallbacks only"
            )
            return None

        try:
            kwargs: Dict[str, Any] = {
                "public_key": self._public_key,
                "secret_key": self._secret_key,
                **{k: v for k, v in {"host": self._host}.items() if v},
            }

            self._client = Langfuse(**kwargs)
            logger.info(
                "Langfuse prompt client connected (host=%s)",
                self._host or "default",
            )
            return self._client
        except Exception:
            logger.warning(
                "Langfuse client initialization failed — using local fallbacks",
                exc_info=True,
            )
            return None

    # -- Internal helpers -------------------------------------------------

    def _build_fetch_kwargs(
        self,
        version: Optional[int] = None,
        label: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Build the kwargs dict for ``client.get_prompt()``."""
        effective_label = label or self._default_label if version is None else None
        kwargs: Dict[str, Any] = {
            "cache_ttl_seconds": self._cache_ttl,
            **{
                k: v
                for k, v in {
                    "version": version,
                    "label": effective_label,
                }.items()
                if v is not None
            },
            **(extra or {}),
        }
        return kwargs

    # -- Fallback registration -------------------------------------------

    def register_fallback(
        self,
        name: str,
        template: Union[str, List[Dict[str, str]]],
    ) -> None:
        """Register a local fallback prompt.

        Used when Langfuse is unavailable or the prompt doesn't exist
        remotely.  The template uses ``{{variable}}`` placeholders.

        Args:
            name: Prompt name (same as in Langfuse, e.g. ``"kibo/rag-answer"``).
            template: A string (text prompt) or a list of
                ``{"role": "...", "content": "..."}`` dicts (chat prompt).

        Example::

            pm.register_fallback(
                "kibo/system",
                [
                    {"role": "system", "content": "You are {{agent_name}}."},
                    {"role": "user", "content": "{{user_message}}"},
                ],
            )
        """
        self._fallbacks[name] = template
        logger.debug("Registered local fallback for prompt '%s'", name)

    # -- Core: fetch & compile -------------------------------------------

    def get(
        self,
        name: str,
        *,
        version: Optional[int] = None,
        label: Optional[str] = None,
        fallback: Optional[str] = None,
        **variables: Any,
    ) -> str:
        """Fetch a **text** prompt from Langfuse, compile, and return.

        Resolution order:
        1. Langfuse (by label or version)
        2. Locally registered fallback
        3. ``fallback`` argument (inline template)
        4. Raise ``ValueError``

        Args:
            name: Prompt name in Langfuse (e.g. ``"kibo/rag-answer"``).
            version: Specific version number.  Overrides ``label``.
            label: Prompt label (e.g. ``"production"``).  Defaults to
                ``self.default_label``.
            fallback: Inline fallback template if nothing else is found.
            **variables: Variables to compile into the prompt.

        Returns:
            The compiled prompt string.

        Example::

            text = pm.get(
                "kibo/rag-answer",
                question="What is Python?",
                context="Python is a programming language.",
            )
        """
        # 1. Try Langfuse
        client = self._get_client()
        if client is not None:
            try:
                prompt_obj = client.get_prompt(
                    name,
                    **self._build_fetch_kwargs(version, label),
                )
                compiled = prompt_obj.compile(**variables)
                logger.debug(
                    "Prompt '%s' fetched from Langfuse (v%s, label=%s)",
                    name,
                    prompt_obj.version,
                    getattr(prompt_obj, "labels", "?"),
                )
                return compiled
            except Exception as exc:
                logger.warning(
                    "Failed to fetch prompt '%s' from Langfuse: %s — trying fallback",
                    name,
                    exc,
                )

        # 2. Local fallback
        tmpl = self._fallbacks.get(name)
        if tmpl is not None:
            if isinstance(tmpl, list):
                if not tmpl:
                    logger.warning("Fallback for prompt '%s' is an empty chat list", name)
                    return ""
                tmpl = tmpl[0]["content"]
            return _compile_local(tmpl, **variables)

        # 3. Inline fallback
        if fallback is not None:
            return _compile_local(fallback, **variables)

        raise ValueError(
            f"Prompt '{name}' not found in Langfuse and no fallback registered. "
            f"Create it in Langfuse or call pm.register_fallback('{name}', template)."
        )

    def get_chat(
        self,
        name: str,
        *,
        version: Optional[int] = None,
        label: Optional[str] = None,
        fallback: Optional[List[Dict[str, str]]] = None,
        **variables: Any,
    ) -> List[Dict[str, str]]:
        """Fetch a **chat** prompt from Langfuse, compile, and return messages.

        Same resolution order as :meth:`get` but returns a list of
        ``{"role": "...", "content": "..."}`` dicts.

        Args:
            name: Prompt name in Langfuse.
            version: Specific version number.
            label: Prompt label.
            fallback: Inline fallback messages.
            **variables: Variables to compile.

        Returns:
            Compiled list of chat messages.

        Example::

            messages = pm.get_chat(
                "kibo/system",
                agent_name="Kibo",
                user_message="Hello!",
            )
            result = await llm.ainvoke(messages)
        """
        # 1. Try Langfuse
        client = self._get_client()
        if client is not None:
            try:
                prompt_obj = client.get_prompt(
                    name,
                    **self._build_fetch_kwargs(version, label, {"type": "chat"}),
                )
                compiled = prompt_obj.compile(**variables)
                logger.debug(
                    "Chat prompt '%s' fetched from Langfuse (v%s)",
                    name,
                    prompt_obj.version,
                )
                return compiled
            except Exception as exc:
                logger.warning(
                    "Failed to fetch chat prompt '%s' from Langfuse: %s — trying fallback",
                    name,
                    exc,
                )

        # 2. Local fallback
        if name in self._fallbacks:
            tmpl = self._fallbacks[name]
            if isinstance(tmpl, list):
                return _compile_local_chat(tmpl, **variables)
            # Text fallback → wrap as user message
            return [{"role": "user", "content": _compile_local(tmpl, **variables)}]

        # 3. Inline fallback
        if fallback is not None:
            return _compile_local_chat(fallback, **variables)

        raise ValueError(f"Chat prompt '{name}' not found in Langfuse and no fallback registered.")

    def get_langchain_prompt(
        self,
        name: str,
        *,
        version: Optional[int] = None,
        label: Optional[str] = None,
    ) -> Any:
        """Fetch a prompt and return a LangChain-compatible PromptTemplate.

        Requires both ``langfuse`` and ``langchain-core`` to be installed.

        Args:
            name: Prompt name in Langfuse.
            version: Specific version number.
            label: Prompt label.

        Returns:
            A LangChain ``PromptTemplate`` or ``ChatPromptTemplate``.

        Example::

            from langchain_openai import ChatOpenAI

            lc_prompt = pm.get_langchain_prompt("kibo/rag-answer")
            chain = lc_prompt | ChatOpenAI(model="gpt-4o-mini")
            result = await chain.ainvoke({"question": "...", "context": "..."})
        """
        _check_available()

        client = self._get_client()
        if client is None:
            raise RuntimeError(
                "Langfuse client not available — cannot create LangChain prompt. "
                "Check your LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY env vars."
            )

        prompt_obj = client.get_prompt(
            name,
            **self._build_fetch_kwargs(version, label),
        )
        from langchain_core.prompts import ChatPromptTemplate, PromptTemplate  # lazy: optional dep

        template = prompt_obj.get_langchain_prompt()  # str, or a message list for chat prompts
        if isinstance(template, str):
            return PromptTemplate.from_template(template)
        return ChatPromptTemplate.from_messages(template)

    def get_config(
        self,
        name: str,
        *,
        version: Optional[int] = None,
        label: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Fetch the JSON config attached to a Langfuse prompt.

        Useful for storing LLM parameters (model, temperature, max_tokens)
        alongside the prompt text — editable from the Langfuse UI.

        Args:
            name: Prompt name in Langfuse.
            version: Specific version number.
            label: Prompt label.

        Returns:
            The config dict (empty dict if not available).

        Example::

            config = pm.get_config("kibo/rag-answer")
            # {"model": "gpt-4o-mini", "temperature": 0.2, "max_tokens": 1024}
        """
        client = self._get_client()
        if client is None:
            return {}

        try:
            prompt_obj = client.get_prompt(
                name,
                **self._build_fetch_kwargs(version, label),
            )
            return prompt_obj.config or {}
        except Exception as exc:
            logger.warning("Failed to fetch config for prompt '%s': %s", name, exc)
            return {}

    # -- Async wrappers (event-loop safe) -----------------------------------

    async def async_get(
        self,
        name: str,
        *,
        version: Optional[int] = None,
        label: Optional[str] = None,
        fallback: Optional[str] = None,
        **variables: Any,
    ) -> str:
        """Async version of :meth:`get` — safe for use in async handlers.

        Offloads the synchronous Langfuse SDK call to a thread so the
        event loop is never blocked.
        """
        return await asyncio.to_thread(
            self.get,
            name,
            version=version,
            label=label,
            fallback=fallback,
            **variables,
        )

    async def async_get_chat(
        self,
        name: str,
        *,
        version: Optional[int] = None,
        label: Optional[str] = None,
        fallback: Optional[List[Dict[str, str]]] = None,
        **variables: Any,
    ) -> List[Dict[str, str]]:
        """Async version of :meth:`get_chat` — safe for use in async handlers.

        Offloads the synchronous Langfuse SDK call to a thread so the
        event loop is never blocked.
        """
        return await asyncio.to_thread(
            self.get_chat,
            name,
            version=version,
            label=label,
            fallback=fallback,
            **variables,
        )

    async def async_get_config(
        self,
        name: str,
        *,
        version: Optional[int] = None,
        label: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Async version of :meth:`get_config` — safe for use in async handlers."""
        return await asyncio.to_thread(
            self.get_config,
            name,
            version=version,
            label=label,
        )

    # -- Introspection -------------------------------------------------------

    def list_fallbacks(self) -> Dict[str, str]:
        """Return registered fallback names and their type (text/chat)."""
        return {
            name: "chat" if isinstance(tmpl, list) else "text"
            for name, tmpl in self._fallbacks.items()
        }


# ---------------------------------------------------------------------------
# Convenience: module-level singleton
# ---------------------------------------------------------------------------

_default_manager: Optional[PromptManager] = None


def get_prompt_manager(**kwargs: Any) -> PromptManager:
    """Get or create the default :class:`PromptManager` singleton.

    Passes any kwargs to the constructor on first call.
    Subsequent calls return the same instance (kwargs ignored).

    Example::

        from kibo_fwk.prompts import get_prompt_manager

        pm = get_prompt_manager()
        text = pm.get("kibo/rag-answer", question="...", context="...")
    """
    global _default_manager
    if _default_manager is None:
        _default_manager = PromptManager(**kwargs)
    return _default_manager


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

__all__ = [
    "PromptsConfig",
    "PromptManager",
    "get_prompt_manager",
]
