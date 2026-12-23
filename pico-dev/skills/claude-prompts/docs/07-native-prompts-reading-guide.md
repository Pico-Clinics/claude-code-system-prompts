# 07 — Reading guide to Claude Code's native prompts

A curated path through the catalog (2,513 pages at `7d96f5b`): the pages worth reading to learn how Claude Code steers
the model. Tokens are the catalog's counts. For everything else, use the catalog README (`README.md` at the repo root,
or [online][catalog]).

## 1. Core behaviour and methodology

| Page | Tokens | Read it for |
|---|---|---|
| [harness] | 336 | One template serving several surfaces through variables; permission denials, hook feedback, system turns |
| [action-safety] | 161 | Dense safety contract: confirm outward or irreversible actions, look before deleting, report truthfully |
| [executing-actions] | 1,105 | The long version: reversibility, blast radius, concrete examples of risky actions |
| [act-when-ready] | 68 | Stop deliberating; recommend instead of surveying |
| [finish] | 785 | Finish the request without needless check-ins, keep the confirmations that matter |
| [autonomous] | 407 | Rules for unattended sessions |
| [outcome-first] | 691 | How to write user-facing updates |
| [doing-noadd] · [doing-ambitious] · [doing-se] | 73 · 47 · 104 | Older scope-discipline lines |

## 2. Agents and delegation

| Page | Tokens | Read it for |
|---|---|---|
| [explore] | 862 | A read-only specialist: hard prohibitions, speed hints, report-only output |
| [plan] | 1,066 | The Plan subagent: architect role, read-only, step-by-step plan output |
| [general-purpose] | 446 | "Complete the task fully—don't gold-plate, but don't leave it half-done" |
| [working-as-subagent] | 131 | The final report is the only channel back to the parent |
| [worker-fork] · [fork-usage] | 412 · 541 | Forks: inherit context, run one directive, never read fork output mid-flight |
| [agent-usage] | 4,966 | The full Agent tool description with every branch (briefing, background, isolation) |
| [delegation-cost] · [delegation-restraint] | 503 · 479 | When delegation pays for itself |

## 3. Plan mode

| Page | Tokens | Read it for |
|---|---|---|
| [plan-active] | 51 | The short "Entered plan mode… DO NOT write or edit any files yet" reminder |
| [plan-diskless] | 1,242 | Plan mode in a session without a local plan file: the plan goes to a Claude Doc or the reply. Its `## Plan Workflow` is the one 2.1.357 sends ([13](13-permission-modes.md)) |
| [plan-subagent] | 456 | Plan mode as seen by a subagent. Its `## Plan File Info` is the one 2.1.357 sends |
| [plan-phase4] | 238 | Final plan-writing instructions |
| [plan-reentry] · [plan-exited] · [plan-user-exit] | 220 · 57 · 182 | Entering and leaving plan mode |
| [plan-approval] | 360 | Only ExitPlanMode asks for approval (the interactive plan note's ending) |
| [tool-exitplan] · [tool-enterplan] · [tool-askuser] | 442 · 646 · 203 | The tools that drive plan mode |
| [ultraplan] · [ultraplan-mode] | 870 · 646 | Remote "ultraplan" variant |

## 4. Tools (how tool guidance is written)

| Page | Tokens | Read it for |
|---|---|---|
| [bash-git-commit] · [bash-pr] | 1,136 · 745 | Step-by-step git commit and PR workflows inside a tool description |
| [todowrite] | 2,037 | Task-list discipline, with examples |
| [webfetch] · [websearch] | 550 · 568 | Web tools and source citation |
| [edit] · [write] | 261 · 154 | Minimal, precise tool contracts |
| [deferred-reminder] | 121 | How deferred tools are announced |

## 5. Skills and slash commands

See [06](06-skills-and-slash-commands.md) for the full map. Best reads: [security-review] (3,881), [simplify] (677),
[batch] (1,524), [cr-low] (747), [loop-dynamic] (2,531), [init] (5,673).

## 6. Memory, CLAUDE.md and compaction

| Page | Tokens | Read it for |
|---|---|---|
| [summarization] | 1,125 | The conversation-compaction prompt |
| [recent-summary] · [no-tools-guard] | 750 · 168 | Partial summaries; keeping the summarizer from calling tools |
| [dream] | 992 | Multi-phase memory consolidation |
| [memory-attach] | 388 | Choosing which memory files to attach |
| [memory-building] | 58 | Why to build memory over time |
| [claude-md-creation] · [codebase-header] | 631 · 47 | Writing CLAUDE.md; how it is framed when injected |

## 7. Hooks, classifiers and autonomy

| Page | Tokens | Read it for |
|---|---|---|
| [agent-hook] · [hook-eval] · [hook-eval-stop] | 275 · 263 · 510 | LLM-evaluated hooks returning pass/fail |
| [auto-mode] | 244 | An older (2.1.139) "continuous execution" prompt: execute immediately, minimize interruptions. Not the 2.1.357 auto note, which starts with [stop-only] ([13](13-permission-modes.md)) |
| [security-monitor] | 10,528 | The action classifier for autonomous agents (largest agent prompt) |
| [loop-check] · [loop-persist] | 1,484 · 1,630 | Autonomous `/loop` ticks |

## 8. Small utility prompts

[session-title] (714), [agent-summary] (294), [away-summary] (73), [rename] (80): compact single-purpose prompts,
good models for your own helpers.

## 9. Output styles

[concise-style] (373), [style-intro] (153), [style-active] (102): how an output style replaces the opening line and
announces itself.

[catalog]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/README.md
[harness]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-harness-instructions.md
[action-safety]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-action-safety-and-truthful-reporting.md
[executing-actions]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-executing-actions-with-care.md
[act-when-ready]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-act-when-ready.md
[finish]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-finish-the-request-instead-of-stopping-early.md
[autonomous]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-autonomous-operation-guidelines.md
[outcome-first]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-outcome-first-communication-style.md
[doing-noadd]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-doing-tasks-no-unnecessary-additions.md
[doing-ambitious]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-doing-tasks-ambitious-tasks.md
[doing-se]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-doing-tasks-software-engineering-focus.md
[explore]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-explore.md
[plan]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-plan-mode-enhanced.md
[general-purpose]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-general-purpose.md
[working-as-subagent]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-working-as-a-subagent.md
[worker-fork]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-worker-fork.md
[fork-usage]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-fork-usage-guidelines.md
[agent-usage]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-agent-usage-notes.md
[delegation-cost]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-subagent-delegation-cost-guidance.md
[delegation-restraint]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-subagent-delegation-restraint.md
[plan-active]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-plan-mode-is-active.md
[plan-diskless]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-plan-mode-is-active-diskless-session.md
[plan-subagent]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-plan-mode-is-active-subagent.md
[plan-phase4]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-phase-four-of-plan-mode.md
[plan-reentry]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-plan-mode-re-entry.md
[plan-exited]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-exited-plan-mode.md
[plan-user-exit]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-user-controlled-plan-mode-exit.md
[plan-approval]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-plan-mode-approval-tool-enforcement.md
[tool-exitplan]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-exitplanmode.md
[tool-enterplan]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-enterplanmode-ambiguous-tasks.md
[tool-askuser]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-askuserquestion.md
[ultraplan]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-remote-plan-mode-ultraplan.md
[ultraplan-mode]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-ultraplan-mode.md
[bash-git-commit]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-bash-git-commit-instructions.md
[bash-pr]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-bash-pr-creation-instructions.md
[todowrite]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-todowrite.md
[webfetch]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-webfetch.md
[websearch]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-websearch.md
[edit]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-edit.md
[write]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/tool-description-write.md
[deferred-reminder]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-deferred-tools-available.md
[security-review]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-security-review-slash-command.md
[simplify]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-simplify-slash-command.md
[batch]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-batch-slash-command.md
[cr-low]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-code-review-part-2-low-effort-mode.md
[loop-dynamic]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-loop-slash-command-dynamic-mode.md
[init]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-init-claude-md-and-skill-setup-new-version.md
[summarization]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-conversation-summarization-with-additional-instructions.md
[recent-summary]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-recent-message-summarization.md
[no-tools-guard]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-summarization-no-tools-guard.md
[dream]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-dream-memory-consolidation.md
[memory-attach]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-determine-which-memory-files-to-attach.md
[memory-building]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-building-memory-across-conversations.md
[claude-md-creation]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-claude-md-creation.md
[codebase-header]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-codebase-and-user-instructions-header.md
[agent-hook]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-agent-hook.md
[hook-eval]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-hook-condition-evaluator.md
[hook-eval-stop]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-hook-condition-evaluator-stop.md
[auto-mode]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-auto-mode.md
[stop-only]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-stop-only-programs-you-started.md
[security-monitor]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-security-monitor-for-autonomous-agent-actions-first-part.md
[loop-check]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-autonomous-loop-check.md
[loop-persist]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-autonomous-loop-persistence-guidance-claude-code-loop-persistent.md
[session-title]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-coding-session-title-generator.md
[agent-summary]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-agent-summary-generation.md
[away-summary]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-away-summary-generation.md
[rename]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-rename-auto-generate-session-name.md
[concise-style]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-concise-output-style.md
[style-intro]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-interactive-agent-intro-output-style-conditional.md
[style-active]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-reminder-output-style-active.md
