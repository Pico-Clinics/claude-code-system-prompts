# 08 — CLI flags that change what the model receives

Measured on Claude Code 2.1.357 with prompt `hi` ([matrix](../evidence/2.1.357/matrix.md)). "Total" is everything sent
before the user's text: system blocks + tool definitions + system turn + reminders (chars; tokens ≈ chars/4).

## Totals per scenario

| Scenario | System | Tools | System turn | Reminders | **Total** |
|---|---|---|---|---|---|
| `-p` default | 5,083 | 30,784 | 33,063 | 4,972 | **73,902 (~18.5k tok)** |
| interactive default | 5,705 | 28,792 | 31,671 | 4,972 | **71,140 (~17.8k tok)** |
| `-p --system-prompt X` | 161 | 30,784 | 33,063 | 4,311 | 68,319 (~17.1k tok) |
| interactive `--system-prompt X` | 152 | 28,792 | 31,671 | 4,972 | 65,587 (~16.4k tok) |
| `-p --tools Bash,Read,Edit` | 4,918 | 19,069 | 4,734 | 4,972 | 33,693 (~8.4k tok) |
| `-p --disable-slash-commands` | 4,918 | 29,022 | 13,964 | 4,972 | 52,876 (~13.2k tok) |
| `-p --strict-mcp-config` | 5,083 | 25,347 | 28,857 | 4,972 | 64,259 (~16.1k tok) |
| `-p --setting-sources ""` | 7,850 | 30,980 | 11,217 | 1,816 | 51,863 (~13.0k tok) |
| **`-p` trimmed** (below) | 161 | 7,405 | 934 | 1,155 | **9,655 (~2.4k tok)** |
| interactive trimmed | 152 | 10,843 | 2,634 | 1,816 | 15,445 (~3.9k tok) |
| `-p --bare` | 207 | 3,298 | 0 | 0 | 3,505 (~0.9k tok) |

Trimmed = `--system-prompt X --tools "Bash,Read,Edit" --strict-mcp-config --disable-slash-commands --setting-sources ""`.
Reminders include the git status, so they grow and shrink with the working tree (4,972 here, captured with no
tracked changes and one untracked file). On models other than Opus 5.5 the System column changes
([12](12-prompts-by-model.md)).

## Flag by flag

| Flag | What changed (measured) | Docs say |
|---|---|---|
| `--system-prompt TEXT` / `--system-prompt-file F` | `system[2]` = your text. Identity line, tools, system turn and CLAUDE.md unchanged. Git status dropped **in `-p` only**; interactive kept it. With auto-memory on, its `# Memory` section goes with `system[2]` but the `MEMORY.md` reminder stays ([14](14-auto-memory.md)) | "Replacing drops all of the default prompt, including tool guidance and safety instructions" ([cli-sp]); headless runs start without the git status snapshot ([headless]) |
| `--append-system-prompt TEXT` | Appended to `system[2]` after a blank line. In `-p` the identity line becomes "…official CLI for Claude, running within the Claude Agent SDK." | Works in both modes; can be combined with `--system-prompt` ([cli-sp]) |
| `--system-prompt X --append-system-prompt Y` | `system[2]` = `X\n\nY` | "pass `--append-system-prompt` … together with `--system-prompt`" ([cli-sp]) |
| `--tools "Bash,Read,Edit"` | `-p`: only those built-ins. Interactive (`interactive-trimmed`) also kept `EndConversation` up front. Without ToolSearch nothing is deferred, so all MCP tools load in full. Agent list, skills list and skill bullet gone | Built-in tool availability; doesn't affect MCP tools ([cli-ref]) |
| `--strict-mcp-config` | MCP tools (the claude.ai connector tools too) and MCP instructions gone; main prompt unchanged | Skip MCP servers from config files and plugins ([cli-ref]) |
| `--disable-slash-commands` | Skills list (19k chars), `Skill` tool and skill bullet gone | "Disable all skills and commands" ([cli-ref]) |
| `--setting-sources user` | Project CLAUDE.md, project and local settings gone. Here the plugin enabled in `.claude/settings.local.json` left, and with it 6.6k chars of agent descriptions (agent list 8,088 → 1,501) | Comma list of `user`, `project`, `local` ([cli-ref]) |
| `--setting-sources project` or `""` | User settings gone, so auto-memory **turns on** (+2.7k `# Memory` section), user-scope MCP servers go, `defaultMode` falls back. The `Workflow` tool appears up front, the skills list shrinks from 19,099 to 8,046 chars, and effort drops to `medium`. CLAUDE.md as in [04](04-context-and-reminders.md) | CLAUDE.md effect not documented for the CLI ([memory-doc]) |
| `--exclude-dynamic-system-prompt-sections` | Fast mode line and skill bullet **removed** from `system[2]` (−345 chars); not found elsewhere in the request | "Move per-user context, such as the auto memory location, … into the first user message"; ignored with `--system-prompt` ([cli-ref]) |
| `--bare` | `system[2]` = `CWD: …\nDate: …`; 3 tools with one-line descriptions; no system turn, no reminders, no CLAUDE.md. Needs `ANTHROPIC_API_KEY` | Skips hooks, skills, commands, subagents, MCP, auto memory, CLAUDE.md; API key only ([cli-ref], [headless]) |
| `--permission-mode plan` | Adds a plan-mode note to the system turn; tools and `system[2]` unchanged. In `-p` the note still says "Ask the user with AskUserQuestion" though that tool is absent ([11](11-print-vs-interactive.md)) | Permission mode choices include `plan` (`claude --help`) |
| `--permission-mode bypassPermissions` / `auto` / others | `auto` adds a 139-char note on every model (592 on Opus 5.5 / 5.6, with a "use Bash" paragraph). `bypassPermissions` adds that paragraph as its whole note (493) on Opus 5.5 / 5.6 only, nothing on the others. On Opus 5.5 / 5.6 both also drop the Bash tool's "avoid `cat`/`sed`" bullet. `manual`, `acceptEdits`, `dontAsk` added nothing (captured on Opus 5.5 only). A running stream-json session can switch with `set_permission_mode`: plan notes are appended; a switch into bypass needs `--allow-dangerously-skip-permissions` and appends the bypass note, with the tools unchanged ([13](13-permission-modes.md)) | `--permission-mode` choices (`claude --help`) |
| `--permission-prompts none` (`-p`) | Identical request: it changes who answers permission prompts, not the prompt | `claude --help` |
| `-p --input-format stream-json` | Same prompt and context as plain `-p`, except: Bash's default background timeout is 30 min (not 10), and `thinking.display` is `updates` (not `omitted`) with the `thinking-display-updates-2026-08-18` beta | [headless] |
| `--agents JSON` + `--agent NAME` | The session runs as that agent. A custom agent's prompt becomes `system[2]`, the same request `--system-prompt` sends, but the agent also lists itself among the agent types. A `tools` list narrows the tools, while MCP instructions stay. `--system-prompt(-file)` replaces the agent's prompt. A built-in (`Explore`, `Plan`) changes only the tools ([15](15-agent-as-main-session.md)) | "replaces the default Claude Code system prompt entirely, the same way `--system-prompt` does" ([subagents-doc]) |

The **identity line** (`system[1]`) cannot be removed by any flag ([01](01-request-anatomy.md)).

## Recipes

- **Keep everything and add instructions**: `--append-system-prompt-file extra.md` (~18.5k tokens of context).
- **Specialised agent on a subscription (OAuth)**: the trimmed set above (~2.4k tokens plus your prompt). You lose
  your user settings, so pass what still matters explicitly: `--model`, `--permission-mode`, and `--effort` (effort
  fell back to `medium`). Auto-memory turns on without user settings, but its `# Memory` section is part of
  `system[2]`, which `--system-prompt` replaces, so it isn't sent (`print-trimmed`'s main prompt is the 25-char marker).
  A non-empty `MEMORY.md` would still arrive as a reminder (inferred from `print-memory-system-prompt-file`,
  [14](14-auto-memory.md)). The captured repo's memory folder was empty.
- **Keep your settings and CLAUDE.md but cut noise**: `--system-prompt-file p.md --disable-slash-commands
  --strict-mcp-config`, mostly tools and the agent list. Not captured as one scenario; estimated from the
  `print-system-prompt`, `print-strict-mcp` and `print-no-slash-commands` rows: system blocks 136 + tools 23,585 +
  system turn 9,758 + reminders 4,311 = 37,790 chars plus your prompt (~9.5k tokens).
- **Smallest possible**: `--bare` with an API key, then write tool guidance yourself in the prompt.

## Sources

- Evidence: [matrix](../evidence/2.1.357/matrix.md), per-flag diffs in
  [system-prompt-print](../evidence/2.1.357/system-prompt-print.md)
- Docs: [CLI reference][cli-ref], [system prompt flags][cli-sp], [headless][headless], [memory][memory-doc],
  [subagents][subagents-doc], [Agent SDK: modifying system prompts][sdk-sp]

[cli-ref]: https://code.claude.com/docs/en/cli-reference
[cli-sp]: https://code.claude.com/docs/en/cli-reference#system-prompt-flags
[headless]: https://code.claude.com/docs/en/headless
[memory-doc]: https://code.claude.com/docs/en/memory
[subagents-doc]: https://code.claude.com/docs/en/sub-agents
[sdk-sp]: https://code.claude.com/docs/en/agent-sdk/modifying-system-prompts
