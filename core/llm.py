"""
NOVA LLM Layer — Unified interface for Groq and OpenRouter APIs.
Supports streaming responses, tool/function calling, and automatic failover.
"""

import json
import logging
from typing import Generator, Optional
from dataclasses import dataclass, field

import httpx

from core.config import Config

logger = logging.getLogger("nova.llm")


@dataclass
class LLMMessage:
    """A single message in the conversation."""
    role: str  # "system", "user", "assistant", "tool"
    content: Optional[str] = None
    tool_calls: Optional[list] = None
    tool_call_id: Optional[str] = None
    name: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to API-compatible dict."""
        d = {"role": self.role}
        if self.content is not None:
            d["content"] = self.content
        if self.tool_calls is not None:
            d["tool_calls"] = self.tool_calls
        if self.tool_call_id is not None:
            d["tool_call_id"] = self.tool_call_id
        if self.name is not None:
            d["name"] = self.name
        return d


@dataclass
class LLMResponse:
    """Response from the LLM."""
    content: str = ""
    tool_calls: Optional[list] = None
    finish_reason: str = "stop"
    model: str = ""
    provider: str = ""
    error: Optional[str] = None

    @property
    def has_tool_calls(self) -> bool:
        return self.tool_calls is not None and len(self.tool_calls) > 0


class NovaLLM:
    """
    Unified LLM interface supporting Groq (primary) and OpenRouter (fallback).
    Handles streaming, tool calling, and automatic failover.
    """

    def __init__(self):
        self._client = httpx.Client(timeout=60.0)
        self._async_client = httpx.AsyncClient(timeout=60.0)
        self._conversation_history: list[LLMMessage] = []

    def _get_headers(self, provider: str) -> dict:
        """Get API headers for the specified provider."""
        if provider == "groq":
            return {
                "Authorization": f"Bearer {Config.GROQ_API_KEY}",
                "Content-Type": "application/json",
            }
        else:  # openrouter
            return {
                "Authorization": f"Bearer {Config.OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://nova-ai.local",
                "X-Title": "NOVA AI Assistant",
            }

    def _get_endpoint(self, provider: str) -> str:
        """Get the chat completions endpoint."""
        if provider == "groq":
            return f"{Config.GROQ_BASE_URL}/chat/completions"
        else:
            return f"{Config.OPENROUTER_BASE_URL}/chat/completions"

    def _get_model(self, provider: str) -> str:
        """Get the model name for the provider."""
        if provider == "groq":
            return Config.GROQ_MODEL
        else:
            return Config.OPENROUTER_MODEL

    def _build_messages(self, user_message: str, context_messages: list[dict] = None,
                        memory_context: str = "") -> list[dict]:
        """Build the full message list including system prompt and context."""
        messages = [{"role": "system", "content": Config.get_system_prompt(memory_context=memory_context)}]

        # Add context from memory
        if context_messages:
            messages.extend(context_messages)

        # Add current conversation history
        for msg in self._conversation_history:
            messages.append(msg.to_dict())

        # Add the new user message
        messages.append({"role": "user", "content": user_message})
        return messages

    def chat(
        self,
        user_message: str,
        tools: list[dict] = None,
        context_messages: list[dict] = None,
        tool_choice: str = "auto",
        memory_context: str = "",
    ) -> LLMResponse:
        """
        Send a chat message and get a complete response.
        Tries Groq first, falls back to OpenRouter on failure.
        """
        messages = self._build_messages(user_message, context_messages, memory_context=memory_context)

        # Try Groq first
        if Config.has_groq():
            response = self._call_api("groq", messages, tools, tool_choice)
            if response.error is None:
                self._update_history(user_message, response)
                return response
            logger.warning(f"Groq failed: {response.error}, trying OpenRouter...")

        # Fallback to OpenRouter
        if Config.has_openrouter():
            response = self._call_api("openrouter", messages, tools, tool_choice)
            if response.error is None:
                self._update_history(user_message, response)
                return response
            logger.error(f"OpenRouter also failed: {response.error}")

        # Both failed
        return LLMResponse(
            error="No LLM provider available. Please configure your API keys in .env file.",
            content="⚠️ I'm unable to connect to any AI service. Please check your API keys in the .env file."
        )

    def chat_stream(
        self,
        user_message: str,
        tools: list[dict] = None,
        context_messages: list[dict] = None,
        tool_choice: str = "auto",
        memory_context: str = "",
    ) -> Generator[str, None, LLMResponse]:
        """
        Stream a chat response token by token.
        Yields content chunks, returns final LLMResponse.
        """
        messages = self._build_messages(user_message, context_messages, memory_context=memory_context)

        # Try Groq first
        if Config.has_groq():
            result = yield from self._stream_api("groq", messages, tools, tool_choice)
            if result.error is None:
                self._update_history(user_message, result)
                return result
            logger.warning(f"Groq streaming failed: {result.error}, trying OpenRouter...")

        # Fallback to OpenRouter
        if Config.has_openrouter():
            result = yield from self._stream_api("openrouter", messages, tools, tool_choice)
            if result.error is None:
                self._update_history(user_message, result)
                return result
            logger.error(f"OpenRouter streaming also failed: {result.error}")

        # Both failed
        error_response = LLMResponse(
            error="No LLM provider available.",
            content="⚠️ I'm unable to connect to any AI service. Please check your API keys in the .env file."
        )
        yield error_response.content
        return error_response

    def _safe_error_text(self, response: httpx.Response) -> str:
        """Read streamed error bodies before accessing text."""
        try:
            response.read()
        except Exception:
            pass
        try:
            return response.text
        except Exception:
            return "<response body unavailable>"

    def _call_api(
        self,
        provider: str,
        messages: list[dict],
        tools: list[dict] = None,
        tool_choice: str = "auto",
    ) -> LLMResponse:
        """Make a non-streaming API call."""
        payload = {
            "model": self._get_model(provider),
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 4096,
        }

        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice

        logger.debug(f"LLM API Payload ({provider}): {json.dumps(payload, indent=2)}")

        try:
            resp = self._client.post(
                self._get_endpoint(provider),
                headers=self._get_headers(provider),
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()

            choice = data["choices"][0]
            message = choice["message"]

            logger.debug(f"LLM API Response ({provider}): {json.dumps(data, indent=2)}")

            return LLMResponse(
                content=message.get("content", "") or "",
                tool_calls=message.get("tool_calls"),
                finish_reason=choice.get("finish_reason", "stop"),
                model=data.get("model", self._get_model(provider)),
                provider=provider,
            )

        except httpx.HTTPStatusError as e:
            return LLMResponse(
                error=f"HTTP {e.response.status_code}: {self._safe_error_text(e.response)}"
            )
        except httpx.RequestError as e:
            return LLMResponse(error=f"Request failed: {str(e)}")
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            return LLMResponse(error=f"Response parse error: {str(e)}")

    def _stream_api(
        self,
        provider: str,
        messages: list[dict],
        tools: list[dict] = None,
        tool_choice: str = "auto",
    ) -> Generator[str, None, LLMResponse]:
        """Make a streaming API call, yielding content chunks."""
        payload = {
            "model": self._get_model(provider),
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 4096,
            "stream": True,
        }

        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = tool_choice

        logger.debug(f"LLM Stream Payload ({provider}): {json.dumps(payload, indent=2)}")

        full_content = ""
        tool_calls_accumulated = []
        finish_reason = "stop"

        try:
            with self._client.stream(
                "POST",
                self._get_endpoint(provider),
                headers=self._get_headers(provider),
                json=payload,
            ) as resp:
                resp.raise_for_status()

                for line in resp.iter_lines():
                    if not line or not line.startswith("data: "):
                        continue

                    data_str = line[6:]  # Remove "data: " prefix
                    if data_str.strip() == "[DONE]":
                        break

                    try:
                        data = json.loads(data_str)
                        choice = data["choices"][0]
                        delta = choice.get("delta", {})
                        finish_reason = choice.get("finish_reason") or finish_reason

                        # Handle content chunks
                        content_chunk = delta.get("content", "")
                        if content_chunk:
                            full_content += content_chunk
                            yield content_chunk

                        # Handle tool call chunks
                        if "tool_calls" in delta:
                            for tc in delta["tool_calls"]:
                                idx = tc.get("index", 0)
                                while len(tool_calls_accumulated) <= idx:
                                    tool_calls_accumulated.append({
                                        "id": "",
                                        "type": "function",
                                        "function": {"name": "", "arguments": ""}
                                    })
                                if "id" in tc:
                                    tool_calls_accumulated[idx]["id"] = tc["id"]
                                if "function" in tc:
                                    if "name" in tc["function"]:
                                        tool_calls_accumulated[idx]["function"]["name"] = tc["function"]["name"]
                                    if "arguments" in tc["function"]:
                                        tool_calls_accumulated[idx]["function"]["arguments"] += tc["function"]["arguments"]

                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue

            return LLMResponse(
                content=full_content,
                tool_calls=tool_calls_accumulated if tool_calls_accumulated else None,
                finish_reason=finish_reason,
                model=self._get_model(provider),
                provider=provider,
            )

        except httpx.HTTPStatusError as e:
            error_msg = (
                f"HTTP {e.response.status_code}: "
                f"{self._safe_error_text(e.response)}"
            )
            return LLMResponse(error=error_msg)
        except httpx.RequestError as e:
            return LLMResponse(error=f"Request failed: {str(e)}")

    def _update_history(self, user_message: str, response: LLMResponse):
        """Update internal conversation history."""
        self._conversation_history.append(LLMMessage(role="user", content=user_message))

        assistant_msg = LLMMessage(
            role="assistant",
            content=response.content,
            tool_calls=response.tool_calls,
        )
        self._conversation_history.append(assistant_msg)

        # Keep history manageable (last N exchanges)
        max_messages = Config.MAX_CONTEXT_MESSAGES * 2  # pairs
        if len(self._conversation_history) > max_messages:
            self._conversation_history = self._conversation_history[-max_messages:]

    def add_tool_result(self, tool_call_id: str, result: str):
        """Add a tool execution result to the conversation."""
        self._conversation_history.append(
            LLMMessage(role="tool", content=result, tool_call_id=tool_call_id)
        )

    def clear_history(self):
        """Clear conversation history."""
        self._conversation_history.clear()

    def get_embedding(self, text: str) -> Optional[list[float]]:
        """Get an embedding vector using OpenRouter (Nomic Embed Text)."""
        # OpenRouter's standard API doesn't support embeddings. 
        # Returning None forces keyword fallback which works perfectly.
        return None

    def close(self):
        """Close HTTP clients."""
        self._client.close()
