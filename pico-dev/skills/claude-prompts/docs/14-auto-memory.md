# 14 — Auto-memory: what reaches the model

Measured on Claude Code 2.1.357, `claude-opus-5-5`, in the `*-memory*` scenarios
([evidence/2.1.357/memory.md](../evidence/2.1.357/memory.md)). Each run sets auto-memory on or off with its own flag
settings and points it at a new folder holding a one-line `MEMORY.md` index, which links to one topic file. The user's
own setting and memory files play no part.

These scenarios were captured later than the rest of the 2.1.357 evidence, and that session got less from the claude.ai
account: the claude.ai Docs connector didn't load, and fewer skills came. So in
[matrix.md](../evidence/2.1.357/matrix.md) their skills list (8,054 chars in `-p` and 9,198 interactive, against
19,099 and 20,243) and deferred tools are smaller than in the other rows. The raw capture shows only 4 of the 15
`anthropic-skills:*` entries, with names only (not in the evidence files). Memory doesn't cause this:
`print-memory-off` and `interactive-memory-off` show the same.

## On or off

- **The setting decides** (documented, [memory][memory-auto]):
  - `autoMemoryEnabled` in settings. The `/memory` toggle writes it to `~/.claude/settings.json`.
  - `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` turns it off.
  - It is on by default in local sessions.
- **Off sends nothing**, even with a non-empty `MEMORY.md` (measured). There is no `# Memory` section and no reminder,
  and `system[2]` equals the default capture byte for byte (`print-memory-off`, `interactive-memory-off`).
- **Replacing the prompt doesn't turn it off** (measured). `--system-prompt` and `--system-prompt-file` remove only
  the `# Memory` section, because it sits in `system[2]`. The `MEMORY.md` reminder still arrives (below).
- **Leaving out user settings can turn it on.** With `--setting-sources project` or `""`, a `false` kept in user
  settings no longer applies, so memory comes back on (measured, [08](08-cli-flags-and-overrides.md)).

## What memory on adds to the main agent

`-p` and interactive send the same text. The two captures differ only in the folder path (measured).

| Part | Where | Chars | With the prompt replaced |
|---|---|---|---|
| `# Memory` section: the folder path, one fact per file with frontmatter, the `MEMORY.md` pointer line, and what to save and what not | `system[2]`, after `# Session-specific guidance`, before `# Environment` | 2,747 here (2,767 with the default `~/.claude/projects/<slug>/memory/` path, [02](02-system-prompt.md)) | **Not sent** |
| `MEMORY.md` index: "Auto-memory is shown below. Contents of `<folder>` (user's auto-memory…)", each line quoted with `> ` | A `<system-reminder>` in the first user message, after CLAUDE.md (`auto-memory` part) | 316 for one index line | **Still sent** |
| Topic files | Not sent at start. Claude reads them on demand (documented, [memory][memory-how]) | — | Same |
| Tools | None added: memory uses Read, Write and Edit, and the tool definitions equal `print-default`'s | — | Same |

So with a replaced prompt and memory on, the model still gets the index and the folder path, and can Read topic
files. It isn't told how to save memories or in what format (measured). Apart from the reminder's own header, no text
in the request is about auto-memory. To keep saving, put your own instructions in the prompt (inferred). The native
text is in [memory.md](../evidence/2.1.357/memory.md#the--memory-section-print-memory).

## Subagents

Captured in `-p` (stream-json). The stub answers the main agent's first request with an Agent call, then captures the
subagent's first request, which Claude Code marks `cc_is_subagent=true` in `system[0]` (measured).

| Subagent | Its `system[2]` | `# Memory` section | `MEMORY.md` index | Read / Write / Edit |
|---|---|---|---|---|
| `general-purpose` | Its own (5,320 chars), the same when the main prompt is replaced | No | **Yes**, the same reminder | All three |
| `Explore` | Its own (3,639 chars) | No | No | Read only, of 7 tools (below) |
| `fork` | The parent's, byte for byte, so with `--system-prompt-file` it runs on that file | Only if the parent has it | Yes, in the history it inherits | All three |

- **Explore's tools.** Its agent-list entry gives it "All tools except Agent, …, Edit, Write, NotebookEdit", which
  leaves Bash in ([context-print](../evidence/2.1.357/context-print.md)). Run as the main session it loses Agent,
  Edit and Write and keeps Bash (`print-agent-explore`, [agents.md](../evidence/2.1.357/agents.md)). The evidence
  doesn't list the subagent's 7 tools. The raw capture has Bash among them (not in the evidence files).
- **Not documented.** The docs' list of what a non-fork subagent starts with (its own prompt, the task, CLAUDE.md,
  git status, preloaded skills, a sibling roster) doesn't mention auto-memory ([subagents][sub-startup]). Yet
  `general-purpose` gets the index (measured).
- **Forks** see "the same system prompt, tools, model, and message history as its parent conversation"
  (documented, [subagents][sub-fork]).
- **Subagent memory is separate.** A custom subagent's `memory` frontmatter field gives it a folder of its own, such
  as `~/.claude/agent-memory/<name>/`. Its system prompt then holds memory instructions and that folder's `MEMORY.md`,
  and Read, Write and Edit are added (documented, [subagents][sub-memory]; not captured). With auto-memory off, the
  field has no effect.
- **Not captured:** subagents in interactive sessions, since the step scenarios that reply run in `-p` only.

## Sources

- Evidence: [memory.md](../evidence/2.1.357/memory.md), [matrix.md](../evidence/2.1.357/matrix.md) (the
  `*-memory*` rows)
- Docs: [memory][memory-auto], [subagents][sub-startup]

[memory-auto]: https://code.claude.com/docs/en/memory#enable-or-disable-auto-memory
[memory-how]: https://code.claude.com/docs/en/memory#how-it-works
[sub-startup]: https://code.claude.com/docs/en/sub-agents#what-loads-at-startup
[sub-fork]: https://code.claude.com/docs/en/sub-agents#fork-the-current-conversation
[sub-memory]: https://code.claude.com/docs/en/sub-agents#enable-persistent-memory
