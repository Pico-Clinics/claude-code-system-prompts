# 10 — Capturing what Claude Code really sends

The evidence in this skill comes from `pico-dev/scripts/capture.py` in the source repo
(`Pico-Clinics/claude-code-system-prompts`). Re-run it after every Claude Code update. Prompts change often, and the
catalog lags behind.

## How it works

1. Starts a stub HTTP server on `127.0.0.1:<free port>`.
2. Runs `claude` with `ANTHROPIC_BASE_URL` pointing at the stub, once per scenario, prompt `hi`, pinned `--model`
   (`claude-opus-5-5` unless `run --model` says otherwise; the `*-model-*` and `print-mode-*-<model>` scenarios set
   their own).
   - All `-p` scenarios run first, then one discarded interactive warm-up session, then the interactive scenarios.
     In an earlier 2.1.357 run the first interactive session after a `-p` run lacked feature-gated text that every
     later session had: the Easel chart line in `system[2]` and a sentence of the `code-review` skill description
     (recorded in a `capture.py` comment; not in evidence).
   - `-p` scenarios add `--no-session-persistence` (that flag works only with `-p`).
   - `print-stream-json` sends the prompt as a stream-json message on stdin instead of as an argument.
   - `print-switch-*` drive a stream-json session step by step: user messages and `set_permission_mode` control
     requests. For these the stub replies to each request (text "ok", or a scripted Bash call that `claude` runs
     locally), so later turns happen. `print-switch-into-bypass` starts in `manual` with
     `--allow-dangerously-skip-permissions`: without it, 2.1.357 refused the switch into bypass.
   - `print-memory-agent-*` are step scenarios too. The stub answers the first main request with an Agent call
     (`general-purpose`, `Explore` or `fork`), so the subagent's own first request is captured.
   - `print-agent-custom-as-subagent` and `print-nested-agents*` are step scenarios as well. A scripted reply marked
     `sub:` answers a subagent's first request, which is how a subagent spawns the next layer. That request is marked
     `cc_is_subagent=true` and has no assistant turn of its own yet: a fork's starts with a copy of its parent's
     conversation, up to the parent's Agent call. `:foreground` sets `run_in_background: false`, so the layers start in
     order. Unmarked replies go to the main agent only.
   - Each step scenario states how many subagents it starts, and the run fails if another number of first subagent
     requests is captured. A refused Agent call, or a renamed `cc_is_subagent` marker, would otherwise pass unnoticed.
   - `print-agent-custom*`, `print-agent-<built-in>` and `interactive-agent-custom` run the session as an agent: a
     probe agent defined with `--agents` JSON and chosen with `--agent`, or a built-in. `*-agent-baseline` passes the
     probe's prompt text with `--system-prompt` in the same run, for an exact comparison.
   - `*-memory*` point auto-memory at a new temp folder holding a seeded `MEMORY.md` and one topic file. They pass
     `autoMemoryEnabled` (`true`, or `false` in `*-memory-off`) and `autoMemoryDirectory` in the per-run
     `--settings`, so the user's setting and memory files play no part. The folder goes to the Trash after the run.
     The run fails if the seeded index line is missing from the first main request (or, with memory off, present), or
     if an index from another folder shows up.
   - Servers in a repo-root `.mcp.json` are left out with a per-run `--settings '{"disabledMcpjsonServers": […]}'`:
     interactive mode would wait at their approval dialog, and they aren't Claude Code defaults. Nothing is saved.
   - Interactive scenarios run under a pseudo-terminal (`script -q /dev/null claude …`). They are stopped once requests
     settle, and the transcript of the session they created is moved to the Trash.
3. The stub saves each request body plus an **allow-list of headers** (`anthropic-beta`, `anthropic-version`,
   `user-agent`, `x-app`), then answers HTTP 400, except in the step scenarios (`print-switch-*`,
   `print-memory-agent-*`, `print-agent-custom-as-subagent`, `print-nested-agents*`, above). Auth headers are never
   written.
   No request body reaches Anthropic, because Messages API calls go to the stub. Claude Code's own telemetry and
   feature-flag traffic is not redirected.
4. `run` writes, per scenario, the raw requests, `run.log` and `status.json` (request count, problems, every
   step's outcome), plus `stderr.log` for the stream-json step scenarios. One failed scenario
   doesn't stop the run, but `run` exits non-zero when any scenario failed.
5. `summarize` picks the **first** request carrying the user's `hi`. It skips the interactive quota probe, the retries
   and the flattened fallback ([01](01-request-anatomy.md)). It then writes redacted Markdown into
   `evidence/<version>/`, including `modes.md` (`-p` vs interactive), `models.md` (per-model diff,
   [12](12-prompts-by-model.md)), `permission-modes.md` ([13](13-permission-modes.md)), `memory.md`
   ([14](14-auto-memory.md)) and `agents.md` ([15](15-agent-as-main-session.md)). A scenario that is
   missing or failed is listed under "Not captured or failed" in `matrix.md`.
6. A difference seen in only one capture may be start-up timing (feature flags, MCP servers still connecting).
   Re-run that scenario before you trust it.
7. Run on a clean working tree and don't edit files in the repo during a run: the git status in `user-context` is part
   of the request and would then differ between scenarios. `run` warns and exits 1 if the working tree changed.

## Commands (from the source repo root)

```bash
python3 -I pico-dev/scripts/capture.py scenarios                       # list the 86 scenarios
python3 -I pico-dev/scripts/capture.py run                             # all scenarios (~5 min); raw → pico-dev/.captures/<ver>/
python3 -I pico-dev/scripts/capture.py run --scenario print-default    # one scenario (repeatable)
python3 -I pico-dev/scripts/capture.py summarize                       # redacted evidence → skills/claude-prompts/evidence/<ver>/
python3 -I pico-dev/scripts/capture.py check-leaks pico-dev            # scan for personal data (below)
python3 -m unittest discover -s pico-dev/tests                         # tests
```

`--bare` needs an API key, so that scenario passes a dummy key; its Messages API calls go to the stub.

## Fresh-terminal environment

A `claude` started from inside a Claude Code session inherits variables such as `CLAUDECODE`, `CLAUDE_EFFORT`,
`CLAUDE_CODE_CHILD_SESSION` and the messaging socket and token. These change behaviour (one earlier capture showed
`effort: xhigh` from the parent). The script removes **every** `CLAUDE*` and `ANTHROPIC*` variable before each run, so
settings are what decide behaviour.

## Redaction (the repo is public)

Applied to everything written outside `.captures/`:

| Data | Becomes |
|---|---|
| Email addresses (except `noreply@anthropic.com`) | `<EMAIL>` |
| UUIDs, long hex ids (device id, session id) | `<UUID>`, `<HEX>` |
| `/Users/<name>/…` | `~/…` |
| Temp and scratchpad paths | `<TMPDIR>` |
| `-Users-<name>-` project slugs, the local username | `-Users-<USER>`, `<USER>` |
| `Git user: …` | `Git user: <GIT_USER>` |
| Plan-file names (`~/.claude/plans/<random>.md`, random per session) | `<PLAN_FILE>` |
| CLAUDE.md bodies | `<CLAUDE_MD: N chars>` |
| `MEMORY.md` index lines, except the one `capture.py` seeds | `<MEMORY_LINE: N chars>`, whatever their prefix |
| `# userEmail` context | `<USER_EMAIL_CONTEXT>` |
| `metadata.user_id` | not written |
| Skill and MCP-server descriptions | names and sizes only |

`summarize` refuses to write any evidence (exit 1) when its leak check still finds something, or when a context part
it doesn't recognise mentions auto-memory (a reworded reminder opening would otherwise print the index whole). `check-leaks PATH…`
flags emails, UUIDs (account and session ids), 64-hex device ids, home and temp paths, `-Users-<name>` slugs,
`Git user:` names and the local username in every file under the paths, except `.captures/`, `__pycache__/`, `.git/`
and binary files. It fails on a missing path, and it can't recognise CLAUDE.md text: check that by eye. Raw captures in
`pico-dev/.captures/` are gitignored and unredacted. Don't share them.

## Refreshing after a Claude Code update

1. `claude --version`; then, on a clean working tree, `capture.py run && capture.py summarize`. This creates
   `evidence/<new-version>/`. If `run` reports failed scenarios, read their `run.log` and `status.json` first.
2. Diff against the previous version:
   `diff -r skills/claude-prompts/evidence/<old> skills/claude-prompts/evidence/<new>`.
3. Update the docs that cite changed numbers or sections, and the version named in `SKILL.md`.

## Limits

- One machine, one account, one set of settings and plugins. Your captures will differ where your settings, plugins
  and MCP servers differ.
- The stub answers HTTP 400, so a scenario shows only the **first** request of a session (and its retries), except
  `print-switch-*`, which capture later turns, tool results and plan notes. Compaction and long sessions are not
  captured.
- Token counts are estimates (chars/4). Exact counts need the token-counting API.
