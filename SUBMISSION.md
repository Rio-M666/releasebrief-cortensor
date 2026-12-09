# Hackathon #5 Submission Notes — ReleaseBrief

Project: ReleaseBrief (this repository)
SDK: OpenMinion 0.1.22 (`openminion==0.1.22`, PyPI), Python 3.12
Status: implemented and verified locally (unit tests + SDK smoke test +
offline end-to-end demo). Public repo published 2026-11-21:
https://github.com/Rio-M666/releasebrief-cortensor
Live model run on 2026-12-09 with Gemini (`gemini-4-hydrogen` via
OpenMinion's Gemini preset, free-tier project key): the model called
`get_git_log`, `get_changed_files` and `save_brief`, and wrote
`briefs/release-brief-30d.md` from real tool results. The final typed
output did not yet validate (model returned prose, then JSON with renamed
fields), and follow-up runs hit the free-tier rate limit (HTTP 429)
before a clean validating run could be captured — see "Live run status".
Demo video, submission PR and DoraHacks listing not yet submitted — see
"Remaining steps" below.

## Building Blocks Tested

| Building block | How ReleaseBrief uses it | Worked? |
| --- | --- | --- |
| Agent execution | `Agent(...).run(msg, timeout_seconds=...)` inside a context manager | ✅ Clean startup/shutdown; `run_state=completed` |
| Decorated tools | `@tool(min_scope="READ_ONLY", idempotent=True)` read tools; write tool with `idempotent=False` | ✅ Schema derived from annotations/docstrings as documented |
| Permissions / scopes | Read tools declared READ_ONLY; `save_brief` deliberately left non-read-only as the write path | ⚠️ Partially — see Finding 2 |
| Sessions | Stable per-repo `session_id` (`releasebrief-<repo>`); smoke run used `releasebrief-smoke` | ✅ Session id echoed back on the result |
| Typed output | `output_type=ReleaseBrief` (Pydantic) in live mode; same schema built deterministically offline | ✅ Schema validates; live validation path wired to `AgentOutputValidationError` |
| Diagnostics | `result.stats` / `result.metadata`, `ProviderError`, `TurnTimeoutError` surfaced in CLI | ✅ Stats are rich (llm_calls, tool_calls, duration, termination reason) |
| Providers | Echo provider for credential-free wiring checks; real provider via `openminion setup` for the demo | ⚠️ Echo works but cannot exercise tools — see Finding 1 |
| Config | `openminion config init --provider echo --force` in an isolated HOME | ✅ Fully offline, reproducible |

## Findings (product feedback)

### Finding 1 — `forced_tools` does not execute the tool under the echo provider

- **Steps to reproduce:** configure the echo provider
  (`openminion config init --provider echo --force`), then run an `Agent`
  with a decorated READ_ONLY tool and `forced_tools=["<tool>"]`
  (our `tests/smoke_agent.py` does exactly this).
- **Expected:** the docs say `forced_tools` "makes the first demo exercise
  the tool" and only caution that echo "cannot prove *model-selected* tool
  use" — a forced tool is not model-selected, so we expected it to fire.
- **Actual:** the run completes (`run_state=completed`,
  `tool_loop_termination_reason=model_final`) with
  `stats.tool_calls == 0`; `result.text` is the prompt echoed back. There is
  no signal in the result that the forced tool was skipped — we only caught
  it by reading `stats`.
- **Suggestion:** either execute forced tools before the first model turn
  regardless of provider, or surface a visible warning (e.g. in
  `result.metadata`) when a forced tool never ran, so a builder's first
  "working demo" cannot silently be a no-op.

### Finding 2 — No documented scope value for write tools

- The quickstart and examples only ever show `min_scope="READ_ONLY"`. For a
  tool that writes files there is no documented enum value to declare
  (e.g. `WORKSPACE_WRITE`), so we omitted `min_scope` on `save_brief` and
  relied on `idempotent=False` — but it is unclear what scope the runtime
  assigns by default, which makes the permission story hard to reason about
  and hard to demonstrate to judges.
- **Suggestion:** publish the full `min_scope` value list in the Tool System
  docs, with one worked example of a write tool.

### What worked well

- The quickstart path is genuinely reproducible: pinned install, config
  init, and an agent run all worked first try on a clean venv (Python 3.12).
- `AgentRunResult.stats` / `.metadata` are excellent for diagnostics — the
  tool-call counters are exactly how Finding 1 was proven.
- Run-scoped tool registration/cleanup matches the docs; nothing leaked
  into the global tool list after the `with` block.

## What We Learned

- Treat the echo provider as a wiring check only; budget a real
  tool-capable model for the first end-to-end verification, and assert on
  `stats.tool_calls > 0` in smoke tests instead of trusting `result.text`.
- Keeping tool *logic* in pure functions (separate from the `@tool`
  wrappers) made the whole workflow testable offline and gave us a
  deterministic fallback demo — a pattern worth recommending to other
  SDK builders.
- Typed output (`output_type=`) is the right contract between an agent and
  an application; sharing one Pydantic schema between live and offline
  modes kept both honest.

## Live run status (clean run captured 2026-12-10)

Clean end-to-end live run captured 2026-12-10 (exit 0): model called the
git tools, `save_brief` was approved and wrote the brief, and the final
JSON was recovered into the typed `ReleaseBrief` schema. The model wraps
its JSON with an `openminion:` prefix and near-miss field names despite
pinned instructions, so `parse_model_output` now extracts and coerces it
(tests 6/6). Earlier history:

- With a free-tier project key, `python main.py --repo . --since "30 days
  ago"` ran the full tool loop: the model read the git log and changed
  files (4 commits, 5 files, 238 insertions / 3 deletions — matching the
  repo) and called `save_brief`, writing `briefs/release-brief-30d.md`.
  This proves model-selected tool use end to end, unlike the echo
  provider (Finding 1).
- Two findings from that run, both fixed in `release_brief/agent.py`:
  (a) the default action policy asks for confirmation before the
  non-idempotent `save_brief` write, so a headless run stalls on a
  policy prompt — `run_live` now passes an `approval_callback` that
  approves only `save_brief` and denies anything else; (b) the model's
  final answer came back as prose, then as JSON with renamed/extra
  fields (`period`, `files_changed`, `saved_path`), failing
  `output_type=ReleaseBrief` validation — instructions now pin the exact
  JSON shape and field names.
- Re-runs after those fixes hit HTTP 429 (`RATE_LIMITED`) on the
  free-tier `gemini-4-hydrogen` quota, so a final validating run with
  the `[live] run_state=... llm_calls=... tool_calls=...` stats line has
  not been captured yet. No code change is expected to be needed; rerun
  after the quota window resets.
- Note: `tests/smoke_agent.py` runs `openminion config init --provider
  echo --force` in the project directory, which resets the provider
  config to echo. Re-run `openminion setup --no-chat --provider gemini
  --model gemini-4-hydrogen` after the smoke test before a live run.

Earlier attempt the same day, blocked by provider billing state:

- `openminion setup --no-chat --provider gemini --model gemini-4-hydrogen`
  saved config to the project `.openminion/` (gitignored). The credential
  is referenced by environment variable name (`GEMINI_API_KEY`) only; no
  key material is stored in the repo or the OpenMinion config.
- The Gemini OpenAI-compatible models endpoint answered HTTP 200 and
  listed `models/gemini-4-hydrogen`, so authentication and model naming
  are correct.
- `python main.py --repo . --since "30 days ago"` reached the provider
  and failed with HTTP 402: "Your prepayment credits are depleted"
  (`RESOURCE_EXHAUSTED`). The supplied key belongs to a prepay/billing
  project with no remaining credits, not a free-tier project. A direct
  minimal chat-completions call reproduced the same 402.
- Environment note: with `NO_PROXY` containing bracketed IPv6 entries
  (`[::1]`), OpenMinion's HTTP client fails before the request with
  `InvalidURL: Invalid port: ':1]'`. Unsetting `NO_PROXY`/`no_proxy`
  for the run works around it.
- `release_brief/agent.py` now prints `run_state`, `llm_calls` and
  `tool_calls` to stderr after a live run, so the demo can prove
  `tool_calls > 0` from the terminal output.
- Tests still pass: unit tests 5/5, echo-provider smoke test OK.

That 402 was resolved by switching to a free-tier project key, which is
what produced the verified tool loop above.

## Remaining steps to submit (before the Dec 19, 2026 deadline)

1. ✅ DONE (2026-11-21) — Public GitHub repository:
   https://github.com/Rio-M666/releasebrief-cortensor (full history pushed;
   history grepped for key-like strings before publishing — 0 matches, no
   `.env` or key material ever committed).
2. Capture one clean live run: tool execution is verified (2026-12-09,
   brief written to `briefs/release-brief-30d.md`); rerun
   `python main.py --repo . --since "30 days ago"` with the free-tier
   Gemini key in `GEMINI_API_KEY` and `NO_PROXY` unset once the
   free-tier rate limit resets — verify typed output validates and
   `tool_calls > 0` in the stderr stats line. Re-run the Gemini
   `openminion setup` first if the echo smoke test ran since.
3. Record a 1–5 minute demo video of the live run and add its link to the
   README. (User task — depends on step 2.)
4. ✅ Fork + star DONE (2026-11-21) — forked
   github.com/OpenMinion/openminion to
   https://github.com/Rio-M666/openminion and starred the upstream repo
   (participation step 2 in the hackathon docs). Still open from that
   step: follow @OpenMinion / @Cortensor on X (user task).
5. Open a PR to the dedicated Hackathon #5 submission repository (URL to
   be announced by Cortensor; check
   https://docs-v2.cortensor.network/ecosystem/hackathon-5/ and the
   DoraHacks page) linking: this public repo, the demo video, and this
   SUBMISSION.md (Building Blocks Tested + What We Learned).
6. Also submit the project on the DoraHacks hackathon page for
   Cortensor Hackathon #5.
7. Designate one payout wallet for $COR (prizes: 50% liquid upfront,
   50% in a one-month staking lock). (User task.)
