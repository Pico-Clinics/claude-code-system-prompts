# pico-dev conventions

- All our work stays inside `pico-dev/`. Never modify upstream-owned files: anything outside `pico-dev/` (root
  `README.md`, `CLAUDE.md`, `.gitignore`, `system-prompts/`, `tools/`, `CHANGELOG.md`, `COMPILED-PROMPT-CHANGES.md`,
  `DATA.md`, `LICENSE`).
- The fork is **public**: committed files must not contain emails, account/device/session ids, home paths, the local
  username or CLAUDE.md bodies. Run `python3 -I pico-dev/scripts/capture.py check-leaks pico-dev` before committing.
  It flags emails, UUIDs (account and session ids), 64-hex device ids, home and temp paths, `-Users-<name>` slugs,
  `Git user:` names and the local username, in every file under the given paths except `.captures/` and
  `__pycache__/`, and fails on a missing path. It cannot recognise CLAUDE.md bodies: check those by eye.
- `.captures/` holds unredacted raw requests: never commit, paste or upload it.
- Evidence under `skills/claude-prompts/evidence/<version>/` is generated. Change `scripts/capture.py` and re-run
  `summarize` rather than hand-editing it.
- Docs cite the catalog with permalinks pinned to upstream commit `7d96f5b59e290bee6718f8ca010e4bbfd7091ddb`, so they
  work after the skill is copied elsewhere. The tests check that every cited SHA is the pinned one and that every
  cited file exists at that commit: verify a new path with `git cat-file -e 7d96f5b59e290bee6718f8ca010e4bbfd7091ddb:<path>`.
- Keep docs short and structured, and mark each claim as measured (evidence), documented (official docs) or catalog.
- Tests: `python3 -m unittest discover -s pico-dev/tests`. Scripts: stdlib only, run with `python3 -I`.
- PRs target the fork: `gh pr create --repo Pico-Clinics/claude-code-system-prompts --base main`.
