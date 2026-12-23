"""Tests for pico-dev/scripts/capture.py and the integrity of the claude-prompts skill.

Run: python3 -m unittest discover -s pico-dev/tests

A test scans every file under pico-dev/, this one included, for personal-data patterns. So every fixture value that
looks like personal data (home path, email, UUID, 64-hex id, project slug, git user line) is assembled at runtime.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import http.client
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from unittest import mock

PICO_DEV = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PICO_DEV / "scripts"))

import capture as cap  # noqa: E402  # pyright: ignore[reportMissingImports]

SKILL = PICO_DEV / "skills" / "claude-prompts"
PINNED = "7d96f5b59e290bee6718f8ca010e4bbfd7091ddb"  # the upstream commit every catalog permalink cites
PERMALINK_RE = re.compile(
    r"https://github\.com/Piebald-AI/claude-code-system-prompts/blob/([0-9a-f]{40})/([^\s)#>]+)")
FENCE_RE = re.compile(r"^(`{3,}).*?^\1\s*$", re.M | re.S)
LINK_RE = re.compile(r"\]\(([^)\s]+)\)|^\[[^\]]+\]:\s*(\S+)", re.M)

# Fixture values are assembled at runtime so this file never contains a literal leak pattern.
HOME = "/Users/" + "someone"
EMAIL = "someone" + "@example.com"
UUID = "-".join(["12345678", "1234", "1234", "1234", "123456789abc"])
UUID2 = "-".join(["87654321", "4321", "4321", "4321", "cba987654321"])
HEX64 = "ab" * 32
TMP_PATH = "/private/var/" + "folders/ab/cd/T/x"
SLUG = "-Users-" + "someone"  # Claude Code's project-folder name for a path under HOME
GIT_LINE = "Git " + "user: Gitperson Name"
LEAK = f"{HOME}/Projects/x {EMAIL} {UUID}"
# Substrings that betray a fixture value even when only part of it survives (a cut email, UUID or hex id).
CANARIES = ("someone", "12345678-", "87654321-", "ab" * 8, "var/" + "folders", "Gitperson")
# Text that only appears in bodies the evidence must condense away (CLAUDE.md, skill and MCP descriptions, userEmail).
BODY_MARKERS = ("SENTINEL-", "Review a pull request", "Ship it", "Use the docs server", "The user's email address")

BYPASS_NOTE = "While bypass permissions mode is active:\n\nYou can do much of your work through the Bash tool."
PLAN_NOTE = "Plan mode is active. The user indicated that they do not want you to execute yet."


# --------------------------------------------------------------------------- fixture builders

def request(user_text: str = "hi", *, system_turn: str = "", reminders: tuple[str, ...] = (),
            model: str = "claude-opus-5-5", tools: int = 2) -> dict:
    user = [{"type": "text", "text": f"<system-reminder>\n{r}\n</system-reminder>\n"} for r in reminders]
    user.append({"type": "text", "text": user_text})
    messages = [{"role": "user", "content": user}]
    if system_turn:
        messages.append({"role": "system", "content": [{"type": "text", "text": system_turn}]})
    return {
        "model": model, "max_tokens": 128000, "stream": True,
        "system": [{"type": "text", "text": "x-anthropic-billing-header: cc_version=9.9.9;"},
                   {"type": "text", "text": "You are Claude Code, Anthropic's official CLI for Claude.",
                    "cache_control": {"type": "ephemeral", "ttl": "1h"}},
                   {"type": "text", "text": "\nYou are an agent working with the user.\n\n# Harness\n - bullet",
                    "cache_control": {"type": "ephemeral", "ttl": "1h"}}],
        "tools": [tool(f"Tool{i}") for i in range(tools)],
        "messages": messages,
        "metadata": {"user_id": json.dumps({"device_id": "a" * 64, "session_id": UUID})},
    }


def tool(name: str, description: str = "Does a thing.") -> dict:
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": {"x": {"type": "string"}}}}


def probe_body() -> dict:
    """The quota probe Claude Code sends before the main request."""
    return {"model": "claude-haiku", "max_tokens": 1, "system": "",
            "messages": [{"role": "user", "content": "quota"}]}


def side_call_body() -> dict:
    """A side call (a title, a summary): a short system prompt and no tools."""
    return {"model": "claude-haiku-5-5", "max_tokens": 512, "tools": [],
            "system": [{"type": "text", "text": "x-anthropic-billing-header: cc_version=9.9.9;"},
                       {"type": "text", "text": "Write a five-word title."}],
            "messages": [{"role": "user", "content": "Summarise: turn 1"}]}


def claude_md_reminder(body: str) -> str:
    return ("Codebase and user instructions are shown below. Be sure to adhere to these instructions.\n\n"
            f"Contents of {HOME}/.claude/CLAUDE.md (user's private global instructions for all projects):\n\n{body}")


def user_context(extra: str = "") -> str:
    return ("As you answer the user's questions, you can use the following context:\n# userEmail\n"
            f"The user's email address is {EMAIL}.{' ' + extra if extra else ''}\n"
            f"# gitStatus\nCurrent branch: main\n\n{GIT_LINE}\n")


def attribution(name: str = "Claude") -> str:
    return ("Attribution for git commits and pull requests you create from here on:\n"
            f"Co-Authored-By: {name} <noreply@anthropic.com>")


SYSTEM_TURN = (
    "# Environment\nYou have been invoked in the following environment: \n"
    f" - Primary working directory: {HOME}/Projects/x\n - Shell: bash\n\n"
    "You are powered by the model named Opus 5.5.\n\n"
    "Available agent types for the Agent tool:\n- Explore: read-only (Tools: Read)\n\n"
    "The following skills are available for use with the Skill tool:\n\n- code-review: Review diffs.\n"
    "- simplify: Clean up code.\n\n"
    "Today's date is 2026-01-01."
)
REMINDERS = (claude_md_reminder("# Secret preferences\nalways use jq\n"), user_context(), attribution())
# A CLAUDE.md body whose lines open like other context parts: it must still stay one `claude-md` part.
CLAUDE_MD_BODY = ("# House rules\nWhile plan mode is active, never edit files.\nToday's date is irrelevant here.\n"
                  "When you launch multiple agents, name them.\nPlan mode is active only on request.\n"
                  "The following skills are available for use with the Skill tool: none.\nSENTINEL-CLAUDEMD-BODY\n")
SKILLS_PART = ("The following skills are available for use with the Skill tool:\n\n"
               "- kit:review-pr: Review a pull request. SENTINEL-SKILL-DESC\n"
               "- ship-local (ship): Ship it: commit, push and open a PR.\n"
               "- code-review: Review diffs.")
DEFERRED = ("The following deferred tools are now available via ToolSearch. Their schemas are NOT loaded:\n"
            "ExitPlanMode\nMonitor\nMcpTaskCheck: When the user asks how a task is going, use it.\n\n"
            "The following MCP servers are still connecting — their tools are not yet available:\n"
            "context7\n\nIf the user's request might be served by one of these servers, call ToolSearch.")


MEMORY_SECTION = ("# Memory\n\nYou have a persistent file-based memory at "
                  f"`{HOME}/.claude/projects/{SLUG}-Projects-x/memory/`. Write to it with the Write tool.")


MEMORY_FOLDER = f"{HOME}/.claude/projects/{SLUG}-Projects-x/memory"  # the user's own memory folder


def memory_reminder(*lines: str, folder: str = MEMORY_FOLDER) -> str:
    """The auto-memory reminder as 2.1.357 sends it: each MEMORY.md line quoted with "> "."""
    return ("Auto-memory is shown below.\n\n"
            f"Contents of {folder}/MEMORY.md (user's auto-memory, persists across conversations):\n\n"
            "Each line's leading \"> \" was added here: leave it out of edits to the file.\n\n"
            + "\n".join(f"> {ln}" for ln in lines))


# A memory reminder whose opening Claude Code has reworded: no marker names it, so it would be an `other` part.
REWORDED_MEMORY = "Auto memory is shown below.\n\nContents of x/MEMORY.md:\n\n> SENTINEL-M"


# The line capture.py seeds, then one of a user's own index, which the evidence must condense away.
SEEDED_LINES = (f"- [Capture probe](capture-probe.md) — {cap.MEMORY_INDEX}",
                "- [Private](p.md) — SENTINEL-MEMORY-LINE")


def memory_body(*, section: bool = True, index: bool = True, subagent: bool = False, prompt: str = "",
                tools: tuple[str, ...] = ("Read", "Write", "Edit"), user_text: str = "hi") -> dict:
    """A request of a memory scenario: the `# Memory` section in system[2] and the MEMORY.md reminder after CLAUDE.md;
    `subagent` marks it as a subagent's in the billing header block, as 2.1.357 does."""
    reminders = REMINDERS[:1] + ((memory_reminder(*SEEDED_LINES),) if index else ()) + REMINDERS[1:]
    body = request(user_text, reminders=reminders)
    prompt = prompt or "\nYou are an agent working with the user.\n\n# Session-specific guidance\n - bullet\n\n"
    body["system"][2]["text"] = prompt + (MEMORY_SECTION + "\n\n" if section else "") + "# Environment\n - x"
    if subagent:
        body["system"][0]["text"] += " cc_is_subagent=true;"
    body["tools"] = [tool(n) for n in tools]
    return body


AGENT_TYPES = "Available agent types for the Agent tool:\n- Explore: read-only (Tools: Read)\n- general-purpose: all"


def agent_body(prompt: str = cap.AGENT_PROMPT, *, tools: tuple[str, ...] = ("Agent", "Bash", "Read", "Skill"),
               agents: str = AGENT_TYPES, subagent: bool = False, user_text: str = "hi",
               extra_user: tuple[str, ...] = ()) -> dict:
    """A request of an --agent scenario: `prompt` as system[2], a system turn with the agent list, skills and MCP
    instructions (each left out when its tool is), and the usual reminders."""
    turn = ("# Environment\nYou have been invoked in the following environment: \n - Shell: bash\n\n"
            + (agents + "\n\n" if "Agent" in tools else "")
            + "# MCP Server Instructions\n\nThe following MCP servers have provided instructions:\n\n"
            + "## docs\nUse it.\n\n"
            + ("The following skills are available for use with the Skill tool:\n\n- simplify: Clean up.\n\n"
               if "Skill" in tools else "") + "Today's date is 2026-01-01.")
    body = request(user_text, system_turn=turn, reminders=REMINDERS if "Bash" in tools else REMINDERS[:2])
    body["system"][2]["text"] = prompt
    if subagent:
        body["system"][0]["text"] += " cc_is_subagent=true;"
    body["tools"] = [tool(n) for n in tools]
    body["messages"][0]["content"] += [{"type": "text", "text": t} for t in extra_user]
    return body


def fork_body(parent: dict, directive: str = "Reply with the word ok.") -> dict:
    """A fork's first request as Claude Code sends it: a copy of the parent's conversation (`parent`'s messages: user,
    and a system turn if it has one), the parent's Agent call with `subagent_type: fork` (the block the stub replies
    with), then its tool_result and the fork's directive; marked as a subagent's."""
    body = json.loads(json.dumps(parent))
    body["system"][0]["text"] += " cc_is_subagent=true;"
    call = cap.reply_message(cap.reply_events(str(body.get("model")), "agent:fork"))["content"][0]
    body["messages"] += [{"role": "assistant", "content": [call]},
                         {"role": "user", "content": [{"type": "tool_result", "tool_use_id": call["id"],
                                                       "content": "Forked."},
                                                      {"type": "text", "text": directive}]}]
    return body


@functools.cache
def all_scenarios() -> dict[str, cap.Scenario]:
    return {s.name: s for s in cap.scenarios(Path("FILE"))}


def tmpdir(test: unittest.TestCase) -> Path:
    d = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, d, True)
    return d


def section(text: str, heading: str) -> str:
    """The text under the first heading line that starts with `heading`, up to the next heading of its level or
    higher. Empty if there is no such heading."""
    m = re.search(rf"^{re.escape(heading)}.*$", text, re.M)
    if m is None:
        return ""
    level = len(heading) - len(heading.lstrip("#"))
    end = re.compile(rf"^#{{1,{level}}} ", re.M).search(text, m.end())
    return text[m.end():end.start() if end else len(text)]


def contains(seq: list[str], sub: list[str]) -> bool:
    """Whether `sub` occurs in `seq` as a contiguous run."""
    return any(seq[i:i + len(sub)] == sub for i in range(len(seq) - len(sub) + 1))


def captured(out: io.StringIO, err: io.StringIO) -> contextlib.ExitStack:
    stack = contextlib.ExitStack()
    stack.enter_context(contextlib.redirect_stdout(out))
    stack.enter_context(contextlib.redirect_stderr(err))
    return stack


def http_post(base_url: str, path: str, data: bytes, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
    """POST with http.client, which (unlike urllib) sends no User-Agent of its own."""
    url = urllib.parse.urlsplit(base_url)
    conn = http.client.HTTPConnection(url.hostname or "127.0.0.1", url.port, timeout=5)
    try:
        conn.request("POST", path, body=data, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def start_stub(test: unittest.TestCase) -> cap._Stub:
    stub = cap._Stub()
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    test.addCleanup(stub.server_close)
    test.addCleanup(stub.shutdown)  # cleanups run last-in first-out: shut down, then close
    return stub


def stub_url(stub: cap._Stub) -> str:
    return f"http://127.0.0.1:{stub.server_address[1]}"


# The redaction sweep: personal data and condensed-away bodies seeded everywhere a renderer reads from.

def leaky_tools(names: tuple[str, ...], tag: str = "") -> list[dict]:
    out = []
    for n in names:
        t = {"name": n, "description": f"{n} tool.",
             "input_schema": {"type": "object", "properties": {"path": {"type": "string", "description": "A path."}}}}
        if n == "Bash":
            t["description"] = f"Runs commands. Logs go to {LEAK}.{tag}"
            t["input_schema"]["properties"]["path"]["description"] = f"Working path, e.g. {HOME}/Projects/x {EMAIL}.{tag}"
        out.append(t)
    return out


PLAN_LEAK = PLAN_NOTE + f"\nWrite the plan to {HOME}/.claude/plans/x.md for {EMAIL} ({UUID})."


def leaky_body(*, user_text: str = "hi", model: str = "claude-opus-5-5", tag: str = "A",
               tools: tuple[str, ...] = ("Bash", "Read"), tool_tag: str = "", note: str = "",
               main_extra: str = "") -> dict:
    turn = (f"The following deferred tools are now available via ToolSearch:\nExitPlanMode\n"
            f"mcp__docs__read: Reads {LEAK}\n\nThe following MCP servers are still connecting:\ndocs\n\n"
            "# Environment\nYou have been invoked in the following environment: \n"
            f" - Primary working directory: {HOME}/Projects/x\n\n"
            "You are powered by the model named Opus 5.5.\n\n"
            "Available agent types for the Agent tool:\n- Explore: read-only (Tools: Read)\n\n"
            "# MCP Server Instructions\n\n"
            "The following MCP servers have provided instructions for how to use their tools and resources:\n\n"
            f"## docs\nUse the docs server. SENTINEL-MCP-{tag} {LEAK}\n\n"
            "The following skills are available for use with the Skill tool:\n\n"
            f"- kit:review-pr: Review a pull request. SENTINEL-SKILL-{tag}\n"
            f"- ship-local (ship): Ship it from {LEAK}.\n\n"
            "Today's date is 2026-01-01." + (f"\n\n{note}" if note else ""))
    reminders = (claude_md_reminder(f"# Rules\nWhile plan mode is active, obey SENTINEL-CLAUDEMD-{tag}.\n{LEAK}\n"),
                 user_context(f"SENTINEL-USEREMAIL-{tag}"), attribution(f"Claude {tag} {UUID}"))
    body = request(user_text, system_turn=turn, reminders=reminders, model=model)
    body["system"][0]["text"] = f"x-anthropic-billing-header: cc_version=9.9.9; cch={UUID}; {EMAIL};"
    body["system"][1]["text"] = f"You are Claude Code, Anthropic's official CLI for Claude, at {HOME}/Projects/x."
    body["system"][2]["text"] = (
        "\nYou are an agent working with the user.\n\n"
        f"# Memory\nYour memory is at {HOME}/.claude/projects/{SLUG}-Projects-x/memory/ for {EMAIL}.\n\n"
        f"Scratch files go in {TMP_PATH} ({UUID}).\n\nDevice {HEX64}.\n" + main_extra)
    body["tools"] = leaky_tools(tools, tool_tag)
    return body


def leaky_runs() -> dict[str, list[cap.Request]]:
    def req(body: dict) -> cap.Request:
        return cap.Request(body, {"anthropic-beta": "a,b", "user-agent": "claude-cli/9.9.9 (external, cli)"})
    first = leaky_body(user_text="turn 1")
    second = leaky_body(user_text="turn 1")
    second["messages"] = first["messages"] + [
        {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_1", "name": "Bash",
                                           "input": {"command": f"cat {HOME}/x"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "r" * 25 + " " + EMAIL},
                                     {"type": "tool_result", "tool_use_id": "toolu_1", "content": "r" * 25 + " " + UUID}]},
        {"role": "system", "content": [{"type": "text", "text": PLAN_LEAK}]}]
    custom = leaky_body()
    custom["system"][2]["text"] = f"{cap.CUSTOM} for {LEAK}"
    interactive = {"tools": ("AskUserQuestion", "Bash", "Read"), "tool_tag": " (interactive)",
                   "main_extra": f"\nInteractive adds {LEAK}.\n"}  # so the print-vs-interactive diffs show text
    def with_memory(body: dict, tag: str = "") -> dict:
        """The auto-memory reminder after CLAUDE.md, with a private line of the user's index (its length differs by
        `tag`, so the models.md context diff shows the part), then an unquoted note such as a truncation warning."""
        reminder = (memory_reminder(cap.MEMORY_LINE, f"- [Private](p.md) SENTINEL-MEMORY{tag} {LEAK}")
                    + f"\n\nNote: SENTINEL-MEMORY-NOTE{tag} {LEAK}")
        body["messages"][0]["content"].insert(1, {"type": "text",
                                                  "text": f"<system-reminder>\n{reminder}\n</system-reminder>\n"})
        return body
    return {
        "print-memory": [req(with_memory(leaky_body()))],
        "print-agent-baseline": [req(leaky_body(main_extra=cap.AGENT_PROMPT))],
        "print-agent-custom": [req(leaky_body(main_extra=cap.AGENT_PROMPT))],
        "print-agent-custom-as-subagent": [
            req(leaky_body()),
            req(agent_body(f"{cap.AGENT_PROMPT}\n\nNotes:\n- Work in {LEAK}.", subagent=True, user_text="Reply.",
                           extra_user=(f"<command-message>simplify</command-message> for {LEAK}",)))],
        "print-memory-agent-fork": [req(with_memory(leaky_body())),
                                    req(fork_body(with_memory(leaky_body()), f"Reply with ok in {LEAK}."))],
        "print-default": [req(probe_body()), req(with_memory(leaky_body(), "-PD"))],
        "interactive-default": [req(with_memory(leaky_body(**interactive), "-ID"))],
        "print-model-opus-5-6": [req(with_memory(leaky_body(model="claude-opus-5-6", tag="BBBB",
                                                            main_extra=f"\nOnly this model gets {LEAK}.\n"),
                                                 "-MODEL-BBBB"))],
        "print-mode-bypass": [req(leaky_body(note=f"{BYPASS_NOTE} Work in {LEAK}.", tool_tag=f" Avoid cat in {HOME}/w.",
                                             main_extra=f"\nBypass adds {LEAK}.\n"))],
        "print-plan-mode": [req(leaky_body(note=PLAN_LEAK))],
        "interactive-plan-mode": [req(leaky_body(**interactive, note=PLAN_LEAK))],
        "print-system-prompt": [req(custom)],
        "print-stream-json": [req(leaky_body(tool_tag=f" Streams to {HOME}/z {UUID}."))],
        "print-switch-between-turns": [req(first), req(side_call_body()), req(second)],
    }


# --------------------------------------------------------------------------- redaction

class RedactionTests(unittest.TestCase):
    def test_personal_patterns_are_replaced(self) -> None:
        text = (f"mail {EMAIL} id {UUID} dev " + "f" * 64 +
                f" path {HOME}/x tmp {TMP_PATH} slug {SLUG}-Projects-x\n" + "Git " + "user: Someone Else")
        out = cap.redact(text)
        for leaked in (EMAIL, UUID, "f" * 64, HOME, "/var/" + "folders", SLUG + "-", "Someone Else"):
            self.assertNotIn(leaked, out)
        for placeholder in ("<EMAIL>", "<UUID>", "<HEX>", "~/x", "<TMPDIR>", "-Users-<USER>",
                            "Git user: <GIT_USER>"):
            self.assertIn(placeholder, out)

    def test_anthropic_noreply_is_kept(self) -> None:
        self.assertIn("noreply@anthropic.com", cap.redact("Co-Authored-By: Claude <noreply@anthropic.com>"))

    def test_local_username_is_replaced(self) -> None:
        if cap.USER_RE is None:
            self.skipTest("USER too short to redact safely")
        self.assertNotIn(cap.USER, cap.redact(f"hello {cap.USER} there").replace("<USER>", ""))

    def test_find_leaks_flags_raw_and_accepts_placeholders(self) -> None:
        self.assertTrue(cap.find_leaks(f"contact {EMAIL}"))
        self.assertTrue(cap.find_leaks(f"{HOME}/project"))
        self.assertEqual(cap.find_leaks(cap.redact(f"{EMAIL} {HOME}/x")), [])
        self.assertEqual(cap.find_leaks("placeholder /Users/<name>/x and <EMAIL>"), [])

    def test_find_leaks_flags_every_pattern(self) -> None:
        flagged = {
            "email": f"contact {EMAIL}", "uuid": f"session {UUID}", "home path": f"{HOME}/project",
            "temp path": f"scratch {TMP_PATH}", "64-hex id": f"device {HEX64}",
            "project slug": f"~/.claude/projects/{SLUG}-Projects-x/memory/",
            "git user line": f"Current branch: main\n\n{GIT_LINE}\n",
        }
        if cap.USER_RE is not None:
            flagged["local username"] = f"by {cap.USER}"
        for label, text in flagged.items():
            with self.subTest(label):
                self.assertTrue(cap.find_leaks(text), text)

    def test_find_leaks_accepts_placeholders_shas_and_anthropic_noreply(self) -> None:
        for text in (f"permalink blob/{PINNED}/system-prompts/x.md", "~/.claude/projects/-Users-<USER>-Projects-x/",
                     "Current branch: main\n\nGit user: <GIT_USER>\n", "<EMAIL> <UUID> <HEX> <TMPDIR> ~/x",
                     "Co-Authored-By: Claude <noreply@anthropic.com>"):
            with self.subTest(text):
                self.assertEqual(cap.find_leaks(text), [])

    def test_redacted_text_has_no_leaks(self) -> None:
        text = f"{LEAK} {HEX64} {TMP_PATH} {SLUG}-Projects-x\n{GIT_LINE}\n"
        self.assertEqual(cap.find_leaks(cap.redact(text)), [])

    def run_isolated(self, env: dict[str, str], text: str) -> list:
        """USER, its regex and the home slug are module state built at import: import capture under this env."""
        code = ("import json, sys; sys.path.insert(0, sys.argv[1]); import capture as cap; "
                "print(json.dumps([cap.USER, cap.redact(sys.argv[2]), cap.find_leaks(sys.argv[2])]))")
        res = subprocess.run([sys.executable, "-I", "-c", code, str(PICO_DEV / "scripts"), text],
                             env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_home_slug_with_a_dotted_username_is_redacted(self) -> None:
        name = "first" + "." + "last"
        slug = "-Users-" + name.replace(".", "-")  # Claude Code turns "/" and "." into "-"
        text = f"~/.claude/projects/{slug}-Projects-x/memory/"
        user, redacted, leaks = self.run_isolated(
            {"PATH": os.environ.get("PATH", ""), "HOME": "/Users/" + name, "USER": name}, text)
        self.assertEqual(user, name)
        self.assertEqual(redacted, "~/.claude/projects/-Users-<USER>-Projects-x/memory/")
        self.assertTrue(leaks)

    def test_user_falls_back_to_the_home_folder_name(self) -> None:
        name = "first" + "." + "last"
        user, redacted, _ = self.run_isolated({"PATH": os.environ.get("PATH", ""), "HOME": "/Users/" + name},
                                              f"hello {name}")
        self.assertEqual(user, name)
        self.assertNotIn(name, redacted)


# --------------------------------------------------------------------------- request parsing

class ParsingTests(unittest.TestCase):
    def test_split_parts_names_each_part(self) -> None:
        keys = [p.key for p in cap.split_parts(SYSTEM_TURN)]
        self.assertEqual(keys, ["environment", "model", "agent-types", "skills", "date"])

    def test_text_before_first_marker_is_kept_as_other(self) -> None:
        parts = cap.split_parts("Unknown header\n\nToday's date is 2026-01-01.")
        self.assertEqual([p.key for p in parts], ["other", "date"])

    def test_claude_md_part_runs_to_the_end_of_its_text(self) -> None:
        text = claude_md_reminder(CLAUDE_MD_BODY)
        parts = cap.split_parts(text)
        self.assertEqual([p.key for p in parts], ["claude-md"])
        self.assertEqual(parts[0].text, text.strip("\n"))

    def test_parts_before_claude_md_still_split(self) -> None:
        parts = cap.split_parts("Today's date is 2026-01-01.\n\n" + claude_md_reminder(CLAUDE_MD_BODY))
        self.assertEqual([p.key for p in parts], ["date", "claude-md"])

    def test_claude_md_body_stays_out_of_context_and_mode_note(self) -> None:
        r = cap.Request(request(system_turn=SYSTEM_TURN, reminders=(claude_md_reminder(CLAUDE_MD_BODY),)), {})
        self.assertEqual(cap.mode_note(r), "")
        text = cap.render_context("9.9.9", "print", {"print-default": [r]})
        self.assertIn("<CLAUDE_MD:", text)
        for body in ("never edit files", "name them", "only on request", "SENTINEL-CLAUDEMD-BODY"):
            self.assertNotIn(body, text)

    def test_request_classifies_turn_reminders_and_user_text(self) -> None:
        r = cap.Request(request(system_turn=SYSTEM_TURN, reminders=REMINDERS), {})
        self.assertEqual(r.user_text, "hi")
        self.assertEqual([p.key for p in r.reminder_parts], ["claude-md", "user-context", "attribution"])
        self.assertTrue(r.has_git_status)
        self.assertEqual(r.identity, "You are Claude Code, Anthropic's official CLI for Claude.")
        self.assertTrue(r.main_prompt.startswith("\nYou are an agent"))

    def test_parts_rejects_unknown_keys(self) -> None:
        r = cap.Request(request(system_turn=SYSTEM_TURN), {})
        for bad in ("claude_md", "skill", "Environment", ""):
            with self.subTest(bad), self.assertRaises(KeyError):
                r.parts(bad)
        self.assertEqual(r.parts("other"), [])
        self.assertEqual([p.key for p in r.parts("skills")], ["skills"])

    def test_main_request_skips_quota_probe(self) -> None:
        probe = cap.Request(probe_body(), {})
        main = cap.Request(request(), {})
        self.assertIs(cap.main_request([probe, main]), main)

    def test_main_request_never_falls_back_to_a_side_call(self) -> None:
        probe, side = cap.Request(probe_body(), {}), cap.Request(side_call_body(), {})
        turn, hi = cap.Request(request("turn 1"), {}), cap.Request(request(), {})
        self.assertIsNone(cap.main_request([]))
        self.assertIsNone(cap.main_request([probe, side]))
        self.assertIs(cap.main_request([probe, side, turn]), turn)
        self.assertIs(cap.main_request([turn, hi]), hi)

    def test_is_main_needs_tools_and_three_system_blocks(self) -> None:
        self.assertTrue(cap.is_main(request()))
        two_blocks = request()
        two_blocks["system"] = two_blocks["system"][:2]
        string_system = request() | {"system": "You are Claude Code."}
        for label, body in (("no tools", request(tools=0)), ("probe", probe_body()), ("side call", side_call_body()),
                            ("two system blocks", two_blocks), ("string system", string_system), ("empty", {})):
            with self.subTest(label):
                self.assertFalse(cap.is_main(body))

    def test_main_requests_drops_side_calls(self) -> None:
        main, side = cap.Request(request(), {}), cap.Request(side_call_body(), {})
        self.assertEqual(cap.main_requests([cap.Request(probe_body(), {}), main, side]), [main])

    def test_listed_names_keep_colons_and_parentheses(self) -> None:
        self.assertEqual(cap.listed_names(SKILLS_PART), ["kit:review-pr", "ship-local (ship)", "code-review"])
        self.assertEqual(cap.listed_names("Available agent types:\n- Explore: read-only (Tools: Read)"), ["Explore"])

    def test_split_parts_recognises_the_auto_memory_reminder(self) -> None:
        r = cap.Request(memory_body(), {})
        self.assertEqual([p.key for p in r.reminder_parts], ["claude-md", "auto-memory", "user-context", "attribution"])

    def test_is_subagent_reads_the_billing_header(self) -> None:
        self.assertFalse(cap.is_subagent(cap.Request(memory_body(), {})))
        self.assertTrue(cap.is_subagent(cap.Request(memory_body(subagent=True), {})))
        self.assertFalse(cap.is_subagent(cap.Request(probe_body(), {})))  # a string system prompt

    def test_deferred_names_stop_at_the_server_note(self) -> None:
        r = cap.Request(request(system_turn=DEFERRED + "\n\n" + SYSTEM_TURN), {})
        self.assertEqual(cap.deferred_names(r), ["ExitPlanMode", "Monitor", "McpTaskCheck"])


# --------------------------------------------------------------------------- condensing

class CondenseTests(unittest.TestCase):
    def test_condensed_parts_hide_bodies(self) -> None:
        r = cap.Request(request(system_turn=SYSTEM_TURN, reminders=REMINDERS), {})
        claude_md = cap.render_part(r.parts("claude-md")[0])
        self.assertNotIn("Secret preferences", claude_md)
        self.assertIn("<CLAUDE_MD:", claude_md)
        self.assertNotIn(HOME, claude_md)
        skills = cap.render_part(r.parts("skills")[0])
        self.assertIn("- code-review:", skills)
        self.assertNotIn("Review diffs", skills)
        context = cap.render_part(r.parts("user-context")[0])
        self.assertIn("<USER_EMAIL_CONTEXT>", context)
        self.assertNotIn("The user's email address is", context)
        self.assertNotIn(EMAIL, context)
        self.assertIn("Git user: <GIT_USER>", context)

    def test_skills_condensing_lists_every_full_name(self) -> None:
        out = cap.render_part(cap.Part("skills", SKILLS_PART))
        for name in ("kit:review-pr", "ship-local (ship)", "code-review"):
            self.assertRegex(out, rf"(?m)^- {re.escape(name)}: ")
        self.assertIn("(descriptions omitted; 3 skills)", out)
        for desc in ("Review a pull request", "SENTINEL-SKILL-DESC", "Ship it", "Review diffs"):
            self.assertNotIn(desc, out)

    def test_mcp_skills_condensing_keeps_plugin_names(self) -> None:
        text = ("The skills below are served by MCP servers. Use them as any other skill.\n"
                "- context7:context7-mcp: \"Use for library docs.\" SENTINEL-MCPSKILL\n")
        out = cap.render_part(cap.Part("mcp-skills", text.strip("\n")))
        self.assertRegex(out, r"(?m)^- context7:context7-mcp: ")
        self.assertNotIn("SENTINEL", out)
        self.assertNotIn("library docs", out)

    def test_auto_memory_keeps_only_the_seeded_line(self) -> None:
        out = cap.render_part(cap.Part("auto-memory", memory_reminder(*SEEDED_LINES)))
        self.assertIn(f"> {SEEDED_LINES[0]}", out)
        self.assertIn(f"> <MEMORY_LINE: {len(SEEDED_LINES[1])} chars>", out)
        self.assertIn("Auto-memory is shown below.", out)
        self.assertNotIn("SENTINEL", out)
        self.assertNotIn(HOME, out)

    def test_auto_memory_of_2_1_357_renders_as_before(self) -> None:
        # Byte for byte what the quoted-lines-only condensing gave: header, Contents-of line redacted, note, seeded line.
        out = cap.render_part(cap.Part("auto-memory", memory_reminder(*SEEDED_LINES)))
        self.assertEqual(out, "Auto-memory is shown below.\n\n"
                              "Contents of ~/.claude/projects/-Users-<USER>-Projects-x/memory/MEMORY.md (user's "
                              "auto-memory, persists across conversations):\n\n"
                              "Each line's leading \"> \" was added here: leave it out of edits to the file.\n\n"
                              f"> {cap.MEMORY_LINE}\n"
                              f"> <MEMORY_LINE: {len(SEEDED_LINES[1])} chars>")

    def test_auto_memory_hides_every_line_it_does_not_know(self) -> None:
        near = f"- [Capture probe](capture-probe.md) — {cap.MEMORY_INDEX} SENTINEL-E"  # the marker, but not the line
        odd = ["> SENTINEL-A", ">SENTINEL-B", "SENTINEL-C", f"> {near}", near]
        note = "Note: SENTINEL-D (MEMORY.md was truncated)"  # an unquoted line after the index
        text = memory_reminder(cap.MEMORY_LINE) + "\n" + "\n".join(odd) + "\n\n" + note
        out = cap.render_part(cap.Part("auto-memory", text))
        self.assertNotIn("SENTINEL", out)
        lines = out.splitlines()
        self.assertEqual(lines[:7], cap.render_part(cap.Part("auto-memory", memory_reminder(cap.MEMORY_LINE)))
                         .splitlines())  # the header, known lines and seeded line stay
        self.assertEqual(lines[6], f"> {cap.MEMORY_LINE}")
        # quoted ("> ") lines keep the prefix and count without it; any other line counts whole
        self.assertEqual(lines[7:], [f"> <MEMORY_LINE: {len('SENTINEL-A')} chars>",
                                     f"<MEMORY_LINE: {len('>SENTINEL-B')} chars>",
                                     f"<MEMORY_LINE: {len('SENTINEL-C')} chars>",
                                     f"> <MEMORY_LINE: {len(near)} chars>", f"<MEMORY_LINE: {len(near)} chars>",
                                     "", f"<MEMORY_LINE: {len(note)} chars>"])

    def test_a_reworded_memory_reminder_is_flagged_as_unrecognised(self) -> None:
        r = cap.Request(request(reminders=(REWORDED_MEMORY,)), {})
        self.assertEqual([p.key for p in r.reminder_parts], ["other"])  # so _condense would not reach it
        self.assertEqual(cap.unrecognised_memory({"print-memory": [r], "print-default": [cap.Request(request(), {})]}),
                         ["print-memory: an unrecognised context part mentions auto-memory"])
        known = {"print-memory": [cap.Request(memory_body(), {})],
                 "print-default": [cap.Request(request(reminders=(claude_md_reminder("Keep MEMORY.md short."),)), {})]}
        self.assertEqual(cap.unrecognised_memory(known), [])  # a named part may mention it

    def test_mcp_instructions_keep_server_names_only(self) -> None:
        text = ("# MCP Server Instructions\n\nThe following MCP servers have provided instructions:\n\n"
                "## docs\nUse the docs server. SENTINEL-MCP\n\n## context7\nCall it first.\n")
        out = cap.render_part(cap.Part("mcp-instructions", text.strip("\n")))
        self.assertRegex(out, r"(?m)^## docs — ")
        self.assertRegex(out, r"(?m)^## context7 — ")
        self.assertNotIn("SENTINEL", out)
        self.assertNotIn("Call it first", out)


# --------------------------------------------------------------------------- scenarios

class ScenarioTests(unittest.TestCase):
    def test_scenario_names_are_unique(self) -> None:
        names = [s.name for s in cap.scenarios(Path("f"))]
        self.assertEqual(len(names), len(set(names)))

    def test_invalid_scenarios_raise(self) -> None:
        bad = {
            "unknown mode": {"mode": "batch"},
            "stdin on interactive": {"mode": "interactive", "stdin": "hi\n"},
            "steps on interactive": {"mode": "interactive", "steps": (("say", "hi"),)},
            "replies without steps": {"replies": ("text",)},
            "unknown step kind": {"steps": (("jump", ""),)},
            "unknown permission mode": {"steps": (("mode", "yolo"),)},
            "reply neither text nor bash": {"steps": (("say", "hi"),), "replies": ("ls",)},
            "agent reply without a type": {"steps": (("say", "hi"),), "replies": ("agent:",)},
            "sub: on a bash reply": {"steps": (("say", "hi"),), "replies": ("sub:bash:ls",)},
            "unknown agent reply option": {"steps": (("say", "hi"),), "replies": ("agent:x:later",)},
            "unknown memory state": {"memory": "maybe"},
            "negative subagent count": {"steps": (("say", "hi"),), "subagents": -1},
            "subagents without steps": {"subagents": 1},
        }
        for label, kw in bad.items():
            with self.subTest(label), self.assertRaises(ValueError):
                cap.Scenario(**({"name": "x", "mode": "print", "args": (), "note": ""} | kw))

    def test_valid_scenarios_construct(self) -> None:
        cap.Scenario("x", "print", (), "", stdin="{}\n")
        cap.Scenario("x", "interactive", ("--permission-mode", "plan"), "")
        steps = (("say", "hi"), ("send", "go"), ("tool_call", ""), ("result", ""),
                 *(("mode", m) for m in cap.MODES))
        sc = cap.Scenario("x", "print", (), "", steps=steps,
                          replies=("text", "bash:sleep 1", "agent:general-purpose", "agent:Explore:foreground",
                                   "sub:agent:general-purpose:foreground"))
        self.assertEqual(sc.steps, steps)
        for memory in ("", "on", "off"):
            cap.Scenario("x", "interactive", (), "", memory=memory)
        self.assertEqual(cap.Scenario("x", "print", (), "", steps=(("say", "hi"),), subagents=2).subagents, 2)

    def test_each_scenario_expects_its_subagent_count(self) -> None:
        expected = {"print-agent-custom-as-subagent": 1, "print-nested-agents": 3, "print-nested-agents-depth-1": 1}
        expected |= {n: 1 for n in all_scenarios() if n.startswith("print-memory-agent-")}
        self.assertEqual(len(expected), 3 + 2 * len(cap.SUBAGENTS))
        self.assertEqual({n: s.subagents for n, s in all_scenarios().items() if s.subagents}, expected)

    def test_every_built_in_scenario_is_valid(self) -> None:
        self.assertEqual(len(all_scenarios()), len(cap.scenarios(Path("FILE"))))

    def test_memory_scenarios(self) -> None:
        memory = {n: s for n, s in all_scenarios().items() if s.memory}
        agents = {f"print-memory-agent-{a.lower()}{x}" for a in cap.SUBAGENTS for x in ("", "-system-prompt-file")}
        self.assertEqual(set(memory), {f"{m}-memory{x}" for m in ("print", "interactive")
                                       for x in ("", "-system-prompt-file", "-off")} | agents)
        self.assertEqual({n for n, s in memory.items() if s.memory == "off"},
                         {"print-memory-off", "interactive-memory-off"})
        for a in cap.SUBAGENTS:
            for x in ("", "-system-prompt-file"):
                sc = memory[f"print-memory-agent-{a.lower()}{x}"]
                self.assertEqual((sc.mode, sc.steps, sc.replies), ("print", (("say", "hi"),), (f"agent:{a}",)))
                # --prompt-file runs exactly the scenarios whose names end in -system-prompt-file
                self.assertEqual("--system-prompt-file" in sc.args, bool(x))

    def test_agent_scenarios(self) -> None:
        scs = all_scenarios()
        customs = [n for n in scs if n.startswith("print-agent-custom") and n != "print-agent-custom-as-subagent"]
        self.assertEqual({n.removeprefix("print-agent-custom") for n in customs},
                         {"", "-tools", "-empty-prompt", "-append", "-system-prompt-file", "-tools-system-prompt-file",
                          "-spawn-allowlist", "-skills", "-model"})
        for name in [*customs, "interactive-agent-custom"]:
            with self.subTest(name):
                args = list(scs[name].args)
                definition = json.loads(args[args.index("--agents") + 1])[cap.AGENT_NAME]
                self.assertEqual(definition["description"], "Capture probe agent")
                self.assertTrue(contains(args, ["--agent", cap.AGENT_NAME]))
        args = list(scs["print-agent-custom-system-prompt-file"].args)
        self.assertTrue(contains(args, ["--system-prompt-file", "FILE"]))
        for mode in ("print", "interactive"):
            self.assertEqual(scs[f"{mode}-agent-baseline"].args, ("--system-prompt", cap.AGENT_PROMPT))
        for name in ("Explore", "general-purpose", "Plan"):
            self.assertEqual(scs[f"print-agent-{name.lower()}"].args, ("--agent", name))
        sub = scs["print-agent-custom-as-subagent"]
        self.assertNotIn("--agent", sub.args)
        self.assertEqual(sub.replies, (f"agent:{cap.AGENT_NAME}:foreground",))
        nested, off = scs["print-nested-agents"], scs["print-nested-agents-depth-1"]
        self.assertEqual(len([r for r in nested.replies if r.startswith("sub:")]), 2)
        self.assertEqual(dict(off.env), {cap.SPAWN_DEPTH: "1"})

    def test_agents_arg_defines_the_probe_agent(self) -> None:
        flag, value = cap.agents_arg(tools=["Read"], prompt="")
        self.assertEqual(flag, "--agents")
        self.assertEqual(json.loads(value), {cap.AGENT_NAME: {"description": "Capture probe agent", "prompt": "",
                                                              "tools": ["Read"]}})

    def test_mode_run_name(self) -> None:
        self.assertEqual(cap.mode_run_name("plan"), "print-plan-mode")
        self.assertEqual(cap.mode_run_name("bypassPermissions"), "print-mode-bypass")
        self.assertEqual(cap.mode_run_name("auto", "opus-5-6"), "print-mode-auto-opus-5-6")

    def test_model_run_name(self) -> None:
        self.assertEqual(cap.model_run_name("print", "claude-opus-5-6"), "print-model-opus-5-6")
        self.assertEqual(cap.model_run_name("interactive", "claude-fable-5-2"), "interactive-model-fable-5-2")
        for mode in ("print", "interactive"):
            for model in cap.MODELS:
                self.assertIn(cap.model_run_name(mode, model), all_scenarios())

    def test_renderers_only_look_up_scenarios_that_exist(self) -> None:
        class Recorder(dict):
            seen: set[str] = set()

            def get(self, key, default=None):  # noqa: ANN001, ANN202
                self.seen.add(key)
                return super().get(key, default)

            def __getitem__(self, key):  # noqa: ANN001, ANN204
                self.seen.add(key)
                return super().__getitem__(key)

            def __contains__(self, key):  # noqa: ANN001, ANN204
                self.seen.add(key)
                return super().__contains__(key)

        main = cap.Request(request(system_turn=SYSTEM_TURN, reminders=REMINDERS), {})
        runs = Recorder({"print-default": [main], "interactive-default": [main]})
        scs = all_scenarios()
        cap.render_models("9.9.9", runs)
        cap.render_permission_modes("9.9.9", runs, scs)
        cap.render_modes("9.9.9", runs)
        cap.render_matrix("9.9.9", "m", runs, scs)
        cap.render_memory("9.9.9", runs, scs)
        cap.render_agents("9.9.9", runs, scs)
        for mode in ("print", "interactive"):
            cap.render_system("9.9.9", mode, runs)
            cap.render_context("9.9.9", mode, runs)
            cap.render_tools("9.9.9", mode, runs)
        self.assertTrue(runs.seen)
        self.assertEqual(sorted(runs.seen - set(scs)), [])


# --------------------------------------------------------------------------- stub server

class StubTests(unittest.TestCase):
    def post(self, stub: cap._Stub, body: dict) -> tuple[int, str]:
        req = urllib.request.Request(f"{stub_url(stub)}/v1/messages", data=json.dumps(body).encode(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as err:
            with err:
                return err.code, err.read().decode()

    def test_stub_answers_with_scripted_then_text_replies(self) -> None:
        stub = start_stub(self)
        main = request() | {"stream": True}
        self.assertEqual(self.post(stub, main)[0], 400)  # no replies set: the capture-only error
        stub.replies = ["bash:sleep 1"]
        status, text = self.post(stub, main)
        self.assertEqual(status, 200)
        self.assertIn('"name": "Bash"', text)
        self.assertIn('"stop_reason": "tool_use"', text)
        self.assertIn("sleep 1", text)
        status, text = self.post(stub, main)
        self.assertIn('"text": "ok"', text)
        status, text = self.post(stub, {"model": "m", "max_tokens": 1, "messages": []})  # side call, no stream
        self.assertEqual(json.loads(text)["content"], [{"type": "text", "text": "ok"}])

    def test_reply_message_matches_the_events(self) -> None:
        msg = cap.reply_message(cap.reply_events("claude-x", "bash:ls"))
        self.assertEqual((msg["stop_reason"], msg["content"][0]["input"]["command"]), ("tool_use", "ls"))

    def stub(self, replies: list[str]) -> cap._Stub:
        stub = cap._Stub()
        self.addCleanup(stub.server_close)
        stub.replies = replies
        return stub

    def test_sub_replies_go_only_to_a_subagents_first_request(self) -> None:
        fresh, later = agent_body(subagent=True), agent_body(subagent=True)
        later["messages"] += [{"role": "assistant", "content": [{"type": "text", "text": "ok"}]},
                              {"role": "user", "content": "go on"}]
        fork = fork_body(agent_body())  # starts with its parent's conversation, which ends in the parent's fork call
        stub = self.stub(["sub:agent:Explore", "agent:general-purpose:foreground", "sub:agent:fork"])
        self.assertEqual(stub.next_reply(request()), "agent:general-purpose:foreground")  # skips the sub: one
        self.assertEqual(stub.next_reply(later), "text")  # a subagent's later request
        self.assertEqual(stub.next_reply(fresh), "agent:Explore")
        self.assertEqual(stub.next_reply(request()), "text")  # only sub: replies are left
        self.assertEqual(stub.next_reply(side_call_body()), "text")
        self.assertEqual(stub.next_reply(fork), "agent:fork")  # a fork's first request is a first request
        self.assertEqual(stub.next_reply(fresh), "text")

    def test_first_subagent_body_counts_a_forks_turns_from_the_fork_call(self) -> None:
        fork = fork_body(agent_body())
        self.assertEqual([m["role"] for m in fork["messages"]], ["user", "system", "assistant", "user"])
        fork_later = json.loads(json.dumps(fork))
        fork_later["messages"] += [{"role": "assistant", "content": [{"type": "text", "text": "ok"}]},
                                   {"role": "user", "content": "go on"}]
        other = agent_body(subagent=True)  # a non-fork subagent with an assistant turn: the Agent call isn't a fork
        explore = cap.reply_message(cap.reply_events("m", "agent:Explore"))["content"][0]
        other["messages"] += [{"role": "assistant", "content": [explore]},
                              {"role": "user", "content": [{"type": "tool_result", "tool_use_id": explore["id"],
                                                            "content": "done"}]}]
        unmarked = fork_body(agent_body())
        unmarked["system"][0]["text"] = unmarked["system"][0]["text"].replace(" cc_is_subagent=true;", "")
        cases = {"fork, first request": (fork, True), "fork, later request": (fork_later, False),
                 "subagent with an assistant turn": (other, False), "fresh subagent": (agent_body(subagent=True), True),
                 "unmarked": (unmarked, False), "main agent": (agent_body(), False)}
        for label, (body, first) in cases.items():
            with self.subTest(label):
                self.assertIs(cap.first_subagent_body(body), first)
        reqs = [cap.Request(b, {}) for b in (agent_body(), fork, fork_later, unmarked)]
        self.assertEqual(cap.fresh_subagent_requests(reqs), [reqs[1]])

    def test_a_fresh_subagent_with_no_sub_reply_left_gets_text(self) -> None:
        stub = self.stub(["agent:Explore", "bash:ls"])
        self.assertEqual(stub.next_reply(agent_body(subagent=True)), "text")
        self.assertEqual(stub.replies, ["agent:Explore", "bash:ls"])  # the main agent's replies stay

    def test_separate_fresh_subagents_take_sub_replies_in_order(self) -> None:
        stub = self.stub(["sub:agent:Explore", "sub:agent:general-purpose"])
        one, two = agent_body(subagent=True, user_text="task one"), agent_body(subagent=True, user_text="task two")
        self.assertEqual([stub.next_reply(one), stub.next_reply(two)], ["agent:Explore", "agent:general-purpose"])
        self.assertEqual(stub.replies, [])

    def test_a_retried_first_request_takes_the_next_sub_reply(self) -> None:
        # Pinned behaviour: the stub can't tell a retry from another subagent's first request, so a retried first
        # request consumes the next sub: reply (the stub answers 200, so Claude Code has no reason to retry).
        stub = self.stub(["sub:agent:Explore", "sub:agent:general-purpose"])
        fresh = agent_body(subagent=True)
        self.assertEqual([stub.next_reply(fresh), stub.next_reply(json.loads(json.dumps(fresh)))],
                         ["agent:Explore", "agent:general-purpose"])

    def test_subagent_body_reads_the_billing_header(self) -> None:
        self.assertTrue(cap.subagent_body(agent_body(subagent=True)))
        for body in (agent_body(), probe_body(), {}, {"system": [None]}, {"system": []}):
            self.assertFalse(cap.subagent_body(body))

    def test_foreground_agent_reply_waits_for_the_subagent(self) -> None:
        fg = cap.reply_message(cap.reply_events("m", "agent:general-purpose:foreground"))["content"][0]["input"]
        bg = cap.reply_message(cap.reply_events("m", "agent:general-purpose"))["content"][0]["input"]
        self.assertEqual((fg["subagent_type"], fg["run_in_background"]), ("general-purpose", False))
        self.assertNotIn("run_in_background", bg)

    def test_agent_reply_starts_that_subagent(self) -> None:
        msg = cap.reply_message(cap.reply_events("claude-x", "agent:Explore"))
        block = msg["content"][0]
        self.assertEqual((msg["stop_reason"], block["type"], block["name"]), ("tool_use", "tool_use", "Agent"))
        self.assertEqual(block["input"]["subagent_type"], "Explore")
        self.assertTrue(block["input"]["prompt"] and block["input"]["description"])

    def test_saves_the_body_and_allow_listed_headers_only(self) -> None:
        tmp = tmpdir(self)
        stub = start_stub(self)
        stub.sink, stub.replies = tmp, ["text"]
        secret = "sk-ant-" + "not-a-real-key"
        body = request()
        status, data = http_post(stub_url(stub), "/v1/messages?beta=true", json.dumps(body).encode(),
                                 {"Authorization": f"Bearer {secret}", "x-api-key": secret,
                                  "anthropic-beta": "b1,b2", "content-type": "application/json"})
        self.assertEqual(status, 200)
        self.assertIn(b"text_delta", data)
        self.assertTrue((tmp / "00_v1_messages.json").is_file())
        headers_file = tmp / "00_v1_messages.headers.json"
        self.assertTrue(headers_file.is_file())
        self.assertEqual(set(json.loads(headers_file.read_text())), {"anthropic-beta"})
        for f in tmp.iterdir():
            self.assertNotIn(secret, f.read_text(), f.name)
        reqs = cap.load_requests(tmp)
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0].body, body)
        self.assertEqual(cap.session_id_of(tmp), UUID)

    def test_invalid_json_does_not_crash_the_handler(self) -> None:
        stub = start_stub(self)
        stub.replies = []
        status, data = http_post(stub_url(stub), "/v1/messages", b"{not json")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["content"], [{"type": "text", "text": "ok"}])
        stub.replies = None
        self.assertEqual(http_post(stub_url(stub), "/v1/messages", b"{not json")[0], 400)
        self.assertEqual(http_post(stub_url(stub), "/v1/messages", json.dumps(request()).encode())[0], 400)

    def test_next_reply_takes_the_parsed_body(self) -> None:
        stub = cap._Stub()
        self.addCleanup(stub.server_close)
        self.assertIsNone(stub.next_reply(request()))
        stub.replies = ["bash:ls"]
        self.assertEqual(stub.next_reply(side_call_body()), "text")  # a side call leaves the scripted reply
        self.assertEqual(stub.next_reply({}), "text")
        self.assertEqual(stub.next_reply(request()), "bash:ls")
        self.assertEqual(stub.next_reply(request()), "text")


# --------------------------------------------------------------------------- run

class RunTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tmpdir(self)
        (self.tmp / "repo").mkdir()
        self.enterContext(mock.patch.multiple(cap, TRASH=self.tmp / "trash", REPO_ROOT=self.tmp / "repo"))
        self.enterContext(mock.patch("pathlib.Path.home", return_value=self.tmp / "home"))
        self.enterContext(mock.patch.dict(os.environ, {"CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli",
                                                       "ANTHROPIC_API_KEY": "parent-key", "ANTHROPIC_MODEL": "m"}))

    def assert_clean_env(self, env: dict[str, str], sc: cap.Scenario) -> None:
        allowed = {"ANTHROPIC_BASE_URL", *dict(sc.env)}
        self.assertEqual(sorted(k for k in env if k.startswith(("CLAUDE", "ANTHROPIC")) and k not in allowed), [])
        self.assertTrue(env["ANTHROPIC_BASE_URL"].startswith("http://127.0.0.1:"))
        for k, v in sc.env:
            self.assertEqual(env[k], v)

    def post_main(self, env: dict[str, str], body: dict | None = None) -> None:
        """What `claude` would do: send one main request (or `body`) to the stub named in its environment."""
        http_post(env["ANTHROPIC_BASE_URL"], "/v1/messages?beta=true", json.dumps(body or request()).encode(),
                  {"anthropic-beta": "b1"})

    def status(self, sink: Path) -> dict:
        status = cap.load_status(sink)
        self.assertIsInstance(status, dict)
        self.assertLessEqual({"scenario", "model", "requests", "tree", "ok", "problems", "steps"}, set(status))
        return status

    def test_clean_env_drops_parent_session_variables(self) -> None:
        sc = cap.Scenario("x", "print", (), "", (("ANTHROPIC_API_KEY", "dummy"),))
        with mock.patch.dict("os.environ", {"CLAUDECODE": "1", "CLAUDE_EFFORT": "xhigh",
                                            "ANTHROPIC_DEFAULT_OPUS_MODEL": "m", "PATH": "/bin"}, clear=True):
            env = cap.clean_env(sc, "http://127.0.0.1:1")
        self.assertEqual(env, {"PATH": "/bin", "ANTHROPIC_BASE_URL": "http://127.0.0.1:1",
                               "ANTHROPIC_API_KEY": "dummy"})

    def test_project_mcp_servers_are_read_from_the_repo_root(self) -> None:
        with mock.patch.object(cap, "REPO_ROOT", self.tmp):
            self.assertEqual(cap.project_mcp_servers(), [])
            (self.tmp / ".mcp.json").write_text(json.dumps({"mcpServers": {"b": {}, "a": {}}}))
            self.assertEqual(cap.project_mcp_servers(), ["a", "b"])
            (self.tmp / ".mcp.json").write_text("not json")
            self.assertEqual(cap.project_mcp_servers(), [])

    def test_run_settings_merge_into_one_flag(self) -> None:
        self.assertEqual(cap.run_settings(), [])
        folder = self.tmp / "mem"
        self.assertEqual(json.loads(cap.run_settings(folder, False)[1]),
                         {"autoMemoryEnabled": False, "autoMemoryDirectory": str(folder)})
        (self.tmp / "repo" / ".mcp.json").write_text(json.dumps({"mcpServers": {"local": {}}}))
        flag, value = cap.run_settings(folder)
        self.assertEqual((flag, json.loads(value)), ("--settings", {"disabledMcpjsonServers": ["local"],
                                                                     "autoMemoryEnabled": True,
                                                                     "autoMemoryDirectory": str(folder)}))

    def test_memory_run_seeds_a_folder_then_trashes_it(self) -> None:
        (self.tmp / "repo" / ".mcp.json").write_text(json.dumps({"mcpServers": {"local": {}}}))
        for name, on in (("print-memory", True), ("print-memory-off", False)):
            with self.subTest(name):
                seen: dict[str, Any] = {}

                def fake_run(cmd: list[str], *args: object, **kw: object) -> subprocess.CompletedProcess:
                    settings = json.loads(cmd[cmd.index("--settings") + 1])
                    folder = Path(settings["autoMemoryDirectory"])
                    seen.update(settings=settings, folder=folder, files=sorted(p.name for p in folder.iterdir()),
                                index=(folder / "MEMORY.md").read_text(),
                                topic=(folder / "capture-probe.md").read_text())
                    self.post_main(kw["env"])  # type: ignore[arg-type]
                    return subprocess.CompletedProcess(cmd, 0, "", "")

                stub = start_stub(self)
                with mock.patch.object(cap.subprocess, "run", side_effect=fake_run) as run:
                    cap.run_one(stub, all_scenarios()[name], "claude-opus-5-5", self.tmp / "captures" / name, 5)
                self.assertEqual(run.call_args.args[0].count("--settings"), 1)
                self.assertEqual(seen["settings"]["autoMemoryEnabled"], on)
                self.assertEqual(seen["settings"]["disabledMcpjsonServers"], ["local"])
                self.assertEqual(seen["files"], ["MEMORY.md", "capture-probe.md"])
                self.assertEqual(seen["index"], f"{SEEDED_LINES[0]}\n")
                self.assertIn(cap.MEMORY_TOPIC, seen["topic"])
                self.assertFalse(seen["folder"].exists())
                self.assertTrue(any(p.name.startswith(seen["folder"].name) for p in (self.tmp / "trash").iterdir()))

    def memory_run(self, name: str, error: BaseException | None = None,
                   trash_error: OSError | None = None) -> tuple[Path, Path, str]:
        """run_one of a -p memory scenario whose `claude` sends the seeded index from the folder it was given, then
        raises `error`; `trash_error` makes moving that folder to the Trash fail. Returns (folder, sink, line)."""
        seen: dict[str, Path] = {}
        real_to_trash = cap.to_trash

        def fake_run(cmd: list[str], *args: object, **kw: object) -> subprocess.CompletedProcess:
            folder = seen["folder"] = Path(json.loads(cmd[cmd.index("--settings") + 1])["autoMemoryDirectory"])
            self.addCleanup(shutil.rmtree, folder, True)  # in case it was not moved
            seeded = request(reminders=(memory_reminder(cap.MEMORY_LINE, folder=str(folder)),))
            self.post_main(kw["env"], seeded)  # type: ignore[arg-type]
            if error is not None:
                raise error
            return subprocess.CompletedProcess(cmd, 0, "", "")

        def fake_to_trash(path: Path) -> None:
            if trash_error is not None and path.name.startswith("pico-memory-"):
                raise trash_error
            real_to_trash(path)

        stub, sink = start_stub(self), self.tmp / "captures" / name
        with mock.patch.object(cap.subprocess, "run", side_effect=fake_run), \
                mock.patch.object(cap, "to_trash", side_effect=fake_to_trash), captured(io.StringIO(), io.StringIO()):
            line = cap.run_one(stub, all_scenarios()[name], "claude-opus-5-5", sink, 5)
        return seen["folder"], sink, line

    def assert_trashed(self, folder: Path) -> None:
        self.assertTrue(folder.name.startswith("pico-memory-"), folder)
        self.assertFalse(folder.exists())
        self.assertTrue(any(p.name.startswith(folder.name) for p in (self.tmp / "trash").iterdir()))

    def test_memory_run_with_the_seeded_index_is_ok(self) -> None:
        folder, sink, line = self.memory_run("print-memory")
        self.assert_trashed(folder)
        self.assertEqual((self.status(sink)["ok"], self.status(sink)["problems"]), (True, []))
        self.assertEqual(line, "print-memory: 1 request(s)")

    def test_memory_folder_is_trashed_after_a_timeout(self) -> None:
        folder, sink, _ = self.memory_run("print-memory", subprocess.TimeoutExpired(["claude"], 5))
        self.assert_trashed(folder)
        status = self.status(sink)
        self.assertFalse(status["ok"])
        self.assertIn("timed out after 5 s", status["problems"])

    def test_memory_folder_is_trashed_when_the_run_raises(self) -> None:
        with self.assertRaisesRegex(OSError, "claude not found"):
            self.memory_run("print-memory-off", OSError("claude not found"))
        folder = next(p for p in (self.tmp / "trash").iterdir() if p.name.startswith("pico-memory-"))
        self.assertTrue((folder / "MEMORY.md").is_file())  # the seeded folder, moved whole

    def test_a_memory_folder_left_behind_is_a_warning_not_a_lost_capture(self) -> None:
        folder, sink, _ = self.memory_run("print-memory", trash_error=OSError("Trash is full"))
        self.assertTrue(folder.exists())
        status = self.status(sink)
        self.assertEqual((status["ok"], status["requests"]), (True, 1))
        self.assertEqual(status["warnings"], ["memory folder not moved to the Trash: Trash is full"])

    def run_steps(self, sc: cap.Scenario, bodies: list[dict]) -> tuple[str, dict]:
        """run_one of a step scenario whose `claude` sends `bodies` and passes every step."""
        stub, sink = start_stub(self), self.tmp / "captures" / sc.name

        def fake_drive(cmd: list[str], env: dict[str, str], steps: tuple, *a: object, **kw: object):  # noqa: ANN202
            for body in bodies:
                self.post_main(env, body)
            return "log", [{"kind": k, "value": v, "ok": True, "detail": ""} for k, v in steps]

        with mock.patch.object(cap, "drive_steps", side_effect=fake_drive):
            line = cap.run_one(stub, sc, "claude-opus-5-5", sink, 5)
        return line, self.status(sink)

    def test_a_step_run_that_starts_no_subagent_fails(self) -> None:
        sc = all_scenarios()["print-agent-custom-as-subagent"]
        line, status = self.run_steps(sc, [request()])
        self.assertFalse(status["ok"])
        self.assertEqual(status["problems"], ["expected 1 subagent(s), captured 0; no request is marked "
                                              "cc_is_subagent=true: has Claude Code changed the marker?"])
        self.assertIn("expected 1 subagent(s), captured 0", line)
        _, status = self.run_steps(sc, [request(), agent_body(subagent=True)])
        self.assertEqual((status["ok"], status["problems"]), (True, []))

    def test_session_id_of_skips_files_without_an_id(self) -> None:
        bodies = [probe_body(), "not json", {"metadata": {"user_id": "not json"}},
                  {"metadata": {"user_id": json.dumps({"device_id": "d"})}}, {"metadata": None}, request()]
        for i, b in enumerate(bodies):
            (self.tmp / f"{i:02d}_v1_messages.json").write_text(b if isinstance(b, str) else json.dumps(b))
        self.assertEqual(cap.session_id_of(self.tmp), UUID)

    def test_session_id_of_is_none_without_an_id(self) -> None:
        (self.tmp / "00_v1_messages.json").write_text(json.dumps(probe_body()))
        self.assertIsNone(cap.session_id_of(self.tmp))
        self.assertIsNone(cap.session_id_of(self.tmp / "missing"))

    def test_trash_session_moves_only_that_session(self) -> None:
        project = self.tmp / "home" / ".claude" / "projects" / "proj-dir"
        (project / UUID).mkdir(parents=True)
        (project / UUID / "agent.jsonl").write_text("{}")
        (project / f"{UUID}.jsonl").write_text("{}")
        (project / f"{UUID2}.jsonl").write_text("{}")
        moved = cap.trash_session(UUID)
        self.assertEqual(sorted(moved), sorted([UUID, f"{UUID}.jsonl"]))
        self.assertEqual([p.name for p in project.iterdir()], [f"{UUID2}.jsonl"])
        trashed = sorted(p.name for p in (self.tmp / "trash").iterdir())
        self.assertEqual(len(trashed), 2)
        self.assertTrue(all(n.startswith(UUID) for n in trashed), trashed)

    def test_load_status_is_none_without_a_status_file(self) -> None:
        self.assertIsNone(cap.load_status(self.tmp))
        self.assertIsNone(cap.load_status(self.tmp / "missing"))

    def run_print(self, sc: cap.Scenario, *, post: bool = True, timeout: bool = False,
                  model: str = "claude-opus-5-5") -> tuple[str, mock.MagicMock, Path]:
        stub, sink = start_stub(self), self.tmp / "captures" / sc.name

        def fake_run(cmd: list[str], *args: object, **kw: object) -> subprocess.CompletedProcess:
            if post:
                self.post_main(kw["env"])  # type: ignore[arg-type]
            if timeout:
                raise subprocess.TimeoutExpired(cmd, 1)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with mock.patch.object(cap.subprocess, "run", side_effect=fake_run) as run:
            line = cap.run_one(stub, sc, model, sink, 5, tree="tree-x")
        return line, run, sink

    def test_print_run_command_env_and_status(self) -> None:
        sc = all_scenarios()["print-bare"]
        line, run, sink = self.run_print(sc)
        cmd, kw = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(cmd[:2], ["claude", "-p"])
        self.assertTrue(contains(cmd, ["--model", "claude-opus-5-5"]), cmd)
        self.assertTrue(contains(cmd, list(sc.args)), cmd)
        self.assertIn("--no-session-persistence", cmd)
        self.assertEqual(kw["cwd"], self.tmp / "repo")
        self.assert_clean_env(kw["env"], sc)
        status = self.status(sink)
        self.assertEqual({k: status[k] for k in ("scenario", "model", "requests", "tree", "ok", "problems", "steps")},
                         {"scenario": "print-bare", "model": "claude-opus-5-5", "requests": 1, "tree": "tree-x",
                          "ok": True, "problems": [], "steps": []})
        self.assertEqual(line, "print-bare: 1 request(s)")

    def test_pinned_model_is_the_one_passed_and_recorded(self) -> None:
        sc = all_scenarios()["print-model-opus-5-6"]
        _, run, sink = self.run_print(sc, model="claude-opus-5-5")
        cmd = run.call_args.args[0]
        self.assertEqual(cmd.count("--model"), 1)
        self.assertTrue(contains(cmd, ["--model", "claude-opus-5-6"]), cmd)
        self.assertEqual(self.status(sink)["model"], "claude-opus-5-6")

    def test_print_timeout_fails_the_run(self) -> None:
        line, _, sink = self.run_print(all_scenarios()["print-default"], timeout=True)
        status = self.status(sink)
        self.assertEqual((status["ok"], status["requests"]), (False, 1))
        self.assertTrue(status["problems"])
        self.assertEqual(line, f"print-default: 1 request(s) — FAILED: {'; '.join(status['problems'])}")

    def test_no_request_fails_the_run(self) -> None:
        line, _, sink = self.run_print(all_scenarios()["print-default"], post=False)
        status = self.status(sink)
        self.assertEqual((status["ok"], status["requests"]), (False, 0))
        self.assertTrue(status["problems"])
        self.assertEqual(line, f"print-default: 0 request(s) — FAILED: {'; '.join(status['problems'])}")

    def test_interactive_run_command_and_session_cleanup(self) -> None:
        sc = all_scenarios()["interactive-append"]
        project = self.tmp / "home" / ".claude" / "projects" / "proj-dir"
        project.mkdir(parents=True)
        (project / f"{UUID}.jsonl").write_text("{}")
        (project / f"{UUID2}.jsonl").write_text("{}")
        stub, sink = start_stub(self), self.tmp / "captures" / sc.name
        proc = mock.MagicMock(pid=424242, returncode=0)  # beyond macOS's pid range: nothing real is signalled
        proc.poll.return_value = 0
        proc.wait.return_value = 0

        def fake_popen(cmd: list[str], *args: object, **kw: object) -> mock.MagicMock:
            self.post_main(kw["env"])  # type: ignore[arg-type]
            return proc

        # subprocess.run too: stopping the session may shell out (pkill), and nothing real may be signalled.
        with mock.patch.object(cap.subprocess, "Popen", side_effect=fake_popen) as popen, \
                mock.patch.object(cap.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, b"", b"")), \
                mock.patch.object(cap.os, "killpg"):
            line = cap.run_one(stub, sc, "claude-opus-5-5", sink, 5, tree="tree-x")
        self.assertEqual(popen.call_count, 1)
        cmd, kw = popen.call_args.args[0], popen.call_args.kwargs
        self.assertEqual(cmd[:4], ["script", "-q", "/dev/null", "claude"])
        self.assertTrue(contains(cmd, ["--model", "claude-opus-5-5"]), cmd)
        self.assertTrue(contains(cmd, list(sc.args)), cmd)
        self.assertNotIn("--no-session-persistence", cmd)
        self.assertNotIn("-p", cmd)
        self.assertEqual(kw["cwd"], self.tmp / "repo")
        self.assert_clean_env(kw["env"], sc)
        self.assertEqual([p.name for p in project.iterdir()], [f"{UUID2}.jsonl"])
        status = self.status(sink)
        self.assertEqual((status["ok"], status["requests"], status["steps"]), (True, 1, []))
        self.assertEqual(line, "interactive-append: 1 request(s)")

    def test_steps_run_command_replies_and_failed_step(self) -> None:
        sc = all_scenarios()["print-switch-mid-turn"]
        stub, sink = start_stub(self), self.tmp / "captures" / sc.name
        outcomes = [{"kind": k, "value": v, "ok": True, "detail": ""} for k, v in sc.steps]
        outcomes[-1] = outcomes[-1] | {"ok": False, "detail": "no result"}
        seen: dict[str, object] = {}

        def fake_drive(cmd: list[str], env: dict[str, str], steps: tuple, timeout: int, *a: object,
                       **kw: object) -> tuple[str, list[dict]]:
            seen["replies"] = None if stub.replies is None else list(stub.replies)
            self.post_main(env)
            return "log", outcomes

        with mock.patch.object(cap, "drive_steps", side_effect=fake_drive) as drive:
            line = cap.run_one(stub, sc, "claude-opus-5-5", sink, 5, tree="tree-x")
        cmd, env, steps = drive.call_args.args[:3]
        self.assertEqual(cmd[:2], ["claude", "-p"])
        for run in (["--input-format", "stream-json"], ["--output-format", "stream-json"], ["--verbose"],
                    ["--model", "claude-opus-5-5"], ["--no-session-persistence"], list(sc.args)):
            self.assertTrue(contains(cmd, run), (run, cmd))
        self.assertEqual(tuple(steps), sc.steps)
        self.assert_clean_env(env, sc)
        self.assertEqual(seen["replies"], list(sc.replies))
        self.assertIsNone(stub.replies)
        status = self.status(sink)
        self.assertEqual((status["ok"], status["requests"], status["steps"]), (False, 1, outcomes))
        self.assertTrue(status["problems"])
        self.assertEqual(line, f"print-switch-mid-turn: 1 request(s) — FAILED: {'; '.join(status['problems'])}")

    def cmd_run(self, fake_run_one: object, scenario: tuple[str, ...] | None = ("print-default", "print-append"),
                prompt_file: str | None = None) -> tuple[int, str]:
        """cmd_run with run_one faked; scenario=None means every scenario, as when `run` gets no --scenario."""
        ns = argparse.Namespace(scenario=None if scenario is None else list(scenario), model="claude-opus-5-5",
                                timeout=1, prompt_file=prompt_file)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.multiple(cap, CAPTURES=self.tmp / "captures", cc_version=mock.Mock(return_value="9.9.9"),
                                 tree_state=mock.Mock(return_value=""), run_one=mock.Mock(side_effect=fake_run_one)), \
                captured(out, err):
            rc = cap.cmd_run(ns)
        return rc, out.getvalue() + err.getvalue()

    @staticmethod
    def write_status(sink: Path, name: str, ok: bool) -> str:
        sink.mkdir(parents=True, exist_ok=True)
        problems = [] if ok else ["no request captured"]
        (sink / "status.json").write_text(json.dumps({"scenario": name, "model": "m", "requests": int(ok), "tree": "",
                                                      "ok": ok, "problems": problems, "steps": []}))
        return f"{name}: {int(ok)} request(s)" + ("" if ok else f" — FAILED: {problems[0]}")

    def test_cmd_run_keeps_going_after_a_scenario_raises(self) -> None:
        calls = []

        def fake_run_one(stub: object, sc: cap.Scenario, model: str, sink: Path, *a: object, **kw: object) -> str:
            calls.append(sc.name)
            if sc.name == "print-default":
                raise RuntimeError("claude crashed")
            return self.write_status(sink, sc.name, True)

        rc, output = self.cmd_run(fake_run_one)
        self.assertEqual(rc, 1)
        self.assertEqual(sorted(calls), ["print-append", "print-default"])
        self.assertIn("print-default", output)

    def test_cmd_run_fails_when_a_scenario_reports_failure(self) -> None:
        rc, _ = self.cmd_run(lambda stub, sc, model, sink, *a, **kw: self.write_status(sink, sc.name,
                                                                                       sc.name != "print-append"))
        self.assertEqual(rc, 1)

    def test_cmd_run_succeeds_when_every_scenario_does(self) -> None:
        rc, _ = self.cmd_run(lambda stub, sc, model, sink, *a, **kw: self.write_status(sink, sc.name, True))
        self.assertEqual(rc, 0)

    def recording_run_one(self) -> tuple[list[tuple[str, tuple[str, ...], Path]], Any]:
        """A run_one fake that succeeds, and the (scenario, args, sink) of each call it gets."""
        calls: list[tuple[str, tuple[str, ...], Path]] = []

        def fake_run_one(stub: object, sc: cap.Scenario, model: str, sink: Path, *a: object, **kw: object) -> str:
            calls.append((sc.name, sc.args, sink))
            return self.write_status(sink, sc.name, True)
        return calls, fake_run_one

    def assert_refused(self, prompt_file: str, scenario: tuple[str, ...] | None = None) -> str:
        """`run --prompt-file` exits 2 before it runs anything or creates a folder. Returns its output."""
        calls, fake_run_one = self.recording_run_one()
        rc, output = self.cmd_run(fake_run_one, scenario=scenario, prompt_file=prompt_file)
        self.assertEqual(rc, 2, output)
        self.assertEqual(calls, [])
        self.assertFalse((self.tmp / "captures").exists())
        return output

    def prompt(self) -> Path:
        prompt = self.tmp / "my prompt.md"
        prompt.write_text("MY PROMPT\n")
        return prompt

    def test_prompt_file_runs_only_file_scenarios_under_custom(self) -> None:
        prompt = self.prompt()
        file_scs = [s for s in cap.scenarios(prompt) if s.name.endswith("-system-prompt-file")]
        expected = [s.name for s in sorted(file_scs, key=lambda s: s.mode != "print")]
        self.assertTrue(expected)
        calls, fake_run_one = self.recording_run_one()
        rc, _ = self.cmd_run(fake_run_one, scenario=None, prompt_file=str(prompt))
        self.assertEqual(rc, 0)
        runs = [c for c in calls if c[0] != "warm-up"]
        self.assertEqual([c[0] for c in runs], expected)
        custom = self.tmp / "captures" / "custom" / "9.9.9"
        for name, args, sink in runs:
            with self.subTest(name):
                self.assertTrue(contains(list(args), ["--system-prompt-file", str(prompt.resolve())]), args)
                self.assertEqual(sink, custom / name)
        # The marker prompt is not written, and there is no <version>/ folder for summarize to read.
        self.assertEqual(sorted(p.name for p in custom.iterdir()), sorted([*expected, "meta.json"]))
        self.assertFalse((self.tmp / "captures" / "9.9.9").exists())

    def test_prompt_file_with_one_scenario_runs_the_warm_up_and_it(self) -> None:
        calls, fake_run_one = self.recording_run_one()
        rc, output = self.cmd_run(fake_run_one, scenario=("interactive-system-prompt-file",),
                                  prompt_file=str(self.prompt()))
        self.assertEqual(rc, 0, output)
        custom = self.tmp / "captures" / "custom" / "9.9.9"
        self.assertEqual([(name, sink) for name, _, sink in calls],
                         [("warm-up", custom / "_warm-up"),
                          ("interactive-system-prompt-file", custom / "interactive-system-prompt-file")])

    def test_prompt_file_refuses_a_mixed_scenario_list(self) -> None:
        output = self.assert_refused(str(self.prompt()), ("interactive-system-prompt-file", "interactive-default"))
        self.assertIn("interactive-default", output)
        self.assertNotIn("interactive-system-prompt-file", output)

    def test_prompt_file_refuses_a_scenario_that_reads_no_file(self) -> None:
        self.assertIn("print-default", self.assert_refused(str(self.prompt()), ("print-default",)))

    def test_prompt_file_must_exist(self) -> None:
        self.assertIn("no such prompt file", self.assert_refused(str(self.tmp / "missing.md")))

    def test_empty_prompt_file_is_an_error_not_a_full_run(self) -> None:
        self.assertIn("no such prompt file", self.assert_refused(""))

    def test_prompt_file_must_not_be_a_folder(self) -> None:
        self.assertIn("no such prompt file", self.assert_refused(str(self.tmp)))

    def test_relative_prompt_file_is_resolved_against_the_callers_cwd(self) -> None:
        # claude runs with cwd=REPO_ROOT, so a relative path must be made absolute first.
        elsewhere = self.tmp / "elsewhere"
        (elsewhere / "prompts").mkdir(parents=True)
        (elsewhere / "prompts" / "p.md").write_text("MY PROMPT\n")
        self.enterContext(contextlib.chdir(elsewhere))
        calls, fake_run_one = self.recording_run_one()
        rc, output = self.cmd_run(fake_run_one, scenario=("print-system-prompt-file",), prompt_file="prompts/p.md")
        self.assertEqual(rc, 0, output)
        self.assertEqual([args for _, args, _ in calls],
                         [("--system-prompt-file", str((elsewhere / "prompts" / "p.md").resolve()))])


class OutcomeTests(unittest.TestCase):
    """outcome_problems: what a run that went through every step still got wrong."""
    FOLDER = Path("/capture-run/pico-memory-probe")  # the seeded folder run_one passes in

    @staticmethod
    def reqs(*bodies: dict) -> list[cap.Request]:
        return [cap.Request(b, {}) for b in bodies]

    def problems(self, name: str, *bodies: dict) -> list[str]:
        return cap.outcome_problems(all_scenarios()[name], self.reqs(*bodies), self.FOLDER)

    def seeded(self, *lines: str, folder: Path = FOLDER, subagent: bool = False) -> dict:
        body = request(reminders=(memory_reminder(*lines, folder=str(folder)),))
        if subagent:
            body["system"][0]["text"] += " cc_is_subagent=true;"
        return body

    def test_wrong_subagent_counts(self) -> None:
        later = agent_body(subagent=True)
        later["messages"].append({"role": "assistant", "content": [{"type": "text", "text": "ok"}]})
        fresh = agent_body(subagent=True)
        cases = {("print-nested-agents", 2): [request(), fresh, later, fresh],
                 ("print-agent-custom-as-subagent", 0): [request(), later],  # marked, but no first request
                 ("print-switch-between-turns", 1): [request(), fresh],
                 ("print-nested-agents-depth-1", 2): [request(), fresh, fresh]}
        for (name, n), bodies in cases.items():
            with self.subTest(name):
                self.assertEqual(self.problems(name, *bodies),
                                 [f"expected {all_scenarios()[name].subagents} subagent(s), captured {n}"])

    def test_no_marked_request_points_at_the_marker(self) -> None:
        (problem,) = self.problems("print-nested-agents", request(), request("again"))
        self.assertTrue(problem.startswith("expected 3 subagent(s), captured 0; "), problem)
        self.assertIn("cc_is_subagent=true", problem)

    def test_right_counts_and_runs_without_steps_pass(self) -> None:
        fresh = agent_body(subagent=True)
        self.assertEqual(self.problems("print-nested-agents", request(), fresh, fresh, fresh), [])
        self.assertEqual(self.problems("print-agent-custom-as-subagent", request(), fork_body(request())), [])
        self.assertEqual(self.problems("print-switch-between-turns", request()), [])
        self.assertEqual(self.problems("print-default", request(), fresh), [])  # no steps: not counted

    def test_memory_on_needs_the_seeded_index_in_the_first_main_request(self) -> None:
        self.assertEqual(self.problems("print-memory", probe_body(), self.seeded(cap.MEMORY_LINE)), [])
        self.assertEqual(self.problems("print-memory-agent-explore", self.seeded(cap.MEMORY_LINE),
                                       agent_body(subagent=True)), [])
        for label, bodies in (("no reminder", [request()]),
                              ("only a subagent has it", [request(), self.seeded(cap.MEMORY_LINE, subagent=True)])):
            with self.subTest(label):
                (problem,) = [p for p in self.problems("print-memory-agent-explore", *bodies) if "subagent" not in p]
                self.assertIn("seeded MEMORY.md index is not in the first main request", problem)

    def test_memory_on_with_another_folders_index(self) -> None:
        other = self.seeded(cap.MEMORY_LINE, "- [Private](p.md) — SENTINEL-OTHER", folder=Path(MEMORY_FOLDER))
        self.assertEqual(self.problems("print-memory", other),
                         ["the first main request has a MEMORY.md index from another folder than the seeded one"])
        both = request(reminders=(memory_reminder(cap.MEMORY_LINE, folder=str(self.FOLDER)),
                                  memory_reminder("- [Private](p.md)", folder=MEMORY_FOLDER)))
        self.assertIn("the first main request has a MEMORY.md index from another folder than the seeded one",
                      self.problems("print-memory", both))

    def test_memory_off_must_send_no_index(self) -> None:
        self.assertEqual(self.problems("print-memory-off", request()), [])
        for label, body in (("the seeded index", self.seeded(cap.MEMORY_LINE)),
                            ("another auto-memory reminder", self.seeded("- [Private](p.md)",
                                                                         folder=Path(MEMORY_FOLDER)))):
            with self.subTest(label):
                self.assertEqual(self.problems("print-memory-off", body),
                                 ["auto-memory is off, yet the first main request has a MEMORY.md index"])


# --------------------------------------------------------------------------- stream-json steps

# A stand-in for `claude -p --input-format stream-json`: reads stdin lines, prints stream-json events.
FAKE_CLAUDE = '''\
import json, signal, sys
signal.alarm(20)  # never outlive the test
sys.stderr.write("fake-claude-stderr\\n")
sys.stderr.flush()
if "--exit-now" in sys.argv:
    sys.exit(0)


def emit(obj):
    print(json.dumps(obj), flush=True)


for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("type") == "control_request":
        mode = msg["request"].get("mode")
        if mode == "bad":
            response = {"subtype": "error", "request_id": msg["request_id"], "error": "unknown mode bad"}
        else:
            response = {"subtype": "success", "request_id": msg["request_id"], "response": {"mode": mode}}
        emit({"type": "control_response", "response": response})
        continue
    text = msg["message"]["content"]
    if text == "exit":
        sys.exit(0)
    if text == "silent":
        continue
    if text == "tool":
        emit({"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "true"}}]}})
    emit({"type": "result", "subtype": "error_max_turns" if text == "max-turns" else "success",
          "is_error": text == "error"})
'''


class DriveStepsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tmpdir(self)
        self.fake = self.tmp / "fake_claude.py"
        self.fake.write_text(FAKE_CLAUDE)

    def drive(self, steps: tuple[tuple[str, str], ...], timeout: int = 3, *flags: str,
              **kw: object) -> tuple[str, list[dict]]:
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.tmp)}
        return cap.drive_steps([sys.executable, "-I", str(self.fake), *flags], env, steps, timeout, **kw)

    def assert_outcomes(self, outcomes: list[dict], steps: tuple, oks: list[bool]) -> None:
        self.assertEqual([(o["kind"], o["value"]) for o in outcomes], list(steps))
        self.assertEqual([o["ok"] for o in outcomes], oks, outcomes)
        for o in outcomes:
            self.assertEqual(set(o), {"kind", "value", "ok", "detail"})
            self.assertIsInstance(o["detail"], str)

    def test_one_ok_outcome_per_step(self) -> None:
        steps = (("say", "turn 1"), ("mode", "plan"), ("send", "tool"), ("tool_call", ""), ("result", ""),
                 ("say", "turn 2"))
        log, outcomes = self.drive(steps, 5, stderr_path=self.tmp / "stderr.log")
        self.assertIsInstance(log, str)
        self.assert_outcomes(outcomes, steps, [True] * len(steps))
        self.assertIn("fake-claude-stderr", (self.tmp / "stderr.log").read_text())

    def test_error_results_and_a_refused_mode_fail(self) -> None:
        steps = (("say", "error"), ("say", "max-turns"), ("mode", "bad"), ("say", "fine"))
        _, outcomes = self.drive(steps)
        self.assert_outcomes(outcomes, steps, [False, False, False, True])
        self.assertIn("unknown mode bad", outcomes[2]["detail"])

    def test_missing_result_or_tool_call_fails(self) -> None:
        steps = (("say", "silent"), ("send", "no tool here"), ("tool_call", ""))
        _, outcomes = self.drive(steps, 1)
        self.assert_outcomes(outcomes, steps, [False, True, False])

    def test_a_result_that_arrives_during_another_wait_is_kept(self) -> None:
        steps = (("send", "turn 1"), ("mode", "plan"), ("result", ""))  # the result comes before the mode's answer
        _, outcomes = self.drive(steps)
        self.assert_outcomes(outcomes, steps, [True, True, True])

    def test_wait_ends_once_the_process_has_exited(self) -> None:
        start = time.monotonic()
        _, outcomes = self.drive((("say", "exit"),), 5)
        self.assertLess(time.monotonic() - start, 3.5)
        self.assert_outcomes(outcomes, (("say", "exit"),), [False])

    def test_send_to_an_exited_process_fails_without_raising(self) -> None:
        steps = (("result", ""), ("send", "late"), ("say", "later"))
        start = time.monotonic()
        _, outcomes = self.drive(steps, 5, "--exit-now")
        self.assertLess(time.monotonic() - start, 4)
        self.assert_outcomes(outcomes, steps, [False, False, False])

    def test_unknown_step_kind_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.drive((("jump", ""),), 1)


# --------------------------------------------------------------------------- renderers

class RenderTests(unittest.TestCase):
    def test_matrix_counts_deferred_tools_not_the_server_note(self) -> None:
        r = cap.Request(request(system_turn=DEFERRED + "\n\n" + SYSTEM_TURN), {})
        text = cap.render_matrix("9.9.9", "m", {"print-default": [r]}, all_scenarios())
        self.assertRegex(text, r"(?m)^\| `print-default` \|.*\| 0 / 3 \|")

    def test_matrix_names_the_memory_settings(self) -> None:
        scs = {n: all_scenarios()[n] for n in ("print-memory", "print-memory-off", "print-memory-system-prompt-file")}
        text = cap.render_matrix("9.9.9", "m", {n: [cap.Request(request(), {})] for n in scs}, scs)
        self.assertRegex(text, r"(?m)^\| `print-memory` \| `--settings MEMORY` \|")
        self.assertRegex(text, r"(?m)^\| `print-memory-off` \| `--settings MEMORY-OFF` \|")
        self.assertRegex(text, r"(?m)^\| `print-memory-system-prompt-file` \| "
                               r"`--system-prompt-file FILE --settings MEMORY` \|")

    def test_matrix_shows_agents_json_as_a_placeholder(self) -> None:
        scs = {n: all_scenarios()[n] for n in ("print-agent-custom", "print-agent-baseline")}
        text = cap.render_matrix("9.9.9", "m", {n: [cap.Request(agent_body(), {})] for n in scs}, scs)
        self.assertRegex(text, rf"(?m)^\| `print-agent-custom` \| `--agents JSON --agent {cap.AGENT_NAME}` \| .*"
                               r"\| custom \(17\) \|")
        self.assertNotIn('"description"', text)

    def test_matrix_lists_scenarios_not_captured_or_failed(self) -> None:
        scs = {n: all_scenarios()[n] for n in ("print-default", "print-append", "interactive-default", "print-bare")}
        main = cap.Request(request(), {})
        runs = {"print-default": [main], "print-append": [main], "interactive-default": [cap.Request(probe_body(), {})]}
        statuses = {"print-default": {"ok": True, "problems": []}, "print-append": {"ok": False, "problems": ["timed out"]}}
        text = cap.render_matrix("9.9.9", "m", runs, scs, statuses=statuses)
        self.assertNotRegex(text, r"(?m)^\| `interactive-default` \|")  # a probe is not a main request
        self.assertIn("## Not captured or failed", text)
        lines = section(text, "## Not captured or failed").splitlines()
        named = {n: " ".join(ln for ln in lines if f"`{n}`" in ln) for n in scs}
        self.assertEqual(named["print-default"], "")
        self.assertIn("not captured", named["interactive-default"])
        self.assertIn("not captured", named["print-bare"])
        self.assertIn("failed: timed out", named["print-append"])

    def test_matrix_omits_the_section_when_everything_was_captured(self) -> None:
        scs = {n: all_scenarios()[n] for n in ("print-default", "interactive-default")}
        main = cap.Request(request(), {})
        text = cap.render_matrix("9.9.9", "m", {n: [main] for n in scs}, scs,
                                 statuses={n: {"ok": True, "problems": []} for n in scs})
        self.assertNotIn("Not captured or failed", text)

    def test_renderers_ignore_a_scenario_with_only_side_calls(self) -> None:
        runs = {"print-default": [cap.Request(probe_body(), {}), cap.Request(side_call_body(), {})]}
        for render in (cap.render_system, cap.render_context, cap.render_tools):
            with self.subTest(render.__name__):
                self.assertIn("_No capture._", render("9.9.9", "print", runs))

    def test_render_diffs_skips_custom_prompts_and_other_docs(self) -> None:
        base_text = request()["system"][2]["text"]

        def run(main: str) -> list[cap.Request]:
            body = request()
            body["system"][2]["text"] = main
            return [cap.Request(body, {})]
        runs = {"print-default": run(base_text), "interactive-default": run(base_text + "\n\nInteractive only."),
                "print-append": run(base_text + "\n\n" + cap.APPEND), "print-bare": run(base_text),
                "print-system-prompt": run(cap.CUSTOM), "print-system-prompt-file": run(cap.FILE_PROMPT + "\n"),
                "print-trimmed": run(cap.CUSTOM), "print-model-opus-5-6": run(base_text + "\n\nModel."),
                "print-mode-bypass": run(base_text + "\n\nMode."), "print-switch-between-turns": run(base_text + "\nX"),
                "print-memory": run(base_text + "\n\n# Memory\nx")}
        out = "\n".join(cap.render_diffs("print", runs["print-default"][0], runs))
        self.assertIn("### `print-append`", out)
        self.assertIn("+" + cap.APPEND, section(out, "### `print-append`"))
        self.assertIn("_No change._", section(out, "### `print-bare`"))
        for skipped in ("print-system-prompt", "print-system-prompt-file", "print-trimmed", "print-model-opus-5-6",
                        "print-mode-bypass", "print-switch-between-turns", "interactive-default", "print-memory"):
            self.assertNotIn(f"### `{skipped}`", out)
        interactive = "\n".join(cap.render_diffs("interactive", runs["interactive-default"][0], runs))
        self.assertIn("### `print-default`", interactive)


class MemoryRenderTests(unittest.TestCase):
    def runs(self) -> dict[str, list[cap.Request]]:
        def req(**kw: Any) -> cap.Request:
            return cap.Request(memory_body(**kw), {})
        own = f"\nYou are a file search specialist.\n\n{cap.SUBAGENT_HEADING}\nReport back.\n\n"
        return {"print-default": [req(section=False, index=False)],
                "print-memory": [cap.Request(probe_body(), {}), req()],
                "print-memory-system-prompt-file": [req(section=False, prompt=cap.FILE_PROMPT + "\n")],
                "print-memory-off": [req(section=False, index=False)],
                "print-memory-agent-explore": [req(), req(subagent=True, section=False, index=False, prompt=own,
                                                          tools=("Bash", "Read"), user_text="Reply with the word ok.")],
                "print-memory-agent-fork": [req(), cap.Request(fork_body(memory_body()), {})],
                "print-memory-agent-general-purpose": [req()]}  # its subagent never sent a request

    def rows(self, text: str) -> dict[tuple[str, str], list[str]]:
        out = {}
        for line in section(text, "## Where the memory text goes").splitlines():
            cells = [c.strip() for c in line.strip("|").split("|")]
            if line.startswith("| `"):
                out[(cells[0].strip("`"), cells[2])] = cells
        return out

    def test_table_shows_where_each_marker_lands(self) -> None:
        text = cap.render_memory("9.9.9", self.runs(), all_scenarios())
        rows = self.rows(text)
        main = rows[("print-memory", "main")]
        self.assertEqual(main[1], "on")
        self.assertTrue(main[3].startswith("default ("), main)
        self.assertEqual(main[4], f"yes ({len(MEMORY_SECTION):,})")
        self.assertEqual(main[5:8], ["no", "reminder `auto-memory`", "no"])
        self.assertEqual(main[8], "Read, Write, Edit (of 3 tools)")
        custom = rows[("print-memory-system-prompt-file", "main")]
        custom_prompt = memory_body(section=False, prompt=cap.FILE_PROMPT + "\n")["system"][2]["text"]
        self.assertEqual((custom[3], custom[4], custom[6]),
                         (f"custom ({len(custom_prompt)})", "no", "reminder `auto-memory`"))
        off = rows[("print-memory-off", "main")]
        self.assertEqual((off[1], off[4], off[6]), ("off", "no", "no"))
        explore = rows[("print-memory-agent-explore", "subagent `Explore`")]
        own = self.runs()["print-memory-agent-explore"][1].main_prompt
        self.assertEqual((explore[3], explore[4], explore[6], explore[8]),
                         (f"its own ({len(own):,})", "no", "no", "Read (of 2 tools)"))
        fork = rows[("print-memory-agent-fork", "subagent `fork`")]
        self.assertTrue(fork[3].startswith("same as main ("), fork)
        self.assertEqual(fork[6], "reminder `auto-memory`")  # the parent's reminder, in the history it inherits
        # the `# Working as a subagent` column: only the prompt with that heading line
        self.assertEqual((main[5], explore[5], fork[5]), ("no", "yes", "no"))
        self.assertIn(("print-memory-agent-general-purpose", "subagent `general-purpose`: not captured"), rows)
        # scenarios with no capture at all get a row too
        self.assertIn(("interactive-memory", "main: not captured"), rows)

    def test_two_agent_replies_pair_with_fresh_subagents_in_order(self) -> None:
        sc = cap.Scenario("print-memory-two-agents", "print", (), "", steps=(("say", "hi"),),
                          replies=("agent:Explore", "agent:general-purpose:foreground"), memory="on", subagents=2)
        first = memory_body(subagent=True, section=False, prompt=f"\nFirst.\n\n{cap.SUBAGENT_HEADING}\n\n")
        second = memory_body(subagent=True, section=False,
                             prompt=f"\nThe second one.\n\nSee {cap.SUBAGENT_HEADING} below.\n\n")  # not a heading line
        later = memory_body(subagent=True)
        later["messages"].append({"role": "assistant", "content": [{"type": "text", "text": "ok"}]})
        for label, bodies in (("both", [memory_body(), later, first, second]), ("one", [memory_body(), first])):
            with self.subTest(label):
                text = cap.render_memory("9.9.9", {sc.name: [cap.Request(b, {}) for b in bodies]}, {sc.name: sc})
                rows = self.rows(text)
                one = rows[(sc.name, "subagent `Explore`")]
                self.assertEqual((one[3], one[5]), (f"its own ({len(first['system'][2]['text'])})", "yes"))
                if label == "both":
                    two = rows[(sc.name, "subagent `general-purpose`")]  # the label drops `:foreground`
                    self.assertEqual((two[3], two[5]), (f"its own ({len(second['system'][2]['text'])})", "no"))
                else:
                    self.assertIn((sc.name, "subagent `general-purpose`: not captured"), rows)
                self.assertEqual(len(rows), 3)

    def test_sections_quote_the_memory_section_and_reminder(self) -> None:
        text = cap.render_memory("9.9.9", self.runs(), all_scenarios())
        # section() would stop at the quoted "# Memory" heading, so these look in the whole file
        self.assertIn(f"{len(MEMORY_SECTION):,} chars of `system[2]`, after `# Session-specific guidance`, before "
                      "`# Environment`.", text)
        self.assertIn("persistent file-based memory at `~/.claude/projects/-Users-<USER>-Projects-x/memory/`", text)
        self.assertIn("Tool definitions equal `print-default`'s (auto-memory off there", text)
        reminder = section(text, "## The `auto-memory` reminder")
        self.assertIn(SEEDED_LINES[0], reminder)
        self.assertNotIn("SENTINEL", text)
        self.assertEqual(cap.find_leaks(text), [])

    def test_failed_runs_are_named(self) -> None:
        statuses = {"print-memory-agent-fork": {"ok": False, "problems": ["no result"]}, "print-memory": {"ok": True}}
        text = cap.render_memory("9.9.9", self.runs(), all_scenarios(), statuses)
        self.assertIn("Failed runs (see `matrix.md`): `print-memory-agent-fork`.", text)

    def test_without_a_print_memory_capture_only_the_table_is_written(self) -> None:
        text = cap.render_memory("9.9.9", {}, all_scenarios())
        self.assertIn("| `print-memory` | on | main: not captured |", text)
        self.assertNotIn("## The `# Memory` section", text)

    def test_memory_section_and_places(self) -> None:
        prompt = memory_body()["system"][2]["text"]
        self.assertEqual(cap.memory_section(prompt), MEMORY_SECTION)
        self.assertEqual(cap.memory_section("# Memory, notes and feedback\nOther models."), "")
        r = cap.Request(memory_body(), {})
        self.assertEqual(cap.places(r, "persistent file-based memory"), ["`system[2]`"])
        self.assertEqual(cap.places(r, cap.MEMORY_INDEX), ["reminder `auto-memory`"])
        self.assertEqual(cap.places(r, "absent"), [])


class AgentRenderTests(unittest.TestCase):
    NATIVE = "\nYou are an agent working with the user.\n\n# Harness\n - bullet"
    PROBE = AGENT_TYPES + "\n- pico-probe: Capture probe agent"

    def runs(self) -> dict[str, list[cap.Request]]:
        def req(*args: Any, **kw: Any) -> cap.Request:
            return cap.Request(agent_body(*args, **kw), {})
        later = agent_body("SUB", subagent=True, user_text="Reply with the word ok.")
        later["messages"].append({"role": "assistant", "content": [{"type": "text", "text": "ok"}]})
        sub = {"subagent": True, "user_text": "Reply with the word ok."}
        return {
            "print-default": [req(self.NATIVE)],
            "print-agent-baseline": [req()],
            "print-agent-custom": [req(agents=self.PROBE)],
            "print-agent-custom-tools": [req(tools=("Read", "Grep"))],
            "print-agent-custom-skills": [req(agents=self.PROBE)],
            "print-agent-explore": [req(self.NATIVE, tools=("Bash", "Read", "Skill"))],
            "print-agent-custom-as-subagent": [
                req(self.NATIVE),
                req(f"{cap.AGENT_PROMPT}\n\nNotes:\n- Use absolute paths.", **sub,
                    extra_user=("<command-message>simplify</command-message>", "Skill body."))],
            "print-nested-agents": [req(self.NATIVE), req("SUB", **sub), cap.Request(later, {}), req("SUB", **sub),
                                    req("SUB", **sub, tools=("Bash", "Read"))],
            "print-nested-agents-depth-1": [req(self.NATIVE), req("SUB", **sub, tools=("Bash", "Read"))],
        }

    def rows(self, text: str, heading: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for line in section(text, heading).splitlines():
            if line.startswith("| `"):
                cells = [c.strip() for c in line.strip("|").split("|")]
                out.setdefault(cells[0].strip("`"), []).append(cells)  # type: ignore[arg-type]
        return out

    def render(self, *, without: tuple[str, ...] = (), **kw: Any) -> str:
        runs = {k: v for k, v in self.runs().items() if k not in without}
        return cap.render_agents("9.9.9", runs, all_scenarios(), **kw)

    def test_without_a_default_capture_no_prompt_is_called_native(self) -> None:
        rows = self.rows(self.render(without=("print-default",)), "## The session as an agent")
        self.assertEqual(rows["print-agent-explore"][0][1], f"other ({len(self.NATIVE)})")

    def test_missing_captures_are_named_not_skipped(self) -> None:
        skills = section(self.render(without=("print-agent-custom-skills",)), "## Preloaded skills")
        self.assertIn("As the main session: not captured (`print-agent-custom` and `print-agent-custom-skills`).",
                      skills)
        self.assertIn("Spawned as a subagent (`print-agent-custom-as-subagent`)", skills)
        skills = section(self.render(without=("print-agent-custom-as-subagent",)), "## Preloaded skills")
        self.assertIn("Spawned as a subagent: not captured (`print-agent-custom-as-subagent`).", skills)
        self.assertIn("`metadata` aside: nothing is preloaded", skills)
        nested = self.rows(self.render(without=("print-nested-agents",)), "## Nested subagents")
        self.assertEqual(nested["print-nested-agents"], [["`print-nested-agents`", "", "not captured", "", "", ""]])
        self.assertEqual(len(nested["print-nested-agents-depth-1"]), 2)

    def test_tool_order_alone_is_a_difference(self) -> None:
        a, b = cap.Request(agent_body(), {}), cap.Request(agent_body(tools=("Skill", "Read", "Bash", "Agent")), {})
        self.assertEqual(cap._tool_delta(b, a), "4, same names, other order")
        self.assertIn("tools: 4, same names, other order", cap.request_differences(b, a))
        self.assertEqual(cap._tool_delta(a, cap.Request(agent_body(), {})), "4, same")
        self.assertNotIn("tools", " ".join(cap.request_differences(a, cap.Request(agent_body(), {}))))

    def test_session_table(self) -> None:
        rows = {k: v[0] for k, v in self.rows(self.render(), "## The session as an agent").items()}
        self.assertEqual(rows["print-agent-baseline"][1:4], [f"`{cap.AGENT_PROMPT}` (17)", "`claude-opus-5-5`", "4"])
        custom = rows["print-agent-custom"]
        self.assertEqual(custom[3], "4, same")
        self.assertIn(f"`{cap.AGENT_NAME}`", custom[4])
        restricted = rows["print-agent-custom-tools"]
        self.assertEqual(restricted[3], "2: +Grep −Agent −Bash −Skill")
        self.assertEqual((restricted[4], restricted[5]), ("—", "—"))
        self.assertRegex(restricted[6], r"^0 · \d")  # MCP instructions without MCP tools
        self.assertEqual(restricted[9], "no")  # no attribution reminder
        self.assertTrue(rows["print-agent-explore"][1].startswith("native ("))
        self.assertIn("not captured", rows["print-agent-plan"][1])

    def test_differences_from_system_prompt(self) -> None:
        text = section(self.render(), "## `--agent` against `--system-prompt`")
        self.assertIn(f"- system turn `agent-types`: {len(self.PROBE):,} vs {len(AGENT_TYPES):,} chars; "
                      f"+`{cap.AGENT_NAME}`", text)
        self.assertIn("- `interactive`: not captured", text)

    def test_preloaded_skills(self) -> None:
        text = section(self.render(), "## Preloaded skills")
        self.assertIn("`metadata` aside: nothing is preloaded", text)
        for block in ("Reply with the word ok.", "<command-message>simplify</command-message>", "Skill body."):
            self.assertIn(f"| {len(block)} | {block} |", text)
        self.assertIn(f"followed by {len('Notes:' + chr(10) + '- Use absolute paths.')} chars that Claude Code appends",
                      text)
        self.assertIn("Notes:\n- Use absolute paths.", text)

    def test_nested_layers(self) -> None:
        rows = self.rows(self.render(), "## Nested subagents")
        nested = rows["print-nested-agents"]
        self.assertEqual([r[2] for r in nested], ["main", "1", "2", "3"])  # the later request is not a layer
        self.assertEqual([r[4] for r in nested], ["yes", "yes", "yes", "**no**"])
        self.assertEqual(nested[0][1], "unset (3)")
        self.assertEqual(nested[2][3], "same as layer 1 (3)")
        off = rows["print-nested-agents-depth-1"]
        self.assertEqual((off[1][1], off[1][4]), ("1", "**no**"))

    def test_failed_runs_are_named(self) -> None:
        text = self.render(statuses={"print-nested-agents": {"ok": False}, "print-agent-custom": {"ok": True}})
        self.assertIn("Failed runs (see `matrix.md`): `print-nested-agents`.", text)


class RedactionSweepTests(unittest.TestCase):
    """Personal data and bodies seeded everywhere a renderer reads; no rendered file may show any of it."""

    def render_all(self) -> dict[str, str]:
        runs, scs = leaky_runs(), all_scenarios()
        files = {"matrix.md": cap.render_matrix("9.9.9", "claude-opus-5-5", runs, scs),
                 "modes.md": cap.render_modes("9.9.9", runs),
                 "models.md": cap.render_models("9.9.9", runs),
                 "permission-modes.md": cap.render_permission_modes("9.9.9", runs, scs),
                 "memory.md": cap.render_memory("9.9.9", runs, scs),
                 "agents.md": cap.render_agents("9.9.9", runs, scs)}
        for mode in ("print", "interactive"):
            files[f"system-prompt-{mode}.md"] = cap.render_system("9.9.9", mode, runs)
            files[f"context-{mode}.md"] = cap.render_context("9.9.9", mode, runs)
            files[f"tools-{mode}.md"] = cap.render_tools("9.9.9", mode, runs)
        return files

    def test_no_rendered_file_leaks(self) -> None:
        for name, text in self.render_all().items():
            with self.subTest(name):
                self.assertEqual(cap.find_leaks(text), [])
                for s in CANARIES + BODY_MARKERS:
                    self.assertNotIn(s, text)

    def test_the_seeded_sections_are_rendered(self) -> None:
        """Guards the sweep itself: each seeded place reaches the output, redacted."""
        files = self.render_all()
        self.assertIn("-Users-<USER>-Projects-x", files["system-prompt-print.md"])
        self.assertIn("<TMPDIR>", files["system-prompt-print.md"])
        self.assertIn("<HEX>", files["system-prompt-print.md"])
        self.assertIn("<EMAIL>", files["tools-print.md"])
        self.assertIn("Git user: <GIT_USER>", files["context-print.md"])
        self.assertIn("<USER_EMAIL_CONTEXT>", files["context-print.md"])
        self.assertIn("### Other context parts that differ", files["models.md"])
        self.assertIn("user/tool_result", files["permission-modes.md"])
        self.assertIn("### Changes to `system[2]` or the tools", files["permission-modes.md"])
        self.assertIn("`path` parameter description", files["modes.md"])
        self.assertIn("## Plan mode", files["modes.md"])
        self.assertIn("Your memory is at ~/.claude/projects/-Users-<USER>-Projects-x/memory/", files["memory.md"])
        reminder = section(files["memory.md"], "## The `auto-memory` reminder")
        self.assertIn(f"> {cap.MEMORY_LINE}", reminder)
        self.assertIn("<MEMORY_LINE:", reminder)
        self.assertNotIn("SENTINEL-MEMORY", "".join(files.values()))
        for mode in ("print", "interactive"):  # the reminder renderers that print it whole, condensed
            context = section(files[f"context-{mode}.md"], "### `auto-memory`")
            self.assertIn(f"> {cap.MEMORY_LINE}", context)
            self.assertIn("<MEMORY_LINE:", context)
        self.assertIn("`auto-memory` on `claude-opus-5-6`:", files["models.md"])
        self.assertIn("| subagent `fork` | same as main", files["memory.md"])
        self.assertIn("- Work in ~/Projects/x <EMAIL> <UUID>.", files["agents.md"])
        self.assertIn("<command-message>simplify</command-message> for ~/Projects/x <EMAIL> <UUID>", files["agents.md"])
        redacted = "Interactive adds ~/Projects/x <EMAIL> <UUID>."
        self.assertIn(redacted, section(files["modes.md"], "## Main prompt diff"))
        self.assertIn(redacted, section(files["system-prompt-interactive.md"], "### `print-default`"))


# The files `summarize` writes for one version.
EVIDENCE_FILES = {"matrix.md", "modes.md", "models.md", "permission-modes.md", "memory.md", "agents.md",
                  *(f"{kind}-{mode}.md" for kind in ("system-prompt", "context", "tools")
                    for mode in ("print", "interactive"))}


class SummarizeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tmpdir(self)
        self.root = self.tmp / ".captures" / "9.9.9"
        model = request(system_turn=SYSTEM_TURN, reminders=REMINDERS, model="claude-opus-5-6")
        model["system"][2]["text"] += "\n\nThe training of this model included measures to limit a narrow set.\n"
        self.write("print-default", [request(system_turn=SYSTEM_TURN, reminders=REMINDERS)] * 2)
        self.write("interactive-default", [probe_body(), request(system_turn=SYSTEM_TURN, reminders=REMINDERS)])
        self.write("print-model-opus-5-6", [model])
        self.write("print-mode-bypass", [request(system_turn=SYSTEM_TURN + "\n\n" + BYPASS_NOTE, reminders=REMINDERS)])
        (self.root / "meta.json").write_text(json.dumps({"version": "9.9.9", "model": "claude-opus-5-5"}))

    def write(self, name: str, bodies: list[dict]) -> None:
        (self.root / name).mkdir(parents=True)
        for i, body in enumerate(bodies):
            (self.root / name / f"{i:02d}_v1_messages.json").write_text(json.dumps(body))
            (self.root / name / f"{i:02d}_v1_messages.headers.json").write_text(json.dumps({"anthropic-beta": "b1"}))

    def run_summarize(self, version: str = "9.9.9", **patches: Any) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.multiple(cap, REPO_ROOT=self.tmp, CAPTURES=self.tmp / ".captures",
                                 EVIDENCE=self.tmp / "evidence", **patches), captured(out, err):
            rc = cap.cmd_summarize(argparse.Namespace(version=version))
        return rc, out.getvalue(), err.getvalue()

    def summarize(self) -> dict[str, str]:
        rc, _, err = self.run_summarize()
        self.assertEqual(rc, 0, err)
        return {p.name: p.read_text() for p in sorted((self.tmp / "evidence" / "9.9.9").iterdir())}

    def test_writes_all_files_without_leaks(self) -> None:
        files = self.summarize()
        self.assertEqual(set(files), EVIDENCE_FILES)
        for name, text in files.items():
            self.assertEqual(cap.find_leaks(text), [], name)
        self.assertIn("| `interactive-default` |", files["matrix.md"])
        self.assertIn("## Retries and fallback", files["matrix.md"])

    def test_output_is_deterministic(self) -> None:
        self.assertEqual(self.summarize(), self.summarize())

    def test_leaks_block_every_write(self) -> None:
        rc, _, err = self.run_summarize(render_tools=lambda *a, **kw: f"# Tools\n\nSee {HOME}/notes.\n")
        self.assertEqual(rc, 1)
        self.assertIn("tools-print.md", err)
        evidence = self.tmp / "evidence"
        self.assertEqual([p for p in evidence.rglob("*") if p.is_file()] if evidence.exists() else [], [])

    def test_nothing_captured_is_an_error_and_writes_nothing(self) -> None:
        # A version folder with no scenario, or only side calls, has no main request to render.
        (self.tmp / ".captures" / "9.9.7").mkdir()
        side_calls_only = self.tmp / ".captures" / "9.9.8" / "print-default"
        side_calls_only.mkdir(parents=True)
        (side_calls_only / "00_v1_messages.json").write_text(json.dumps(probe_body()))
        for version in ("9.9.7", "9.9.8"):
            with self.subTest(version):
                rc, _, err = self.run_summarize(version)
                self.assertEqual(rc, 2)
                self.assertIn("nothing captured", err)
                self.assertFalse((self.tmp / "evidence").exists())

    def test_warns_about_scenarios_missing_or_failed(self) -> None:
        self.write("print-append", [probe_body()])
        (self.root / "print-default" / "status.json").write_text(json.dumps(
            {"scenario": "print-default", "model": "claude-opus-5-5", "requests": 2, "tree": "", "ok": False,
             "problems": ["timed out"], "steps": []}))
        _, _, err = self.run_summarize()
        self.assertIn("print-append", err)
        self.assertIn("print-default", err)
        matrix = (self.tmp / "evidence" / "9.9.9" / "matrix.md").read_text()
        failed = section(matrix, "## Not captured or failed")
        self.assertIn("`print-append`", failed)
        self.assertIn("failed: timed out", failed)

    def test_output_is_identical_across_hash_seeds(self) -> None:
        # `python3 -I` would ignore PYTHONHASHSEED (it implies -E), so: -s -P and an environment without PYTHON*.
        driver = self.tmp / "driver.py"
        driver.write_text(
            "import argparse, sys\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\nimport capture as cap\n"
            "root, dest = Path(sys.argv[2]), Path(sys.argv[3])\n"
            "cap.REPO_ROOT, cap.CAPTURES, cap.EVIDENCE, cap.TRASH = root, root / '.captures', dest, root / 'trash'\n"
            "sys.exit(cap.cmd_summarize(argparse.Namespace(version='9.9.9')))\n")
        outputs = []
        for seed in ("1", "2"):
            dest = self.tmp / f"evidence-{seed}"
            env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")} | {"PYTHONHASHSEED": seed}
            res = subprocess.run([sys.executable, "-s", "-P", str(driver), str(PICO_DEV / "scripts"), str(self.tmp),
                                  str(dest)], cwd=self.tmp, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            outputs.append({p.name: p.read_bytes() for p in sorted((dest / "9.9.9").iterdir())})
        self.assertEqual(set(outputs[0]), EVIDENCE_FILES)  # every file, not an empty run compared with another
        self.assertEqual(outputs[0], outputs[1])

    def test_a_reworded_memory_reminder_blocks_every_write(self) -> None:
        self.write("print-memory", [request(reminders=(REWORDED_MEMORY,))])
        rc, _, err = self.run_summarize()
        self.assertEqual(rc, 1)
        self.assertIn("print-memory: an unrecognised context part mentions auto-memory", err)
        self.assertNotIn("SENTINEL", err)
        evidence = self.tmp / "evidence"
        self.assertEqual([p for p in evidence.rglob("*") if p.is_file()] if evidence.exists() else [], [])


class CheckLeaksTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tmpdir(self)

    def check(self, *paths: Path | str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with captured(out, err):
            rc = cap.cmd_check_leaks(argparse.Namespace(paths=[str(p) for p in paths]))
        return rc, out.getvalue(), err.getvalue()

    def test_missing_path_is_an_error(self) -> None:
        rc, _, err = self.check(self.tmp / "missing-dir")
        self.assertEqual(rc, 2)
        self.assertIn("missing-dir", err)

    def test_scans_every_suffix_and_skips_binaries_and_caches(self) -> None:
        (self.tmp / "notes.txt").write_text(f"see {HOME}/x\n")
        (self.tmp / "ci.yml").write_text(f"path: {HOME}/y\n")
        (self.tmp / "blob.bin").write_bytes(b"\x00\x01" + f"{HOME}/z".encode())
        for skipped in (".captures", "__pycache__"):
            (self.tmp / skipped).mkdir()
            (self.tmp / skipped / f"in-{skipped.strip('._')}.md").write_text(f"{HOME}/w\n")
        rc, out, _ = self.check(self.tmp)
        self.assertEqual(rc, 1)
        self.assertIn("notes.txt", out)
        self.assertIn("ci.yml", out)
        for name in ("blob.bin", "in-captures.md", "in-pycache.md"):
            self.assertNotIn(name, out)

    def test_clean_tree_reports_none_and_counts_files(self) -> None:
        for i in range(3):
            (self.tmp / f"f{i}.txt").write_text("nothing personal here\n")
        rc, out, _ = self.check(self.tmp)
        self.assertEqual(rc, 0)
        self.assertIn("no personal data patterns found", out)
        self.assertRegex(out, r"\b3\b")

    def test_relative_path_falls_back_to_the_repo_root(self) -> None:
        name = f"leak-fixture-{os.getpid()}-{time.monotonic_ns()}"
        (self.tmp / name).mkdir()
        (self.tmp / name / "a.txt").write_text(f"{HOME}/x\n")
        self.assertFalse(Path(name).exists())
        with mock.patch.object(cap, "REPO_ROOT", self.tmp):
            rc, out, _ = self.check(name)
        self.assertEqual(rc, 1)
        self.assertIn("a.txt", out)


# --------------------------------------------------------------------------- print vs interactive

class ModesTests(unittest.TestCase):
    PLAN = ("Plan mode is active. The user indicated that they do not want you to execute yet.\n\n"
            "Ask the user with AskUserQuestion rather than assume what they want.\n")

    def runs(self) -> dict:
        def req(tools: list[str], turn: str) -> "cap.Request":
            body = request(system_turn=turn)
            body["tools"] = [{"name": n, "description": f"{n} tool", "input_schema": {"type": "object"}} for n in tools]
            return cap.Request(body, {"anthropic-beta": "a,b"})
        deferred = "The following deferred tools are now available via ToolSearch:\nExitPlanMode\n\n"
        return {
            "print-default": [req(["Bash", "Read"], SYSTEM_TURN)],
            "interactive-default": [req(["AskUserQuestion", "Bash", "Read"], deferred + SYSTEM_TURN)],
            "print-plan-mode": [req(["Bash", "Read"], SYSTEM_TURN + "\n\n" + self.PLAN)],
            "interactive-plan-mode": [req(["AskUserQuestion", "Bash", "Read"], deferred + SYSTEM_TURN + "\n\n" + self.PLAN)],
        }

    def test_reports_tools_missing_in_print_mode(self) -> None:
        text = cap.render_modes("9.9.9", self.runs())
        self.assertIn("| `AskUserQuestion` | absent | up front |", text)
        self.assertIn("| `ExitPlanMode` | absent | deferred |", text)

    def test_flags_plan_note_naming_an_absent_tool(self) -> None:
        text = cap.render_modes("9.9.9", self.runs())
        self.assertRegex(text, r"`-p`: plan-mode note .* mentions AskUserQuestion: yes \(tool absent\)")
        self.assertRegex(text, r"interactive: plan-mode note .* mentions AskUserQuestion: yes \(tool up front\)")

    def test_split_parts_recognises_plan_mode(self) -> None:
        self.assertEqual([p.key for p in cap.split_parts(self.PLAN)], ["plan-mode"])

    def test_at_a_glance_has_a_user_agent_row(self) -> None:
        runs = self.runs()
        runs["print-default"][0].headers["user-agent"] = "claude-cli/9.9.9 (external, sdk-cli)"
        runs["interactive-default"][0].headers["user-agent"] = "claude-cli/9.9.9 (external, cli)"
        text = cap.render_modes("9.9.9", runs)
        rows = section(text, "## At a glance").splitlines()
        self.assertTrue(any("user-agent" in ln and "(external, sdk-cli)" in ln and "(external, cli)" in ln
                            for ln in rows), rows)
        self.assertNotIn("Everything not listed here is identical", text)


# --------------------------------------------------------------------------- per model

class ModelsTests(unittest.TestCase):
    SHARED = "You are an agent working with the user.\n\n# Harness\n - bullet"
    CONFIRM = "For actions that are hard to reverse, confirm first."
    EXTRA = "The training of this model included measures to limit a narrow set of capabilities."

    def req(self, model: str, *paras: str, context: str = "") -> "cap.Request":
        turn, reminders = self.context(context) if context else ("", ())
        body = request(model=model, system_turn=turn, reminders=reminders)
        body["system"][2]["text"] = "\n" + "\n\n".join((self.SHARED,) + paras) + "\n"
        return cap.Request(body, {"anthropic-beta": "a,b" if model.endswith("5-5") else "a"})

    @staticmethod
    def context(tag: str) -> tuple[str, tuple[str, ...]]:
        """A system turn and reminders whose bodies differ by `tag` (of different lengths, so sizes differ too)."""
        turn = ("You are powered by the model named Opus 5.5.\n\n# MCP Server Instructions\n\n"
                "The following MCP servers have provided instructions for how to use their tools and resources:\n\n"
                f"## docs\nUse the docs server. SENTINEL-MCP-{tag} {HOME}/x\n\n"
                "The following skills are available for use with the Skill tool:\n\n"
                f"- kit:review-pr: Review a pull request. SENTINEL-SKILL-{tag}\n\nToday's date is 2026-01-01.")
        reminders = (claude_md_reminder(f"# Rules\nSENTINEL-CLAUDEMD-{tag}\n"),
                     user_context(f"SENTINEL-USEREMAIL-{tag}"), attribution(f"Claude {tag} {UUID}"))
        return turn, reminders

    def runs(self, interactive_extra: tuple[str, ...] | None = None) -> dict:
        new = ("claude-opus-5-6", self.EXTRA)
        return {"print-default": [self.req("claude-opus-5-5", self.CONFIRM)],
                "print-model-opus-5-6": [self.req(*new)],
                "interactive-default": [self.req("claude-opus-5-5", self.CONFIRM)],
                "interactive-model-opus-5-6": [self.req(new[0], *(interactive_extra or new[1:]))]}

    def test_marks_which_model_gets_each_paragraph(self) -> None:
        text = cap.render_models("9.9.9", self.runs())
        self.assertRegex(text, r"\| P1 \| For actions that are hard to reverse, confirm first\. \| \d+ \| ✓ \|  \|")
        self.assertRegex(text, r"\| P2 \| The training of this model .* \|  \| ✓ \|")
        self.assertNotIn("You are an agent working with the user.", text.split("## Full text")[1])
        self.assertIn("only baseline: `b`", text)
        self.assertIn("| `claude-opus-5-6` | P2 / P2 | P1 / P1 | yes |", text)

    def test_flags_a_change_seen_in_one_mode_only(self) -> None:
        text = cap.render_models("9.9.9", self.runs(interactive_extra=(self.CONFIRM, self.EXTRA)))
        self.assertIn("| `claude-opus-5-6` | P2 / P2 | P1 / — | no |", text)

    def test_needs_a_baseline_and_a_model_capture(self) -> None:
        self.assertIn("_Needs", cap.render_models("9.9.9", {"print-default": self.runs()["print-default"]}))

    def test_context_diffs_are_condensed_and_redacted(self) -> None:
        runs = {"print-default": [self.req("claude-opus-5-5", self.CONFIRM, context="A")],
                "print-model-opus-5-6": [self.req("claude-opus-5-6", self.EXTRA, context="BBBB")]}
        text = cap.render_models("9.9.9", runs)
        self.assertIn("### Other context parts that differ", text)
        self.assertIn("<CLAUDE_MD:", text)
        self.assertEqual(cap.find_leaks(text), [])
        for s in CANARIES + BODY_MARKERS:
            self.assertNotIn(s, text)
        self.assertIn("Claude BBBB <UUID>", text)

    def test_catalog_source_whole_partial_and_missing(self) -> None:
        page = ("The first sentence is long enough to count for matching. "
                "The second sentence is also long enough to count here.")
        corpus = {"a.md": cap._norm("Unrelated text only."), "b.md": cap._norm(page)}
        self.assertEqual(cap.catalog_source(page, corpus), "`b.md`")
        changed = "The first sentence is long enough to count for matching. A brand new sentence for this model only."
        self.assertEqual(cap.catalog_source(changed, corpus), "`b.md` (1 of 2 sentences)")
        self.assertEqual(cap.catalog_source("Nothing like this appears anywhere in the corpus.", corpus),
                         "not in catalog")

    def test_model_scenarios_pin_their_model(self) -> None:
        models = {s.name: s.model for s in cap.scenarios(Path("f")) if s.model}
        self.assertEqual(len([n for n in models if "-model-" in n]), 2 * len(cap.MODELS))
        self.assertEqual(models["print-mode-bypass-opus-5-6"], "claude-opus-5-6")
        self.assertEqual(models["print-model-haiku-5-5"], "claude-haiku-5-5")
        self.assertEqual(models["interactive-model-fable-5-2"], "claude-fable-5-2")


# --------------------------------------------------------------------------- permission modes

class PermissionModesTests(unittest.TestCase):
    BYPASS = BYPASS_NOTE
    PLAN = PLAN_NOTE

    def test_same_history_ignores_cache_markers_only(self) -> None:
        before = [{"role": "user", "content": [{"type": "text", "text": "hi", "cache_control": {"type": "ephemeral"}}]}]
        after = [{"role": "user", "content": "hi"}, {"role": "system", "content": self.PLAN}]
        self.assertTrue(cap.same_history(before, after))
        self.assertFalse(cap.same_history(before, [{"role": "user", "content": "edited"}]))

    def runs(self) -> dict:
        def req(turn: str = SYSTEM_TURN, *, model: str = "claude-opus-5-5", messages: list | None = None) -> "cap.Request":
            body = request(system_turn=turn, model=model)
            if messages is not None:
                body["messages"] = messages
            return cap.Request(body, {})
        user = {"role": "user", "content": [{"type": "text", "text": "turn 1"}]}
        return {
            "print-default": [req()],
            "print-model-opus-5-6": [req(model="claude-opus-5-6")],
            "print-model-sonnet-5-6": [req(model="claude-sonnet-5-6")],
            "print-mode-bypass": [req(SYSTEM_TURN + "\n\n" + self.BYPASS)],
            "print-mode-bypass-opus-5-6": [req(SYSTEM_TURN + "\n\n" + self.BYPASS, model="claude-opus-5-6")],
            "print-mode-bypass-sonnet-5-6": [req(model="claude-sonnet-5-6")],
            "print-switch-between-turns": [
                req(messages=[user]),
                req(messages=[{"role": "user", "content": "turn 1"}, {"role": "assistant", "content": "ok"},
                              {"role": "user", "content": "turn 2"}, {"role": "system", "content": self.PLAN}])],
        }

    def test_reports_notes_by_mode_and_model(self) -> None:
        text = cap.render_permission_modes("9.9.9", self.runs(), {s.name: s for s in cap.scenarios(Path("f"))})
        self.assertRegex(text, r"\| `bypassPermissions` \| [\d,]+ \(N1\) \| [\d,]+ \(N1\) \| none \|")
        self.assertIn("Sent for `bypassPermissions` on `claude-opus-5-5`, `bypassPermissions` on `claude-opus-5-6`.", text)
        self.assertNotIn("not compared", text)
        # the "all equal" sentence, with no list of exceptions after "cell above"
        self.assertRegex(text, r"(?m)^.*equal the same model's default capture\b.* in every (captured )?cell above\.$")

    def test_a_cell_without_a_default_capture_is_not_compared(self) -> None:
        runs = self.runs()
        del runs["print-model-sonnet-5-6"]
        text = cap.render_permission_modes("9.9.9", runs, all_scenarios())
        row = next(ln for ln in text.splitlines() if ln.startswith("| `bypassPermissions` |"))
        self.assertIn("not compared", row)
        claim = next(ln for ln in text.splitlines() if "equal the same model's default capture" in ln)
        self.assertNotRegex(claim, r"cell above\.$")
        self.assertIn("not compared", claim)
        self.assertIn("`bypassPermissions` on `claude-sonnet-5-6`", claim)

    def test_reports_a_tool_description_a_mode_changes(self) -> None:
        runs = self.runs()
        changed = runs["print-mode-bypass"][0].body
        changed["tools"][0]["description"] = "Does a thing.\nIMPORTANT: avoid cat."
        changed["tools"][1]["input_schema"] = {"type": "object", "properties": {"y": {"type": "integer"}}}
        text = cap.render_permission_modes("9.9.9", runs, {s.name: s for s in cap.scenarios(Path("f"))})
        self.assertIn("### Changes to `system[2]` or the tools", text)
        self.assertIn("Sent for `bypassPermissions` on `claude-opus-5-5`:", text)
        self.assertIn("`Tool0` description (+22 chars):\n+IMPORTANT: avoid cat.", text)
        self.assertIn("`Tool1` schema changed", text)

    def test_reports_what_a_switch_appends(self) -> None:
        text = cap.render_permission_modes("9.9.9", self.runs(), {s.name: s for s in cap.scenarios(Path("f"))})
        self.assertRegex(text, r"\| 2 \| yes \| yes \| yes \| assistant/text: ok; user/text: turn 2; "
                               r"system/text: Plan mode is active\..* \(\d+ chars\) \|")
        self.assertIn("| 1 | yes | yes | yes | user/text: turn 1 |", text)

    def test_switch_table_marks_a_changed_system_and_tools(self) -> None:
        user = [{"role": "user", "content": [{"type": "text", "text": "turn 1"}]}]
        first, second = request(), request()
        first["messages"] = user
        second["messages"] = user + [{"role": "assistant", "content": "ok"}, {"role": "user", "content": "turn 2"}]
        second["tools"].append(tool("Tool9"))
        second["system"][2]["text"] += "\nA line the switch added."
        runs = {"print-default": [cap.Request(request(), {})],
                "print-switch-between-turns": [cap.Request(b, {}) for b in (first, side_call_body(), second)]}
        text = cap.render_permission_modes("9.9.9", runs, all_scenarios())
        rows = [ln for ln in section(text, "### `print-switch-between-turns`").splitlines() if re.match(r"\| \d+ \|", ln)]
        self.assertEqual(len(rows), 2, rows)
        self.assertTrue(rows[1].startswith("| 2 | yes | **no** | **no** |"), rows[1])

    def step_line(self, statuses: dict | None) -> tuple[str, str]:
        text = cap.render_permission_modes("9.9.9", self.runs(), all_scenarios(), statuses=statuses)
        sec = section(text, "### `print-switch-between-turns`")
        return next(ln for ln in sec.splitlines() if ln.startswith("Steps")), sec

    def statuses(self, failed: int | None) -> dict:
        sc = all_scenarios()["print-switch-between-turns"]
        outcomes = [{"kind": k, "value": v, "ok": i != failed, "detail": "no result" if i == failed else ""}
                    for i, (k, v) in enumerate(sc.steps)]
        return {sc.name: {"scenario": sc.name, "model": "claude-opus-5-5", "requests": 2, "tree": "",
                          "ok": failed is None, "problems": [] if failed is None else ["step 3 failed"],
                          "steps": outcomes}}

    def test_steps_line_marks_each_outcome(self) -> None:
        line, sec = self.step_line(self.statuses(failed=2))
        n = len(all_scenarios()["print-switch-between-turns"].steps)
        self.assertIn("✗ (no result)", line)
        self.assertEqual(line.count("✓"), n - 1)
        self.assertIn("**This run failed", sec)

    def test_steps_line_when_every_step_passed(self) -> None:
        line, sec = self.step_line(self.statuses(failed=None))
        self.assertEqual(line.count("✓"), len(all_scenarios()["print-switch-between-turns"].steps))
        self.assertNotIn("✗", line)
        self.assertNotIn("**This run failed", sec)

    def test_steps_line_without_a_status(self) -> None:
        line, sec = self.step_line(None)
        self.assertTrue(line.startswith("Steps (outcomes not recorded): "), line)
        self.assertNotIn("**This run failed", sec)

    def test_prompt_changes_reports_added_and_removed_tools(self) -> None:
        base = cap.Request(request(tools=2), {})
        body = request(tools=1)
        body["tools"].append(tool("Tool9"))
        body["system"][2]["text"] += f"\nSee {HOME}/notes."
        lines = cap.prompt_changes(base, cap.Request(body, {})).splitlines()
        self.assertIn("tool `Tool9` added", lines)
        self.assertIn("tool `Tool1` removed", lines)
        self.assertIn("+See ~/notes.", lines)
        self.assertNotIn("someone", "\n".join(lines))
        self.assertEqual(cap.prompt_changes(base, cap.Request(request(tools=2), {})), "")

    def test_appended_merges_repeats(self) -> None:
        msgs = [{"role": "system", "content": [{"type": "tool_addition"}, {"type": "tool_addition"}]}]
        self.assertEqual(cap._appended(msgs), "system/tool_addition ×2")

    def test_appended_redacts_before_normalising_and_cutting(self) -> None:
        msgs = [{"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t", "content": "r" * 25 + " " + EMAIL},  # straddles the 40 cut
            {"type": "tool_result", "tool_use_id": "t", "content": "r" * 25 + " " + UUID},
            {"type": "text", "text": "u" * 50 + " " + EMAIL},  # straddles the 60 cut
            {"type": "text", "text": "v" * 50 + " " + UUID}]},
            {"role": "system", "content": [{"type": "text", "text": f"status\n{GIT_LINE}\nmore"}]}]
        out = cap._appended(msgs)
        self.assertIn("user/tool_result", out)
        for canary in CANARIES:
            self.assertNotIn(canary, out)


# --------------------------------------------------------------------------- skill integrity

class SkillIntegrityTests(unittest.TestCase):
    def docs(self) -> list[Path]:
        return sorted(SKILL.rglob("*.md"))

    def test_skill_frontmatter(self) -> None:
        head = (SKILL / "SKILL.md").read_text().split("---")[1]
        self.assertRegex(head, r"(?m)^name: claude-prompts$")
        self.assertRegex(head, r"(?m)^description: .{50,}")
        self.assertLess(len((SKILL / "SKILL.md").read_text().splitlines()), 500)

    def test_relative_links_stay_inside_the_skill_and_resolve(self) -> None:
        for doc in self.docs():
            prose = FENCE_RE.sub("", doc.read_text())  # verbatim prompt text in fences is not a link
            for m in LINK_RE.finditer(prose):
                target = m.group(1) or m.group(2)
                if re.match(r"^(https?:|mailto:|#)", target):
                    continue
                path = (doc.parent / target.split("#")[0]).resolve()
                self.assertTrue(path.is_relative_to(SKILL.resolve()), f"{doc.name}: {target} leaves the skill")
                self.assertTrue(path.exists(), f"{doc.name}: broken link {target}")

    def test_catalog_permalinks_exist_at_pinned_commit(self) -> None:
        cited = {(m.group(1), m.group(2)) for doc in self.docs() for m in PERMALINK_RE.finditer(doc.read_text())}
        self.assertTrue(cited)
        self.assertEqual({sha for sha, _ in cited}, {PINNED})
        unpinned = [f"{doc.relative_to(SKILL)}: {m.group(0)}" for doc in self.docs()
                    for m in re.finditer(r"Piebald-AI/claude-code-system-prompts/(?:blob/main/|tree/)\S*",
                                         doc.read_text())]
        self.assertEqual(unpinned, [])
        if shutil.which("git") is None:
            self.skipTest("git not available")
        for sha, path in sorted(cited):
            ok = subprocess.run(["git", "-C", str(PICO_DEV), "cat-file", "-e", f"{sha}:{path}"],
                                capture_output=True).returncode == 0
            self.assertTrue(ok, f"{path} missing at {sha[:7]}")

    def test_docs_state_the_real_scenario_count(self) -> None:
        n = len(cap.scenarios(Path("FILE")))
        for doc in (PICO_DEV / "README.md", SKILL / "docs" / "10-capture-method.md"):
            with self.subTest(doc.name):
                counts = {int(c) for c in re.findall(r"\b(\d+) scenarios\b", doc.read_text())}
                self.assertEqual(counts, {n})

    def test_files_under_pico_dev_have_no_personal_data(self) -> None:
        leaks = []
        for f in sorted(PICO_DEV.rglob("*")):
            if f.is_file() and ".captures" not in f.parts and "__pycache__" not in f.parts:
                leaks += [f"{f.relative_to(PICO_DEV)}: {x}" for x in cap.find_leaks(f.read_text(errors="replace"))]
        self.assertEqual(leaks, [])


if __name__ == "__main__":
    unittest.main()
