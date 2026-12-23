# 01 — Anatomy of a Claude Code request

What Claude Code 2.1.357 sends to the Messages API for the prompt `hi`, captured on a stub server
([evidence/2.1.357/matrix.md](../evidence/2.1.357/matrix.md)). Sizes are characters; tokens ≈ chars/4.

## The request, top to bottom

```
POST /v1/messages
├─ system[0]   billing header            74 (-p) / 70   not cached
├─ system[1]   identity line             57–94       cache 1h
├─ system[2]   MAIN SYSTEM PROMPT        ~5k         cache 1h   ← the only part --system-prompt replaces
├─ tools[]     tool definitions          ~30k        (descriptions + JSON schemas)
└─ messages[]
   ├─ user     <system-reminder> CLAUDE.md, user context (email, git status), attribution   ~5k
   │           "hi"
   └─ system   mid-conversation system turn: environment, model, deferred tools,
               agent types, MCP instructions, skills list, date  ~33k
               (+ a mode note in plan, auto and, on Opus 5.5 / 5.6, bypass)
               + tool_addition blocks (MCP tools added after start)
```

| Part | Print (`-p`) | Interactive | Changed by `--system-prompt`? |
|---|---|---|---|
| `system[0]` billing header | 74 | 70 | No |
| `system[1]` identity | 62 | 57 | No |
| `system[2]` main prompt | 4,947 (~1.2k tok) | 5,578 (~1.4k tok) | **Yes** |
| `tools[]` up front | 13 tools · 30,784 | 12 tools · 28,792 | No |
| System turn | ~33k (skills list alone 19,099) | ~31.7k | No |
| Reminders in first user message | 4,972 | 4,972 | Only git status, and only in `-p` |

So the default system prompt is **about 7% of what is sent before the user's first word**. For every `-p` vs
interactive difference (tools, plan mode, background runs) see [11](11-print-vs-interactive.md).
Details per part: [02 system prompt](02-system-prompt.md), [03 tools](03-tools.md),
[04 context and reminders](04-context-and-reminders.md).

## `system[]` blocks

- **Billing header** (`x-anthropic-billing-header: cc_version=…; cc_entrypoint=cli|sdk-cli;`): a system block, not an
  HTTP header. No cache marker.
- **Identity line**: chosen by mode and flags, never replaceable:

  | When | Text | Repo source |
  |---|---|---|
  | Interactive | `You are Claude Code, Anthropic's official CLI for Claude.` | [cli-intro] |
  | `-p` | `You are a Claude agent, built on Anthropic's Claude Agent SDK.` | [sdk-intro] |
  | `-p` with `--append-system-prompt` | `You are Claude Code, Anthropic's official CLI for Claude, running within the Claude Agent SDK.` | [inside-sdk] |
  | `--bare` | same as `-p` | [sdk-intro] |

- **Main prompt**: sections listed in [02](02-system-prompt.md). Both cached blocks use
  `cache_control: {"type": "ephemeral", "ttl": "1h"}`.

## Messages

- **First user message**: `<system-reminder>` blocks (CLAUDE.md, user context, attribution), then the prompt text.
- **System turn**: a `role: "system"` message placed **after** the user message (requests carry the
  `mid-conversation-tool-changes` beta). It holds the per-session data, which keeps it out of the cached prefix
  (`tools`, `system`). MCP tools that connect after start arrive here as `tool_addition` blocks.
- **Interactive mode first sends a quota probe**: `claude-haiku-4-5-20251001`, `max_tokens: 1`, user text `quota`.

## Request parameters (default scenarios)

| Field | Value | Notes |
|---|---|---|
| `max_tokens` | 128000 | |
| `thinking` | `{"type": "adaptive", "display": "omitted"}` (`-p`) / `"updates"` (interactive, and `-p --input-format stream-json`) | `updates` comes with the `thinking-display-updates-2026-08-18` beta |
| `output_config.effort` | `xhigh` | This machine's `modelSettings.claude-opus-5-5.effortLevel`. Models without an `effortLevel` there got `medium` ([12](12-prompts-by-model.md)), and so did Opus 5.5 with no settings files. A parent session's `CLAUDE_EFFORT` overrides it ([10](10-capture-method.md)) |
| `context_management` | `clear_thinking_20251015`, `keep: all` | |
| `stream` | `true` | |
| `metadata.user_id` | JSON string: device id, account uuid, session id, entrypoint | Redacted in evidence |
| `anthropic-beta` header | `claude-code-20250219`, `oauth-2025-04-20`, `interleaved-thinking`, `context-management`, `per-turn-control`, `mid-conversation-tool-changes`, `inline-tools`, `advisor-tool`, `advanced-tool-use`, `effort`, `extended-cache-ttl`, … | Full list in the matrix |

## Retries and the flattened fallback

When the API answers 400, Claude Code retries the same request twice, then sends one **flattened** request, in both
modes: `print-default` made 4 requests, `interactive-default` 5 (a quota probe first). The flattened request has no
system turn, moves everything into `<system-reminder>` blocks, declares **every tool in full** (nothing deferred: 38 in
`-p`, 29 interactive, where no MCP tools had connected) and adds a reminder saying `ToolSearch is no longer
available`. The plan and auto scenarios (`interactive-trimmed` too, which ran in auto) tried 8 times and then sent 2
flattened requests: 10 requests in `-p`, 11 interactive. A capture of a failed run therefore shows the fallback last.
Use the first request.

## Prompt caching consequences

The API caches the prefix in the order **tools → system → messages**, and changing a tool definition invalidates the
whole cache ([prompt caching][api-cache]). Claude Code therefore keeps `tools` and `system` stable and puts anything
per-machine or per-session into messages. `--exclude-dynamic-system-prompt-sections` goes further (see
[08](08-cli-flags-and-overrides.md)). Do the same in your own prompts: static instructions in the system prompt,
dynamic data in messages.

## Sources

- Evidence: [matrix](../evidence/2.1.357/matrix.md), [system-prompt-print](../evidence/2.1.357/system-prompt-print.md),
  [system-prompt-interactive](../evidence/2.1.357/system-prompt-interactive.md)
- Docs: [tool definitions go in `tools`][api-tools], [prompt caching][api-cache], [system prompt flags][cli-sp]

[cli-intro]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-claude-code-cli-introduction.md
[sdk-intro]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-claude-agent-sdk-agent-introduction.md
[inside-sdk]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-claude-code-inside-the-agent-sdk.md
[api-tools]: https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools
[api-cache]: https://platform.claude.com/docs/en/build-with-claude/prompt-caching
[cli-sp]: https://code.claude.com/docs/en/cli-reference#system-prompt-flags
