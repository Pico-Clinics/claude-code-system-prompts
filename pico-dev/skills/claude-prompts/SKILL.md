---
name: claude-prompts
description: Knowledge base on how Claude Code builds what the model receives — system prompt sections, tool definitions, deferred tools, agents and subagent prompts, skills and slash commands, CLAUDE.md, auto-memory and other injected context, the CLI flags that change them (--system-prompt, --append-system-prompt, --agent, --tools, --bare, --setting-sources…), what each permission mode adds (plan, auto, bypassPermissions, acceptEdits, dontAsk, manual) and what switching mode mid-session sends, and how all of it differs between -p and interactive mode and between models (Opus, Sonnet, Haiku, Fable). Use when answering questions about Claude Code's prompts, tools, agents, skills or flags, or when writing a custom or minimal system prompt for Claude Code agents. Backed by captured requests from Claude Code 2.1.357 and the Piebald prompt catalog.
---

# Claude Code prompt knowledge

Measured on **Claude Code 2.1.357** (captured 2026-12-23, `claude-opus-5-5` plus five other models, macOS). Docs are in `docs/` and the
redacted raw evidence in `evidence/2.1.357/`, both next to this file.

## Key facts

1. A request = `system[]` (billing header, identity line, **main prompt ~5k chars**) + `tools[]` (~30k chars) +
   `messages[]` (reminders ~5k, plus a mid-conversation `role: "system"` turn ~33k). The main prompt is ~7% of it.
2. `--system-prompt` / `--system-prompt-file` replace **only** the main prompt. The identity line, tools, skills list,
   agent list, MCP instructions, CLAUDE.md and environment all stay. Git status is dropped in `-p` only.
3. Tool descriptions travel in the API `tools` parameter, not in the system prompt. Many tools are **deferred**: name
   only, schema loaded on demand via ToolSearch.
4. The biggest single piece of context is the **skills list** (~19k chars). Remove it with `--disable-slash-commands`.
5. Subagents get **their own** system prompt (built-in or your agent file's body), not the main one. A fork is the
   exception: it runs on the parent's, a `--system-prompt-file` included. `--agent <custom>` runs the whole session
   on the agent's body. That's the same request `--system-prompt` sends, except the agent lists itself as a
   subagent. A built-in name changes only the tools, and `--system-prompt(-file)` beats the agent's prompt. Subagents
   nest up to three layers.
6. The identity line changes by mode ("You are Claude Code, Anthropic's official CLI for Claude." interactive, "You
   are a Claude agent, built on Anthropic's Claude Agent SDK." `-p`) and can't be removed.
7. `--tools X` restricts built-ins only (in `-p` you get exactly those; interactive also keeps `EndConversation`).
   Without ToolSearch nothing can be deferred, so MCP tools load in full; use `--strict-mcp-config` for those.
8. Dropping user settings (`--setting-sources`) can **add** prompt text: auto-memory defaults on (+2.7k chars).
   With memory on, `--system-prompt` drops its `# Memory` instructions but not the `MEMORY.md` index, which comes in a
   reminder. `general-purpose` subagents get the index too, Explore doesn't, and forks get the parent's prompt.
9. `--bare` is the smallest request (~0.9k tokens) but needs an API key, and tool descriptions shrink to one line.
10. The Piebald catalog (2.1.350) matches the core prompt sentences but lags on newer text (e.g. Bash 1/13 lines).
    Trust `evidence/` for what is sent now, and the catalog for variants and history.
11. `-p` vs interactive: nothing tells a `-p` model it is non-interactive. `AskUserQuestion`, plan-mode tools and
    `EndConversation` are simply absent. The prompt still says "confirm first" / "ask the user", and in plan mode
    "Ask the user with AskUserQuestion", which is impossible in `-p`.
12. The main prompt differs by **model**: same flags, only `--model` changed, up to ~4.5k chars longer than Opus 5.5's
    (Sonnet 5.5's is 267 shorter). Opus 5.6 and Sonnet 5.6 lose the "confirm first" sentence and gain image/video
    rules. Haiku 5.5 gets "finish the request" guidance. Fable 5.2 gets its identity, "Finishing work" and memory-notes
    sections. In the default mode, tool definitions are the same. The context differs only in the model line, the
    Co-Authored-By name and, on interactive Haiku 5.5, a missing `EndConversation`. Effort differs (from settings).
    As of 2.1.357 there is no Haiku 5.6. The catalog has most of this text; only its change notes (2.1.354 for the
    5.6 models, 2.1.293 for Haiku 5.5) say which model gets some of it.
13. **Permission modes** never change `system[2]`. At start-up, plan (~2k chars, every model) and auto (a one-line
    note) add a note to the system turn; manual, acceptEdits and dontAsk add nothing where captured. On Opus 5.5 / 5.6
    only, bypass and auto also get a "use Bash" paragraph (for bypass that is the whole note), and the Bash tool loses
    its "avoid `cat`/`head`/…" bullet. Mid-session (stream-json `set_permission_mode`, even mid-turn), nothing is
    re-sent: entering or leaving plan, and entering bypass, **appends** a note.
    - Switching into bypass needs `--allow-dangerously-skip-permissions` at start (else a `control_response` error).
    - An accepted switch into bypass appends the bypass note (Opus 5.5: the "use Bash" paragraph) but keeps the
      tools: Bash keeps the "avoid `cat`/`head`" bullet a bypass start removes.

## Where to look

| Question | Read |
|---|---|
| What exactly is sent, in what order, cached how? | [docs/01-request-anatomy.md](docs/01-request-anatomy.md) |
| Which sections make up the default system prompt, and where do they come from? | [docs/02-system-prompt.md](docs/02-system-prompt.md) |
| Where do tool descriptions live? Deferred tools? MCP tools? | [docs/03-tools.md](docs/03-tools.md) |
| What else is injected (env, CLAUDE.md, skills/agent lists, git status, attribution)? | [docs/04-context-and-reminders.md](docs/04-context-and-reminders.md) |
| How do subagents get prompts? Built-in agents? Custom agents? | [docs/05-agents-and-subagents.md](docs/05-agents-and-subagents.md) |
| Skills vs slash commands vs built-in commands; native skills | [docs/06-skills-and-slash-commands.md](docs/06-skills-and-slash-commands.md) |
| Which native prompts are worth reading (plan mode, agents, tools, methodology, hooks and classifiers, compaction, output styles)? | [docs/07-native-prompts-reading-guide.md](docs/07-native-prompts-reading-guide.md) |
| What does each CLI flag remove or keep, and how big is the result? | [docs/08-cli-flags-and-overrides.md](docs/08-cli-flags-and-overrides.md) |
| How is the Piebald catalog organised? How does this fork stay in sync? | [docs/09-this-repo.md](docs/09-this-repo.md) |
| How to re-capture after a Claude Code update | [docs/10-capture-method.md](docs/10-capture-method.md) |
| What differs in `-p` (headless/SDK) vs interactive? AskUserQuestion, plan mode, background runs | [docs/11-print-vs-interactive.md](docs/11-print-vs-interactive.md) |
| Is the prompt different for Opus 5.5 / 5.6, Sonnet, Haiku, Fable? Effort per model? | [docs/12-prompts-by-model.md](docs/12-prompts-by-model.md) |
| What does each permission mode (plan, auto, bypassPermissions, acceptEdits, dontAsk) add? What happens when the mode changes mid-session, or a message arrives mid-run? | [docs/13-permission-modes.md](docs/13-permission-modes.md) |
| Is auto-memory on, what does it add, and what survives `--system-prompt`? Do subagents get `MEMORY.md`? | [docs/14-auto-memory.md](docs/14-auto-memory.md) |
| What does `claude --agent X` send, against `--system-prompt`? Skills and MCP under it? Can subagents spawn subagents? | [docs/15-agent-as-main-session.md](docs/15-agent-as-main-session.md) |
| Raw numbers and verbatim text | [evidence/2.1.357/matrix.md](evidence/2.1.357/matrix.md), [modes.md](evidence/2.1.357/modes.md), [models.md](evidence/2.1.357/models.md), [permission-modes.md](evidence/2.1.357/permission-modes.md), [memory.md](evidence/2.1.357/memory.md), [agents.md](evidence/2.1.357/agents.md), `system-prompt-*.md`, `context-*.md`, `tools-*.md` |

## Rules when answering from this skill

- Name the version: facts are for 2.1.357 unless re-captured. If `claude --version` is newer, say so; small details
  (lines, sizes, tool lists) may have changed.
- Separate **measured** (evidence) from **documented** (linked docs) from **catalog** (Piebald pages, possibly
  older). The docs mark which is which.
- Captures reflect one machine's settings, plugins and MCP servers. Another setup will differ in the context parts.
- Never paste unredacted capture content (emails, account ids, home paths, CLAUDE.md bodies) into public places.
