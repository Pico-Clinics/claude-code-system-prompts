"""Tests for the trimmed main prompt (pico-dev/prompts/general.md) and its launcher (pico-dev/bin/claude-pico).

Run: python3 -m unittest discover -s pico-dev/tests
"""

from __future__ import annotations

import difflib
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

PICO_DEV = Path(__file__).resolve().parent.parent
PROMPT = PICO_DEV / "prompts" / "general.md"
LAUNCHER = PICO_DEV / "bin" / "claude-pico"
EVIDENCE = PICO_DEV / "skills" / "claude-prompts" / "evidence"

# The Claude Code version whose interactive main prompt general.md was reviewed against, line by line. After
# re-capturing a newer version, re-review the lines the drift test shows, update general.md, then bump this.
REVIEWED = "2.1.357"
# Lines of general.md that are ours (shortened or edited), so they don't appear in the native prompt.
REWRITTEN = (" - Text inside <pasted_content> tags", "For hard-to-reverse or outward-facing actions",
             "When you have enough information to act, act.")


def native_prompt(version: str) -> str:
    """The interactive `system[2]` text recorded in evidence/<version>/system-prompt-interactive.md."""
    text = (EVIDENCE / version / "system-prompt-interactive.md").read_text(encoding="utf-8")
    m = re.search(r"## `system\[2\]`.*?```text\n(.*?)```", text, re.S)
    if m is None:
        raise AssertionError(f"no system[2] block in evidence/{version}/system-prompt-interactive.md")
    return m.group(1)


def version_key(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


class PromptTests(unittest.TestCase):
    def test_native_lines_are_verbatim(self) -> None:
        native = set(native_prompt(REVIEWED).split("\n"))
        for line in PROMPT.read_text(encoding="utf-8").split("\n"):
            if line and not line.startswith(REWRITTEN):
                with self.subTest(line[:60]):
                    self.assertIn(line, native)

    def test_every_rewritten_line_is_present_once(self) -> None:
        lines = PROMPT.read_text(encoding="utf-8").split("\n")
        for prefix in REWRITTEN:
            with self.subTest(prefix):
                self.assertEqual(sum(line.startswith(prefix) for line in lines), 1)

    def test_native_prompt_has_not_drifted_since_review(self) -> None:
        versions = [p.name for p in EVIDENCE.iterdir() if p.is_dir() and re.fullmatch(r"\d+\.\d+\.\d+", p.name)]
        self.assertIn(REVIEWED, versions, "the reviewed evidence folder is missing")
        latest = max(versions, key=version_key)
        if latest == REVIEWED:
            return
        old, new = native_prompt(REVIEWED), native_prompt(latest)
        diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), REVIEWED, latest))
        self.assertEqual(old, new, f"the native main prompt changed in {latest}; re-review prompts/general.md "
                                   f"against these lines, then set REVIEWED = {latest!r}:\n{diff}")


class LauncherTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        bindir = self.tmp / "bin"
        bindir.mkdir()
        fake = bindir / "claude"  # a stand-in that records its arguments, each NUL-terminated
        fake.write_text(f'#!/usr/bin/env bash\nprintf "%s\\0" "$@" > "{self.tmp / "argv"}"\n')
        fake.chmod(0o755)
        self.env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}

    def launch(self, launcher: Path, *args: str) -> list[str]:
        subprocess.run([str(launcher), *args], env=self.env, check=True, timeout=10)
        return (self.tmp / "argv").read_bytes().decode().split("\0")[:-1]

    def test_passes_the_prompt_file_and_every_argument(self) -> None:
        args = ["--model", "opus", "two words", "--resume"]
        got = self.launch(LAUNCHER, *args)
        self.assertEqual(got[0], "--system-prompt-file")
        self.assertEqual(Path(got[1]).resolve(), PROMPT)
        self.assertEqual(got[2:], args)

    def test_finds_the_prompt_when_started_through_a_symlink(self) -> None:
        link = self.tmp / "claude-pico"
        link.symlink_to(LAUNCHER)
        self.assertEqual(Path(self.launch(link)[1]).resolve(), PROMPT)


if __name__ == "__main__":
    unittest.main()
