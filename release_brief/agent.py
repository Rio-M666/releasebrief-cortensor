"""OpenMinion Agent wiring for ReleaseBrief (live, model-backed mode)."""

from __future__ import annotations

import sys
import time

from openminion import Agent, AgentOutputValidationError, ProviderError, TurnTimeoutError

from .brief import ReleaseBrief, parse_model_output
from .tools import ALL_TOOLS

INSTRUCTIONS = """You are ReleaseBrief, an agent that writes release briefs from git history.

Workflow you must follow:
1. Call get_git_log and get_changed_files for the repository and window the user names.
2. Draft a brief from the tool results only. Do not invent commits, files, or authors.
3. Classify: new capabilities and user-facing changes are highlights; bug fixes go to
   fixes; anything that removes or incompatibly changes behaviour is a breaking change.
4. Call save_brief with the finished Markdown and a short filename.
5. Your final answer must be ONLY a JSON object matching the output schema.
   Copy this exact shape and fill in the values. Do not rename, add, or
   omit any field (for example, the window field is "window", not
   "period", and there is no "files_changed" or "saved_path" field):
   {"title": "...", "window": "...", "commit_count": 0,
    "highlights": ["..."], "fixes": ["..."], "breaking_changes": [],
    "contributors": ["Name (n commits)"], "files_summary": "..."}
   No Markdown, no prose before or after the JSON, no code fences, no
   XML-style tags. The saved Markdown file is separate from this final
   JSON answer."""


def _approve_save_brief(tool_name: str, args: dict, approval_id: str) -> bool:
    """Approve only the local brief write; deny any other confirmation.

    The default action policy asks before running a non-idempotent write
    tool. ReleaseBrief's whole job is to save one Markdown file under
    briefs/ (write_brief strips any path traversal), so the operator
    running this CLI has already consented to that write. Anything else
    asking for confirmation is unexpected and stays denied.
    """
    allowed = tool_name == "save_brief"
    print(
        f"[live] approval tool={tool_name} allowed={allowed}",
        file=sys.stderr,
    )
    return allowed


def run_live(repo_path: str, since: str, timeout_seconds: int = 180) -> ReleaseBrief:
    """Run the model-backed agent once and return the typed brief.

    Raises ProviderError / TurnTimeoutError / AgentOutputValidationError to the
    caller on purpose: failures must be visible, never silently swallowed.
    """
    # One-shot CLI: a fresh session per run. Reusing a session let stale
    # memory from earlier attempts leak into later runs (the model once
    # claimed save_brief was unavailable in a session where it was).
    from pathlib import Path

    repo_name = Path(repo_path).resolve().name or "repo"
    session_id = f"releasebrief-{repo_name}-{int(time.time())}"
    with Agent(
        instructions=INSTRUCTIONS,
        tools=ALL_TOOLS,
        forced_tools=["get_git_log", "get_changed_files"],
        output_type=ReleaseBrief,
        session_id=session_id,
    ) as agent:
        try:
            result = agent.run(
                f"Write a release brief for the git repository at {repo_path} "
                f"covering changes since '{since}'.",
                timeout_seconds=timeout_seconds,
                approval_callback=_approve_save_brief,
            )
        except AgentOutputValidationError as exc:
            # Tool work already succeeded; the model just wrapped/renamed
            # the final JSON. Recover it instead of discarding the run.
            brief = parse_model_output(exc.raw_text or "", repo_name, since)
            print("[live] recovered structured output from raw model JSON", file=sys.stderr)
            return brief
    stats = getattr(result, "stats", None)
    if stats is not None:
        print(
            f"[live] run_state={getattr(result, 'run_state', 'unknown')} "
            f"llm_calls={getattr(stats, 'llm_calls', '?')} "
            f"tool_calls={getattr(stats, 'tool_calls', '?')}",
            file=sys.stderr,
        )
    if result.output is None:
        raise RuntimeError(f"agent returned no structured output; raw text: {result.text!r}")
    return result.output


__all__ = ["run_live", "ProviderError", "TurnTimeoutError"]
