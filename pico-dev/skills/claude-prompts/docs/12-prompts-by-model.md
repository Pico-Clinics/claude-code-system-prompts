# 12 — Prompts by model (Opus, Sonnet, Haiku, Fable)

**Short answer (measured, 2.1.357):** yes, the prompt differs by model. With the same CLI, machine, settings and flags,
changing only `--model` changes `system[2]` by up to ~4.5k characters. In the default mode everything else stays
byte-identical: identity line, tool definitions, skills list, agent list, MCP instructions, CLAUDE.md. The exceptions
are the model line, the attribution name, effort, and two small Haiku items. In `bypassPermissions` and `auto` the Bash
description differs by model too ([13](13-permission-modes.md)).

**As of 2.1.357 there is no Haiku 5.6.** The [models overview][models] lists Fable 5.2, Opus 5.6 / 5.5, Sonnet 5.6 /
5.5 and Haiku 5.5 as current (documented). Claude Code's own `# Environment` section names the same latest four:
Fable 5.2, Opus 5.6, Sonnet 5.6, Haiku 5.5 (measured). This doc compares Haiku 5.5.

Evidence: [models.md](../evidence/2.1.357/models.md) has the presence table and the full text of every paragraph under
the P-numbers used below. The baseline is Opus 5.5.

## What each model gets in `system[2]` (measured, `-p` and interactive)

| Model | Chars `-p` / interactive | Added vs Opus 5.5 | Dropped vs Opus 5.5 |
|---|---|---|---|
| Opus 5.5 | 4,947 / 5,578 | — (baseline) | — |
| Opus 5.6 | 5,613 / 6,244 | P3 action safety **without** "confirm first"; P4 AI-development training note naming Opus 5.6; P5 image and video rules (no sexual visual content, no realistic edits of real people) | P1 action safety with "For actions that are hard to reverse or outward-facing, confirm first…"; P2 "Do build original games…" |
| Sonnet 5.6 | 6,785 / 7,416 | P3, P5 as Opus 5.6; P6 training note naming Sonnet 5.6; P7 "make an original game instead" (games **and characters**); P8 "The user knows their situation better than you do…": state a concern once, then do the work in full | P1, P2 |
| Sonnet 5.5 | 4,680 / 5,311 | — | P2 |
| Haiku 5.5 | 7,472 / 7,860 | P9–P13 "finish the request" guidance (~2.8k): effort doesn't shrink the task, don't end the turn early, ask only when you can't name the likely reading, working-tree edits aren't hard-to-reverse actions, finish what isn't blocked | P2; interactive: also the `EndConversation` note, and `EndConversation` isn't deferred |
| Fable 5.2 | 9,431 / 10,062 | P14 Fable 5.2 identity (Mythos-class tier, shares a model with Mythos 5.2); P15 training note (Fable and Mythos 5.2); P16 `# Finishing work`; P17 "Edit works without a prior Read inside the working directory" (overrides the Edit tool description); P18–P23 `# Memory, notes and feedback` | — |

Each model adds and drops the same paragraphs in `-p` and interactive mode ([models.md](../evidence/2.1.357/models.md),
"Same per-model changes in both modes?"). Haiku 5.5's missing `EndConversation` note is the only extra difference, and
that note exists only in interactive mode.

## What else changes (measured)

| Item | Varies by model? |
|---|---|
| Model line in the system turn | Yes: "You are powered by the model named Opus 5.6. The exact model ID is claude-opus-5-6. Assistant knowledge cutoff is October 2026." The cutoff is October 2026 for Opus 5.6 and Sonnet 5.6, June 2026 for the rest |
| Attribution reminder | Yes: `Co-Authored-By: Claude <model name>` |
| `output_config.effort` | Comes from settings, not the prompt. Here: Opus 5.5 `xhigh`, Opus 5.6 `high`, Sonnet 5.5 `xhigh` (this machine's `modelSettings.<id>.effortLevel`). Models without an `effortLevel` there got `medium`, even though top-level `effortLevel` is `high`: Sonnet 5.6 has no `modelSettings` entry, and the Haiku 5.5 and Fable 5.2 entries hold other keys only. With no settings files, Opus 5.5 got `medium` too (`print-setting-sources-none`) |
| `anthropic-beta` | Haiku 5.5 only: no `fallback-credit-2026-06-01` |
| `thinking`, `max_tokens` | No: adaptive (`omitted` in plain `-p`, `updates` interactive and with `-p --input-format stream-json`), 128000 for all |
| Permission-mode note, Bash description | Only when started in `bypassPermissions` or `auto`: Opus 5.5 and 5.6 get an extra "use Bash for small edits" paragraph, and the Bash bullet against `cat`/`sed` is dropped ([13](13-permission-modes.md)) |
| Identity line, tool definitions, skills, agent types, MCP, CLAUDE.md, user context | No, in the default mode: byte-identical. Exception: interactive Haiku 5.5's deferred list has no `EndConversation` |

The `code-review` skill description names models ("On Fable and on Opus 5.5 or later, … nits and bugs that predate the
change are left out"). The description itself is the same for every model.

## Can you tell from the catalog?

Partly (catalog). The pages store each piece once, **without the condition that selects it**. Some conditions are in
the change notes: the `## 2.1.354` section of [compiled] quotes the package's model table for the 5.6 models.

| Difference | Text in the catalog? | Model condition in the catalog? |
|---|---|---|
| Fable identity (P14) | Yes: [fable52], also [fable51] and [fable5] | By page name |
| Training note (P4, P6, P15) | Only the Fable/Mythos 5.2 wording, in [training] | [compiled] 2.1.354: the note "now covers Opus 5.6 and Sonnet 5.6 too" and drops the "less confidence" clause (as P4/P6 do) |
| P5 (image and video rules) | No page | [compiled] 2.1.354: "Editing photos of people", listed "for both 5.6 models" |
| P8 ("The user knows their situation…") | No page | [compiled] 2.1.354: "declining legitimate work fails the user", listed "for Sonnet 5.6" |
| Games paragraphs (P2, P7) | [games] and [games-chars] | P7: [compiled] 2.1.354 lists Sonnet 5.6. P2: none |
| P3 (action safety without "confirm first") | Whole, inside [action-safety] (P1 minus its first sentence) | None |
| Haiku 5.5 guidance (P9–P13) | [finish] | Only the [changelog] (2.1.293) says it is "feature-gated Haiku 5.5" |
| Finishing work, Edit without Read, memory notes (P16–P23) | [work] and [memnotes] | None marks them as Fable-only |

So read the catalog for wording and history, and capture to learn which model gets what.

## Observe it yourself

```bash
python3 -I pico-dev/scripts/capture.py run --scenario print-default --scenario print-model-opus-5-6
python3 -I pico-dev/scripts/capture.py summarize      # → evidence/<ver>/models.md
```

- The models compared are `MODELS` in `capture.py`; add an ID there to compare it too. The stub never checks the model,
  so you can capture IDs your plan can't run.
- The stub sees what Claude Code sends. Anything the API adds on the server side is invisible here.
- Subagent prompts were not compared by model.

## Consequences for custom prompts

- `--system-prompt` replaces the model-specific paragraphs too. Replacing it on Fable 5.2 drops its identity and the
  Edit-without-Read note. On Opus 5.6 or Sonnet 5.6 it drops the image and video rules.
- Opus 5.6 and Sonnet 5.6 have no "confirm first" sentence in `system[2]`. Add your own if your agent needs it.
- A "reproduce the original" profile must be built per model, not once.

## Sources

- Evidence: [models.md](../evidence/2.1.357/models.md), [matrix.md](../evidence/2.1.357/matrix.md) (`*-model-*` rows)
- Docs: [models overview][models]
- Catalog: pages above, pinned to upstream `7d96f5b`

[models]: https://platform.claude.com/docs/en/models/overview
[fable52]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-claude-fable-5-2-model-identity.md
[fable51]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-claude-fable-5-1-model-identity.md
[fable5]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-claude-fable-5-model-identity.md
[training]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-ai-development-training-limits.md
[action-safety]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-action-safety-and-truthful-reporting.md
[compiled]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/COMPILED-PROMPT-CHANGES.md
[finish]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-finish-the-request-instead-of-stopping-early.md
[work]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-work-completion-and-direct-editing.md
[memnotes]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-memory-notes-and-feedback-rules.md
[games]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-original-games.md
[games-chars]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-original-games-and-characters.md
[changelog]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/CHANGELOG.md
