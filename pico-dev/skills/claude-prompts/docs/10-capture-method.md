# 10 — Capturing what Claude Code really sends

The evidence in this skill comes from `pico-dev/scripts/capture.py` in the source repo
(`Pico-Clinics/claude-code-system-prompts`). Re-run it after every Claude Code update. Prompts change often, and the
catalog lags behind.

## How it works

1. Starts a stub HTTP server on `127.0.0.1:<free port>`.
2. Runs `claude` with `ANTHROPIC_BASE_URL` pointing at the stub, once per scenario, prompt `hi`, pinned `--model`
   (`claude-opus-5-5` unless `run --model` says otherwise; the `*-model-*` scenarios set their own).
   - All `-p` scenarios run first, then one discarded interactive warm-up session, then the interactive scenarios.
     In 2.1.357 the first interactive session after a `-p` run lacked feature-gated text that every later session
     had: the Easel chart line in `system[2]` and one sentence of the `code-review` skill description.
   - `-p` scenarios add `--no-session-persistence` (that flag works only with `-p`).
   - `print-stream-json` sends the prompt as a stream-json message on stdin instead of as an argument.
   - `print-switch-*` drive a stream-json session step by step: user messages and `set_permission_mode` control
     requests. For these the stub answers each request (text "ok", or a scripted Bash call), so later turns happen.
   - Servers in a repo-root `.mcp.json` are left out with a per-run `--settings '{"disabledMcpjsonServers": […]}'`:
     interactive mode would wait at their approval dialog, and they aren't Claude Code defaults. Nothing is saved.
   - Interactive scenarios run under a pseudo-terminal (`script -q /dev/null claude …`). They are stopped once requests
     settle, and the transcript of the session they created is moved to the Trash.
3. The stub saves each request body plus an **allow-list of headers** (`anthropic-beta`, `anthropic-version`,
   `user-agent`, `x-app`), then answers HTTP 400 (except in `print-switch-*`). Auth headers are never written, and nothing reaches Anthropic.
4. `summarize` picks the **first** request carrying the user's `hi`. It skips the interactive quota probe, the retries
   and the flattened fallback ([01](01-request-anatomy.md)). It then writes redacted Markdown into
   `evidence/<version>/`, including `modes.md` (`-p` vs interactive), `models.md` (per-model diff,
   [12](12-prompts-by-model.md)) and `permission-modes.md` ([13](13-permission-modes.md)).
5. A difference seen in only one capture may be start-up timing (feature flags, MCP servers still connecting).
   Re-run that scenario before you trust it.
6. Don't edit files in the repo during a run: the git status in `user-context` would then differ between
   scenarios. `run` warns and exits 1 if the working tree changed.

## Commands (from the source repo root)

```bash
python3 -I pico-dev/scripts/capture.py scenarios                       # list the 56 scenarios
python3 -I pico-dev/scripts/capture.py run                             # all scenarios (~3 min); raw → pico-dev/.captures/<ver>/
python3 -I pico-dev/scripts/capture.py run --scenario print-default    # one scenario (repeatable)
python3 -I pico-dev/scripts/capture.py summarize                       # redacted evidence → skills/claude-prompts/evidence/<ver>/
python3 -I pico-dev/scripts/capture.py check-leaks pico-dev            # scan for emails, UUIDs, home paths, username
python3 -m unittest discover -s pico-dev/tests                         # tests
```

`--bare` needs an API key, so that scenario passes a dummy key that only ever reaches localhost.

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
| CLAUDE.md bodies | `<CLAUDE_MD: N chars>` |
| `# userEmail` context | `<USER_EMAIL_CONTEXT>` |
| `metadata.user_id` | not written |
| Skill and MCP-server descriptions | names and sizes only |

`summarize` exits with code 1 if any leak pattern survives. Raw captures in `pico-dev/.captures/` are gitignored and
unredacted. Don't share them.

## Refreshing after a Claude Code update

1. `claude --version`; then `capture.py run && capture.py summarize`. This creates `evidence/<new-version>/`.
2. Diff against the previous version:
   `diff -r skills/claude-prompts/evidence/<old> skills/claude-prompts/evidence/<new>`.
3. Update the docs that cite changed numbers or sections, and the version named in `SKILL.md`.

## Limits

- One machine, one account, one set of settings and plugins. Your captures will differ where your settings, plugins
  and MCP servers differ.
- The stub answers with an error, so this shows the **first** request of a session only, not later turns (tool
  results, compaction, plan-mode reminders).
- Token counts are estimates (chars/4). Exact counts need the token-counting API.
