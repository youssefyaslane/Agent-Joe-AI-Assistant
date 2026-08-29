"""Pipecat LLM service that runs a LangGraph agent instead of a single provider call.

Standard Pipecat extension point: subclass ``LLMService`` and react to
``LLMContextFrame`` (see AnthropicLLMService for the same pattern). Messages
come from ``LLMContext.get_messages()`` — Pipecat's universal, OpenAI-shaped
format — which LangChain/LangGraph already know how to consume directly.
"""

import asyncio

from langchain_core.messages import AIMessageChunk
from pipecat.frames.frames import (
    Frame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
)
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.llm_service import LLMService
from pipecat.services.settings import LLMSettings

from langgraph_agent import build_agent


class LangGraphLLMService(LLMService):
    """Runs each LLM turn through a compiled LangGraph agent, streamed token by token."""

    def __init__(self, *, system_instruction: str, **kwargs):
        super().__init__(settings=LLMSettings(system_instruction=system_instruction), **kwargs)
        self._agent = build_agent(system_instruction)

    def can_generate_metrics(self) -> bool:
        return True

    @staticmethod
    def _prepare_messages(messages: list) -> list:
        """Make the context safe for a direct LangChain call.

        The graph's own system_prompt already carries the durable identity, so a
        context made up only of "developer" messages (e.g. the on-connect
        greeting kick) has zero actual conversational turns. Gemini rejects that
        ("contents are required") where Anthropic tolerates it. Pipecat's own
        adapters translate the "developer" role per-provider for this same
        reason (see AGENTS.md); since this service talks to LangChain directly
        instead of through an adapter, do the equivalent translation here.
        """
        has_turn = any(m.get("role") in ("user", "assistant") for m in messages if isinstance(m, dict))
        if has_turn:
            return messages
        return [{**m, "role": "user"} if isinstance(m, dict) and m.get("role") == "developer" else m for m in messages]

    async def _process_context(self, context: LLMContext):
        got_first_token = False
        try:
            await self.push_frame(LLMFullResponseStartFrame())
            await self.start_processing_metrics()
            await self.start_ttfb_metrics()

            messages = self._prepare_messages(context.get_messages())
            async for chunk, _metadata in self._agent.astream(
                {"messages": messages}, stream_mode="messages"
            ):
                if not isinstance(chunk, AIMessageChunk) or chunk.tool_call_chunks:
                    continue
                text = chunk.content if isinstance(chunk.content, str) else ""
                if not text:
                    continue
                if not got_first_token:
                    await self.stop_ttfb_metrics()
                    got_first_token = True
                await self._push_llm_text(text)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            await self.push_error(error_msg=f"Erreur agent LangGraph : {e}", exception=e)
        finally:
            if not got_first_token:
                await self.stop_ttfb_metrics()
            await self.stop_processing_metrics()
            await self.push_frame(LLMFullResponseEndFrame())

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, LLMContextFrame):
            await self._process_context(frame.context)
        else:
            await self.push_frame(frame, direction)
