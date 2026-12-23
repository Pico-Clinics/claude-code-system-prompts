# 03 — Tools: where their descriptions live and how they are loaded

## Where tool text travels

Tool descriptions are **not part of the system prompt**. They go in the API's top-level `tools` parameter, and the API
builds its own tool-use system prompt from them ([define tools][api-tools]). That is why a session started with
`--system-prompt "…"` still knows every tool: replacing the prompt leaves `tools[]` untouched
([matrix](../evidence/2.1.357/matrix.md): same 13 tools and 30,784 chars with or without `--system-prompt`).

Each tool definition = `name` + `description` + `input_schema` (JSON Schema). In 2.1.357 the up-front set costs about
**7.7k tokens**: 17.7k chars of descriptions plus 13.1k of schemas. Full text:
[tools-print](../evidence/2.1.357/tools-print.md) · [tools-interactive](../evidence/2.1.357/tools-interactive.md).

## Three ways a tool reaches the model

| Way | What the model gets | Example (2.1.357) |
|---|---|---|
| **Up front** in `tools[]` | Full description + schema | `Agent`, `Bash`, `Edit`, `Read`, `Write`, `Skill`, `ToolSearch`, `ScheduleWakeup`, `ListAgents`, `ReportFindings`; `AskUserQuestion` (interactive) |
| **Deferred** | Only the name, in a system-turn list ([deferred-reminder]); schema loaded on demand with `ToolSearch` `select:<name>` | `CronCreate/List/Delete`, `EnterPlanMode`, `ExitPlanMode`, `EnterWorktree`, `ExitWorktree`, `LSP`, `Monitor`, `NotebookEdit`, `PushNotification`, `RemoteTrigger`, `SavePlugin`, `SendMessage`, `TaskStop`, `WebFetch`, `WebSearch`, `EndConversation`, `McpTaskCheck` |
| **Added mid-conversation** | `tool_addition` blocks in a `role: "system"` turn, announced by "The following tools just became available" | MCP tools that connected after start |

`DeferredToolPlaceholder` (83 chars, no parameters) stands in the up-front list whenever tools are deferred.

**Mode matters.** `AskUserQuestion` is up front only in interactive mode. In `-p` it is absent entirely, as are
`EnterPlanMode`, `ExitPlanMode` and `EndConversation`. `Agent` and `Bash` also describe background runs differently
([11](11-print-vs-interactive.md)).

**MCP timing.** In interactive mode the first request went out before MCP servers finished connecting. The
deferred-tools note then says "The following MCP servers are still connecting… call ToolSearch with a relevant keyword".
In `-p` mode they were connected and their tools sat up front or arrived as `tool_addition` blocks.

**No ToolSearch, no deferral.** With `--tools Bash,Read,Edit`, ToolSearch is gone, so nothing can be deferred: all 10
MCP tools moved **up front** (14 entries in total, counting the three built-ins and `DeferredToolPlaceholder`). `--tools` restricts built-ins only; use `--strict-mcp-config` or
`--disallowedTools "mcp__*"` for MCP ([CLI reference][cli-ref]).

**`--bare` shrinks descriptions to one line**: `Bash: execute shell commands`, `Edit: modify file contents in place`,
`Read: read files, images, PDFs, notebooks` (3,298 chars in total, mostly schemas). The guidance on `cd`, timeouts and
git safety is gone.

## Live vs catalog coverage

Built-in descriptions are assembled from fragments: Bash alone has 42 `tool-description-bash-*` pages for git, sandbox,
sleep and so on. Line-level match of the live 2.1.357 text against the 2.1.350 catalog:

| Coverage | Tools |
|---|---|
| Fully or nearly covered | `ToolSearch` 6/6, `Skill` 4/4, `ScheduleWakeup` 11/11, `LSP` 16/16, `RemoteTrigger` 9/9, `Write` 2/2, `EnterWorktree` 16/17, `ExitWorktree` 15/16, `Monitor` 35/39, `CronCreate` 18/21 |
| Partly | `Agent` 8/12, `AskUserQuestion` 6/7, `Read` 6/8, `Edit` 3/4, `SendMessage` 11/14, `WebFetch` 4/5 |
| **Mostly new** | **`Bash` 4/13**, `TaskStop` 0/6, `ListAgents` 0/1 |

Read live tool text from `evidence/`, and use the catalog for history and conditional variants.

## Catalog layout for tools

- `tool-description-<tool>*.md`: description text and its fragments. Examples: [bash-overview],
  [bash-git-commit] (the commit workflow), [bash-pr] (PR workflow), [agent-usage] (4,966 tokens, every branch),
  [exitplanmode], [askuser], [todowrite].
- `tool-parameter-<tool>-*.md`: individual parameter descriptions.
- MCP tool descriptions come from the MCP server, not from Claude Code.

## Flags that change the tool set

| Flag | Effect (measured) |
|---|---|
| `--tools "Bash,Read,Edit"` | Built-ins limited to those three; ToolSearch removed, so MCP tools load in full |
| `--tools ""` | No built-in tools ([CLI reference][cli-ref]) |
| `--disallowedTools X` | A bare name removes the tool from context; `Bash(rm *)` only denies matching calls ([CLI reference][cli-ref]) |
| `--allowedTools X` | Permission only: runs without prompting, availability unchanged |
| `--strict-mcp-config` | Drops MCP servers from config files and plugins: 11 tools up front, 15 deferred |
| `--bare` | Three tools with one-line descriptions |

## Sources

- Evidence: [tools-print](../evidence/2.1.357/tools-print.md), [tools-interactive](../evidence/2.1.357/tools-interactive.md),
  [context-interactive](../evidence/2.1.357/context-interactive.md) (deferred list), [matrix](../evidence/2.1.357/matrix.md)
- Docs: [define tools][api-tools], [CLI reference][cli-ref], [prompt caching][api-cache] (changing tools invalidates
  the cache)

[api-tools]: https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools
[api-cache]: https://platform.claude.com/docs/en/build-with-claude/prompt-caching
[cli-ref]: https://code.claude.com/docs/en/cli-reference
[deferred-reminder]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-deferred-tools-available.md
[bash-overview]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-bash-overview.md
[bash-git-commit]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-bash-git-commit-instructions.md
[bash-pr]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-bash-pr-creation-instructions.md
[agent-usage]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-agent-usage-notes.md
[exitplanmode]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-exitplanmode.md
[askuser]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-askuserquestion.md
[todowrite]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-todowrite.md
