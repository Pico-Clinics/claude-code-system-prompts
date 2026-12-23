"""Tests for the trimmed main prompts (pico-dev/prompts/general.md, and print.md for -p) and their launcher
(pico-dev/bin/claude-pico).

Run: python3 -m unittest discover -s pico-dev/tests
"""

from __future__ import annotations

import difflib
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PICO_DEV = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PICO_DEV / "scripts"))

import capture as cap  # noqa: E402  # pyright: ignore[reportMissingImports]

PROMPT = PICO_DEV / "prompts" / "general.md"
PRINT = PICO_DEV / "prompts" / "print.md"
MODES = {"interactive": PROMPT, "print": PRINT}  # evidence mode -> our prompt for it
README = PICO_DEV / "prompts" / "README.md"
LAUNCHER = PICO_DEV / "bin" / "claude-pico"
EVIDENCE = PICO_DEV / "skills" / "claude-prompts" / "evidence"

# The Claude Code version whose native main prompts general.md and print.md were reviewed against, line by line, and
# per mode the sha16() of that native prompt as native_prompt() reads it. After re-capturing a newer version, re-review
# the lines the drift test shows and update both files, then bump REVIEWED, the REVIEWED_SHA256 values the failure
# messages print, and `reviewed=` in bin/claude-pico together.
REVIEWED = "2.1.357"
REVIEWED_SHA256 = {"interactive": "a497538a15b69694", "print": "5e01c13f50a30d31"}
ACT = "When you have enough information to act, act."  # print.md's may differ: -p has no AskUserQuestion
BANG = " - If you need the user to run a shell command themselves"  # the `! <command>` bullet, left out of print.md
# Lines of general.md and print.md that are ours (shortened or edited), so they don't appear in the native prompt.
REWRITTEN = (" - Text inside <pasted_content> tags", ACT)
# A `system[2]` block as capture.py's fence() writes it: three backticks, or four when the text contains three.
SYSTEM2_RE = re.compile(r"^## `system\[2\]`[^\n]*\n\n(`{3,})text\n(.*?)\n\1\n", re.M | re.S)
README_HEADER_RE = re.compile(r"\*\*([\d,]+) → ([\d,]+) chars \([−-](\d+)%\)\*\*")
README_CELL_RE = re.compile(r"^\|.*\*\*(?:Shortened|Edited)\*\* → ([\d,]+)", re.M)


def native_prompt(version: str, mode: str = "interactive", evidence: Path = EVIDENCE) -> str:
    """The `system[2]` text recorded in <evidence>/<version>/system-prompt-<mode>.md."""
    text = (evidence / version / f"system-prompt-{mode}.md").read_text(encoding="utf-8")
    m = SYSTEM2_RE.search(text)
    if m is None:
        raise AssertionError(f"no system[2] block in evidence/{version}/system-prompt-{mode}.md")
    return m.group(2)


def sha16(text: str) -> str:
    """The first 16 hex digits of the sha256: enough to pin a text, and short of the 40-hex runs capture.py redacts."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def version_key(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def check_native_prompt(evidence: Path, mode: str, reviewed: str = REVIEWED, sha: str | None = None) -> None:
    """Fail if the reviewed version's evidence for `mode` was regenerated with other text (`sha` defaults to the
    pinned REVIEWED_SHA256), or if the newest version's differs from it."""
    versions = [p.name for p in evidence.iterdir() if p.is_dir() and re.fullmatch(r"\d+\.\d+\.\d+", p.name)]
    if reviewed not in versions:
        raise AssertionError(f"the reviewed evidence folder {reviewed} is missing")
    ours, pin = f"prompts/{MODES[mode].name}", f"REVIEWED_SHA256[{mode!r}]"
    old = native_prompt(reviewed, mode, evidence)
    if sha16(old) != (sha or REVIEWED_SHA256[mode]):
        raise AssertionError(f"the reviewed {mode} evidence changed: its system[2] no longer matches {pin}. Run git "
                             f"diff -- '{evidence / reviewed / f'system-prompt-{mode}.md'}', re-review {ours} against "
                             f"it, then set {pin} = {sha16(old)!r}")
    latest = max(versions, key=version_key)
    new = native_prompt(latest, mode, evidence)
    if new != old:
        diff = "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), reviewed, latest))
        raise AssertionError(f"the native {mode} main prompt changed in {latest}; re-review {ours} against these "
                             f"lines, then set REVIEWED = {latest!r}, {pin} = {sha16(new)!r} and reviewed= in "
                             f"bin/claude-pico:\n{diff}")


def kept_line_problems(prompt: str, native: str) -> list[str]:
    """Kept lines of `prompt` (non-blank, not REWRITTEN) that aren't native lines, repeat, or break native order."""
    order = [line for line in native.split("\n") if line]
    problems: list[str] = []
    seen: set[str] = set()
    i = 0  # kept lines must be a subsequence of `order`: each is looked for after the previous one's match
    for line in prompt.split("\n"):
        if not line or line.startswith(REWRITTEN):
            continue
        if line in seen:
            problems.append(f"duplicate: {line[:60]!r}")
        elif line not in order:
            problems.append(f"not native: {line[:60]!r}")
        elif line not in order[i:]:
            problems.append(f"out of native order: {line[:60]!r}")
        else:
            i = order.index(line, i) + 1
        seen.add(line)
    return problems


def write_evidence(root: Path, version: str, main_prompt: str, mode: str = "interactive") -> None:
    """<root>/<version>/system-prompt-<mode>.md, laid out as capture.py's render_system() writes it."""
    out = [f"# System prompt — {mode} mode, Claude Code {version}", ""]
    for i, text in enumerate(("billing", "You are Claude Code.", main_prompt)):
        out += [f"## `system[{i}]` — {cap.chars(len(text))} chars, cache_control `null`", "", cap.fence(text), ""]
    out += ["## What flags change in these blocks", "", cap.fence("```diff\n-a\n+b\n```"), ""]
    (root / version).mkdir(parents=True, exist_ok=True)
    (root / version / f"system-prompt-{mode}.md").write_text("\n".join(out), encoding="utf-8")


class PromptTests(unittest.TestCase):
    def test_kept_lines_are_native_once_and_in_native_order(self) -> None:
        for mode, path in MODES.items():
            with self.subTest(path.name):
                problems = kept_line_problems(path.read_text(encoding="utf-8"), native_prompt(REVIEWED, mode))
                self.assertEqual(problems, [], "\n".join(problems))

    def test_every_rewritten_line_is_present_once(self) -> None:
        for path in MODES.values():
            lines = path.read_text(encoding="utf-8").split("\n")
            for prefix in REWRITTEN:
                with self.subTest(f"{path.name}: {prefix}"):
                    self.assertEqual(sum(line.startswith(prefix) for line in lines), 1)

    def test_print_md_is_general_md_without_the_bang_bullet(self) -> None:
        general = PROMPT.read_text(encoding="utf-8").split("\n")
        self.assertEqual(sum(line.startswith(BANG) for line in general), 1, "general.md's `! <command>` bullet")

        def masked(lines: list[str]) -> list[str]:  # the act-when-ready line is the one that may differ
            return [ACT if line.startswith(ACT) else line for line in lines]

        self.assertEqual(masked(PRINT.read_text(encoding="utf-8").split("\n")),
                         masked([line for line in general if not line.startswith(BANG)]))

    def test_native_prompt_has_not_drifted_since_review(self) -> None:
        for mode in MODES:
            with self.subTest(mode):
                check_native_prompt(EVIDENCE, mode)

    def test_readme_numbers_match_the_files(self) -> None:
        readme = README.read_text(encoding="utf-8")
        texts = {mode: path.read_text(encoding="utf-8") for mode, path in MODES.items()}
        headers = []  # "**N → M chars (−P%)**": interactive native → general.md, then print native → print.md
        for mode, text in texts.items():
            native = len(native_prompt(REVIEWED, mode))
            headers.append((f"{native:,}", f"{len(text):,}", str(round(100 * (native - len(text)) / native))))
        general = texts["interactive"].split("\n")
        known = set(general)
        cells = [len(line) for line in general if line.startswith(REWRITTEN)]  # then print.md's lines of its own
        cells += [len(line) for line in texts["print"].split("\n") if line and line not in known]
        with self.subTest("headers"):
            self.assertEqual(README_HEADER_RE.findall(readme), headers)
        with self.subTest("Shortened/Edited cells"):
            self.assertEqual(README_CELL_RE.findall(readme), [f"{n:,}" for n in cells])


class KeptLineTests(unittest.TestCase):
    NATIVE = "Intro.\n\n# A\n - a1\n - a2\n\n# B\n - b1\n\nLast."

    def test_accepts_native_lines_in_order_with_cuts_and_rewrites(self) -> None:
        prompt = f"Intro.\n\n# A\n - a2\n{REWRITTEN[0]}, ours.\n\n# B\n\nLast.\n"
        self.assertEqual(kept_line_problems(prompt, self.NATIVE), [])

    def test_rejects_a_bullet_moved_under_another_header(self) -> None:
        prompt = "Intro.\n\n# A\n - a1\n\n# B\n - b1\n - a2\n"
        self.assertEqual(kept_line_problems(prompt, self.NATIVE), ["out of native order: ' - a2'"])

    def test_rejects_a_duplicated_paragraph(self) -> None:
        self.assertEqual(kept_line_problems("Intro.\n\nLast.\n\nLast.\n", self.NATIVE), ["duplicate: 'Last.'"])

    def test_rejects_an_edited_line(self) -> None:
        self.assertEqual(kept_line_problems("Intro!\n", self.NATIVE), ["not native: 'Intro!'"])


class EvidenceTests(unittest.TestCase):
    """native_prompt() and check_native_prompt() on temporary evidence folders."""
    OLD = "# A\n - one\n - two\n\nEnd."
    FENCED = "Intro.\n\n```markdown\n# Title\n```\n\nAfter the fence."

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def check(self, reviewed: str, versions: dict[str, str], mode: str = "interactive") -> None:
        for version, text in versions.items():
            write_evidence(self.root, version, text, mode)
        check_native_prompt(self.root, mode, reviewed, sha16(versions[reviewed]))

    def test_reads_the_whole_block_past_an_inner_fence(self) -> None:
        write_evidence(self.root, "9.9.9", self.FENCED)
        self.assertEqual(native_prompt("9.9.9", "interactive", self.root), self.FENCED)

    def test_each_mode_reads_its_own_file(self) -> None:
        write_evidence(self.root, "9.9.9", self.OLD, "interactive")
        write_evidence(self.root, "9.9.9", self.FENCED, "print")
        self.assertEqual(native_prompt("9.9.9", "print", self.root), self.FENCED)

    def test_a_change_after_an_inner_fence_is_drift(self) -> None:
        with self.assertRaisesRegex(AssertionError, "REVIEWED = '2.1.358'"):
            self.check("2.1.357", {"2.1.357": self.FENCED, "2.1.358": self.FENCED + " More."})

    def test_a_changed_line_in_a_newer_version_fails_with_the_diff(self) -> None:
        with self.assertRaises(AssertionError) as cm:
            self.check("2.1.357", {"2.1.357": self.OLD, "2.1.358": self.OLD.replace(" - two", " - 2")})
        self.assertIn("REVIEWED = '2.1.358'", str(cm.exception))
        self.assertIn("\n- - two\n+ - 2\n", str(cm.exception))

    def test_print_drift_names_print_md_and_its_pin(self) -> None:
        new = self.OLD.replace(" - two", " - 2")
        with self.assertRaisesRegex(AssertionError, rf"prompts/print\.md.*REVIEWED_SHA256\['print'\] = '{sha16(new)}'"):
            self.check("2.1.357", {"2.1.357": self.OLD, "2.1.358": new}, "print")

    def test_an_unchanged_newer_version_passes(self) -> None:
        self.check("2.1.357", {"2.1.357": self.OLD, "2.1.358": self.OLD})

    def test_versions_compare_as_numbers(self) -> None:
        with self.assertRaisesRegex(AssertionError, "REVIEWED = '2.1.1000'"):
            self.check("2.1.999", {"2.1.999": self.OLD, "2.1.1000": self.OLD + " More."})

    def test_regenerated_reviewed_evidence_fails(self) -> None:
        for mode in MODES:
            write_evidence(self.root, "2.1.357", self.OLD, mode)
            with self.subTest(mode), self.assertRaisesRegex(
                    AssertionError, rf"reviewed {mode} evidence changed.*git diff -- '.*2\.1\.357/system-prompt-{mode}"
                                    rf"\.md'.*= '{sha16(self.OLD)}'"):
                check_native_prompt(self.root, mode, "2.1.357", sha16(self.OLD + " More."))


class LauncherTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.argv = self.tmp / "argv"
        self.bindir = self.tmp / "bin"
        self.bindir.mkdir()
        # A stand-in claude. It answers the launcher's `claude --version` with $FAKE_CLAUDE_VERSION (failing when
        # that's empty) and otherwise records its arguments, each NUL-terminated.
        fake = self.bindir / "claude"
        fake.write_text('#!/usr/bin/env bash\n'
                        'if [[ $* == --version ]]; then [[ -n $FAKE_CLAUDE_VERSION ]] && echo "$FAKE_CLAUDE_VERSION '
                        '(Claude Code)"; exit; fi\n'
                        f'printf "%s\\0" "$@" > "{self.argv}"\n')
        fake.chmod(0o755)
        self.env = {**os.environ, "PATH": f"{self.bindir}{os.pathsep}{os.environ['PATH']}",
                    "FAKE_CLAUDE_VERSION": REVIEWED}

    def run_launcher(self, launcher: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([str(launcher), *args], env={**self.env, **env}, capture_output=True, text=True,
                              timeout=10)

    def recorded(self) -> list[str]:
        return self.argv.read_bytes().decode().split("\0")[:-1]

    def launch(self, launcher: Path, *args: str) -> list[str]:
        r = self.run_launcher(launcher, *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.recorded()

    def refused(self, launcher: Path, *args: str, code: int) -> str:
        r = self.run_launcher(launcher, *args)
        self.assertEqual(r.returncode, code, r.stderr)
        self.assertFalse(self.argv.exists(), "claude ran")
        return r.stderr

    def clone(self, prompt: str | None) -> Path:
        """claude-pico copied into tmp/"my clone"/pico-dev/bin, with a prompts/general.md of `prompt` unless None."""
        root = self.tmp / "my clone" / "pico-dev"
        (root / "bin").mkdir(parents=True)
        shutil.copy2(LAUNCHER, root / "bin" / "claude-pico")
        if prompt is not None:
            (root / "prompts").mkdir()
            (root / "prompts" / "general.md").write_text(prompt, encoding="utf-8")
        return root / "bin" / "claude-pico"

    def test_passes_the_prompt_file_and_every_argument(self) -> None:
        args = ["--model", "opus", "two words", "--resume"]
        got = self.launch(LAUNCHER, *args)
        self.assertEqual(got[0], "--system-prompt-file")
        self.assertEqual(Path(got[1]).resolve(), PROMPT)
        self.assertEqual(got[2:], args)

    def test_print_flag_anywhere_selects_print_md(self) -> None:
        for args in (["-p"], ["--print"], ["--model", "opus", "-p", "hi"], ["hi", "--print"]):
            with self.subTest(args):
                got = self.launch(LAUNCHER, *args)
                self.assertEqual((Path(got[1]).resolve(), got[2:]), (PRINT, args))

    def test_a_prompt_mentioning_p_selects_general_md(self) -> None:
        self.assertEqual(Path(self.launch(LAUNCHER, "explain -p usage")[1]).resolve(), PROMPT)

    def test_finds_the_prompt_when_started_through_a_symlink(self) -> None:
        link = self.tmp / "claude-pico"
        link.symlink_to(LAUNCHER)
        self.assertEqual(Path(self.launch(link)[1]).resolve(), PROMPT)

    def test_works_from_a_clone_path_with_a_space(self) -> None:
        got = self.launch(self.clone(PROMPT.read_text(encoding="utf-8")), "--model", "opus")
        self.assertEqual(Path(got[1]).resolve(), (self.tmp / "my clone/pico-dev/prompts/general.md").resolve())
        self.assertEqual(got[2:], ["--model", "opus"])

    def test_stops_when_realpath_is_missing(self) -> None:
        for tool in ("bash", "dirname"):  # dirname too: the old launcher's outer dirname hid realpath's failure
            (self.bindir / tool).symlink_to(shutil.which(tool) or tool)
        r = self.run_launcher(LAUNCHER, PATH=str(self.bindir))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("realpath", r.stderr)
        self.assertFalse(self.argv.exists(), "claude ran")

    def test_stops_when_the_prompt_is_missing(self) -> None:
        self.assertIn("prompt file not found", self.refused(self.clone(None), code=1))

    def test_stops_when_print_md_is_missing_under_p(self) -> None:
        err = self.refused(self.clone(PROMPT.read_text(encoding="utf-8")), "-p", "hi", code=1)
        self.assertIn("prompt file not found", err)
        self.assertIn("print.md", err)

    def test_stops_when_the_prompt_is_empty(self) -> None:
        self.assertIn("prompt file is empty", self.refused(self.clone(""), code=1))

    def test_refuses_options_that_set_the_system_prompt(self) -> None:
        for args in (["--system-prompt", "x"], ["--system-prompt=x"], ["--system-prompt-file", "f"],
                     ["--system-prompt-file=f"], ["--model", "opus", "--system-prompt", "x"]):
            with self.subTest(args):
                self.assertIn("--append-system-prompt", self.refused(LAUNCHER, *args, code=2))

    def test_passes_append_system_prompt_through(self) -> None:
        for args in (["--append-system-prompt", "x"], ["--append-system-prompt=x"],
                     ["--append-system-prompt-file", "f"]):
            with self.subTest(args):
                self.assertEqual(self.launch(LAUNCHER, *args)[2:], args)

    def test_agent_warns_once_and_still_runs(self) -> None:
        for args, file in ((["--agent", "reviewer"], "general.md"), (["--agent=reviewer"], "general.md"),
                           (["-p", "--agent", "Explore", "hi"], "print.md")):
            with self.subTest(args):
                r = self.run_launcher(LAUNCHER, *args)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
                self.assertIn(f"--agent: {file} replaces the agent's own prompt", r.stderr)
                self.assertIn("native main prompt", r.stderr)  # built-ins have no prompt of their own to restore
                self.assertEqual(self.recorded()[2:], args)

    def test_repeated_agent_warns_once(self) -> None:
        args = ["--agent", "a", "--agent", "b"]
        r = self.run_launcher(LAUNCHER, *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
        self.assertEqual(r.stderr.count("replaces the agent's own prompt"), 1, r.stderr)
        self.assertEqual(self.recorded()[2:], args)

    def test_agent_with_system_prompt_is_refused_without_the_agent_warning(self) -> None:
        err = self.refused(LAUNCHER, "--agent", "x", "--system-prompt", "y", code=2)
        self.assertIn("--system-prompt: claude-pico sets the system prompt itself", err)
        self.assertNotIn("--agent", err)

    def test_another_version_and_agent_warn_once_each_and_still_run(self) -> None:
        args = ["--agent", "reviewer"]
        r = self.run_launcher(LAUNCHER, *args, FAKE_CLAUDE_VERSION="9.9.9")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stderr.splitlines()
        self.assertEqual(len(lines), 2, r.stderr)
        self.assertEqual(sum("replaces the agent's own prompt" in line for line in lines), 1, r.stderr)
        self.assertEqual(sum("installed 9.9.9" in line for line in lines), 1, r.stderr)
        self.assertEqual(self.recorded()[2:], args)

    def test_agents_without_agent_is_silent(self) -> None:
        r = self.run_launcher(LAUNCHER, "--agents", '{"x": {"description": "d", "prompt": "p"}}')
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_the_reviewed_version_is_silent(self) -> None:
        r = self.run_launcher(LAUNCHER, "--model", "opus")
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_another_version_warns_once_and_still_runs(self) -> None:
        r = self.run_launcher(LAUNCHER, "-p", "hi", FAKE_CLAUDE_VERSION="9.9.9")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
        self.assertIn(f"reviewed for Claude Code {REVIEWED}, installed 9.9.9", r.stderr)
        got = self.recorded()
        self.assertEqual((got[0], Path(got[1]).resolve(), got[2:]), ("--system-prompt-file", PRINT, ["-p", "hi"]))

    def test_an_unreadable_version_warns_once_and_still_runs(self) -> None:
        r = self.run_launcher(LAUNCHER, "--model", "opus", FAKE_CLAUDE_VERSION="")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stderr.splitlines()), 1, r.stderr)
        self.assertIn("couldn't read the version", r.stderr)
        self.assertEqual(self.recorded()[2:], ["--model", "opus"])

    def test_launcher_and_tests_agree_on_the_reviewed_version(self) -> None:
        m = re.search(r"^reviewed=(\S+)", LAUNCHER.read_text(encoding="utf-8"), re.M)
        self.assertEqual(m and m[1], REVIEWED, "bump reviewed= in bin/claude-pico and REVIEWED here together")


if __name__ == "__main__":
    unittest.main()
