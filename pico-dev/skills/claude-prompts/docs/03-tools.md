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

`DeferredToolPlaceholder` (83 chars, no parameters) is in the up-front list of every request except `--bare` and the
flattened fallback ([01](01-request-anatomy.md)), even when nothing is deferred (`--tools Bash,Read,Edit`, trimmed).

**Mode matters.** `AskUserQuestion` is up front only in interactive mode. In `-p` it is absent entirely, as are
`EnterPlanMode`, `ExitPlanMode` and `EndConversation`. `Agent` and `Bash` also describe background runs differently
([11](11-print-vs-interactive.md)).

**MCP timing.** In interactive mode the first request went out before MCP servers finished connecting. The
deferred-tools note then says "The following MCP servers are still connecting… call ToolSearch with a relevant keyword"
([mcp-connecting]). In `-p` mode they were connected and their tools sat up front or arrived as `tool_addition` blocks.

**No ToolSearch, no deferral.** With `--tools Bash,Read,Edit` in `-p`, ToolSearch is gone, so nothing can be deferred:
all 10 MCP tools moved **up front** (14 entries in total, counting the three built-ins and `DeferredToolPlaceholder`).
`--tools` restricts built-ins only; use `--strict-mcp-config` or `--disallowedTools "mcp__*"` for MCP
([CLI reference][cli-ref]).

**`--bare` shrinks descriptions to one line**: `Bash: execute shell commands`, `Edit: modify file contents in place`,
`Read: read files, images, PDFs, notebooks` (3,298 chars in total, mostly schemas). The guidance on `cd`, timeouts and
git safety is gone.

## Live vs catalog coverage

Built-in descriptions are assembled from fragments: at 7d96f5b, Bash alone has 42 `tool-description-bash-*` pages
for git, sandbox, sleep and so on. Lines of 20+ characters of each live 2.1.357 description found whole in the 2.1.350
catalog (measured: the "Catalog coverage" table at the end of
[tools-print.md](../evidence/2.1.357/tools-print.md) and [tools-interactive.md](../evidence/2.1.357/tools-interactive.md);
tool names count as matching the catalog's `${…}` variables):

| Coverage | Tools |
|---|---|
| Fully or nearly covered | `LSP` 18/18, `ScheduleWakeup` 12/12, `RemoteTrigger` 10/10, `NotebookEdit` 5/5, `Write` 2/2, `EnterPlanMode` 35/36, `ExitPlanMode` 15/16, `CronCreate` 20/22, `EndConversation` 20/23, `AskUserQuestion` 6/7, `ToolSearch` 5/6, `Monitor` 34/41 |
| Partly | `ExitWorktree` 12/16, `Edit` 3/4, `Read` 5/8, `WebFetch` 3/5, `EnterWorktree` 10/17, `SendMessage` 8/14, `Skill` 2/4, `Agent` 6/13 |
| **Mostly new** | **`Bash` 1/13**, `TaskStop` 0/6, `ListAgents` 0/1, `CronList` 0/1, `CronDelete` 0/1 |

Read live tool text from `evidence/`, and use the catalog for history and conditional variants.

## Catalog layout for tools

- `tool-description-<tool>*.md`: description text and its fragments. Examples: [bash-overview],
  [bash-git-commit] (the commit workflow), [bash-pr] (PR workflow), [agent-usage] (4,966 tokens, every branch),
  [exitplanmode], [askuser], [todowrite].
- `tool-parameter-<tool>-*.md`: individual parameter descriptions.
- MCP tool descriptions come from the MCP server, not from Claude Code.

## Flags that change the tool set

| Flag | Effect (measured, unless a doc is cited) |
|---|---|
| `--tools "Bash,Read,Edit"` | `-p`: built-ins limited to those three (interactive also kept `EndConversation` up front); ToolSearch removed, so MCP tools load in full |
| `--tools ""` | No built-in tools ([CLI reference][cli-ref]; not captured) |
| `--disallowedTools X` | A bare name removes the tool from context; `Bash(rm *)` only denies matching calls ([CLI reference][cli-ref]; not captured) |
| `--allowedTools X` | Permission only: "Tools that execute without prompting for permission… To restrict which tools are available, use `--tools` instead" ([CLI reference][cli-ref]; not captured) |
| `--strict-mcp-config` | Drops MCP servers from config files and plugins, and the claude.ai connector tools: 11 tools up front, 15 deferred |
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
[mcp-connecting]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-mcp-servers-connecting.md
[bash-overview]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-bash-overview.md
[bash-git-commit]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-bash-git-commit-instructions.md
[bash-pr]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-bash-pr-creation-instructions.md
[agent-usage]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-agent-usage-notes.md
[exitplanmode]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-exitplanmode.md
[askuser]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-askuserquestion.md
[todowrite]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-todowrite.md
