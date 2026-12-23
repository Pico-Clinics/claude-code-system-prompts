# Permission modes — Claude Code 2.1.357

Generated from the `print-mode-*`, `print-plan-mode` and `print-switch-*` scenarios, redacted. The mode note is the part of the system turn that starts "Plan mode is active" or "While … mode is active".

## Start-up note by mode (`--permission-mode`)

Characters of the mode note; N1… name its text, below. — = not captured.

| Mode | `opus-5-5` | `opus-5-6` | `sonnet-5-6` | `sonnet-5-5` | `haiku-5-5` | `fable-5-2` |
|---|---|---|---|---|---|---|
| `manual` | none | — | — | — | — | — |
| `acceptEdits` | none | — | — | — | — | — |
| `dontAsk` | none | — | — | — | — | — |
| `plan` | 2,016 (N1) | 2,016 (N1) | 2,016 (N1) | 2,016 (N1) | 2,016 (N1) | 2,016 (N1) |
| `bypassPermissions` | 493 (N2) | 493 (N2) | none | none | none | none |
| `auto` | 592 (N3) | 592 (N3) | 139 (N4) | 139 (N4) | 139 (N4) | 139 (N4) |

### Changes to `system[2]` or the tools

Against the same model's default capture (`print-default` / `print-model-*`, which starts in the user's default mode); no other captured cell above changes them.

Sent for `bypassPermissions` on `claude-opus-5-5`, `bypassPermissions` on `claude-opus-5-6`, `auto` on `claude-opus-5-5`, `auto` on `claude-opus-5-6`:

```text
`Bash` description (-310 chars):
-- IMPORTANT: Avoid using this tool to run `cat`, `head`, `tail`, `sed`, `awk`, or `echo` commands, unless explicitly instructed or after you have verified that a dedicated tool cannot accomplish your task. Instead, use the appropriate dedicated tool as this will provide a much better experience for the user.
```

Mode notes in the other scenarios (their start-up mode comes from the flags or the settings they load): `interactive-trimmed` 919 (N5), `interactive-plan-mode` 2,455 (N6).

### N1 — 2,016 chars

Sent for `plan` on `claude-opus-5-5`, `plan` on `claude-opus-5-6`, `plan` on `claude-sonnet-5-6`, `plan` on `claude-sonnet-5-5`, `plan` on `claude-haiku-5-5`, `plan` on `claude-fable-5-2`.

```text
Plan mode is active. The user indicated that they do not want you to execute yet -- you MUST NOT make any edits (with the exception of the plan file mentioned below), run any non-readonly tools (including changing configs or making commits), or otherwise make any changes to the system. This supercedes any other instructions you have received.

## Plan File Info:
No plan file exists yet. You should create your plan at ~/.claude/plans/<PLAN_FILE>.md using the Write tool.
You should build your plan incrementally by writing to or editing this file. NOTE that this is the only file you are allowed to edit - other than this you are only allowed to take READ-ONLY actions.

## Plan Workflow

Explore the code before you plan.

Ask the user with AskUserQuestion rather than assume what they want.

If the user asks you to change something now, even something small or unrelated, do not: plan mode is still on. Add it to the plan.

What the plan file holds:
- Begin with a **Context** section: explain why this change is being made — the problem or need it addresses, what prompted it, and the intended outcome
- Include only your recommended approach, not all alternatives
- Ensure that the plan file is concise enough to scan quickly, but detailed enough to execute effectively
- Name the critical files to be modified. For changes that repeat a pattern across many files, describe the pattern once and list a few representative paths — do not enumerate every file or line number
- Reference existing functions and utilities you found that should be reused, with their file paths
- Include a verification section describing how to test the changes end-to-end (run the code, use MCP tools, run tests)

### End Your Turn
If the user asked for something other than a plan or a change, such as an answer, a review or a text, give just that, in the form they asked for, and make no plan. Otherwise, when the plan is final, give it in your reply. Only the user can end plan mode, by changing the session's permission mode.
```

### N2 — 493 chars

Sent for `bypassPermissions` on `claude-opus-5-5`, `bypassPermissions` on `claude-opus-5-6`.

```text
While bypass permissions mode is active:

You can do much of your work through the Bash tool when it is the simpler route: read files with cat, head, or sed -n, search with grep and find, and make small, mechanical file changes with sed, heredocs, or short scripts instead of the dedicated Read, Edit, or Write tools. The choice is yours: prefer Edit or Write when a shell edit would be fragile, such as exact or multi-line replacements, or sed/awk flags that differ between GNU and BSD/macOS.
```

### N3 — 592 chars

Sent for `auto` on `claude-opus-5-5`, `auto` on `claude-opus-5-6`.

```text
While auto mode is active:

Stop only the programs that you started, by their task or process id, unless the user asks you to stop another.

You can do much of your work through the Bash tool when it is the simpler route: read files with cat, head, or sed -n, search with grep and find, and make small, mechanical file changes with sed, heredocs, or short scripts instead of the dedicated Read, Edit, or Write tools. The choice is yours: prefer Edit or Write when a shell edit would be fragile, such as exact or multi-line replacements, or sed/awk flags that differ between GNU and BSD/macOS.
```

### N4 — 139 chars

Sent for `auto` on `claude-sonnet-5-6`, `auto` on `claude-sonnet-5-5`, `auto` on `claude-haiku-5-5`, `auto` on `claude-fable-5-2`.

```text
While auto mode is active:

Stop only the programs that you started, by their task or process id, unless the user asks you to stop another.
```

### N5 — 919 chars

Sent for `interactive-trimmed`.

```text
While auto mode is active:

If you ask the user in your message to approve an action, end with that question in a paragraph of its own, so they can see exactly what they would be approving. Name each action and its target in plain words, without links (for example: Want me to send this draft to Dana by email?). This changes how you ask, not how often.

Stop only the programs that you started, by their task or process id, unless the user asks you to stop another.

You can do much of your work through the Bash tool when it is the simpler route: read files with cat, head, or sed -n, search with grep and find, and make small, mechanical file changes with sed, heredocs, or short scripts instead of the dedicated Read, Edit, or Write tools. The choice is yours: prefer Edit or Write when a shell edit would be fragile, such as exact or multi-line replacements, or sed/awk flags that differ between GNU and BSD/macOS.
```

### N6 — 2,455 chars

Sent for `interactive-plan-mode`.

```text
Plan mode is active. The user indicated that they do not want you to execute yet -- you MUST NOT make any edits (with the exception of the plan file mentioned below), run any non-readonly tools (including changing configs or making commits), or otherwise make any changes to the system. This supercedes any other instructions you have received.

## Plan File Info:
No plan file exists yet. You should create your plan at ~/.claude/plans/<PLAN_FILE>.md using the Write tool.
You should build your plan incrementally by writing to or editing this file. NOTE that this is the only file you are allowed to edit - other than this you are only allowed to take READ-ONLY actions.

## Plan Workflow

Explore the code before you plan.

Ask the user with AskUserQuestion rather than assume what they want.

If the user asks you to change something now, even something small or unrelated, do not: plan mode is still on. Add it to the plan.

What the plan file holds:
- Begin with a **Context** section: explain why this change is being made — the problem or need it addresses, what prompted it, and the intended outcome
- Include only your recommended approach, not all alternatives
- Ensure that the plan file is concise enough to scan quickly, but detailed enough to execute effectively
- Name the critical files to be modified. For changes that repeat a pattern across many files, describe the pattern once and list a few representative paths — do not enumerate every file or line number
- Reference existing functions and utilities you found that should be reused, with their file paths
- Include a verification section describing how to test the changes end-to-end (run the code, use MCP tools, run tests)

### Call ExitPlanMode
At the very end of your turn, once you have asked the user questions and are happy with your final plan file - you should always call ExitPlanMode to indicate to the user that you are done planning.
This is critical - your turn should only end with either using the AskUserQuestion tool OR calling ExitPlanMode. Do not stop unless it's for these 2 reasons

**Important:** Use AskUserQuestion ONLY to clarify requirements or choose between approaches. Use ExitPlanMode to request plan approval. Do NOT ask about plan approval in any other way - no text questions, no AskUserQuestion. Phrases like "Is this plan okay?", "Should I proceed?", "How does this plan look?", "Any changes before we start?", or similar MUST use ExitPlanMode.
```

## Switching mode in a running `-p` session

`--input-format stream-json`; the mode changes through a `set_permission_mode` control request on stdin. The stub answers each request (text, or the Bash call the scenario scripts), so the session reaches later turns. "History kept" ignores `cache_control` markers and string-vs-list content, which carry no text. ✓ / ✗ = what each step got back.

### `print-switch-between-turns` — bypass → plan → bypass between turns (stream-json, stub replies)

Flags: `--permission-mode bypassPermissions`.

Steps: say 'turn 1' ✓ → mode 'plan' ✓ → say 'turn 2' ✓ → say 'turn 3' ✓ → mode 'bypassPermissions' ✓ → say 'turn 4' ✓.

| Request | History kept | `system[]` same | Tools same | Appended |
|---|---|---|---|---|
| 1 | yes | yes | yes | user/text: <system-reminder> Codebase and user instructions are shown b…; user/text: <system-reminder> As you answer the user's questions, you ca…; user/text: <system-reminder> Attribution for git commits and pull reque…; user/text: turn 1; system/text: # Environment You have been invoked in the following environ… (33,562 chars); system/tool_addition ×3 |
| 2 | yes | yes | yes | assistant/text: ok; user/text: turn 2; system/text: Plan mode is active. The user indicated that they do not wan… (2,016 chars) |
| 3 | yes | yes | yes | assistant/text: ok; user/text: turn 3 |
| 4 | yes | yes | yes | assistant/text: ok; user/text: turn 4; system/text: ## Exited Plan Mode You have exited plan mode. You can now m… (100 chars) |

### `print-switch-mid-turn` — Switch to plan while a tool runs (stream-json, the stub replies with a Bash call)

Flags: `--permission-mode bypassPermissions`.

Steps: send 'turn 1' ✓ → tool_call ✓ → mode 'plan' ✓ → result ✓ → say 'turn 2' ✓.

| Request | History kept | `system[]` same | Tools same | Appended |
|---|---|---|---|---|
| 1 | yes | yes | yes | user/text: <system-reminder> Codebase and user instructions are shown b…; user/text: <system-reminder> As you answer the user's questions, you ca…; user/text: <system-reminder> Attribution for git commits and pull reque…; user/text: turn 1; system/text: # Environment You have been invoked in the following environ… (33,562 chars); system/tool_addition ×3 |
| 2 | yes | yes | yes | assistant/tool_use: Bash; user/tool_result: "(Bash completed with no output)"; system/text: Plan mode is active. The user indicated that they do not wan… (2,016 chars) |
| 3 | yes | yes | yes | assistant/text: ok; user/text: turn 2 |

### `print-switch-into-bypass` — manual → bypass between turns: are the tools rebuilt? (stream-json, stub replies)

Flags: `--permission-mode manual --allow-dangerously-skip-permissions`.

Steps: say 'turn 1' ✓ → mode 'bypassPermissions' ✓ → say 'turn 2' ✓.

| Request | History kept | `system[]` same | Tools same | Appended |
|---|---|---|---|---|
| 1 | yes | yes | yes | user/text: <system-reminder> Codebase and user instructions are shown b…; user/text: <system-reminder> As you answer the user's questions, you ca…; user/text: <system-reminder> Attribution for git commits and pull reque…; user/text: turn 1; system/text: # Environment You have been invoked in the following environ… (33,067 chars); system/tool_addition ×3 |
| 2 | yes | yes | yes | assistant/text: ok; user/text: turn 2; system/text: While bypass permissions mode is active: You can do much of … (493 chars) |
