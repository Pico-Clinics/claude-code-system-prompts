# 06 — Skills and slash commands

## Three kinds of `/command`

| Kind | Example | Who handles it | Reaches the model? | Source |
|---|---|---|---|---|
| **Built-in CLI command** | `/compact`, `/plugin` | The CLI: "Most built-in commands instead execute fixed logic directly" | Not through the Skill tool | documented ([slash commands][slash-doc]); not in evidence |
| **Skill** (bundled, user, project, plugin, MCP-served) | `/code-review`, `/simplify`, `/loop`, `/schedule`, `/claude-prompts` | The model, through the `Skill` tool | Yes: the skill's instructions load into the conversation | listing measured ([context-print](../evidence/2.1.357/context-print.md)) |
| **Built-in command listed as a skill** | `/init`, `/security-review` | The model can call them through `Skill`: both are in the 2.1.357 skills listing | Yes | measured; docs: "A few built-in commands are also available through the Skill tool, including `/init` and `/security-review`" ([slash-doc]) |

## How skills reach the model

1. **Listing.** The system turn carries "The following skills are available for use with the Skill tool:" with one
   `- name: description` line per skill. It is 19–20k chars in a full setup, **the largest piece of context**
   ([04](04-context-and-reminders.md)). The catalog has a separate header for MCP-served skills, "The skills below are
   served by MCP servers…" ([mcp-skills-header]); no capture contained it.
2. **Invocation rule** in the main prompt: "When the user types `/<skill-name>`, invoke it via Skill. Only use skills
   listed in the user-invocable skills section" ([02](02-system-prompt.md), row 7b).
3. **The `Skill` tool** (1,417 chars) is called with `skill` + `args`. The skill's instructions then load into the
   turn, or a background skill runs as an agent ([tools-print](../evidence/2.1.357/tools-print.md)).
4. **Frontmatter** controls this ([skills][skills-doc]): `description` (what the listing shows), `when_to_use`,
   `disable-model-invocation: true` (the model must not load it on its own), `user-invocable`, `allowed-tools`,
   `model`, `effort`, `context: fork`, `agent`, `arguments`, … Keep `SKILL.md` under 500 lines and link supporting
   files relatively.
5. **Discovery** ([skills][skills-doc]): `~/.claude/skills/<name>/SKILL.md` (every project),
   `.claude/skills/<name>/` in the start directory and its parents up to the repo root, a subdirectory's
   `.claude/skills/` only after a file there is read or edited, and plugins as `/plugin:skill`.

Turning skills off: `--disable-slash-commands` removes the listing **and** the invocation rule. Removing the `Skill`
tool (`--tools` without it) does too.

## Native skills in the catalog (`skill-*.md`, 120 pages at `7d96f5b`)

| Family | Pages | Largest page (tokens) | What it does |
|---|---|---|---|
| `code-review` | 27 | [cr-xhigh] (1,527) | `/code-review`: finder angles, effort levels, severity, ReportFindings, stacked branches |
| `steward` | 17 | [steward-feedback] (5,624) | `/steward` PR watch: passes, rules, stopping |
| `doctor` | 4 | [doctor] (11,886) | `/doctor` diagnostics |
| `init` | 1 | [init] (5,673) | `/init`: CLAUDE.md + skills/hooks onboarding |
| `eval` | 3 | [eval] (4,911) | eval-builder for code review / classifiers |
| `workflow` | 1 | [workflow] (4,895) | workflow authoring reference |
| `plugin` | 1 | [plugin-eval] (3,972) | `claude plugin eval` authoring interview |
| `generate` | 1 | [allowlist] (3,449) | `/fewer-permission-prompts` allowlist from transcripts |
| `loop` / `dynamic` / `schedule` | 6 / 2 / 1 | [loop-dynamic] (2,531) | `/loop` (fixed and self-paced) and cron scheduling |
| `run` / `verify` | 7 / 2 | [run-template] (1,596) | launch and drive the app; verify changes |
| `update-config` | 4 | [update-config] (1,755) | settings.json edits with verification |
| `claude-api` | 7 | [claude-api] (718) | Claude API / `ant` CLI guidance |
| others | — | — | `mod`, `design`, `artifact`, `send`, `setup`, `explain`, `team`, `stuck`, `insights`, `import` |

## Commands whose prompt the catalog stores as `agent-prompt-*`

The page prefix is the catalog's filing, not how 2.1.357 offers the command: `/security-review`, `/schedule`, `/init`,
`/code-review` and `/simplify` are in its skills listing ([context-print](../evidence/2.1.357/context-print.md));
`/batch`, `/btw` and `/rename` are not.

| Command | Page | Tokens |
|---|---|---|
| `/security-review` | [security-review] | 3,881 |
| `/schedule` | [schedule] | 3,763 |
| `/code-review` (parts 1–10, minimal, inline modes) | e.g. [cr-low], [cr-max] | 98–1,803 each |
| `/batch` | [batch] | 1,524 |
| `/simplify` | [simplify] | 677 |
| `/btw` | [btw] | 148 |
| `/rename` | [rename] | 80 |
| `/init` (CLAUDE.md writer) | [claude-md-creation] | 631 |

## Packaging your own skill (what this folder does)

A skill is a folder: `SKILL.md` plus supporting files. Copy it to `<repo>/.claude/skills/<name>/` or
`~/.claude/skills/<name>/`, and it shows up in the listing as `<name>: <description>`. In **this** repo `.claude/` is
gitignored, so the skill lives in `pico-dev/skills/` and gets copied in (see `pico-dev/README.md` in the source repo).

## Sources

- Evidence: [context-print](../evidence/2.1.357/context-print.md) (skills listing), [system-prompt-print](../evidence/2.1.357/system-prompt-print.md) (diff for `--disable-slash-commands`)
- Docs: [skills][skills-doc], [slash commands][slash-doc], [plugins][plugins-doc]

[skills-doc]: https://code.claude.com/docs/en/skills
[slash-doc]: https://code.claude.com/docs/en/slash-commands
[plugins-doc]: https://code.claude.com/docs/en/plugins
[mcp-skills-header]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/system-prompt-mcp-served-skills-list-header.md
[cr-xhigh]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-code-review-extra-high-bugs-and-conventions-mode.md
[steward-feedback]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-steward-git-only-host-feedback.md
[doctor]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-doctor-slash-command.md
[init]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-init-claude-md-and-skill-setup-new-version.md
[eval]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-eval-builder-code-review-instructions.md
[workflow]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-workflow-authoring-reference.md
[plugin-eval]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-plugin-eval-authoring-interview.md
[allowlist]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-generate-permission-allowlist-from-transcripts.md
[loop-dynamic]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-loop-slash-command-dynamic-mode.md
[run-template]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-run-skill-template.md
[update-config]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-update-config-7-step-verification-flow.md
[claude-api]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/skill-claude-api-managed-agents-onboarding-source-tier.md
[security-review]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-security-review-slash-command.md
[schedule]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-schedule-slash-command.md
[cr-low]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-code-review-part-2-low-effort-mode.md
[cr-max]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-code-review-part-3-extra-high-and-maximum-effort-modes.md
[batch]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-batch-slash-command.md
[simplify]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-simplify-slash-command.md
[btw]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-btw-side-question-with-read-only-tools.md
[rename]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-rename-auto-generate-session-name.md
[claude-md-creation]: https://github.com/Piebald-AI/claude-code-system-prompts/blob/7d96f5b59e290bee6718f8ca010e4bbfd7091ddb/system-prompts/agent-prompt-claude-md-creation.md
