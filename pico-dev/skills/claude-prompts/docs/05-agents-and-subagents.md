# 05 — Agents and subagents

## How a subagent gets its prompt

The `Agent` tool starts a subagent with **its own** system prompt. It does not inherit the main one:

> "The body becomes the system prompt that guides the subagent's behavior. Subagents receive this system prompt plus
> basic environment details like the working directory, not the Claude Code system prompt." ([subagents][subagents-doc])

So `--system-prompt` and `--append-system-prompt` change the **main** agent only. Built-in subagents keep their
built-in prompts, and custom subagents use their markdown body. The exception is a **fork** (`subagent_type: "fork"`):
- It "sees the same system prompt, tools, model, and message history as its parent conversation", and its first
  request "reuses the parent's prompt cache" (documented, [subagents][subagents-fork]).
- Its `system[2]` is the parent's byte for byte, a `--system-prompt-file` included (measured,
  [14](14-auto-memory.md)).
- It gets a directive on top (catalog, [worker-fork]).

A **custom** subagent's `system[2]` is its body plus 1,660 chars that Claude Code appends: "Messages from the agent
that launched you…", absolute paths, no report files, privacy. Its first request also carries the full content of the
skills its `skills:` field names (measured, [15](15-agent-as-main-session.md)). Run as the main session with
`--agent`, the same agent gets neither.

Subagents can spawn subagents, up to three layers by default (`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`; documented).
Measured: `general-purpose` keeps the Agent tool at layers 1 and 2 and loses it at layer 3
([15](15-agent-as-main-session.md)). `Explore` lacks it: its agent-list entry excludes Agent
([context-print](../evidence/2.1.357/context-print.md)), and run as the main session it loses Agent, Edit and Write
(`print-agent-explore`, [agents.md](../evidence/2.1.357/agents.md)).

## What the main agent sees about agents

1. The **`Agent` tool description** (3,225 chars live in `-p`, 3,047 interactive) covers when to delegate, briefing,
   background runs, isolation and forks. Every conditional branch is in [agent-usage] (4,966 tokens); the live text is
   in [tools-print](../evidence/2.1.357/tools-print.md).
2. The **agent list** sits in the system turn: "Available agent types for the Agent tool:" with one line per agent
   (description + tools). Plugin agents appear here too ([04](04-context-and-reminders.md)).
3. `ListAgents` / `SendMessage` cover messaging running agents and other sessions.

## Built-in agents (2.1.357 capture) → their prompts

Tools come from the measured agent list; prompts and tokens from the catalog. "List text" is the agent-list
description, a separate page from the agent's system prompt.

| Agent | Tools | Prompt (catalog) | Tokens |
|---|---|---|---|
| `Explore` | all except Agent, Edit, Write, NotebookEdit, ExitPlanMode, Artifact* | [explore] | 862 |
| `Plan` | same read-only set | [plan] | 1,066 |
| `general-purpose` | `*` | [general-purpose]; list text: [gp-short] | 446 / 63 |
| `claude` | `*` | [bg-job] (background job agent; catch-all, FleetView default) | 581 |
| `claude-code-guide` | Bash, Read, WebFetch, WebSearch | [cc-guide-agent]; list text: [cc-guide]. Interactive capture only | 2,975 / 442 |
| `statusline-setup` | Read, Edit | [statusline] | 4,924 |
| `web-fetch` | WebFetch | [web-reading]; list text: [web-fetch]. Offered when the main agent has no WebFetch of its own (seen in a live session, not in the capture) | 1,340 / 752 |
| `fork` | parent's tools | [worker-fork] + [forked-guidance] + [fork-usage] | 412 / 150 / 541 |

The catalog's [working-as-subagent] (131 tokens) tells a launched subagent that "It reads your final report and none of
your other work". In the `print-memory-agent-*` captures `general-purpose` has this `# Working as a subagent` section in
its `system[2]`. `Explore` and `fork` don't (measured, that column of "Where the memory text goes" in
[memory.md](../evidence/2.1.357/memory.md)).

Auto-memory reaches subagents unevenly. `general-purpose` gets the `MEMORY.md` index but not the `# Memory`
instructions, `Explore` gets neither, and a fork gets what its parent has (measured, [14](14-auto-memory.md)).

## Delegation guidance worth reading

| Page | Tokens | Technique |
|---|---|---|
| [delegation-cost] | 503 | When delegating is worth the tokens; brief narrowly |
| [delegation-restraint] | 479 | Delegate only independent, large or parallel work |
| [fresh-example] | 315 | Example of briefing a fresh subagent with enough context |
| [delegation-examples] | 847 | Coordinator examples: waiting states and reporting |

## Custom agents

- **File**: `.claude/agents/<name>.md` (project) or `~/.claude/agents/` (user). Frontmatter: `name`, `description`
  (both required), `tools`, `disallowedTools`, `model`, `permissionMode`, `maxTurns`, `skills`, `mcpServers`, `hooks`,
  `memory`, `effort`, `isolation`, `color`, … The body is the agent's whole system prompt ([subagents][subagents-doc]).
- **CLI**: `claude --agents '{"reviewer":{"description":"…","prompt":"…"}}'`. `prompt` plays the role of the markdown
  body ([CLI reference][cli-ref]). `--agent reviewer` runs the whole session as it, with that body as the main prompt
  ([15](15-agent-as-main-session.md)).
- **Plugins** can ship `agents/`, but "for security reasons, plugin subagents don't support the `hooks`, `mcpServers`,
  or `permissionMode` frontmatter fields" ([subagents][subagents-doc]).
- In this repo `.claude/` is gitignored; keep shareable agent templates elsewhere and copy them in.

## Sources

- Evidence: [context-interactive](../evidence/2.1.357/context-interactive.md) (agent list),
  [tools-print](../evidence/2.1.357/tools-print.md) (`Agent` tool), [memory.md](../evidence/2.1.357/memory.md)
  (subagent requests)
- Docs: [subagents][subagents-doc], [CLI reference][cli-ref]

[subagents-doc]: https://code.claude.com/docs/en/sub-agents
[subagents-fork]: https://code.claude.com/docs/en/sub-agents#fork-the-current-conversation
[cli-ref]: https://code.claude.com/docs/en/cli-reference
[agent-usage]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-agent-usage-notes.md
[explore]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-explore.md
[plan]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-plan-mode-enhanced.md
[general-purpose]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-general-purpose.md
[gp-short]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-general-purpose-agent.md
[cc-guide]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-claude-code-guide.md
[cc-guide-agent]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-claude-guide-agent.md
[bg-job]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-background-job-agent-instructions.md
[statusline]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-status-line-setup.md
[web-fetch]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-web-fetch-agent-usage-guidance.md
[web-reading]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-web-reading-specialist.md
[worker-fork]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-worker-fork.md
[forked-guidance]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-forked-agent-guidance.md
[fork-usage]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-fork-usage-guidelines.md
[working-as-subagent]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-working-as-a-subagent.md
[delegation-cost]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-subagent-delegation-cost-guidance.md
[delegation-restraint]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-subagent-delegation-restraint.md
[fresh-example]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-fresh-subagent-delegation-example.md
[delegation-examples]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-subagent-delegation-examples.md
