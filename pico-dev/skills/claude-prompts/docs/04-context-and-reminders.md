# 04 — Context outside the system prompt

Everything below survives `--system-prompt`. It travels in `messages[]`: a mid-conversation **system turn**
(`role: "system"`) and **`<system-reminder>` blocks** in the first user message. Redacted text:
[context-interactive](../evidence/2.1.357/context-interactive.md) · [context-print](../evidence/2.1.357/context-print.md).

## System turn parts (in order)

| Part | Chars (print / interactive) | What it says | Removed by | Repo source |
|---|---|---|---|---|
| `environment` | 783 | "You have been invoked in the following environment": working dir, git repo yes/no, platform, shell, OS; untrusted-download rule; `curl --form-string` rule; sometimes a scratchpad dir | `--bare` (it puts `CWD:`/`Date:` in the main prompt instead) | live only; parts in [curl-form], [scratchpad] |
| `model` | 124 | "You are powered by the model named Opus 5.5… knowledge cutoff" | `--bare` | live only |
| `tools-added` | 166 / — | "The following tools just became available" + `tool_addition` blocks | no late MCP tools | live only |
| `deferred-tools` | 843 / 1,100 | Names of tools whose schemas load through ToolSearch; interactive adds "MCP servers are still connecting" | no ToolSearch (`--tools` subset, `--bare`) | [deferred-reminder]; the connecting note: [mcp-connecting] |
| `agent-types` | 8,088 / 9,261 | "Available agent types for the Agent tool:", one line per agent, including **plugin agents** (pr-review-toolkit alone adds ~6k with examples) | no Agent tool | header live; see [agent-usage] |
| `agent-parallel-note` | 133 | "When you launch multiple agents for independent work, send them in a single message" | no Agent tool | live only |
| `mcp-instructions` | 3,800 / — | "# MCP Server Instructions": each server's own instructions | `--strict-mcp-config`; excluding `user` from `--setting-sources` | live only (server-authored text) |
| `skills` | 19,099 / 20,243 | "The following skills are available for use with the Skill tool": name + description per skill (bundled, user, project, plugin, MCP-served) | `--disable-slash-commands`; no Skill tool | live only |
| `permission-mode` | `-p` 139–592 / interactive up to 919 | "While auto mode is active: …" / "While bypass permissions mode is active: …" (plan mode has its own `plan-mode` part) | absent outside `auto` and `bypassPermissions`; bypass gets one only on Opus 5.5 / 5.6, which also add a Bash paragraph to auto ([13](13-permission-modes.md)) | auto's "Stop only the programs…" line: [stop-only]; interactive approval paragraph: [approval-para]; header and Bash paragraph live only |
| `date` | 27 | "Today's date is YYYY-MM-DD." | `--bare` | live only |

The **skills list is the largest single part**: about 4.8k tokens, more than three times the whole system prompt.

## Reminders in the first user message

| Part | Chars | What it says | Removed by | Repo source |
|---|---|---|---|---|
| `claude-md` | 3,156 | Header "Codebase and user instructions are shown below… OVERRIDE any default behavior", then one "Contents of `<path>` (`<label>`):" block per CLAUDE.md file | `--setting-sources ""`, `--bare` | [codebase-header] |
| `user-context` | 1,274 here, with no tracked changes and one untracked file (varies with git status) | "As you answer the user's questions, you can use the following context:" + `# userEmail` + `# gitStatus`, closing with "Claude Code attached this context automatically…" | git status: `--system-prompt` in **`-p` only**; whole block: `--bare` | [session-context], [question-context], [git-status] |
| `auto-memory` | 316 for a one-line index | "Auto-memory is shown below. Contents of `<folder>` (user's auto-memory, persists across conversations)", then each `MEMORY.md` line quoted with `> `. It comes after `claude-md`. Absent here: memory was off | auto-memory off; **not** `--system-prompt` ([14](14-auto-memory.md)) | live only |
| `attribution` | 542 | "Attribution for git commits and pull requests…": the `Co-Authored-By` and PR footer lines | `--bare` | live only |

### CLAUDE.md loading by `--setting-sources` (measured, `-p`)

| Value | Files loaded |
|---|---|
| default | `~/.claude/CLAUDE.md` (user) + `<repo>/CLAUDE.md` (project) |
| `user` | `~/.claude/CLAUDE.md` only |
| `project` | `<repo>/CLAUDE.md` **and** `~/.claude/CLAUDE.md`, now labelled "project instructions": the repo sits under `$HOME`, so the ancestor-directory walk finds `~/.claude/CLAUDE.md` |
| `""` | none |

The docs leave the CLI behaviour for `user` and `""` unstated ([memory][memory-doc]); the table above is what
2.1.357 did.

## Things that are easy to miss

- **Your settings change the prompt.** Excluding `user` settings re-enabled auto-memory here (`autoMemoryEnabled: false`
  lives in user settings) and added a 2.7k-char `# Memory` section to `system[2]` ([02](02-system-prompt.md)). A
  non-empty `MEMORY.md` would also add an `auto-memory` reminder ([14](14-auto-memory.md)).
- **Permission mode adds text.** Without the user's `defaultMode`, the interactive session ran in auto mode and got a
  919-char "While auto mode is active" note. Every mode's note, and what a switch mid-session adds:
  [13](13-permission-modes.md).
- **The parent environment leaks in.** A `claude` started from inside another Claude Code session inherits variables
  like `CLAUDE_EFFORT` and `CLAUDECODE`, which change effort and other behaviour. The capture script strips them
  ([10](10-capture-method.md)).

## Sources

- Evidence: [context-print](../evidence/2.1.357/context-print.md), [context-interactive](../evidence/2.1.357/context-interactive.md),
  [matrix](../evidence/2.1.357/matrix.md) (parts per scenario)
- Docs: [memory and CLAUDE.md][memory-doc], [settings][settings-doc], [headless mode][headless-doc] (git status note)

[curl-form]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-curl-form-values.md
[scratchpad]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-session-scratchpad-temporary-file-guidance.md
[deferred-reminder]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-deferred-tools-available.md
[mcp-connecting]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-mcp-servers-connecting.md
[stop-only]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-stop-only-programs-you-started.md
[approval-para]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-put-the-approval-question-in-its-own-paragraph.md
[agent-usage]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-agent-usage-notes.md
[codebase-header]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-codebase-and-user-instructions-header.md
[session-context]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-session-context.md
[question-context]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-question-context.md
[git-status]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-git-status.md
[memory-doc]: https://code.claude.com/docs/en/memory
[settings-doc]: https://code.claude.com/docs/en/settings
[headless-doc]: https://code.claude.com/docs/en/headless
