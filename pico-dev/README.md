# pico-dev

Our additions to this fork of [Piebald-AI/claude-code-system-prompts](https://github.com/Piebald-AI/claude-code-system-prompts).
Everything we add lives in this folder, so upstream updates merge cleanly.

| Path | What |
|---|---|
| `skills/claude-prompts/` | **`/claude-prompts` skill**: how Claude Code builds its prompts, tools, agents, skills and context, with redacted evidence from real requests. Self-contained: copy the folder to use it elsewhere |
| `prompts/` | Our **trimmed main prompts**, reviewed line by line against the native ones: `general.md` for interactive sessions (37% shorter) and `print.md` for `-p` (34% shorter). See [prompts/README.md](prompts/README.md) |
| `bin/claude-pico` | Launcher: `claude --system-prompt-file prompts/general.md`, or `print.md` under `-p`/`--print`. Every other option passes through except `--system-prompt[-file]`. Warns when Claude Code isn't the reviewed version |
| `scripts/capture.py` | Captures the exact API requests `claude` sends, via a localhost stub (no request body reaches Anthropic; Claude Code's own telemetry isn't redirected), and writes redacted evidence |
| `tests/` | `python3 -m unittest discover -s pico-dev/tests` |
| `.captures/` | Raw, **unredacted** captures (gitignored); `capture.py run --prompt-file` writes to `.captures/custom/` |

## Use the skill in another repo

```bash
mkdir -p <other-repo>/.claude/skills
cp -R pico-dev/skills/claude-prompts <other-repo>/.claude/skills/
```

Then in that repo, `/claude-prompts <question>`, or just ask about Claude Code's prompts and Claude loads it when
relevant. For every project on this machine, copy it to `~/.claude/skills/` instead.

In **this** repo `.claude/` is gitignored by upstream's `.gitignore`, which is why the skill lives here rather than in
`.claude/skills/`.

## Refresh the evidence after a Claude Code update

Run it on a clean working tree, and don't edit files while it runs: the git status is part of every request.

```bash
python3 -I pico-dev/scripts/capture.py run         # ~4 minutes, 68 scenarios
python3 -I pico-dev/scripts/capture.py summarize   # → skills/claude-prompts/evidence/<version>/
```

See [docs/10-capture-method.md](skills/claude-prompts/docs/10-capture-method.md).

## Syncing with upstream

```bash
git fetch upstream && git switch main && git merge upstream/main && git push origin main
```

- Don't edit upstream-owned files: anything outside `pico-dev/` (root `README.md`, `CLAUDE.md`, `.gitignore`,
  `system-prompts/`, `tools/`, `CHANGELOG.md`, `COMPILED-PROMPT-CHANGES.md`, `DATA.md`, `LICENSE`). Keep all changes in
  `pico-dev/` so merges never conflict.
- Never use `gh repo sync --force`: it hard-resets the fork to upstream and deletes our commits. Plain `gh repo sync`
  refuses once `main` has our commits.
- `gh` in this clone defaults to the fork (`gh repo set-default Pico-Clinics/claude-code-system-prompts`). Still pass
  `--repo Pico-Clinics/claude-code-system-prompts` to `gh pr create` so a PR can't open against Piebald.
