import os

"""Example: Prompt Management with Langfuse.

Demonstrates how to use ``kibo_fwk.prompts.PromptManager`` to fetch,
version, and compile prompts from Langfuse — with local fallbacks.

Install:
    uv add "kibo_fwk[langfuse]"

Environment:
    LANGFUSE_PUBLIC_KEY=pk-lf-...
    LANGFUSE_SECRET_KEY=sk-lf-...
    LANGFUSE_HOST=https://langfuse.example.com

Run:
    LANGFUSE_PUBLIC_KEY=pk-lf-... \\
    LANGFUSE_SECRET_KEY=sk-lf-... \\
    LANGFUSE_HOST=https://langfuse.example.com \\
    python examples/prompts_example.py

──────────────────────────────────────────────────────────────────────
PROMPTS TO CREATE IN LANGFUSE (Prompts → New prompt)
──────────────────────────────────────────────────────────────────────

1) Name: ``kibo/rag-answer``  (Type: Text)

   Prompt:
     Answer the question based ONLY on the provided context.
     If the context doesn't contain the answer, say "I don't know."

     Context:
     {{context}}

     Question: {{question}}

     Answer:

   Config (JSON):
     {"model": "gpt-4o-mini", "temperature": 0.2, "max_tokens": 1024}

   ✅ Set label: "production"


2) Name: ``kibo/system``  (Type: Chat)

   Messages:
     [system]  You are {{agent_name}}, an AI assistant specialized in
               {{agent_role}}. Always respond in {{language}}.
               Be concise and helpful.

     [user]    {{user_message}}

   Config (JSON):
     {"model": "gpt-4o-mini", "temperature": 0.7}

   ✅ Set label: "production"


3) Name: ``kibo/summarize``  (Type: Text)

   Prompt:
     Summarize the following text in {{style}} style.
     Keep it under {{max_words}} words.

     Text:
     {{text}}

     Summary:

   Config (JSON):
     {"model": "gpt-4o-mini", "temperature": 0.3, "max_tokens": 512}

   ✅ Set label: "production"

──────────────────────────────────────────────────────────────────────
"""

from kibo_fwk.prompts import PromptManager, PromptsConfig


def setup_prompt_manager() -> PromptManager:
    """Create a PromptManager with local fallbacks.

    The fallbacks are used when Langfuse is unavailable.
    When Langfuse IS available, the remote prompts take priority.
    """
    pm = PromptManager(
        config=PromptsConfig(
            # These can also be set via env vars:
            # host="https://langfuse.example.com",
            cache_ttl=300,  # Cache prompts for 5 minutes
            default_label="production",  # Always fetch the "production" version
        )
    )

    # -- Register local fallbacks (used when Langfuse is down) -----------

    pm.register_fallback(
        "kibo/rag-answer",
        "Answer the question based ONLY on the provided context.\n"
        "If the context doesn't contain the answer, say \"I don't know.\"\n\n"
        "Context:\n{{context}}\n\n"
        "Question: {{question}}\n\n"
        "Answer:",
    )

    pm.register_fallback(
        "kibo/system",
        [
            {
                "role": "system",
                "content": (
                    "You are {{agent_name}}, an AI assistant specialized in "
                    "{{agent_role}}. Always respond in {{language}}. "
                    "Be concise and helpful."
                ),
            },
            {
                "role": "user",
                "content": "{{user_message}}",
            },
        ],
    )

    pm.register_fallback(
        "kibo/summarize",
        "Summarize the following text in {{style}} style.\n"
        "Keep it under {{max_words}} words.\n\n"
        "Text:\n{{text}}\n\n"
        "Summary:",
    )

    return pm


# ── 1. Text prompt: RAG Answer ──────────────────────────────────────


def example_rag_answer(pm: PromptManager):
    """Fetch and compile a RAG answer prompt."""
    print("── 1. Text prompt: kibo/rag-answer ──\n")

    context = (
        "Python is a high-level, general-purpose programming language. "
        "It was created by Guido van Rossum and first released in 1991. "
        "Python emphasizes code readability with significant whitespace."
    )

    compiled = pm.get(
        "kibo/rag-answer",
        question="Who created Python and when?",
        context=context,
    )

    print(f"Compiled prompt:\n{compiled}\n")

    # Also fetch the config (model params) from Langfuse
    config = pm.get_config("kibo/rag-answer")
    print(f"Prompt config: {config}\n")


# ── 2. Chat prompt: System message ──────────────────────────────────


def example_system_prompt(pm: PromptManager):
    """Fetch and compile a chat prompt (system + user)."""
    print("── 2. Chat prompt: kibo/system ──\n")

    messages = pm.get_chat(
        "kibo/system",
        agent_name="Kibo",
        agent_role="market research",
        language="Spanish",
        user_message="¿Qué medicamentos se usan para la hipertensión?",
    )

    for msg in messages:
        print(f"  [{msg['role']}] {msg['content']}")
    print()


# ── 3. Text prompt with version ─────────────────────────────────────


def example_versioned(pm: PromptManager):
    """Fetch a specific version of a prompt."""
    print("── 3. Versioned prompt ──\n")

    # Fetch production label (default)
    prod = pm.get(
        "kibo/summarize",
        text="This is a sample text to summarize.",
        style="professional",
        max_words="50",
    )
    print(f"Production version:\n{prod}\n")

    # You can also fetch a specific version number:
    # v1 = pm.get("kibo/summarize", version=1, text="...", style="...", max_words="50")


# ── 4. Inline fallback ──────────────────────────────────────────────


def example_inline_fallback(pm: PromptManager):
    """Use an inline fallback for a prompt that doesn't exist."""
    print("── 4. Inline fallback ──\n")

    result = pm.get(
        "kibo/nonexistent-prompt",
        fallback="Translate the following to {{target_language}}: {{text}}",
        target_language="French",
        text="Hello, how are you?",
    )

    print(f"Compiled (from inline fallback):\n{result}\n")


# ── 5. Use with LangChain ──────────────────────────────────────────


def example_langchain(pm: PromptManager):
    """Fetch a prompt as a LangChain PromptTemplate."""
    print("── 5. LangChain integration ──\n")

    try:
        lc_prompt = pm.get_langchain_prompt("kibo/rag-answer")
        print(f"LangChain prompt type: {type(lc_prompt).__name__}")
        print(f"Input variables: {lc_prompt.input_variables}\n")

        # You can now use it in a chain:
        # from langchain_openai import ChatOpenAI
        # chain = lc_prompt | ChatOpenAI(model="gpt-4o-mini")
        # result = await chain.ainvoke({"question": "...", "context": "..."})

    except Exception as exc:
        print(f"  (Skipped — {exc})\n")


# ── 6. Integration with KiboFwkRestApp ────────────────────────────


def example_with_server():
    """Show how to use PromptManager inside a kibo_fwk handler.

    Start:
        LANGFUSE_PUBLIC_KEY=pk-lf-... \\
        LANGFUSE_SECRET_KEY=sk-lf-... \\
        LANGFUSE_HOST=https://langfuse.example.com \\
        OPENAI_API_KEY=sk-... \\
        python examples/prompts_example.py --server
    """
    from kibo_fwk import KiboFwkRestApp, RequestContext

    app = KiboFwkRestApp()
    pm = setup_prompt_manager()

    @app.entrypoint
    async def invoke(payload: dict, context: RequestContext):
        question = payload.get("prompt", payload.get("question", ""))
        retrieval_context = payload.get("context", "No context provided.")

        # Fetch prompt from Langfuse (or fallback)
        compiled_prompt = pm.get(
            "kibo/rag-answer",
            question=question,
            context=retrieval_context,
        )

        # Fetch model config from Langfuse
        config = pm.get_config("kibo/rag-answer")
        model = config.get("model", "gpt-4o-mini")
        temperature = config.get("temperature", 0.2)

        # In a real app, call your LLM here:
        # from langchain_openai import ChatOpenAI
        # llm = ChatOpenAI(model=model, temperature=temperature)
        # result = await llm.ainvoke(compiled_prompt)
        # return {"response": result.content, "model_config": config}

        return {
            "compiled_prompt": compiled_prompt,
            "model_config": config,
            "chosen_model": model,
            "chosen_temperature": temperature,
            "note": "Replace with actual LLM call",
        }

    print("Starting server with Langfuse prompt management on http://localhost:8080 ...")
    print(
        "\nTest:\n"
        "  curl -X POST http://localhost:8080/invoke \\\n"
        '       -H "Content-Type: application/json" \\\n'
        '       -d \'{"input": {"question": "Who created Python?", '
        '"context": "Python was created by Guido van Rossum."}}\'\n'
    )
    app.run(
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8080")),
    )


# ── Main ─────────────────────────────────────────────────────────────


def main():
    print("=" * 60)
    print("  kibo_fwk — Langfuse Prompt Management Examples")
    print("=" * 60)
    print()

    pm = setup_prompt_manager()

    print(f"Registered fallbacks: {pm.list_fallbacks()}\n")

    example_rag_answer(pm)
    example_system_prompt(pm)
    example_versioned(pm)
    example_inline_fallback(pm)
    example_langchain(pm)

    print("=" * 60)
    print("  All examples completed!")
    print()
    print("  To run with a REST server:")
    print("    python examples/prompts_example.py --server")
    print("=" * 60)


if __name__ == "__main__":
    import sys

    if "--server" in sys.argv:
        example_with_server()
    else:
        main()
