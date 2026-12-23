# 13 — Permission modes, and switching them in a running session

**Short answer (measured, 2.1.357):** the mode a session **starts** in adds at most one note to the system turn. On
Opus 5.5 / 5.6, `bypassPermissions` and `auto` also drop one bullet from the Bash tool description. `system[2]` never
changes. A switch while the session runs sends nothing again: `system[]`, the tools and every earlier message stay
as they were, so the prompt cache holds. Entering or leaving **plan** mode appends a note; switching into bypass
appends nothing.

Evidence: [permission-modes.md](../evidence/2.1.357/permission-modes.md) has the note per mode and model with its
text, and a request-by-request account of two switches.

## The modes

`claude --permission-mode` takes `manual`, `acceptEdits`, `auto`, `bypassPermissions`, `dontAsk` and `plan`.
`manual` is the CLI alias for `default` ([permission modes][modes]). Interactive mode switches with Shift+Tab. An SDK
or `-p --input-format stream-json` client switches with `set_permission_mode()` / `setPermissionMode()`: "The new mode
takes effect immediately for all subsequent tool requests" ([SDK permissions][sdk-perm]).

## Start-up note by mode (measured, `-p`)

| Mode | Note in the system turn | Varies by model? |
|---|---|---|
| `manual`, `acceptEdits`, `dontAsk` | none | — |
| `plan` | "Plan mode is active…" (2,016 chars; 2,455 interactive) | no |
| `bypassPermissions` | "While bypass permissions mode is active: You can do much of your work through the Bash tool…" (493) | **Opus 5.5 and Opus 5.6 only**; none on Sonnet 5.6 / 5.5, Haiku 5.5, Fable 5.2 |
| `auto` | "While auto mode is active: Stop only the programs that you started…" (139) | Opus 5.5 and 5.6 add the same Bash paragraph (592 in all) |

The same Opus 5.5 / 5.6 cells (bypass, auto) also remove this bullet from the **Bash tool description** (−310 chars):
"IMPORTANT: Avoid using this tool to run `cat`, `head`, `tail`, `sed`, `awk`, or `echo` commands…". Note and tool
agree: use the shell for small reads and edits. In the transcript this comes with an `auto_mode` attachment with
`bashFirst: true`. Every other mode × model cell has the default `system[2]` and tools.

## Switching in a running `-p` session (measured, stub)

Write a control request on the stream-json stdin. The CLI answers on stdout:

```json
{"type": "control_request", "request_id": "r1", "request": {"subtype": "set_permission_mode", "mode": "plan"}}
{"type": "control_response", "response": {"subtype": "success", "request_id": "r1", "response": {"mode": "plan"}}}
```

What the next requests carry (`print-switch-between-turns`, `bypassPermissions` → `plan` → `bypassPermissions`):

| Request | Appended at the end | Earlier messages, `system[]`, tools |
|---|---|---|
| 1 | first user message (+ the system turn) | — |
| 2, after → plan | reply, user message, then **system: "Plan mode is active…"** (2,016 chars, the start-up note) | unchanged |
| 3 | reply, user message: the note is not repeated | unchanged |
| 4, after → bypass | reply, user message, then **system: "## Exited Plan Mode — You have exited plan mode. You can now make edits, run tools, and take actions."** (100 chars) | unchanged |

- **Mid-turn** (`print-switch-mid-turn`, switched while a Bash `sleep` ran): the plan note comes in the same turn,
  right after that tool's result, not at the next user message.
- **Same on Opus 5.5, Sonnet 5.6 and Haiku 5.5** for both plan switches (one-off stub runs; the evidence holds
  Opus 5.5).
- **Into bypass** (`print-switch-into-bypass`, `manual` → `bypassPermissions`, Opus 5.5): nothing is appended, and
  the Bash description keeps the bullet a bypass start removes. The tools stay those of the start-up mode for the
  whole session: the bypass → plan → bypass run keeps the bypass variant throughout. Switching into `auto`: not
  measured.
- "Unchanged" means the text. The `cache_control` marker moves to the newest block, and a message that held it goes
  from a block list back to a plain string. That carries no text, so the cached prefix still matches.
- In `-p` the tools stay those of `-p`: the plan note still says "Ask the user with AskUserQuestion", and that tool
  doesn't exist there ([11](11-print-vs-interactive.md)).

## What the models did (measured, real runs on Haiku 5.5, Sonnet 5.6, Opus 5.5; not in evidence)

| Test | All three models |
|---|---|
| bypass → plan between turns, then "create notes.txt" | didn't create it; wrote a plan file and said why; created it after the switch back |
| plan while their own `sleep 15` ran, told to create the file after | finished the sleep, didn't create it; asked the mode, answered "Plan" |

The transcript tags each user record with its mode (`permissionMode`), plus a `plan_mode` attachment (`reminderType:
full`) where the switch lands and `plan_mode_exit` after the switch back. No model tried the edit, so Claude Code's
own refusal of edits in plan mode never ran: the note alone did it.

## Messages into a running session (observed in transcripts; not in evidence)

- A second stream-json user message sent mid-turn is queued and delivered after the current tool result, as a
  `queued_command` attachment.
- [`SendMessage`][xs] from another session on the same machine arrives the same way, wrapped in
  `<cross-session-message from="uds:…" from-name="…" from-mode="…">`.
- Neither changes the mode, and in `-p` the model has no `EnterPlanMode` tool. Only `set_permission_mode` switches.

## Interactive sessions

Not measured mid-session: the stub can't press Shift+Tab. The start-up plan note is the interactive variant (2,455
chars, ends "Call ExitPlanMode…"). Interactive transcripts show the same `plan_mode` and `plan_mode_exit` attachments,
so expect the same appended notes.

## Consequences

- A switch is cheap: it adds 0–2k characters at the end, and the cached prefix stays.
- On Opus, start in the mode whose tool text you want. Switching into bypass later doesn't bring the "shell for
  small edits" guidance, and switching out of it doesn't take it away.
- To stop a running `-p` worker from editing, switch it to `plan`. That takes effect at its next request, even in
  the middle of a turn. A message asking it to plan is only text.
- Started in `bypassPermissions` or `auto`, Opus 5.5 / 5.6 get "use Bash for small edits" guidance, and the
  bullet against `cat`/`sed` is gone. Other models get neither, so behaviour in those modes can differ for that
  reason alone ([12](12-prompts-by-model.md)).

## Sources

- Evidence: [permission-modes.md](../evidence/2.1.357/permission-modes.md),
  [matrix.md](../evidence/2.1.357/matrix.md) (`print-mode-*`, `print-switch-*` rows)
- Docs: [permission modes][modes], [SDK permissions][sdk-perm], [cross-session messaging][xs], [headless][headless]
- Catalog: [plan mode is active][plan-active], [exited plan mode][plan-exit]

[modes]: https://code.claude.com/docs/en/permission-modes
[sdk-perm]: https://code.claude.com/docs/en/agent-sdk/permissions
[xs]: https://code.claude.com/docs/en/cross-session-messaging
[headless]: https://code.claude.com/docs/en/headless
[plan-active]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-plan-mode-is-active.md
[plan-exit]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-exited-plan-mode.md
