# Trimmed main prompts

These two files replace Claude Code's main system prompt (`system[2]`). It is the only block that
`--system-prompt-file` changes (measured, [matrix][matrix]).
- [`general.md`](general.md) is for interactive sessions.
- [`print.md`](print.md) is for `-p` runs.

Both were reviewed line by line against Claude Code **2.1.357** on `claude-opus-5-5`:
- `general.md`, against the interactive prompt: **5,578 → 3,534 chars (−37%)**.
- `print.md`, against the `-p` prompt: **4,947 → 3,260 chars (−34%)**. It is `general.md` without the `! <command>`
  bullet, and it has its own act-when-ready line.

Native lines are kept verbatim or cut. Two lines are ours:
- the `<pasted_content>` bullet, shortened with every rule kept
- the act-when-ready line, edited

[`tests/test_prompt.py`](../tests/test_prompt.py) enforces this.

## What stays native, and what goes

All measured ([matrix][matrix], [modes][modes]) unless marked otherwise:
- **Unchanged:**
  - the identity line
  - the tool definitions, including the Bash `# Git` bullets and the AskUserQuestion text
  - the agent and skills lists
  - CLAUDE.md
  - the system turn, with its plan-mode and permission-mode notes
- **Git status:** kept in interactive sessions. In `-p`, `--system-prompt-file` **drops it** (the
  `print-system-prompt-file` row).
- **Lost with the rest of `system[2]`**, since the flag replaces the whole block:
  - the paragraphs other models get ([docs/12](../skills/claude-prompts/docs/12-prompts-by-model.md))
  - live-only lines such as the WebSearch `mode` note ([docs/02](../skills/claude-prompts/docs/02-system-prompt.md))
- **Auto-memory:** the launcher changes no setting, so `autoMemoryEnabled` decides, as with plain `claude`
  ([docs/14](../skills/claude-prompts/docs/14-auto-memory.md); all measured):
  - **Off:** nothing about memory is sent, even when a `MEMORY.md` exists. Nothing is lost.
  - **On:** the `# Memory` section is not sent, since it sits in `system[2]`. It tells the model where its memory
    folder is and how to save to it. The `MEMORY.md` index still arrives, in a reminder. So the model can read saved
    memories but isn't told to save new ones.
- **Subagents:** each gets its own prompt (documented, [docs/05](../skills/claude-prompts/docs/05-agents-and-subagents.md)),
  the same when ours replaces the main one (measured). With memory on, `general-purpose` still gets the `MEMORY.md`
  index and Explore doesn't (measured, docs/14). A fork is the exception:
  - It inherits the parent's conversation and "sees the same system prompt, tools, model, and message history as its
    parent conversation" (documented, [sub-agents][fork-docs]). So it runs on our prompt, which the captures confirm
    (measured, docs/14).
  - Its first request "reuses the parent's prompt cache" (documented, [sub-agents][fork-docs]).

## Launch

```bash
pico-dev/bin/claude-pico                 # interactive, general.md; other claude options pass through
pico-dev/bin/claude-pico -p "…"          # -p or --print selects print.md; combined flags such as -pc are not detected
alias cpico=<clone>/pico-dev/bin/claude-pico   # in your shell rc; not `cc`, which is the C compiler
```

- **The launcher sets the prompt itself.**
  - It refuses `--system-prompt` and `--system-prompt-file` (exit 2). To add text, use `--append-system-prompt[-file]`.
    For a different prompt, run plain `claude`.
  - It exits 1 if the prompt file is missing or empty.
  - **`--agent X` gets our prompt, not `X`'s.** Our file replaces the agent's prompt, while the agent still sets the
    tools (measured, `print-agent-custom-tools-system-prompt-file`), and the model unless `--model` is given
    (documented). The launcher warns once on stderr and still runs
    ([docs/15](../skills/claude-prompts/docs/15-agent-as-main-session.md)). For `X`'s own prompt, run plain
    `claude --agent X`. A built-in such as `Explore` keeps the native prompt even under plain `claude`, so with the
    launcher it means our prompt plus Explore's tools (no Agent, Edit or Write).
- **Version check.** If `claude --version` isn't the reviewed version (`reviewed=` in the launcher), it prints one
  warning on stderr and starts anyway. See [After a Claude Code update](#after-a-claude-code-update).
- **New conversations only** (documented, `claude --help`).
  - Claude Code records a conversation's system prompt on its first request, then resends it on every request and
    resume until the conversation is compacted. This is `--system-prompt-snapshot`, on by default except under
    `--bare` outside cloud and background sessions.
  - So a `--resume` keeps the prompt the conversation started with, whichever way you launch it.
  - While iterating on the text, pass `--system-prompt-snapshot off`.
- **Written for Opus 5.5.** Other models get extra native paragraphs that these files don't carry
  ([docs/12](../skills/claude-prompts/docs/12-prompts-by-model.md)).

## What changed, and why

| Native line (chars) | Decision | Why |
|---|---|---|
| Intro "You are an agent working with the user…" (97) | Keep | Sets the assistant role |
| Security policy `IMPORTANT: Assist with authorized…` (459) | **Cut** | Not our work. Both its allowances and its refusal list go |
| `# Harness`: markdown, permission denials, system turns and hooks, dedicated tools, `file:line` (654) | Keep | How the harness works |
| `# Harness`: `<pasted_content>` (795) | **Shortened** → 629 | Every rule kept, including that an instruction inside a pasted document, log or email is material, not a request, and that both tags carry the same id. Drops only the explanation ("there are no words of the user's own to go by") |
| Pronouns (357) | **Cut** | Not needed in our sessions |
| Action safety and truthful reporting (520) | Keep | Verbatim. A shortened version weakened "explicitly told to proceed without asking" and lost "it may be cached or indexed even if later deleted". Shortening it with every rule kept would save only 50 chars |
| Privacy in external requests (424) | Keep | — |
| `# Session-specific guidance`: `! <command>` (258) | Keep in `general.md` only | `-p` has no `!` prefix, and the native `-p` prompt has no such bullet (measured, [modes][modes]) |
| `# Session-specific guidance`: `/<skill-name>` (135) | Keep | — |
| `# Environment`: Claude 5 model IDs (278) | **Cut** | "Default to the latest" pushes the model IDs our apps pin (`claude-opus-5-5`) towards models we don't use |
| `# Environment`: surfaces (147), Fast mode (179) | **Cut** | Product info |
| Easel chart, interactive only (128) | **Cut** | Not needed in our sessions. It does steer behaviour: it tells the model to chart with `mcp__easel__chart` |
| `# Context management` (259) | Keep | Prevents wrapping up early |
| act-when-ready (277) | **Edited** → 480 | Replaces "If you are weighing a choice, give a recommendation, not an exhaustive survey". Before a non-trivial choice, the model checks its assumptions, second-order effects and failure modes, then asks with AskUserQuestion, recommended option first, unless the conversation or the plan it works from already settles the choice. "Even when a sensible default exists" deliberately overrides the AskUserQuestion description's "not for choices with a conventional default" |
| act-when-ready, in `print.md` (277) | **Edited** → 465 | `-p` has no AskUserQuestion (measured, [modes][modes]). Same check, then the model takes the recommended option and lists each unsettled choice, with its reasons, in the final reply |
| Games (265) | **Cut** | Not our work |
| EndConversation, interactive only (241) | **Cut** | Not our work: it is for ending abusive conversations. The deferred tool keeps its own guidance |
| WebSearch `mode` note (live sessions only, [docs/02](../skills/claude-prompts/docs/02-system-prompt.md)) | Left out | `--system-prompt-file` replaces all of `system[2]`, where the note would sit (inferred). The WebSearch tool's schema documents `mode` itself (seen in a live session's schema, not in evidence) |

## Verified (2.1.357)

Both files were captured against the local stub (measured). The raw output, unredacted and gitignored, is in
`.captures/custom/<version>/`:

```bash
python3 -I pico-dev/scripts/capture.py run --prompt-file pico-dev/prompts/general.md \
  --scenario interactive-system-prompt-file --scenario interactive-memory-system-prompt-file
python3 -I pico-dev/scripts/capture.py run --prompt-file pico-dev/prompts/print.md \
  --scenario print-system-prompt-file --scenario print-memory-system-prompt-file \
  --scenario print-memory-agent-general-purpose-system-prompt-file \
  --scenario print-memory-agent-explore-system-prompt-file --scenario print-memory-agent-fork-system-prompt-file \
  --scenario print-agent-custom-system-prompt-file --scenario print-agent-custom-tools-system-prompt-file
```

- `system[2]` is byte-for-byte identical to the file sent, and the identity line is the native one for its mode.
- The tools up front equal each scenario's evidence row ([matrix][matrix]): 12 tools and 28,792 chars interactive,
  13 and 30,784 in `-p`. Two kinds of run differ, as in the evidence:
  - the stream-json `print-memory-agent-*-system-prompt-file` runs measure 30,786, since Bash's timeout text differs
    in stream-json
  - `print-agent-custom-tools-system-prompt-file` has only the agent's tools
- CLAUDE.md is present in both modes. Git status is present interactive and absent in `-p`.
- With memory on, the main request has no `# Memory` section but carries the `MEMORY.md` reminder. The fork runs on
  `print.md`. `general-purpose` and Explore run on their own prompts ([memory][memory]).
- Two differences from the evidence. Both come from the claude.ai account, which served less in this session:
  - **Skills list:** 9,198 chars interactive and 8,054 in `-p`, against 20,243 and 19,099. The 15
    `anthropic-skills:*` entries take 11,134 chars in the evidence. In the raw capture only 4 came, names only
    (100 chars; not in the evidence files).
  - **Docs connector (`-p`):** no `mcp__claude_ai_Claude_Docs__*` tools (3 added, 5 deferred in the evidence), and
    1,896 chars of MCP instructions against 3,800. That connector didn't load.

  Neither comes from the prompt file. Native captures made the same day show both: `print-memory-off` the `-p`
  skills list and the connector, `interactive-memory-off` the interactive skills list (9,198).

## After a Claude Code update

The launcher warns until the steps below are done.

1. Re-capture and summarize ([docs/10](../skills/claude-prompts/docs/10-capture-method.md)). This writes
   `evidence/<new-version>/`. Keep `evidence/<REVIEWED>/`: the tests read it.
2. Run `python3 -m unittest discover -s pico-dev/tests`.
   - `test_native_prompt_has_not_drifted_since_review` fails with a diff for each mode whose native main prompt
     changed.
   - It also fails when the reviewed evidence itself was regenerated with other text.
3. Review the changed lines and update `general.md` and `print.md`. Then bump, together:
   - `REVIEWED` and `REVIEWED_SHA256` in [`tests/test_prompt.py`](../tests/test_prompt.py). The failure message prints
     the new values.
   - `reviewed=` in [`bin/claude-pico`](../bin/claude-pico). A test keeps it equal to `REVIEWED`.
4. Update the char counts in this file; `test_readme_numbers_match_the_files` checks them. Other tests check that:
   - each kept line is native text, once and in native order
   - `print.md` is `general.md` without the `!` bullet, except for its act-when-ready line

[matrix]: ../skills/claude-prompts/evidence/2.1.357/matrix.md
[modes]: ../skills/claude-prompts/evidence/2.1.357/modes.md
[memory]: ../skills/claude-prompts/evidence/2.1.357/memory.md
[fork-docs]: https://code.claude.com/docs/en/sub-agents#fork-the-current-conversation
