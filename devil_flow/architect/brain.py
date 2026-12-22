"""The one place a model is called. A brain has complete(system, message, schema) -> (reply dict, usage dict)."""
from __future__ import annotations

import json
import os

DEFAULT_MODELS = ("claude-opus-5-6",)


class BrainError(RuntimeError):
    """No usable answer. The message is one plain sentence a person can act on."""


class ClaudeBrain:
    """Real Claude. Needs ``pip install -e ".[architect]"`` and ANTHROPIC_API_KEY.

    models: tried in order when one is unavailable. Set DEVIL_ARCHITECT_MODELS (comma separated) to change them
    without a code change; run the evals before adding one.
    """

    def __init__(self, models=None, effort: str = "medium", max_tokens: int = 32000, client=None):
        env = [m.strip() for m in os.environ.get("DEVIL_ARCHITECT_MODELS", "").split(",") if m.strip()]
        self.models = list(models or env or DEFAULT_MODELS)
        self.effort = effort
        self.max_tokens = max_tokens
        self._client = client

    def complete(self, system: str, message: str, schema: dict) -> tuple[dict, dict]:
        try:
            import anthropic
        except ImportError as e:
            raise BrainError('The Claude library is not installed. Run: pip install -e ".[architect]"') from e
        client = self._client or anthropic.Anthropic()
        for i, model in enumerate(self.models):
            try:
                return self._ask(client, model, system, message, schema)
            except (anthropic.NotFoundError, anthropic.InternalServerError, anthropic.RateLimitError) as e:
                if i == len(self.models) - 1:
                    raise BrainError(f"Claude could not answer right now ({type(e).__name__}). Try again later.") from e
            except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
                raise BrainError("Claude refused the API key. Check ANTHROPIC_API_KEY.") from e
            except anthropic.APIConnectionError as e:
                raise BrainError("Could not reach Claude. Check the internet connection.") from e
            except anthropic.APIStatusError as e:
                raise BrainError(f"Claude rejected the request: {e.message}") from e
            except (anthropic.AnthropicError, TypeError) as e:  # e.g. no credentials found
                raise BrainError(f"Claude is not set up: {e}") from e
        raise BrainError("No Claude model is configured.")

    def _ask(self, client, model, system, message, schema):
        with client.beta.messages.stream(
            model=model, max_tokens=self.max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": message}],
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        ) as stream:
            res = stream.get_final_message()
        if res.stop_reason != "end_turn":
            raise BrainError(f"Claude stopped before finishing the design ({res.stop_reason}). Try again.")
        text = next((b.text for b in reversed(res.content) if b.type == "text"), "")
        try:
            reply = json.loads(text)
        except ValueError as e:
            raise BrainError("Claude's answer was not in the agreed format. Try again.") from e
        return reply, {"model": res.model, "input_tokens": res.usage.input_tokens
                       + (res.usage.cache_read_input_tokens or 0) + (res.usage.cache_creation_input_tokens or 0),
                       "output_tokens": res.usage.output_tokens}


class PracticeBrain:
    """Replays replies written by hand, for tests and demos without a key. It does not think: it proves the code
    around the model, not the model's drafting."""

    def __init__(self, replies: list[dict]):
        self.replies = list(replies)
        self.messages: list[str] = []

    def complete(self, system, message, schema):
        self.messages.append(message)
        if not self.replies:
            raise BrainError("The practice stand-in has no more prepared replies for this job.")
        return self.replies.pop(0), {"model": "practice", "input_tokens": 0, "output_tokens": 0}
