# 05 — Agents and subagents

## How a subagent gets its prompt

The `Agent` tool starts a subagent with **its own** system prompt. It does not inherit the main one:

> "The body becomes the system prompt that guides the subagent's behavior. Subagents receive this system prompt plus
> basic environment details like the working directory, not the Claude Code system prompt." ([subagents][subagents-doc])

So `--system-prompt` and `--append-system-prompt` change the **main** agent only. Built-in subagents keep their
built-in prompts, and custom subagents use their markdown body. The exception is a **fork** (`subagent_type: "fork"`):
it copies the parent's whole conversation and gets a directive on top ([worker-fork]).

## What the main agent sees about agents

1. The **`Agent` tool description** (3,225 chars live) covers when to delegate, briefing, background runs, isolation
   and forks. Every conditional branch is in [agent-usage] (4,966 tokens); the live text is in
   [tools-print](../evidence/2.1.357/tools-print.md).
2. The **agent list** sits in the system turn: "Available agent types for the Agent tool:" with one line per agent
   (description + tools). Plugin agents appear here too ([04](04-context-and-reminders.md)).
3. `ListAgents` / `SendMessage` cover messaging running agents and other sessions.

## Built-in agents (2.1.357 capture) → their prompts

| Agent | Tools | Prompt (catalog) | Tokens |
|---|---|---|---|
| `Explore` | all except Agent, Edit, Write, NotebookEdit, ExitPlanMode, Artifact* | [explore] | 862 |
| `Plan` | same read-only set | [plan] | 1,066 |
| `general-purpose` | `*` | [general-purpose] (+ short form [gp-short]) | 446 |
| `claude` | `*` | catch-all (FleetView default); no separate page found | — |
| `claude-code-guide` | Bash, Read, WebFetch, WebSearch | [cc-guide]; interactive capture only | 442 |
| `statusline-setup` | Read, Edit | no page found | — |
| `web-fetch` | WebFetch | [web-fetch]; offered when the main agent has no WebFetch of its own (seen in a live session, not in the capture) | 752 |
| `fork` | parent's tools | [worker-fork] + [forked-guidance] + [fork-usage] | 412 / 150 / 541 |

Every subagent's final report also follows [working-as-subagent] (131 tokens): "Another agent launched you… It reads
your final report and none of your other work".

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
  body ([CLI reference][cli-ref]).
- **Plugins** can ship `agents/`, but `hooks`, `mcpServers` and `permissionMode` are ignored there.
- In this repo `.claude/` is gitignored; keep shareable agent templates elsewhere and copy them in.

## Sources

- Evidence: [context-interactive](../evidence/2.1.357/context-interactive.md) (agent list),
  [tools-print](../evidence/2.1.357/tools-print.md) (`Agent` tool)
- Docs: [subagents][subagents-doc], [CLI reference][cli-ref]

[subagents-doc]: https://code.claude.com/docs/en/sub-agents
[cli-ref]: https://code.claude.com/docs/en/cli-reference
[agent-usage]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-agent-usage-notes.md
[explore]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-explore.md
[plan]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-plan-mode-enhanced.md
[general-purpose]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-general-purpose.md
[gp-short]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-general-purpose-agent.md
[cc-guide]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-claude-code-guide.md
[web-fetch]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-web-fetch-agent-usage-guidance.md
[worker-fork]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-worker-fork.md
[forked-guidance]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-forked-agent-guidance.md
[fork-usage]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-fork-usage-guidelines.md
[working-as-subagent]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-working-as-a-subagent.md
[delegation-cost]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-subagent-delegation-cost-guidance.md
[delegation-restraint]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-subagent-delegation-restraint.md
[fresh-example]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-fresh-subagent-delegation-example.md
[delegation-examples]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-subagent-delegation-examples.md
