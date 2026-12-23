# 15 — A session run as an agent (`--agent`), and nested subagents

Measured on Claude Code 2.1.357, `claude-opus-5-5`, in the `*-agent-*` and `print-nested-agents*` scenarios
([evidence/2.1.357/agents.md](../evidence/2.1.357/agents.md)). The probe agent is `pico-probe`. It is defined with
`--agents '{"pico-probe": {"description": "…", "prompt": "PICO-AGENT-PROMPT"}}'` plus one field per scenario, and run
with `--agent pico-probe`. The `*-agent-baseline` scenarios pass the same text with `--system-prompt` in the same run,
so the two compare exactly.

## Launching (documented, [subagents][sub-session], [CLI][cli])

- `claude [-p] --agent <name>` runs the whole session as that agent. The main thread takes on its tools and model.
- **Where the name comes from:** `--agents` JSON, `.claude/agents/`, `~/.claude/agents/`, a plugin
  (`plugin:name`), managed settings, or a built-in such as `Explore`.
  - With `-p`, `--agents` also takes a path to a JSON file. Interactive sessions refuse a path.
- **As a default:** `"agent": "<name>"` in settings makes the agent the default, and `--agent` overrides it.
- **Main-session-only fields:** `initialPrompt` is sent as the first turn, and `Agent(type, …)` in `tools` limits which
  agents it can spawn.

## What the session gets (measured)

| Agent | `system[2]` | Tools | Other context |
|---|---|---|---|
| Custom, no `tools` field | **The agent's prompt alone**. No subagent notes are appended | Same as a plain session | Same as `--system-prompt`, plus the agent itself in the agent list (below) |
| Custom, `tools: [Read, Grep]` | The agent's prompt | Those two plus `DeferredToolPlaceholder` ([03](03-tools.md)): 3 tools | No agent list and no skills list. MCP server instructions are **still sent** (1,896 chars) with no MCP tools to use. No attribution reminder (inferred: neither run that lacks it has Bash) |
| Custom, `tools: [Agent(Explore), Read]` | The agent's prompt | Agent, Read and `DeferredToolPlaceholder` | The agent list offers only `Explore` |
| Custom, empty `prompt` | **Native** | Same | As with no agent, git status included (also documented), except that the agent list still offers `pico-probe` (12 types, not 11) |
| Built-in `Explore` or `Plan` | **Native main prompt**, not their own | Minus Agent, Edit, Write | No agent list |
| Built-in `general-purpose` | Native | Same | Identical to a plain session |

- **Git status:** the same as with `--system-prompt`. A custom agent's session drops it in `-p` (also documented) and
  keeps it interactive.
- **Identity line:** `--agent` never changes it. `--append-system-prompt` still does in `-p`, as without an agent
  (`print-agent-custom-append`, [08](08-cli-flags-and-overrides.md)).

## Compared with `--system-prompt` (measured)

A custom agent with no `tools` field sends the **same request** as `--system-prompt` with its prompt text, in both
modes, with one exception: **it lists itself.** The agent shows up in "Available agent types" (+53 chars for a
one-line description), so the model can spawn a copy of it.

Spawned that way, it runs as a subagent: its prompt then gets 1,660 chars of subagent notes appended ("Messages from
the agent that launched you…", absolute paths, no report files, privacy; text in agents.md).

## Combining flags (measured)

| With `--agent <custom>` | Result |
|---|---|
| `--append-system-prompt Y` | The agent's prompt, a blank line, then `Y` |
| `--system-prompt` / `--system-prompt-file` | **Replaces the agent's prompt.** The agent still sets the agent list, and the tools: `tools: [Read, Grep]` still gives 3 tools (`print-agent-custom-tools-system-prompt-file`) |
| `--model M` | `M` wins over the agent's `model: sonnet`. Without `--model` the agent's model applies (documented) |

Not documented: the docs don't say which wins between `--system-prompt` and `--agent`, or what a built-in does to
the prompt.

## Skills and MCP under `--agent`

- **Skills list:** present when the Skill tool is, so with no `tools` field you get the full list. With a `tools`
  list that leaves out Skill, there is no list (measured).
- **`skills:` preloading does nothing for the main session.** The request is byte-identical to the same agent
  without it, apart from `metadata` (measured).
  - Spawned as a subagent, the same agent does get the skill: a `<command-message>` block (115 chars) and the full
    `simplify` content (2,817 chars) after the task (measured).
  - The docs describe the field for subagents only ([subagents][sub-skills]).
- **MCP tools** follow `tools` like any other tool (measured). MCP server instructions don't: they are sent even when
  no MCP tool is (measured).
- **`mcpServers`:** adds servers. For a main-session agent, inline ones connect at startup alongside `.mcp.json` and
  settings servers (documented, [subagents][sub-mcp]; not captured).
- **Project `.mcp.json` servers** load as in any session (documented). The captures leave them out
  ([10](10-capture-method.md)).
- **Auto-memory:** not captured with `--agent`. The docs say "project memory still load[s] through the normal message
  flow" ([subagents][sub-session]). So, as with `--system-prompt`, expect the `MEMORY.md` index without the
  `# Memory` instructions (inferred, [14](14-auto-memory.md)).

## Nested subagents

Documented ([subagents][sub-nested]):
- A subagent can spawn subagents "up to three layers below the main conversation".
- `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` sets the number of layers, and `1` turns nesting off.
- At the limit `Agent` is withheld. A fork at the limit keeps it, but it returns an error.
- In `-p` a spawning subagent waits only for foreground children.
- An `Agent(type)` allowlist works only for an `--agent` main thread.

Measured: a chain of foreground `general-purpose` subagents (`print-nested-agents`).

| Depth setting | Layer 1 | Layer 2 | Layer 3 |
|---|---|---|---|
| unset (3) | Agent tool | Agent tool | **no Agent tool** |
| `1` | **no Agent tool** | — | — |

Every layer runs on the same `general-purpose` prompt (5,320 chars), not the main one.

## Is `--agent` a replacement for a custom system prompt?

For the prompt itself, yes: the request is the one `--system-prompt` sends (measured). The differences:

| | `--system-prompt(-file)` | `--agent <custom>` |
|---|---|---|
| Prompt text | From the flag | From the agent definition |
| Bundles tools, model, effort, permission mode, hooks, MCP servers | No: separate flags | Yes (documented) |
| Default without a wrapper | No | Yes, with the `agent` setting (documented) |
| A different prompt for `-p` and interactive | Pick another file per run | One prompt per agent: a second agent and a manual choice |
| Agent list | Unchanged | Lists the agent itself |
| `skills:` preload | — | No effect for the main session |
| Built-in names | — | Change only the tools, not the prompt |

The source repo keeps `claude-pico` on `--system-prompt-file`, because it picks `general.md` or `print.md` by mode
(`pico-dev/prompts/README.md` there).

## Watch out with `claude-pico`

- `claude-pico [-p] --agent X` sends **our** prompt file, not `X`'s prompt. `X` still sets the agent list and the
  tools (measured: `print-agent-custom-system-prompt-file` with `print.md`, and
  `print-agent-custom-tools-system-prompt-file`), and the model unless `--model` is given (documented). The launcher
  prints a one-line warning.
- For `X`'s own prompt, run plain `claude [-p] --agent X`.
- With a built-in such as `Explore`, the prompt is the native one anyway. So `claude-pico --agent Explore` means our
  prompt with Explore's tools (no Agent, Edit or Write).

## Sources

- Evidence: [agents.md](../evidence/2.1.357/agents.md), [matrix.md](../evidence/2.1.357/matrix.md) (the
  `*-agent-*` rows)
- Docs: [subagents][sub-session], [CLI reference][cli]

[sub-session]: https://code.claude.com/docs/en/sub-agents#invoke-subagents-explicitly
[sub-skills]: https://code.claude.com/docs/en/sub-agents#preload-skills-into-subagents
[sub-mcp]: https://code.claude.com/docs/en/sub-agents#scope-mcp-servers-to-a-subagent
[sub-nested]: https://code.claude.com/docs/en/sub-agents#let-subagents-spawn-their-own-subagents
[cli]: https://code.claude.com/docs/en/cli-reference
