# 11 — `-p` (print / headless) vs interactive

Generated diff: [evidence/2.1.357/modes.md](../evidence/2.1.357/modes.md). Default settings, same machine, same model.

**In short:** the main prompt is nearly identical in both modes, and **nothing in the `-p` request tells the model it
is non-interactive**. The model learns it only from what is missing: no `AskUserQuestion`, no plan-mode tools, no
`EndConversation`. Several sentences still assume a user who can answer.

## Every difference (2.1.357)

| Area | `-p` | Interactive |
|---|---|---|
| Identity line (`system[1]`) | "You are a Claude agent, built on Anthropic's Claude Agent SDK." | "You are Claude Code, Anthropic's official CLI for Claude." |
| Billing header | `cc_entrypoint=sdk-cli` | `cc_entrypoint=cli` |
| `user-agent` header | `claude-cli/2.1.357 (external, sdk-cli)` | `claude-cli/2.1.357 (external, cli)` |
| Main prompt (`system[2]`) | 4,947 chars | 5,578 chars: adds the `! <command>` bullet, the Easel chart line and the `EndConversation` note |
| **`AskUserQuestion`** | **absent**: not up front, not deferred, never named | up front |
| `EnterPlanMode`, `ExitPlanMode` | absent | deferred |
| `EndConversation` | absent | deferred |
| `Agent` tool | has a `run_in_background` parameter: background by default, `false` "only when your very next action depends on the result" | no such parameter: subagents always run in the background and you are notified |
| `Bash` background runs | `timeout` limits a background run (default 10 min, 30 min with `stream-json`; max 2 h), then it is stopped | "You will be notified when it exits — do not poll its output file" |
| Skills listed | — | `computer-use`, `ship-local (ship)`, `steward` only here |
| Agent types | — | `claude-code-guide` only here |
| `thinking.display` | `omitted` (`updates` with `--input-format stream-json`) | `updates` (+ `thinking-display-updates-2026-08-18` beta) |
| Git status with `--system-prompt` | dropped | kept |
| Requests before the first turn | none | a Haiku `quota` probe (`max_tokens: 1`) |
| MCP servers in the first request | connected: tools up front or added, MCP instructions present | still connecting: "call ToolSearch … ToolSearch will wait" |

The same in both: environment block, model line, date, CLAUDE.md, user context, attribution, agent parallel note,
cache layout.

## Sentences that assume a reachable user (present in `-p`)

| Where | Text | What happens in `-p` |
|---|---|---|
| `# Harness` | "a denied call means the user declined it — adjust, don't retry verbatim" | Denials come from the permission mode or `--permission-prompts none`, not a person |
| Action safety | "confirm first unless durably authorized or explicitly told to proceed without asking" | No one can confirm mid-run. Only pre-authorization (permission mode, `--allowedTools`, your prompt) applies |
| Privacy | "use a generic client name or ask the user" | Asking is only possible in the final reply |
| Session-specific | "When the user types `/<skill-name>`, invoke it via Skill" | Works: a `-p` prompt can start with `/skill` |
| Plan-mode note (if `--permission-mode plan`) | "Ask the user with AskUserQuestion rather than assume what they want." | **The tool does not exist in `-p`**: a contradiction inside the prompt |

## Plan mode in `-p`

`--permission-mode plan` works in `-p`. It adds a plan-mode note to the system turn (2,016 chars with the random
plan-file name redacted, 2,073 as sent; interactive 2,455 / 2,511), and it does **not** change `system[2]` or the tool
list. A running `-p` session can also switch into plan and back, with a `set_permission_mode` control request on
stream-json stdin; the note is then appended ([13](13-permission-modes.md)).

- Shared text: read-only rule, plan file path, "Explore the code before you plan", "Ask the user with AskUserQuestion…",
  what the plan holds. In the catalog (no single page): the `## Plan File Info` part is in [plan-subagent], the
  `## Plan Workflow` part in [plan-diskless].
- `-p` ending: "when the plan is final, give it in your reply. Only the user can end plan mode, by changing the
  session's permission mode." No ExitPlanMode. In no catalog page.
- Interactive ending: "Call ExitPlanMode … your turn should only end with either using the AskUserQuestion tool OR
  calling ExitPlanMode." Catalog: [plan-approval].

## Other `-p` variants

| Variant | Difference from plain `-p` |
|---|---|
| `--input-format stream-json --output-format stream-json` (SDK-style) | Same prompt and context. Bash's default background timeout is 30 min instead of 10, and `thinking.display` is `updates` (not `omitted`) with the extra `thinking-display-updates-2026-08-18` beta, as interactive (`print-stream-json` and every `print-switch-*` run) |
| `--permission-prompts none` | Identical request: it changes who answers permission prompts at runtime, not what the model reads |

## Writing prompts for `-p` agents

- Say it explicitly: no one can answer during the run. Say what to do when blocked: state the assumption and
  continue, or stop and report.
- Pre-authorize in configuration (`--permission-mode`, `--allowedTools`), and name the allowed outward actions in the
  prompt. The default text's "confirm first" has no channel in `-p`.
- With plan mode in `-p`, override the AskUserQuestion line (e.g. `--append-system-prompt "No user is available
  during this run; where instructions say to ask, state your assumption in the plan instead."`).
- Background work: in `-p` a background Bash command stops at its `timeout`. Set it for long jobs.

## Sources

- Evidence: [modes](../evidence/2.1.357/modes.md), [matrix](../evidence/2.1.357/matrix.md) (scenarios
  `print-plan-mode`, `interactive-plan-mode`, `print-stream-json`, `print-permission-prompts-none`)
- Docs: [headless mode][headless], [CLI reference][cli-ref]
- Catalog: [plan-subagent], [plan-diskless], [plan-approval], [askuser] (the tool's own description)

[headless]: https://code.claude.com/docs/en/headless
[cli-ref]: https://code.claude.com/docs/en/cli-reference
[plan-subagent]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-plan-mode-is-active-subagent.md
[plan-diskless]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-plan-mode-is-active-diskless-session.md
[plan-approval]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-plan-mode-approval-tool-enforcement.md
[askuser]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-askuserquestion.md
