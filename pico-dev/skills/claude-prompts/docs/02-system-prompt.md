# 02 — The main system prompt (`system[2]`), section by section

This is the only block `--system-prompt` replaces. Verbatim text:
[interactive](../evidence/2.1.357/system-prompt-interactive.md) · [print](../evidence/2.1.357/system-prompt-print.md).
Live order in Claude Code 2.1.357 on `claude-opus-5-5`; other models add or drop paragraphs
([12](12-prompts-by-model.md)). "Repo" links point to the template in the Piebald catalog (2.1.350); "live only"
means no catalog page holds that text.

## Sections in live order

| # | Section (first words) | Chars | Modes | Condition | Repo source |
|---|---|---|---|---|---|
| 1 | "You are an agent working with the user toward their goals…" | 97 | both | No output style set | [intro], also the `OPENING` of [harness] |
| 2 | "IMPORTANT: Assist with authorized security testing…" | 459 | both | always | [cyber] |
| 3 | `# Harness`: Markdown display, permission denials, system turns and hooks, `<pasted_content>`, prefer dedicated tools, `file:line` refs | 1,464 | both | always; the Markdown and `file:line` bullets are dropped for subagents | [harness] (the pasted-content bullet is a variable, live only) |
| 4 | "When you use a pronoun for someone…" (they/them) | 357 | both | always | [pronouns] |
| 5 | "For actions that are hard to reverse or outward-facing, confirm first…" | 520 | both | every model except Opus 5.6 and Sonnet 5.6, which get it without the "confirm first" sentence ([12](12-prompts-by-model.md)) | [action-safety] |
| 6 | "You must treat information you learn about the user… as private" | 424 | both | always | [privacy] |
| 7 | `# Session-specific guidance`: `! <command>` bullet | 259 | interactive | interactive only | live only |
| 7b | `# Session-specific guidance`: "When the user types `/<skill-name>`, invoke it via Skill…" | 163 | both | Skill tool present **and** slash commands enabled; dropped by `--exclude-dynamic-system-prompt-sections` | variant of [skill-in-script] |
| — | `# Memory`: where the memory folder is and how to save to it | 2,767 | both | auto-memory on (the capturing machine's `autoMemoryEnabled: false` removed it). The `MEMORY.md` index itself comes in a reminder, which `--system-prompt` keeps ([14](14-auto-memory.md)) | live only; related: [memory-building] |
| 8 | `# Environment`: Claude 5 model IDs; CLI/desktop/web/IDE surfaces; Fast mode | 620 | both | always; the Fast mode line is dropped by `--exclude-dynamic-system-prompt-sections` (not moved: it appears nowhere else in the request) | live only; model-family wording also in [fable-identity] |
| 8b | "If a tool named mcp__easel__chart is available, call it…" (closes the `# Environment` block) | 129 | interactive | feature-gated; missing from the first interactive session after a `-p` run ([10](10-capture-method.md)) | live only |
| 9 | `# Context management`: "you don't need to wrap up early" | 280 | both | always | live only; announced as "Context management (lean rewrite)" in the [changelog] (2.1.301), whose 2.1.326 entry records the removal of the whole lean-rewrite set |
| 10 | "When you have enough information to act, act…" | 277 | both | always | [act-when-ready] |
| 11 | "Do build original games… Don't build a recreation…" | 265 | both | Opus 5.5 and Fable 5.2 only; Sonnet 5.6 gets a different games paragraph ([12](12-prompts-by-model.md)) | [games] |
| 12 | "EndConversation (deferred tool): for sustained user abuse…" | 241 | interactive | EndConversation is deferred (not on Haiku 5.5) | live only; tool text in [endconv] |
| — | Paragraphs only some models get: training-limits note, image and video rules, Fable 5.2 identity, "Finishing work", Haiku 5.5 completion guidance… | 0–4,500 | both | the session's model | [12](12-prompts-by-model.md) |

Totals on Opus 5.5: print 4,947 chars (~1.2k tokens), interactive 5,578 (~1.4k tokens). Other models: 4,680–10,062
([12](12-prompts-by-model.md)).

### Lines seen in a live session but not in the capture

A long-running interactive session on 2.1.356 also showed lines like the `ultrareview` explanation ([ultra]), a note that
WebSearch takes a `mode`, and a parallel-tool-call note (compare [parallel]). They depend on session state (tools
loaded, features enabled), so expect a session's prompt to differ from the capture in such small details.

## What the template variables tell you

[harness] shows how one template serves several surfaces: `OPENING` picks one of two intros (output style or default)
and, for subagents, drops the Markdown and `file:line` bullets. `CYBER_RISK_INSTRUCTION` inserts section 2,
`EXPLAINS_SYSTEM_TURNS` switches between "system turns" and `<system-reminder>` wording, and `PASTED_CONTENT_SENTENCE`
adds the pasted-content bullet. Catalog pages show **all** branches; the capture shows the branch your session
actually takes.

## Alternatives in the catalog that the live prompt doesn't use

Useful raw material for custom prompts. Older, more verbose sections from the pre-"lean" prompt. (The catalog's
"lean rewrite" pages were a feature-gated set of alternates added in 2.1.301; the [changelog]'s 2.1.326 entry records
the removal of the whole set, 23 prompts.)

| Page | Tokens | Gist |
|---|---|---|
| [executing-actions] | 1,105 | Reversibility and blast radius, with examples of risky actions; don't bypass safety checks |
| [doing-se] | 104 | Interpret vague requests as software-engineering tasks |
| [doing-noadd] | 73 | Don't add features, refactors or "improvements" beyond the ask |
| [doing-ambitious] | 47 | Allow ambitious tasks; defer to the user on scope |
| [tone-short] | 16 | "Your responses should be short and concise." |
| [system-section] | — | Older long form of the permission and system-reminder bullets |
| [finish] | 785 | Finish the request instead of stopping early, keep confirming hard-to-reverse actions |
| [autonomous] | 407 | Autonomous sessions: proceed on reversible work, stop for destructive or scope changes |
| [outcome-first] | 691 | Outcome-first, readable user updates |
| [focus-short] | 91 | Focus mode: only the final text reaches the user |
| [concise-style] | 373 | Built-in Concise output style |

## Practical consequences

- Replacing the prompt drops sections 1–12. Per the docs, that includes "tool guidance and safety instructions"
  ([system prompt flags][cli-sp]). Tool guidance mostly lives in tool descriptions, which stay ([03](03-tools.md)).
- The safety-relevant sections are 2, 3 (permission denials, hook feedback), 5, and 6. Sections 7–12 are environment-
  or product-specific.
- The identity line (`system[1]`) is not in `system[2]` and survives any replacement ([01](01-request-anatomy.md)).

## Sources

- Evidence: [system-prompt-interactive](../evidence/2.1.357/system-prompt-interactive.md) and
  [system-prompt-print](../evidence/2.1.357/system-prompt-print.md), including per-flag diffs
- Docs: [system prompt flags][cli-sp], [memory][memory-doc], [output styles][styles-doc]

[intro]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-agent-intro-collaborative-goals.md
[harness]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-harness-instructions.md
[cyber]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-censoring-assistance-with-malicious-activities.md
[pronouns]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-pronouns-when-unspecified.md
[action-safety]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-action-safety-and-truthful-reporting.md
[privacy]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-privacy-in-external-requests.md
[skill-in-script]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-invoking-a-skill-in-a-script.md
[memory-building]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-building-memory-across-conversations.md
[fable-identity]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-claude-fable-5-2-model-identity.md
[changelog]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/CHANGELOG.md
[act-when-ready]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-act-when-ready.md
[games]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-original-games.md
[endconv]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-endconversation-two-call-confirmation.md
[ultra]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-explain-code-review-ultra.md
[parallel]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-parallel-tool-call-note-part-of-tool-usage-policy.md
[executing-actions]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-executing-actions-with-care.md
[doing-se]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-doing-tasks-software-engineering-focus.md
[doing-noadd]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-doing-tasks-no-unnecessary-additions.md
[doing-ambitious]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-doing-tasks-ambitious-tasks.md
[tone-short]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-tone-and-style-concise-output-short.md
[system-section]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-system-section.md
[finish]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-finish-the-request-instead-of-stopping-early.md
[autonomous]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-autonomous-operation-guidelines.md
[outcome-first]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-outcome-first-communication-style.md
[focus-short]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-focus-mode-short-form.md
[concise-style]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-concise-output-style.md
[cli-sp]: https://code.claude.com/docs/en/cli-reference#system-prompt-flags
[memory-doc]: https://code.claude.com/docs/en/memory
[styles-doc]: https://code.claude.com/docs/en/output-styles
