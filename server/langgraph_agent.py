"""LangGraph agent used as the bot's "brain".

Builds a small LangGraph agent (langchain.agents.create_agent) that stands in
for a plain LLM call. The underlying chat model is chosen with LLM_PROVIDER:
"google" (Google AI Studio / Gemini, default) or "anthropic" (Claude) — both
stay wired so you can compare them, nothing is removed when you switch.
"""

import os

from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel


def build_chat_model() -> BaseChatModel:
    provider = (os.getenv("LLM_PROVIDER") or "google").strip().lower()

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=os.getenv("ANTHROPIC_MODEL") or "claude-sonnet-4-5-20250929",
            api_key=os.getenv("ANTHROPIC_API_KEY"),
        )

    if provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=os.getenv("GOOGLE_MODEL") or "gemini-2.5-flash",
            api_key=os.getenv("GOOGLE_API_KEY"),
        )

    raise ValueError(f"LLM_PROVIDER inconnu : {provider!r} (attendu 'google' ou 'anthropic')")


def build_agent(system_prompt: str):
    """Compile the LangGraph agent. No tools yet — same behavior as the plain LLM it replaces."""
    return create_agent(build_chat_model(), tools=[], system_prompt=system_prompt)
