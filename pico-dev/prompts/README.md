# Trimmed main prompt

[`general.md`](general.md) replaces Claude Code's main system prompt (`system[2]`, the only block that
`--system-prompt-file` changes). It is the interactive prompt of Claude Code **2.1.357** on `claude-opus-5-5`, reviewed
line by line: **5,579 → 2,978 chars (−47%)**. Native lines are kept verbatim or cut. Three are rewritten: two shortened
with every rule kept, and one edited.

Everything else in the request stays native: the identity line, tool definitions (including the Bash `# Git` bullets
and the AskUserQuestion text), the agent and skills lists, CLAUDE.md, git status, plan-mode and other reminders.
Subagents never receive the main prompt, so they are unaffected.

## Launch

```bash
pico-dev/bin/claude-pico                 # any claude option works: --resume, --model, -p "…", …
alias cpico=<clone>/pico-dev/bin/claude-pico   # in your shell rc; not `cc`, which is the C compiler
```

- **New conversations only.** Claude Code records a conversation's system prompt on its first request and reuses it
  on every resume until compaction (`--system-prompt-snapshot`, on by default). A `--resume` keeps the prompt the
  conversation started with, whichever way you launch it. Pass `--system-prompt-snapshot off` while iterating on the
  text.
- Written for interactive sessions on Opus 5.5. `-p` works too, though the `!` bullet doesn't apply there. Other models
  get their own extra paragraphs from the native prompt ([12](../skills/claude-prompts/docs/12-prompts-by-model.md)),
  and this file doesn't carry those.

## What changed, and why

| Native line (chars) | Decision | Why |
|---|---|---|
| Intro "You are an agent working with the user…" (97) | Keep | Sets the assistant role |
| Security policy `IMPORTANT: Assist with authorized…` (459) | **Cut** | Not our work |
| `# Harness`: markdown, permission denials, system turns and hooks, dedicated tools, `file:line` (654) | Keep | How the harness works |
| `# Harness`: `<pasted_content>` (795) | **Shortened** → 348 | Same rules, without the long explanation |
| Pronouns (357) | **Cut** | — |
| Action safety and truthful reporting (520) | **Shortened** → 376 | Same rules |
| Privacy in external requests (424) | Keep | — |
| `# Session-specific guidance`: `! <command>` (258), `/<skill-name>` (135) | Keep | — |
| `# Environment`: Claude 5 model IDs (278) | **Cut** | "Default to the latest" pushes the model IDs our apps pin (`claude-opus-5-5`) towards models we don't use |
| `# Environment`: surfaces (147), Fast mode (179), easel chart (128) | **Cut** | Product info, no behaviour |
| `# Context management` (259) | Keep | Prevents wrapping up early |
| act-when-ready (277) | **Edited** → 346 | Replaces "give a recommendation, not an exhaustive survey": non-trivial choices get assumptions, second-order effects and failure modes checked, then an AskUserQuestion with a reasoned recommendation |
| Games (265), EndConversation (241) | **Cut** | Not our work |
| WebSearch `mode` note (seen in live sessions only) | Left out | `--system-prompt-file` drops it; the WebSearch tool documents `mode` itself |

## Verified (2.1.357)

A capture of `claude --system-prompt-file general.md` against the stub
(`capture.py run --scenario interactive-system-prompt-file --prompt-file pico-dev/prompts/general.md`) shows:
- `system[2]` is byte-for-byte identical to `general.md`, and the identity line is unchanged.
- Compared with a default session captured at the same time, the tools (12, 29,073 chars), the system turn
  (20,986 chars) and the first user message (5,468 chars) are identical.

## After a Claude Code update

1. Re-capture and summarize ([docs/10](../skills/claude-prompts/docs/10-capture-method.md)). This writes
   `evidence/<new-version>/`.
2. `python3 -m unittest discover -s pico-dev/tests`: `test_native_prompt_has_not_drifted_since_review` fails with
   a diff if the native main prompt changed.
3. Review the changed lines, update `general.md`, then set `REVIEWED` in
   [`tests/test_prompt.py`](../tests/test_prompt.py) to the new version. That test also checks that every unchanged
   line in `general.md` is still verbatim native text.
