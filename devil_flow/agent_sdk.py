"""Runs an agent's loop with the Claude Agent SDK (see agent_run.py for everything around the loop).

    pip install -e ".[agent]"      the SDK brings its own program with it, about 310 MB

The SDK is Claude Code as a library: it starts a second program that talks to the model and asks us to run the tools.
By itself that program could run commands, read files, load settings from the disk and see all our keys. Here it can't:

* none of its own tools is there, only the looks we hand in, and anything else is refused
* it gets the Claude key and what it needs to run; every other environment variable is blank (`child_env`)
* it works in an empty folder of its own, reads no settings, and the folder with its notes is deleted afterwards
* it stops at a number of turns and an estimated cost

It needs an API key: Anthropic doesn't allow a product to run on a Claude subscription. NOT RUN AGAINST REAL CLAUDE YET.
"""
from __future__ import annotations

import os
import tempfile

from .agent_run import Limits, Look, Run
from .errors import DataError, PermanentError, TransientError

# What the SDK's program may see of our environment. Everything else could be a key, so it is blanked.
KEEP = {"PATH", "LANG", "LC_ALL", "TZ", "TMPDIR", "TEMP", "TMP", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT",
        "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
        "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL"}
PROGRAM = None  # another file to start instead of the SDK's own; the tests use it to see what the program is given


def child_env(folder: str) -> dict[str, str]:
    """The SDK adds these on top of our environment, so what the program must not see has to be blanked by name."""
    return {**{k: "" for k in os.environ if k.upper() not in KEEP},
            "HOME": folder, "USERPROFILE": folder, "CLAUDE_CONFIG_DIR": os.path.join(folder, "sdk"),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_MAX_RETRIES": "3"}


async def talk(system: str, question: str, looks: list[Look], schema: dict, run: Run, model: str, limits: Limits) -> None:
    try:
        import claude_agent_sdk as sdk
    except ImportError as e:
        raise PermanentError('the Agent SDK is not installed. Run: pip install -e ".[agent]"') from e
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise PermanentError("ANTHROPIC_API_KEY is not set")
    with tempfile.TemporaryDirectory(prefix="devil-agent-", ignore_cleanup_errors=True) as folder:
        options = sdk.ClaudeAgentOptions(
            model=model, system_prompt=system, output_format={"type": "json_schema", "schema": schema},
            tools=[], allowed_tools=[f"mcp__looks__{k.name}" for k in looks], permission_mode="dontAsk",
            mcp_servers={"looks": sdk.create_sdk_mcp_server("looks", tools=[_tool(sdk, k, run) for k in looks])},
            strict_mcp_config=True, setting_sources=[], cwd=folder, env=child_env(folder), cli_path=PROGRAM,
            max_turns=limits.turns, max_budget_usd=limits.usd)
        end, run.asked = None, True
        try:
            async for message in sdk.query(prompt=question, options=options):
                if isinstance(message, sdk.ResultMessage):
                    end = message
        except Exception as e:  # noqa: BLE001  after a failed end the SDK raises as well; the end itself says more
            if end is None:
                raise TransientError(f"the Agent SDK's program failed ({type(e).__name__})") from e
    if end is None:
        raise TransientError("the Agent SDK's program ended without an answer")
    run.turns, run.cost_usd = end.num_turns, end.total_cost_usd
    if end.subtype == "error_max_turns":
        raise DataError(f"no answer after {limits.turns} turns")
    if end.subtype == "error_max_budget_usd":
        raise DataError(f"no answer for {limits.usd:g} dollars")
    if end.is_error or end.subtype != "success":
        status = end.api_error_status
        refused = status is not None and 400 <= status < 500 and status != 429
        raise (PermanentError if refused else TransientError)(f"Claude could not answer ({status or 'no connection, or a broken reply'})")
    run.answer = end.structured_output


def _tool(sdk, look: Look, run: Run):
    async def handler(args: dict) -> dict:
        text, worked = run.show(look, args)
        return {"content": [{"type": "text", "text": text}], "is_error": not worked}

    return sdk.tool(look.name, look.description, look.schema, annotations=sdk.ToolAnnotations(readOnlyHint=True))(handler)
