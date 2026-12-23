# 09 — The upstream catalog (Piebald-AI/claude-code-system-prompts)

## What it is

A catalog of Claude Code's prompt text, maintained by Piebald AI (not Anthropic) ([repo][upstream]). Through 2.1.337
the pages were extracted from the npm package's bundled JavaScript. From 2.1.339 the Linux x64 build is compiled ahead
of time, so 2.1.350 is a **reconstruction**, with change notes up to 2.1.354. A page's `ccVersion` is the build that
was checked, not necessarily the first release with that text. Absence from the catalog doesn't prove removal.

## Layout

Counts are at the pinned commit `7d96f5b`.

| Path | Content |
|---|---|
| `system-prompts/` | 2,513 pages, one prompt piece each |
| `README.md` | The catalog: every page with name, token count (Sonnet 4.6 tokenizer, body only) and one-line description |
| `CHANGELOG.md` | Per-version prompt changes through 2.1.350 (5.4k lines); `**NEW:**` marks new pages |
| `COMPILED-PROMPT-CHANGES.md` | Selected changes for 2.1.339–2.1.354 (compiled builds) |
| `DATA.md` | Index of the 656 `data-*` pages: settings, SDK schema fields, reference data |
| `tools/updatePrompts.js`, `tools/promptMarkdownUtils.mjs` | Extraction and rendering scripts (token counts need `ANTHROPIC_API_KEY`) |

| Prefix | Pages | What it holds |
|---|---|---|
| `system-reminder-` | 853 | Text injected mid-conversation (reminders, system turns, notices) |
| `data-` | 656 | Settings and SDK field descriptions, reference data |
| `system-prompt-` | 368 | Main-prompt sections and helper system prompts |
| `tool-description-` | 308 | Tool descriptions and their fragments |
| `agent-prompt-` | 143 | Subagent and utility-agent prompts (Explore, Plan, summarizer, `/code-review` parts, …) |
| `skill-` | 120 | Bundled skill text (`/code-review`, `/steward`, `/loop`, …) |
| `tool-parameter-` | 65 | Individual tool parameter descriptions |

## Page format

```markdown
<!--
name: "System Prompt: Harness instructions"
description: "…"
ccVersion: "2.1.350"
variables:
  - "OPENING"
  - "CYBER_RISK_INSTRUCTION"
agentMetadata:          # agent pages only: agentType, model, tools, …
-->
${OPENING === "subagent" ? "" : "…"}   ← template: every branch shown
```

`${…}` names are often editorial: the maintainers' names for values the program fills in. One page shows **all**
branches; which branch a session takes is only visible in a capture ([10](10-capture-method.md)).

## Using it efficiently

- **Find where a live sentence comes from**: `grep -rlF "<first ~40 chars>" system-prompts/`. If nothing matches,
  the text is either newer than the catalog or assembled from variables.
- **See how a piece evolved**: search `CHANGELOG.md` / `COMPILED-PROMPT-CHANGES.md` for the page name.
- **Browse a family**: `ls system-prompts | grep '^agent-prompt-'`, or the README section for that type.
- **Read JSON-ish data**: the `data-*` pages are Markdown; DATA.md is the index.

## Drift: catalog vs live (2.1.350 vs 2.1.357)

- Main prompt: every core sentence matches a page. `# Environment`, `# Context management`, the session-specific
  bullets and most system-turn headers are live only ([02](02-system-prompt.md), [04](04-context-and-reminders.md)).
  The deferred-tools header, the "MCP servers are still connecting" note, the MCP-served skills header and auto
  mode's "Stop only the programs that you started" line do have pages ([04](04-context-and-reminders.md),
  [06](06-skills-and-slash-commands.md)).
- Tools: most are covered, but `Bash` only 1 of its 13 longer lines ([03](03-tools.md)).
- So: use `evidence/` for **what is sent now**, and the catalog for **variants and history**.

## Customising Claude Code with it

- **Replace or append via flags** (portable, supported): build a prompt from catalog pieces and pass it with
  `--system-prompt-file` / `--append-system-prompt-file` ([08](08-cli-flags-and-overrides.md)).
- **Patch individual pieces** with [tweakcc]. The README says this works for versions with bundled JavaScript; Linux
  x64 builds are compiled from 2.1.339. Not verified for macOS 2.1.357.

## This fork: staying in sync

Fork `Pico-Clinics/claude-code-system-prompts`, upstream `Piebald-AI/…`. Our files live only in `pico-dev/`, so
upstream merges don't conflict:

```bash
git fetch upstream && git switch main && git merge upstream/main && git push origin main
```

Never run `gh repo sync --force` on the fork: it hard-resets to upstream and drops our commits. Plain `gh repo sync` only
fast-forwards ([GitHub: syncing a fork][gh-sync]).

[upstream]: https://github.com/Piebald-AI/claude-code-system-prompts
[tweakcc]: https://github.com/Piebald-AI/tweakcc
[gh-sync]: https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/working-with-forks/syncing-a-fork
