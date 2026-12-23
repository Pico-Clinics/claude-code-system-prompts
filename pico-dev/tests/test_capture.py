"""Tests for pico-dev/scripts/capture.py and the integrity of the claude-prompts skill.

Run: python3 -m unittest discover -s pico-dev/tests
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

PICO_DEV = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PICO_DEV / "scripts"))

import capture as cap  # noqa: E402  # pyright: ignore[reportMissingImports]

SKILL = PICO_DEV / "skills" / "claude-prompts"
PERMALINK_RE = re.compile(
    r"https://github\.com/Piebald-AI/claude-code-system-prompts/blob/([0-9a-f]{40})/([^\s)#>]+)")
FENCE_RE = re.compile(r"^(`{3,}).*?^\1\s*$", re.M | re.S)
LINK_RE = re.compile(r"\]\(([^)\s]+)\)|^\[[^\]]+\]:\s*(\S+)", re.M)
# Fixture values are assembled at runtime so this file never contains a literal leak pattern.
HOME = "/Users/" + "someone"
EMAIL = "someone" + "@example.com"
UUID = "-".join(["12345678", "1234", "1234", "1234", "123456789abc"])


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
        "tools": [{"name": f"Tool{i}", "description": "Does a thing.",
                   "input_schema": {"type": "object", "properties": {"x": {"type": "string"}}}}
                  for i in range(tools)],
        "messages": messages,
        "metadata": {"user_id": json.dumps({"device_id": "a" * 64, "session_id": UUID})},
    }


SYSTEM_TURN = (
    "# Environment\nYou have been invoked in the following environment: \n"
    f" - Primary working directory: {HOME}/Projects/x\n - Shell: bash\n\n"
    "You are powered by the model named Opus 5.5.\n\n"
    "Available agent types for the Agent tool:\n- Explore: read-only (Tools: Read)\n\n"
    "The following skills are available for use with the Skill tool:\n\n- code-review: Review diffs.\n"
    "- simplify: Clean up code.\n\n"
    "Today's date is 2026-01-01."
)
REMINDERS = (
    "Codebase and user instructions are shown below. Be sure to adhere to these instructions.\n\n"
    f"Contents of {HOME}/.claude/CLAUDE.md (user's private global instructions for all projects):\n\n"
    "# Secret preferences\nalways use jq\n",
    "As you answer the user's questions, you can use the following context:\n# userEmail\n"
    f"The user's email address is {EMAIL}.\n# gitStatus\nCurrent branch: main\n\nGit user: Someone\n",
    "Attribution for git commits and pull requests you create from here on:\n"
    "Co-Authored-By: Claude <noreply@anthropic.com>",
)


class RedactionTests(unittest.TestCase):
    def test_personal_patterns_are_replaced(self) -> None:
        text = (f"mail {EMAIL} id {UUID} dev " + "f" * 64 +
                f" path {HOME}/x tmp /private/var/" + "folders/ab/cd/T/x slug -Users-someone-Projects-x\n"
                "Git user: Someone Else")
        out = cap.redact(text)
        for leaked in (EMAIL, UUID, "f" * 64, HOME, "/var/" + "folders",
                       "-Users-someone-", "Someone Else"):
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


class ParsingTests(unittest.TestCase):
    def test_split_parts_names_each_part(self) -> None:
        keys = [p.key for p in cap.split_parts(SYSTEM_TURN)]
        self.assertEqual(keys, ["environment", "model", "agent-types", "skills", "date"])

    def test_text_before_first_marker_is_kept_as_other(self) -> None:
        parts = cap.split_parts("Unknown header\n\nToday's date is 2026-01-01.")
        self.assertEqual([p.key for p in parts], ["other", "date"])

    def test_request_classifies_turn_reminders_and_user_text(self) -> None:
        r = cap.Request(request(system_turn=SYSTEM_TURN, reminders=REMINDERS), {})
        self.assertEqual(r.user_text, "hi")
        self.assertEqual([p.key for p in r.reminder_parts], ["claude-md", "user-context", "attribution"])
        self.assertTrue(r.has_git_status)
        self.assertEqual(r.identity, "You are Claude Code, Anthropic's official CLI for Claude.")
        self.assertTrue(r.main_prompt.startswith("\nYou are an agent"))

    def test_main_request_skips_quota_probe(self) -> None:
        probe = cap.Request({"model": "claude-haiku", "max_tokens": 1, "system": "",
                             "messages": [{"role": "user", "content": "quota"}]}, {})
        main = cap.Request(request(), {})
        self.assertIs(cap.main_request([probe, main]), main)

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
        self.assertNotIn(EMAIL, context)

    def test_clean_env_drops_parent_session_variables(self) -> None:
        sc = cap.Scenario("x", "print", (), "", (("ANTHROPIC_API_KEY", "dummy"),))
        with mock.patch.dict("os.environ", {"CLAUDECODE": "1", "CLAUDE_EFFORT": "xhigh",
                                            "ANTHROPIC_DEFAULT_OPUS_MODEL": "m", "PATH": "/bin"}, clear=True):
            env = cap.clean_env(sc, "http://127.0.0.1:1")
        self.assertEqual(env, {"PATH": "/bin", "ANTHROPIC_BASE_URL": "http://127.0.0.1:1",
                               "ANTHROPIC_API_KEY": "dummy"})

    def test_project_mcp_servers_are_read_from_the_repo_root(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        with mock.patch.object(cap, "REPO_ROOT", tmp):
            self.assertEqual(cap.project_mcp_servers(), [])
            (tmp / ".mcp.json").write_text(json.dumps({"mcpServers": {"b": {}, "a": {}}}))
            self.assertEqual(cap.project_mcp_servers(), ["a", "b"])
            (tmp / ".mcp.json").write_text("not json")
            self.assertEqual(cap.project_mcp_servers(), [])

    def test_scenario_names_are_unique(self) -> None:
        names = [s.name for s in cap.scenarios(Path("f"))]
        self.assertEqual(len(names), len(set(names)))


class SummarizeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        root = self.tmp / ".captures" / "9.9.9"
        bodies = {
            "print-default": [request(system_turn=SYSTEM_TURN, reminders=REMINDERS)] * 2,
            "interactive-default": [
                {"model": "claude-haiku", "max_tokens": 1, "system": "",
                 "messages": [{"role": "user", "content": "quota"}]},
                request(system_turn=SYSTEM_TURN, reminders=REMINDERS)],
        }
        for name, reqs in bodies.items():
            (root / name).mkdir(parents=True)
            for i, body in enumerate(reqs):
                (root / name / f"{i:02d}_v1_messages.json").write_text(json.dumps(body))
                (root / name / f"{i:02d}_v1_messages.headers.json").write_text(json.dumps({"anthropic-beta": "b1"}))
        (root / "meta.json").write_text(json.dumps({"version": "9.9.9", "model": "claude-opus-5-5"}))

    def summarize(self) -> dict[str, str]:
        with mock.patch.multiple(cap, REPO_ROOT=self.tmp, CAPTURES=self.tmp / ".captures",
                                 EVIDENCE=self.tmp / "evidence"):
            with mock.patch("sys.stdout"):
                self.assertEqual(cap.cmd_summarize(argparse.Namespace(version="9.9.9")), 0)
        return {p.name: p.read_text() for p in sorted((self.tmp / "evidence" / "9.9.9").iterdir())}

    def test_writes_all_files_without_leaks(self) -> None:
        files = self.summarize()
        self.assertEqual(set(files), {"matrix.md", "modes.md", "models.md", "permission-modes.md", "system-prompt-print.md",
                                      "system-prompt-interactive.md",
                                      "context-print.md", "context-interactive.md", "tools-print.md",
                                      "tools-interactive.md"})
        for name, text in files.items():
            self.assertEqual(cap.find_leaks(text), [], name)
        self.assertIn("| `interactive-default` |", files["matrix.md"])
        self.assertIn("## Retries and fallback", files["matrix.md"])

    def test_output_is_deterministic(self) -> None:
        self.assertEqual(self.summarize(), self.summarize())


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


class ModelsTests(unittest.TestCase):
    SHARED = "You are an agent working with the user.\n\n# Harness\n - bullet"
    CONFIRM = "For actions that are hard to reverse, confirm first."
    EXTRA = "The training of this model included measures to limit a narrow set of capabilities."

    def req(self, model: str, *paras: str) -> "cap.Request":
        body = request(model=model)
        body["system"][2]["text"] = "\n" + "\n\n".join((self.SHARED,) + paras) + "\n"
        return cap.Request(body, {"anthropic-beta": "a,b" if model.endswith("5-5") else "a"})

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


class PermissionModesTests(unittest.TestCase):
    BYPASS = "While bypass permissions mode is active:\n\nYou can do much of your work through the Bash tool."
    PLAN = "Plan mode is active. The user indicated that they do not want you to execute yet."

    def post(self, stub: "cap._Stub", body: dict) -> tuple[int, str]:
        req = urllib.request.Request(f"http://127.0.0.1:{stub.server_address[1]}/v1/messages",
                                     data=json.dumps(body).encode(), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, resp.read().decode()
        except urllib.error.HTTPError as err:
            with err:
                return err.code, err.read().decode()

    def test_stub_answers_with_scripted_then_text_replies(self) -> None:
        stub = cap._Stub()
        threading.Thread(target=stub.serve_forever, daemon=True).start()
        self.addCleanup(stub.server_close)
        self.addCleanup(stub.shutdown)  # cleanups run last-in first-out: shut down, then close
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
        self.assertIn("equal the same model's default capture in every cell above.", text)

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

    def test_appended_merges_repeats(self) -> None:
        msgs = [{"role": "system", "content": [{"type": "tool_addition"}, {"type": "tool_addition"}]}]
        self.assertEqual(cap._appended(msgs), "system/tool_addition ×2")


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
        if shutil.which("git") is None:
            self.skipTest("git not available")
        cited = {(m.group(1), m.group(2)) for doc in self.docs() for m in PERMALINK_RE.finditer(doc.read_text())}
        self.assertTrue(cited)
        for sha, path in sorted(cited):
            ok = subprocess.run(["git", "-C", str(PICO_DEV), "cat-file", "-e", f"{sha}:{path}"],
                                capture_output=True).returncode == 0
            self.assertTrue(ok, f"{path} missing at {sha[:7]}")

    def test_committed_files_have_no_personal_data(self) -> None:
        leaks = []
        for f in sorted(PICO_DEV.rglob("*")):
            if f.is_file() and ".captures" not in f.parts and "__pycache__" not in f.parts:
                leaks += [f"{f.relative_to(PICO_DEV)}: {x}" for x in cap.find_leaks(f.read_text(errors="replace"))]
        self.assertEqual(leaks, [])


if __name__ == "__main__":
    unittest.main()
