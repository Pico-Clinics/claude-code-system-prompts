#!/usr/bin/env python3
"""Capture the API requests Claude Code builds, without sending them to Anthropic.

A stub server on 127.0.0.1 stands in for the Anthropic API (via ANTHROPIC_BASE_URL). It saves
every request body `claude` POSTs and answers HTTP 400, so most runs end after the first request
and its retries. In the stream-json step scenarios (`print-switch-*`, `print-memory-agent-*`,
`print-agent-custom-as-subagent`, `print-nested-agents*`) it replies instead (the text "ok", a
scripted Bash call that `claude` runs locally, or an Agent call that starts a subagent, also from
inside a subagent), so the session reaches later turns; a run fails if it starts another number of
subagents than the scenario expects. The `print-agent-custom*`, `print-agent-<built-in>` and
`interactive-agent-custom` scenarios run the whole session as an agent (`--agent`); the
`*-agent-baseline` ones pass its prompt with `--system-prompt` instead. The `*-memory*` scenarios
point auto-memory at a seeded folder of their own (see seed_memory) and turn it on, or off in
`*-memory-off`; a run fails if the seeded index doesn't reach the request (or, off, does). No
request body reaches Anthropic; Claude Code's own telemetry and feature-flag traffic is not
redirected. Credentials are never written: only a short allow-list of headers is kept.

Usage (from the repo root; -I keeps the script's folder, PYTHON* variables and user site-packages off sys.path):
  python3 -I pico-dev/scripts/capture.py scenarios
  python3 -I pico-dev/scripts/capture.py run [--scenario NAME]... [--model MODEL] [--timeout SECONDS]
      --model is the baseline; scenarios that pin a model (`*-model-*`, `print-mode-*-<model>`) ignore it.
      Run on a clean working tree and don't edit files meanwhile: the git status block is part of the request.
  python3 -I pico-dev/scripts/capture.py run --prompt-file FILE [--scenario NAME]...
      Sends FILE in the *-system-prompt-file scenarios only, into .captures/custom/<cc-version>/ (not summarized).
  python3 -I pico-dev/scripts/capture.py summarize [--version VERSION]
  python3 -I pico-dev/scripts/capture.py check-leaks [PATH ...]

Raw captures (unredacted, gitignored): pico-dev/.captures/<cc-version>/<scenario>/ (--prompt-file: custom/<cc-version>/)
Redacted evidence (committed):          pico-dev/skills/claude-prompts/evidence/<cc-version>/
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import hashlib
import http.server
import json
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

PICO_DEV = Path(__file__).resolve().parent.parent
REPO_ROOT = PICO_DEV.parent
CAPTURES = PICO_DEV / ".captures"
EVIDENCE = PICO_DEV / "skills" / "claude-prompts" / "evidence"
TRASH = Path.home() / ".Trash"

CUSTOM = "PICO-CUSTOM-SYSTEM-PROMPT"
APPEND = "PICO-APPENDED-TEXT"
FILE_PROMPT = "PICO-SYSTEM-PROMPT-FROM-FILE"
DUMMY_KEY = "sk-ant-dummy-local-capture-only"
MEMORY_INDEX = "PICO-MEMORY-INDEX-MARKER"  # the one line of the seeded MEMORY.md (memory scenarios)
MEMORY_TOPIC = "PICO-MEMORY-TOPIC-MARKER"  # the topic file that line links to, which Claude reads only on demand
MEMORY_LINE = f"- [Capture probe](capture-probe.md) — {MEMORY_INDEX}"  # that line
# The auto-memory reminder's own lines (2.1.357) after its "Auto-memory is shown below." opening; _condense keeps only
# these, the seeded line and blank lines, and reduces every other line, whatever its prefix, to its size.
MEMORY_BOILERPLATE_RE = re.compile(r"Contents of \S.* \(user's auto-memory, persists across conversations\):"
                                   r"|Each line's leading \"> \" was added here: leave it out of edits to the file\.")
SUBAGENT_HEADING = "# Working as a subagent"  # the section some subagent prompts end with (memory.md shows which)
MEMORY_MENTION_RE = re.compile(r"MEMORY\.md|auto-?memory", re.I)
SUBAGENTS = ("general-purpose", "Explore", "fork")  # the subagent types the print-memory-agent-* scenarios start
AGENT_NAME = "pico-probe"  # the custom agent the *-agent-custom* scenarios define with --agents and run with --agent
AGENT_PROMPT = "PICO-AGENT-PROMPT"  # its prompt
SPAWN_DEPTH = "CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH"  # subagent layers allowed below the main conversation (default 3)
REPLY_RE = re.compile(r"text|bash:.+|(?:sub:)?agent:[\w-]+(?::foreground)?")
TRIM = ["--tools", "Bash,Read,Edit", "--strict-mcp-config", "--disable-slash-commands", "--setting-sources", ""]
KEPT_HEADERS = ("anthropic-beta", "anthropic-version", "user-agent", "x-app")
# Compared against the baseline model (`run --model`, default claude-opus-5-5) in models.md, and the columns of
# permission-modes.md (`print-mode-*-<model>` scenarios).
MODELS = ("claude-opus-5-6", "claude-sonnet-5-6", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2")
# Permission modes (`--permission-mode` choices) and the scenario-name slug of each. permission-modes.md compares the
# start-up note of every mode on the baseline model, and of NOTE_MODES on every model.
MODES = {"manual": "manual", "acceptEdits": "accept-edits", "dontAsk": "dont-ask", "plan": "plan",
         "bypassPermissions": "bypass", "auto": "auto"}
NOTE_MODES = ("plan", "bypassPermissions", "auto")
# Stream-json steps: say = send a user message and wait for its result; send = send without waiting; tool_call = wait
# until the model's reply calls a tool; mode = set_permission_mode control request, then wait for its
# control_response; result = wait for a result. Steps without a value carry "".
STEP_KINDS = ("say", "send", "tool_call", "mode", "result")
SWITCH_BETWEEN = (("say", "turn 1"), ("mode", "plan"), ("say", "turn 2"), ("say", "turn 3"),
                  ("mode", "bypassPermissions"), ("say", "turn 4"))
SWITCH_MID_TURN = (("send", "turn 1"), ("tool_call", ""), ("mode", "plan"), ("result", ""), ("say", "turn 2"))
SWITCH_INTO_BYPASS = (("say", "turn 1"), ("mode", "bypassPermissions"), ("say", "turn 2"))
CATALOG = REPO_ROOT / "system-prompts"


# --------------------------------------------------------------------------- scenarios

@dataclass(frozen=True)
class Scenario:
    name: str
    mode: str  # "print" | "interactive"
    args: tuple[str, ...]
    note: str
    env: tuple[tuple[str, str], ...] = ()
    stdin: str = ""  # print mode only: sent on stdin instead of the positional prompt
    model: str = ""  # overrides `run --model` for this scenario
    steps: tuple[tuple[str, str], ...] = ()  # print mode only: a stream-json session driven step by step (see SWITCH_*)
    replies: tuple[str, ...] = ()  # with steps: the stub's scripted replies, in order, then text: "bash:<cmd>" or
    # "agent:<subagent_type>[:foreground]" answer the main agent; "sub:agent:…" answers a subagent's first request
    memory: str = ""  # "on" / "off": auto-memory for this run, in a seeded folder of its own (see seed_memory)
    subagents: int = 0  # with steps: how many subagents the run must start (first requests marked cc_is_subagent)

    def __post_init__(self) -> None:
        def bad(why: str) -> ValueError:
            return ValueError(f"scenario {self.name!r}: {why}")
        if self.mode not in ("print", "interactive"):
            raise bad(f"mode {self.mode!r}")
        if self.mode != "print" and (self.stdin or self.steps):
            raise bad("stdin and steps need print mode")
        if self.replies and not self.steps:
            raise bad("replies need steps")
        if self.memory not in ("", "on", "off"):
            raise bad(f"memory {self.memory!r}")
        if self.subagents < 0 or (self.subagents and not self.steps):
            raise bad(f"subagents {self.subagents} (a count, and needs steps)")
        for kind, value in self.steps:
            if kind not in STEP_KINDS:
                raise bad(f"step kind {kind!r}")
            if kind == "mode" and value not in MODES:
                raise bad(f"mode step {value!r} is not a --permission-mode choice")
        for reply in self.replies:
            if not REPLY_RE.fullmatch(reply):
                raise bad(f"reply {reply!r}")


def model_run_name(mode: str, model: str) -> str:
    """Scenario name of the default prompt on another model, e.g. print-model-opus-5-6."""
    return f"{mode}-model-{model.removeprefix('claude-')}"


def mode_run_name(mode: str, model_short: str = "") -> str:
    """Scenario name of a start-up mode capture: the baseline model's, or another model's."""
    if not model_short:
        return "print-plan-mode" if mode == "plan" else f"print-mode-{MODES[mode]}"
    return f"print-mode-{MODES[mode]}-{model_short}"


def scenarios(prompt_file: Path) -> list[Scenario]:
    both = [
        ("default", (), "Default prompt and all settings"),
        ("append", ("--append-system-prompt", APPEND), "Default prompt plus appended text"),
        ("system-prompt", ("--system-prompt", CUSTOM), "Default prompt replaced"),
        ("system-prompt-file", ("--system-prompt-file", str(prompt_file)), "Default prompt replaced from a file"),
        ("trimmed", ("--system-prompt", CUSTOM, *TRIM),
         "Replaced prompt plus --tools, --strict-mcp-config, --disable-slash-commands and --setting-sources \"\""),
    ]
    out = [Scenario(f"{mode}-{n}", mode, a, d) for mode in ("print", "interactive") for n, a, d in both]
    out += [
        Scenario("print-system-prompt-and-append", "print", ("--system-prompt", CUSTOM, "--append-system-prompt", APPEND),
                 "Replaced prompt plus appended text"),
        Scenario("print-tools-subset", "print", ("--tools", "Bash,Read,Edit"), "Only three built-in tools"),
        Scenario("print-strict-mcp", "print", ("--strict-mcp-config",), "No MCP servers from config files or plugins"),
        Scenario("print-no-slash-commands", "print", ("--disable-slash-commands",), "No skills or slash commands"),
        Scenario("print-setting-sources-user", "print", ("--setting-sources", "user"), "Only user settings"),
        Scenario("print-setting-sources-project", "print", ("--setting-sources", "project"), "Only project settings"),
        Scenario("print-setting-sources-none", "print", ("--setting-sources", ""), "No settings files"),
        Scenario("print-exclude-dynamic", "print", ("--exclude-dynamic-system-prompt-sections",),
                 "Per-machine sections moved out"),
        Scenario("print-bare", "print", ("--bare",), "Minimal mode (dummy API key, localhost only)",
                 (("ANTHROPIC_API_KEY", DUMMY_KEY),)),
        Scenario("print-stream-json", "print", ("--input-format", "stream-json", "--output-format", "stream-json",
                                                 "--verbose"), "SDK-style streaming input (prompt on stdin)",
                 stdin=json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}}) + "\n"),
        Scenario("print-permission-prompts-none", "print", ("--permission-prompts", "none"),
                 "Nobody answers permission prompts"),
        Scenario(mode_run_name("plan"), "print", ("--permission-mode", "plan"), "Plan permission mode"),
        Scenario("interactive-plan-mode", "interactive", ("--permission-mode", "plan"), "Plan permission mode"),
    ]
    file_args = ("--system-prompt-file", str(prompt_file))
    prompts = (("", (), "Default prompt"), ("-system-prompt-file", file_args, "Prompt replaced from a file"))
    out += [Scenario(f"{mode}-memory{suffix}", mode, args, f"{what}, auto-memory on (seeded `MEMORY.md`)", memory="on")
            for mode in ("print", "interactive") for suffix, args, what in prompts]
    out += [Scenario(f"{mode}-memory-off", mode, (), "Default prompt, auto-memory off (seeded `MEMORY.md`)",
                     memory="off") for mode in ("print", "interactive")]
    out += [Scenario(f"print-memory-agent-{agent.lower()}{suffix}", "print", args,
                     f"{what}, auto-memory on; the stub's first reply starts a subagent (`{agent}`, stream-json)",
                     steps=(("say", "hi"),), replies=(f"agent:{agent}",), memory="on", subagents=1)
            for agent in SUBAGENTS for suffix, args, what in prompts]
    agent = ("--agent", AGENT_NAME)
    out += [Scenario(f"print-agent-custom{suffix}", "print", (*agents_arg(**fields), *agent, *extra), note)
            for suffix, fields, extra, note in (
                ("", {}, (), "Session runs as a custom agent (`--agents` JSON, no `tools` field)"),
                ("-tools", {"tools": ["Read", "Grep"]}, (), "Custom agent with `tools: [Read, Grep]`"),
                ("-empty-prompt", {"prompt": ""}, (), "Custom agent with an empty `prompt`"),
                ("-append", {}, ("--append-system-prompt", APPEND), "Custom agent plus `--append-system-prompt`"),
                ("-system-prompt-file", {}, file_args, "Custom agent plus `--system-prompt-file` (as claude-pico)"),
                ("-tools-system-prompt-file", {"tools": ["Read", "Grep"]}, file_args,
                 "Custom agent with `tools: [Read, Grep]` plus `--system-prompt-file`"),
                ("-spawn-allowlist", {"tools": ["Agent(Explore)", "Read"]}, (),
                 "Custom agent with `tools: [Agent(Explore), Read]`"),
                ("-skills", {"skills": ["simplify"]}, (), "Custom agent preloading the bundled `simplify` skill"),
                ("-model", {"model": "sonnet"}, (), "Custom agent with `model: sonnet` (run also passes `--model`)"))]
    out += [Scenario(f"print-agent-{name.lower()}", "print", ("--agent", name),
                     f"Session runs as the built-in `{name}`") for name in ("Explore", "general-purpose", "Plan")]
    out.append(Scenario("interactive-agent-custom", "interactive", (*agents_arg(), *agent),
                        "Session runs as a custom agent (`--agents` JSON, no `tools` field)"))
    out += [Scenario(f"{mode}-agent-baseline", mode, ("--system-prompt", AGENT_PROMPT),
                     "The custom agent's prompt text passed with `--system-prompt` instead, for comparison")
            for mode in ("print", "interactive")]
    out.append(Scenario("print-agent-custom-as-subagent", "print", agents_arg(skills=["simplify"]),
                        "The custom agent with `skills: [simplify]`, started by the stub's first reply as a foreground "
                        "subagent (stream-json)", steps=(("say", "hi"),), replies=(f"agent:{AGENT_NAME}:foreground",),
                        subagents=1))
    gp = "agent:general-purpose:foreground"
    out += [Scenario("print-nested-agents", "print", (),
                     "The stub's replies start a foreground `general-purpose` subagent, which starts another, which "
                     "starts a third (stream-json)", steps=(("say", "hi"),), replies=(gp, f"sub:{gp}", f"sub:{gp}"),
                     subagents=3),
            Scenario("print-nested-agents-depth-1", "print", (),
                     f"As `print-nested-agents` with `{SPAWN_DEPTH}=1`: one subagent, which may not spawn",
                     env=((SPAWN_DEPTH, "1"),), steps=(("say", "hi"),), replies=(gp, f"sub:{gp}"), subagents=1)]
    out += [Scenario(model_run_name(mode, m), mode, (), f"Default prompt on `{m}`", model=m)
            for mode in ("print", "interactive") for m in MODELS]
    out += [Scenario(mode_run_name(m), "print", ("--permission-mode", m), f"Starts in `{m}`")
            for m in MODES if m != "plan"]  # plan: print-plan-mode, above
    out += [Scenario(mode_run_name(m, model.removeprefix("claude-")), "print", ("--permission-mode", m),
                     f"Starts in `{m}` on `{model}`", model=model) for model in MODELS for m in NOTE_MODES]
    bypass = ("--permission-mode", "bypassPermissions")
    out += [Scenario("print-switch-between-turns", "print", bypass,
                     "bypass → plan → bypass between turns (stream-json, stub replies)", steps=SWITCH_BETWEEN),
            Scenario("print-switch-mid-turn", "print", bypass,
                     "Switch to plan while a tool runs (stream-json, the stub replies with a Bash call)",
                     steps=SWITCH_MID_TURN, replies=("bash:sleep 8",)),
            # Without --allow-dangerously-skip-permissions, a session that didn't start in bypass refuses to switch
            # into it (2.1.357: set_permission_mode answers an error).
            Scenario("print-switch-into-bypass", "print",
                     ("--permission-mode", "manual", "--allow-dangerously-skip-permissions"),
                     "manual → bypass between turns: are the tools rebuilt? (stream-json, stub replies)",
                     steps=SWITCH_INTO_BYPASS)]
    return out


def agents_arg(**fields: object) -> tuple[str, str]:
    """`--agents` defining the probe agent; `fields` override or add to its definition."""
    return "--agents", json.dumps({AGENT_NAME: {"description": "Capture probe agent", "prompt": AGENT_PROMPT} | fields})


def clean_env(scenario: Scenario, base_url: str) -> dict[str, str]:
    """The current environment minus every CLAUDE*/ANTHROPIC* variable (whoever set it: a parent Claude Code session or
    the shell profile), then ANTHROPIC_BASE_URL pointing at the stub and the scenario's own variables."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
    env["ANTHROPIC_BASE_URL"] = base_url
    env.update(dict(scenario.env))
    return env


# --------------------------------------------------------------------------- stub server

class _Handler(http.server.BaseHTTPRequestHandler):
    def _reply(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802 (http.server naming)
        raw = self.rfile.read(int(self.headers.get("content-length", 0) or 0))
        stub = cast(_Stub, self.server)
        stub.save(self.path, raw, {k: self.headers[k] for k in KEPT_HEADERS if k in self.headers})
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = {}
        body = body if isinstance(body, dict) else {}
        reply = stub.next_reply(body) if self.path.split("?")[0].endswith("/v1/messages") else None
        if reply is None:
            self._reply(400, {"type": "error", "error": {"type": "invalid_request_error",
                                                           "message": "captured by pico-dev stub"}})
            return
        events = reply_events(str(body.get("model", "")), reply)
        if not body.get("stream"):
            self._reply(200, reply_message(events))
            return
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close")
        self.end_headers()
        for name, data in events:
            self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
        self.close_connection = True

    def do_GET(self) -> None:  # noqa: N802
        self._reply(404, {"type": "error", "error": {"type": "not_found_error", "message": "stub"}})

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 (base-class name)
        pass


class _Stub(http.server.ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.sink: Path | None = None
        self.count = 0
        self.last = 0.0
        self.lock = threading.Lock()
        self.replies: list[str] | None = None  # None: answer HTTP 400 (no reply); a list: reply, scripted first

    def next_reply(self, body: dict) -> str | None:
        """The reply to send, or None for an error. A main request of the main agent takes the next scripted reply
        without a "sub:" prefix; a subagent's first request (see first_subagent_body) takes the next one with it, in
        arrival order, so only foreground subagents get them in a known order. Any other request, or one with no
        matching reply left, gets plain text."""
        with self.lock:
            if self.replies is None:
                return None
            if not is_main(body):
                return "text"
            if subagent_body(body):
                if not first_subagent_body(body):
                    return "text"
                i = next((i for i, r in enumerate(self.replies) if r.startswith("sub:")), None)
                return self.replies.pop(i).removeprefix("sub:") if i is not None else "text"
            i = next((i for i, r in enumerate(self.replies) if not r.startswith("sub:")), None)
            return self.replies.pop(i) if i is not None else "text"

    def save(self, path: str, body: bytes, headers: dict[str, str]) -> None:
        with self.lock:
            if self.sink is None:
                return
            stem = f"{self.count:02d}{path.split('?')[0].replace('/', '_')}"
            (self.sink / f"{stem}.json").write_bytes(body)
            (self.sink / f"{stem}.headers.json").write_text(json.dumps(headers, indent=1))
            self.count += 1
            self.last = time.monotonic()


def subagent_body(body: dict) -> bool:
    """A subagent's request: Claude Code marks it in the billing header block (`cc_is_subagent=true`)."""
    system = body.get("system")
    first = system[0] if isinstance(system, list) and system else {}
    return isinstance(first, dict) and "cc_is_subagent=true" in str(first.get("text", ""))


def first_subagent_body(body: dict) -> bool:
    """A subagent's first request: marked as a subagent's, with no assistant turn of its own yet. A fork starts with a
    copy of its parent's conversation, which ends in the parent's Agent call with `subagent_type: fork`, so only the
    turns after the last such call are its own. (A subagent that starts a fork itself and gets its result back looks
    the same as that fork's first request; no scenario does that.)"""
    if not subagent_body(body):
        return False
    messages = [m for m in body.get("messages") or [] if isinstance(m, dict)]
    forks = [i for i, m in enumerate(messages) if m.get("role") == "assistant" and any(
        b.get("type") == "tool_use" and b.get("name") == "Agent"
        and (b.get("input") or {}).get("subagent_type") == "fork" for b in _as_blocks(m))]
    own = messages[forks[-1] + 1:] if forks else messages
    return not any(m.get("role") == "assistant" for m in own)


def is_main(body: dict) -> bool:
    """A request that carries the whole system prompt and the tools, not a side call (title, quota probe)."""
    system = body.get("system")
    return bool(body.get("tools")) and isinstance(system, list) and len(system) >= 3


def reply_events(model: str, reply: str) -> list[tuple[str, dict]]:
    """Server-sent events of a minimal reply: the text "ok", one Bash tool call ("bash:<command>"), or one Agent call
    that starts a subagent of that type with a one-line task ("agent:<subagent_type>", in the background as Claude
    Code defaults to; "agent:<subagent_type>:foreground" sets `run_in_background: false`)."""
    usage = {"input_tokens": 10, "output_tokens": 1, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    message = {"id": f"msg_stub{time.monotonic_ns()}", "type": "message", "role": "assistant", "model": model,
               "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage}
    if reply.startswith(("bash:", "agent:")):
        kind, _, value = reply.partition(":")
        if kind == "bash":
            name, args = "Bash", {"command": value, "description": "Wait"}
        else:
            agent, _, how = value.partition(":")
            name = "Agent"
            args = {"description": "Capture probe", "prompt": "Reply with the word ok.", "subagent_type": agent}
            args |= {"run_in_background": False} if how == "foreground" else {}
        block = {"type": "tool_use", "id": f"toolu_stub{time.monotonic_ns()}", "name": name, "input": {}}
        delta, stop = {"type": "input_json_delta", "partial_json": json.dumps(args)}, "tool_use"
    else:
        block, delta, stop = {"type": "text", "text": ""}, {"type": "text_delta", "text": "ok"}, "end_turn"
    return [("message_start", {"type": "message_start", "message": message}),
            ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": block}),
            ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": delta}),
            ("content_block_stop", {"type": "content_block_stop", "index": 0}),
            ("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                               "usage": {"output_tokens": 1}}),
            ("message_stop", {"type": "message_stop"})]


def reply_message(events: list[tuple[str, dict]]) -> dict:
    """The same reply as one JSON message, for a request that doesn't stream."""
    message = dict(events[0][1]["message"])
    block = dict(events[1][1]["content_block"])
    delta = events[2][1]["delta"]
    if block["type"] == "text":
        block["text"] = delta["text"]
    else:
        block["input"] = json.loads(delta["partial_json"])
    return message | {"content": [block], "stop_reason": events[4][1]["delta"]["stop_reason"]}


# --------------------------------------------------------------------------- run

def cc_version() -> str:
    out = subprocess.run(["claude", "--version"], capture_output=True, text=True, check=True).stdout
    return out.split()[0]


def to_trash(path: Path) -> None:
    if path.exists():
        TRASH.mkdir(exist_ok=True)
        shutil.move(str(path), str(TRASH / f"{path.name}.{int(time.time() * 1000)}"))


def session_id_of(sink: Path) -> str | None:
    """The session id in the first request that carries one (`metadata.user_id` is a JSON string)."""
    for f in sorted(sink.glob("*_v1_messages.json")):
        try:
            meta = json.loads(json.loads(f.read_text()).get("metadata", {}).get("user_id", "{}"))
        except (ValueError, AttributeError, TypeError):
            continue
        if isinstance(meta, dict) and meta.get("session_id"):
            return str(meta["session_id"])
    return None


def trash_session(session_id: str) -> list[str]:
    """Interactive runs can't skip persistence; move only the transcript of the session we created."""
    moved = []
    for p in (Path.home() / ".claude" / "projects").glob(f"*/{session_id}*"):
        to_trash(p)
        moved.append(p.name)
    return moved


def seed_memory(folder: Path) -> None:
    """A memory folder as Claude Code's `# Memory` section lays it out: a one-line MEMORY.md index that links to one
    topic file. Each carries a marker, so the evidence shows where each one reaches the request."""
    (folder / "MEMORY.md").write_text(MEMORY_LINE + "\n")
    (folder / "capture-probe.md").write_text("---\nname: capture-probe\ndescription: A marker for capture.py\n"
                                             f"metadata:\n  type: reference\n---\n\n{MEMORY_TOPIC}\n")


def run_settings(memory: Path | None = None, on: bool = True) -> list[str]:
    """Per-run flag settings, so nothing is saved to the user's settings: the repo's .mcp.json servers left out, and in
    a memory scenario auto-memory on (or off) in the seeded folder, whatever the user's own `autoMemoryEnabled` says
    (flag settings override user and project settings)."""
    settings: dict[str, object] = {}
    if servers := project_mcp_servers():
        settings["disabledMcpjsonServers"] = servers
    if memory is not None:
        settings |= {"autoMemoryEnabled": on, "autoMemoryDirectory": str(memory)}
    return ["--settings", json.dumps(settings)] if settings else []


def project_mcp_servers() -> list[str]:
    """Servers a repo-root .mcp.json defines. Captures leave them out: interactive mode would stop at its approval
    dialog, -p loads them unasked, and they are local tooling, not Claude Code's defaults."""
    try:
        return sorted(json.loads((REPO_ROOT / ".mcp.json").read_text()).get("mcpServers") or {})
    except (OSError, ValueError, AttributeError):
        return []


def load_status(sink: Path) -> dict | None:
    """What `run` recorded for a scenario (see run_one), or None for captures made before status files existed."""
    try:
        status = json.loads((sink / "status.json").read_text())
    except (OSError, ValueError):
        return None
    return status if isinstance(status, dict) else None


def run_one(stub: _Stub, sc: Scenario, model: str, sink: Path, timeout: int, tree: str = "") -> str:
    """Captures one scenario into `sink` and writes `status.json` there: ok is False when nothing was captured, a
    stream-json step failed, a -p run timed out, or the run didn't do what the scenario expects (outcome_problems)."""
    to_trash(sink)
    sink.mkdir(parents=True)
    with stub.lock:
        stub.sink, stub.count, stub.last = sink, 0, 0.0
    env = clean_env(sc, f"http://127.0.0.1:{stub.server_address[1]}")
    model = sc.model or model
    cmd = ["claude"]
    problems: list[str] = []
    warnings: list[str] = []
    outcomes: list[dict] = []
    memory: Path | None = None  # the seeded folder of a memory scenario, to the Trash after the run
    try:
        if sc.memory:
            memory = Path(tempfile.mkdtemp(prefix="pico-memory-"))
            seed_memory(memory)
        model_args = ["--model", model] + run_settings(memory, sc.memory == "on")
        cmd = ["claude", "hi", *model_args, *sc.args]
        if sc.steps:
            cmd = ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                   *model_args, "--no-session-persistence", *sc.args]
            with stub.lock:
                stub.replies = list(sc.replies)
            try:
                log, outcomes = drive_steps(cmd, env, sc.steps, timeout, sink / "stderr.log")
            finally:
                with stub.lock:
                    unsent, stub.replies = stub.replies or [], None
            problems += [f"step {i} ({o['kind']} {o['value']!r}): {o['detail']}"
                         for i, o in enumerate(outcomes, 1) if not o["ok"]]
            if unsent:
                problems.append(f"scripted replies never sent: {', '.join(unsent)}")
        elif sc.mode == "print":
            cmd = ["claude", "-p", *([] if sc.stdin else ["hi"]), *model_args, "--no-session-persistence", *sc.args]
            stdin: dict = {"input": sc.stdin} if sc.stdin else {"stdin": subprocess.DEVNULL}
            try:
                res = subprocess.run(cmd, cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=timeout,
                                     **stdin)
                # exit 1 is the normal end: the stub answers HTTP 400
                log = f"exit {res.returncode}\n{res.stdout[-2000:]}{res.stderr[-2000:]}"
            except subprocess.TimeoutExpired:
                log = "timeout"
                problems.append(f"timed out after {timeout} s")
        else:
            log = f"interactive, exit {run_interactive(stub, cmd, env, timeout)}"
            sid = session_id_of(sink)
            moved = trash_session(sid) if sid else []
            log += f"\nmoved to Trash: {moved}"
            if not moved:
                warnings.append("no session transcript moved to the Trash: look in ~/.claude/projects for it")
    finally:
        with stub.lock:
            n, stub.sink = stub.count, None
        if memory is not None:
            try:
                to_trash(memory)
            except OSError as e:  # it holds only the seeded markers: say so, but keep the capture
                warnings.append(f"memory folder not moved to the Trash: {e}")
    if n == 0:
        problems.insert(0, "no request captured")
    else:
        try:
            problems += outcome_problems(sc, load_requests(sink), memory)
        except (OSError, ValueError) as e:
            problems.append(f"captured requests not readable: {e}")
    status = {"scenario": sc.name, "model": model, "requests": n, "tree": tree, "ok": not problems,
              "problems": problems, "warnings": warnings, "steps": outcomes}
    (sink / "status.json").write_text(json.dumps(status, indent=1) + "\n")
    (sink / "run.log").write_text(f"{' '.join(cmd)}\n{log}\n")
    for w in warnings:
        print(f"warning: {sc.name}: {w}", file=sys.stderr)
    return f"{sc.name}: {n} request(s)" + (f" — FAILED: {'; '.join(problems)}" if problems else "")


def outcome_problems(sc: Scenario, reqs: list[Request], memory: Path | None) -> list[str]:
    """Why a run didn't do what its scenario expects, though every step and scripted reply went through: a refused
    Agent call or a subagent marker Claude Code renamed starts no subagent, and a memory folder it ignored leaves the
    seeded index out (or lets another folder's index in)."""
    out = []
    if sc.steps:
        n = len(fresh_subagent_requests(reqs))
        if n != sc.subagents:
            hint = ("; no request is marked cc_is_subagent=true: has Claude Code changed the marker?"
                    if sc.subagents and not any(is_subagent(r) for r in reqs) else "")
            out.append(f"expected {sc.subagents} subagent(s), captured {n}{hint}")
    if sc.memory:
        first = main_request([r for r in reqs if not is_subagent(r)])
        if first is None:
            return out
        seeded = MEMORY_INDEX in json.dumps(first.body)
        if sc.memory == "on" and not seeded:
            out.append("the seeded MEMORY.md index is not in the first main request: was the memory folder ignored?")
        if sc.memory == "off" and (seeded or first.has("auto-memory")):
            out.append("auto-memory is off, yet the first main request has a MEMORY.md index")
        foreign = [p for p in first.parts("auto-memory") if memory is None or memory.name not in p.text]
        if sc.memory == "on" and foreign:
            out.append("the first main request has a MEMORY.md index from another folder than the seeded one")
    return out


def run_interactive(stub: _Stub, cmd: list[str], env: dict[str, str], timeout: int) -> int | None:
    """Interactive mode needs a terminal: `script` gives it a pseudo-terminal. stdin stays open (a closed stdin would
    end the session before the first request). The session never exits by itself: stop it 6 s after the last request.
    Returns the exit status of `script`."""
    proc = subprocess.Popen(["script", "-q", "/dev/null", *cmd], cwd=REPO_ROOT, env=env,
                            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    try:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and proc.poll() is None:
            with stub.lock:
                settled = stub.count > 0 and time.monotonic() - stub.last > 6
            if settled:
                break
            time.sleep(0.5)
    finally:  # also on Ctrl-C: start_new_session keeps the terminal's SIGINT from reaching claude
        stop(proc)
    return proc.returncode


def stop(proc: subprocess.Popen) -> None:
    """Ends `script` and the claude under it. `script` runs its child in a session of its own, so signal the children
    as well as the group `script` leads; escalate to SIGKILL after 5 s."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        subprocess.run(["pkill", f"-{sig.name.removeprefix('SIG')}", "-P", str(proc.pid)], capture_output=True)
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            continue


def drive_steps(cmd: list[str], env: dict[str, str], steps: tuple[tuple[str, str], ...], timeout: int,
                stderr_path: Path | None = None) -> tuple[str, list[dict]]:
    """Runs a stream-json `claude -p` session through its steps (see SWITCH_BETWEEN). Returns a log of what came back
    and one outcome per step, {"kind", "value", "ok", "detail"}. Each wait gets the whole timeout."""
    for kind, _ in steps:
        if kind not in STEP_KINDS:
            raise ValueError(f"step kind {kind!r}")
    with open(stderr_path, "w") if stderr_path else contextlib.nullcontext(subprocess.DEVNULL) as err:
        proc = subprocess.Popen(cmd, cwd=REPO_ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=err, text=True)
    assert proc.stdin is not None and proc.stdout is not None
    stdin, out = proc.stdin, proc.stdout
    lines: queue.Queue[str | None] = queue.Queue()

    def read() -> None:
        for line in out:
            lines.put(line)
        lines.put(None)  # stdout closed: the process has ended

    threading.Thread(target=read, daemon=True).start()
    held: list[dict] = []  # results and control responses that came while another kind was awaited
    ended = False

    def matches(event: dict, kind: str) -> bool:
        if kind == "tool_call":
            return event.get("type") == "assistant" and any(
                b.get("type") == "tool_use" for b in (event.get("message") or {}).get("content") or [])
        return event.get("type") == kind

    def wait(kind: str) -> dict | None:
        nonlocal ended
        for j, event in enumerate(held):
            if matches(event, kind):
                return held.pop(j)
        deadline = time.monotonic() + timeout
        while not ended and time.monotonic() < deadline:
            try:
                line = lines.get(timeout=1)
            except queue.Empty:
                continue
            if line is None:
                ended = True
                break
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            if matches(event, kind):
                return event
            if event.get("type") in ("result", "control_response"):
                held.append(event)
        return None

    def send(obj: dict) -> str:
        """"" once written, else why not."""
        try:
            stdin.write(json.dumps(obj) + "\n")
            stdin.flush()
            return ""
        except OSError as e:  # BrokenPipeError: claude has exited
            return f"stdin closed ({type(e).__name__})"

    def result_problem(event: dict | None) -> str:
        if event is None:
            return "no result" + (" (claude exited)" if ended else f" within {timeout} s")
        if event.get("is_error") or event.get("subtype") != "success":
            return f"error result: {event.get('subtype')}: {str(event.get('result', ''))[:200]}"
        return ""

    outcomes: list[dict] = []
    try:
        for i, (kind, value) in enumerate(steps):
            problem, done = "", ""
            if kind in ("say", "send"):
                problem = send({"type": "user", "message": {"role": "user", "content": value}})
                if kind == "say" and not problem:
                    problem, done = result_problem(wait("result")), "result"
                done = done or "sent"
            elif kind == "mode":
                request_id = f"mode_{i}"
                problem = send({"type": "control_request", "request_id": request_id,
                                "request": {"subtype": "set_permission_mode", "mode": value}})
                if not problem:
                    answer = (wait("control_response") or {}).get("response") or {}
                    done = f"success {json.dumps(answer.get('response'))}"
                    if answer.get("subtype") != "success":
                        problem = f"{answer.get('subtype', 'no answer')}: {answer.get('error') or 'no reason given'}"
                    elif answer.get("request_id") not in (None, request_id):
                        problem = f"answer to another request ({answer.get('request_id')})"
            elif kind == "tool_call":
                if wait("tool_call") is None:
                    problem = "no tool call"
                else:
                    done = "seen"
                    time.sleep(2)  # let the tool start before the next step
            else:  # result
                problem, done = result_problem(wait("result")), "result"
            outcomes.append({"kind": kind, "value": value, "ok": not problem, "detail": problem or done})
    finally:
        try:
            stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    log = [f"{o['kind']} {o['value']!r}: {'ok' if o['ok'] else 'FAILED'}, {o['detail']}" for o in outcomes]
    return f"stream-json steps, exit {proc.returncode}\n" + "\n".join(log), outcomes


def tree_state() -> str:
    """Branch, `git status --porcelain` and the last commits: what the git status block in `user-context` shows."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True).stdout
    return git("status", "--porcelain", "--branch") + git("log", "-5", "--format=%H")


def cmd_run(ns: argparse.Namespace) -> int:
    version = cc_version()
    tree = tree_state()
    tree_id = hashlib.sha1(tree.encode()).hexdigest()[:12]
    custom = ns.prompt_file is not None  # "" (an unset variable) is a missing file, not "no --prompt-file"
    if custom:
        # A prompt of your own runs only the scenarios that read a prompt file, into custom/<version>/: `summarize`
        # reads <version>/<scenario>/, so these never reach the evidence and never create a <version>/ for it.
        # Resolved here: claude runs with cwd=REPO_ROOT.
        prompt_file = Path(ns.prompt_file).resolve()
        if not prompt_file.is_file():
            print(f"no such prompt file: {ns.prompt_file!r}", file=sys.stderr)
            return 2
        root = CAPTURES / "custom" / version
    else:
        root = CAPTURES / version
        prompt_file = root / "system-prompt-file.md"
    available = [s for s in scenarios(prompt_file) if not custom or s.name.endswith("-system-prompt-file")]
    if custom and (others := [n for n in ns.scenario or [] if n not in {s.name for s in available}]):
        print(f"with --prompt-file, only *-system-prompt-file scenarios run, not: {', '.join(others)}",
              file=sys.stderr)
        return 2
    chosen = [s for s in available if not ns.scenario or s.name in ns.scenario]
    if not chosen:
        print("no matching scenario; see `capture.py scenarios`", file=sys.stderr)
        return 2
    root.mkdir(parents=True, exist_ok=True)
    if not custom:
        prompt_file.write_text(FILE_PROMPT + "\n")
    # All -p runs first. Then one discarded interactive session: in 2.1.357 the first interactive session after a
    # -p run left out feature-gated text (the Easel chart line and a code-review skill sentence) that every later
    # session had.
    chosen.sort(key=lambda s: s.mode != "print")
    warm_up = next((s for s in chosen if s.mode == "interactive"), None)
    stub = _Stub()
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    failed = []
    try:
        for sc in chosen:
            if sc is warm_up:
                run_one(stub, Scenario("warm-up", "interactive", (), "discarded"), ns.model, root / "_warm-up",
                        ns.timeout)
                to_trash(root / "_warm-up")
            try:
                line = run_one(stub, sc, ns.model, root / sc.name, ns.timeout, tree_id)
            except Exception as e:  # noqa: BLE001 - one broken scenario shouldn't cost the rest of the run
                traceback.print_exc()
                line = f"{sc.name}: FAILED: {type(e).__name__}: {e}"
            if not (load_status(root / sc.name) or {}).get("ok"):
                failed.append(sc.name)
            print(line, flush=True)
    finally:
        stub.shutdown()
        stub.server_close()
    (root / "meta.json").write_text(json.dumps({"version": version, "model": ns.model}, indent=1))
    status = 0
    if failed:
        print(f"{len(failed)} scenario(s) failed: {', '.join(failed)}; see run.log and status.json in their folders",
              file=sys.stderr)
        status = 1
    if tree_state() != tree:
        print("warning: the working tree changed during the run, so `user-context` (git status) may differ between "
              "scenarios. Re-run without editing files.", file=sys.stderr)
        status = 1
    return status


# --------------------------------------------------------------------------- redaction

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
HEX_RE = re.compile(r"\b[0-9a-f]{40,}\b")
TMP_RE = re.compile(r"/(?:private/)?(?:var/folders|tmp/claude-\d+)/[^\s'\"`)\]]*")
HOME_RE = re.compile(r"/Users/[A-Za-z0-9][^/\s'\"`)\]]*")
SLUG_RE = re.compile(r"-Users-[A-Za-z0-9._]+?(?=-|/|$)", re.M)
# Claude Code names a project folder after its path with every non-alphanumeric character turned into "-", so a
# username with a dot spans several "-" segments: replace the real home's slug whole before the generic SLUG_RE.
HOME_SLUG = re.sub(r"[^A-Za-z0-9]", "-", str(Path.home()))
HOME_SLUG_RE = re.compile(rf"{re.escape(HOME_SLUG)}(?![A-Za-z0-9])") if HOME_SLUG.startswith("-Users-") else None
USER = os.environ.get("USER") or Path.home().name
USER_RE = re.compile(rf"\b{re.escape(USER)}\b", re.I) if len(USER) >= 3 else None
GIT_USER_RE = re.compile(r"^Git user: .*$", re.M)
# find_leaks only: what redact() leaves as a placeholder must not appear any other way. 64-hex is a device id; 40-hex
# (git SHAs, as in the pinned catalog permalinks) is redacted in evidence but fine in docs.
DEVICE_RE = re.compile(r"\b[0-9a-f]{64}\b")
GIT_USER_LEAK_RE = re.compile(r"^Git user: (?!<GIT_USER>).+$", re.M)
PLAN_FILE_RE = re.compile(r"(\.claude/plans/)[\w.<>-]+\.md")  # random per session: noise, not data
# Addresses Claude Code itself writes into prompts and that are not personal.
SAFE_EMAILS = {"noreply@anthropic.com"}


def redact(text: str) -> str:
    text = EMAIL_RE.sub(lambda m: m.group(0) if m.group(0) in SAFE_EMAILS else "<EMAIL>", text)
    text = UUID_RE.sub("<UUID>", text)
    text = HEX_RE.sub("<HEX>", text)
    text = TMP_RE.sub("<TMPDIR>", text)
    text = HOME_RE.sub("~", text)
    text = HOME_SLUG_RE.sub("-Users-<USER>", text) if HOME_SLUG_RE else text
    text = SLUG_RE.sub("-Users-<USER>", text)
    text = GIT_USER_RE.sub("Git user: <GIT_USER>", text)
    text = PLAN_FILE_RE.sub(r"\1<PLAN_FILE>.md", text)
    return USER_RE.sub("<USER>", text) if USER_RE else text


def find_leaks(text: str) -> list[str]:
    """Personal data that redact() would have replaced. Blind to prose: CLAUDE.md bodies need _condense, not this."""
    leaks = [m for m in EMAIL_RE.findall(text) if m not in SAFE_EMAILS]
    leaks += UUID_RE.findall(text) + DEVICE_RE.findall(text) + HOME_RE.findall(text) + TMP_RE.findall(text)
    leaks += SLUG_RE.findall(text) + GIT_USER_LEAK_RE.findall(text)
    leaks += USER_RE.findall(text) if USER_RE else []
    return leaks


# --------------------------------------------------------------------------- request analysis

PART_MARKERS = [
    ("environment", r"^# Environment\nYou have been invoked"),
    ("model", r"^You are powered by the model"),
    ("tools-added", r"^The following tools just became available"),
    ("deferred-tools", r"^The following deferred tools are now available"),
    ("agent-types", r"^Available agent types for the Agent tool"),
    ("agent-parallel-note", r"^When you launch multiple agents"),
    ("mcp-instructions", r"^# MCP Server Instructions"),
    ("skills", r"^The following skills are available for use with the Skill tool"),
    ("mcp-skills", r"^The skills below are served by MCP servers"),
    ("permission-mode", r"^While [\w ]+ mode is active"),
    ("plan-mode", r"^Plan mode is active"),
    ("date", r"^Today's date is"),
    ("claude-md", r"^Codebase and user instructions are shown below"),
    ("auto-memory", r"^Auto-memory is shown below"),
    ("user-context", r"^As you answer the user's questions"),
    ("attribution", r"^Attribution for git commits"),
    ("toolsearch-unavailable", r"^ToolSearch is no longer available"),
]
_MARKER_RE = re.compile("|".join(f"(?P<{k.replace('-', '_')}>{p})" for k, p in PART_MARKERS), re.M)


@dataclass
class Part:
    key: str
    text: str


PART_KEYS = frozenset(k for k, _ in PART_MARKERS) | {"other"}


def split_parts(text: str) -> list[Part]:
    """Split a system turn or reminder into named parts by their opening lines. Nothing after the CLAUDE.md header
    starts a new part: a CLAUDE.md line such as "While plan mode is active, …" would otherwise end the claude-md part
    and print the rest of the body verbatim. (Each reminder is its own text block, so nothing else follows it.)"""
    hits = [(m.start(), (m.lastgroup or "other").replace("_", "-")) for m in _MARKER_RE.finditer(text)]
    cut = next((i for i, (_, key) in enumerate(hits) if key == "claude-md"), None)
    hits = hits if cut is None else hits[: cut + 1]
    parts, starts = [], [h[0] for h in hits]
    if not hits or text[: starts[0]].strip():
        head = text[: starts[0]] if hits else text
        if head.strip():
            parts.append(Part("other", head.strip("\n")))
    for i, (start, key) in enumerate(hits):
        end = starts[i + 1] if i + 1 < len(starts) else len(text)
        parts.append(Part(key, text[start:end].strip("\n")))
    return parts


def strip_reminder(text: str) -> str:
    return re.sub(r"^\s*<system-reminder>\n?|\n?</system-reminder>\s*$", "", text)


@dataclass
class Request:
    body: dict
    headers: dict
    system: list[dict] = field(init=False)
    tools: list[dict] = field(init=False)
    turn_parts: list[Part] = field(init=False)
    reminder_parts: list[Part] = field(init=False)
    added_tools: list[str] = field(init=False)
    user_text: str = field(init=False)

    def __post_init__(self) -> None:
        raw = self.body.get("system") or []
        self.system = [{"type": "text", "text": raw}] if isinstance(raw, str) else list(raw)
        self.tools = self.body.get("tools") or []
        self.turn_parts, self.reminder_parts, self.added_tools, user = [], [], [], []
        for msg in self.body.get("messages", []):
            content = msg.get("content")
            blocks: list[dict] = [{"type": "text", "text": content}] if isinstance(content, str) else content or []
            for b in blocks:
                if b.get("type") == "tool_addition":
                    self.added_tools.append(b.get("tool", {}).get("definition", {}).get("name", "?"))
                elif b.get("type") == "text":
                    t = b.get("text", "")
                    if msg.get("role") == "system":
                        self.turn_parts += split_parts(t)
                    elif "<system-reminder>" in t:
                        self.reminder_parts += split_parts(strip_reminder(t))
                    else:
                        user.append(t)
        self.user_text = "\n".join(user)

    @property
    def main_prompt(self) -> str:
        return self.system[-1].get("text", "") if self.system else ""

    @property
    def identity(self) -> str:
        texts = [b.get("text", "") for b in self.system]
        return next((t for t in texts[:-1] if t.startswith("You are")), "")

    def parts(self, key: str) -> list[Part]:
        if key not in PART_KEYS:
            raise KeyError(f"unknown part {key!r}")
        return [p for p in self.turn_parts + self.reminder_parts if p.key == key]

    def has(self, key: str) -> bool:
        return bool(self.parts(key))

    @property
    def has_git_status(self) -> bool:
        return any("gitStatus" in p.text or "This is the git status" in p.text for p in self.parts("user-context"))


def load_requests(sink: Path) -> list[Request]:
    reqs = []
    for f in sorted(sink.glob("*_v1_messages.json")):
        hf = f.with_name(f.name.replace(".json", ".headers.json"))
        reqs.append(Request(json.loads(f.read_text()), json.loads(hf.read_text()) if hf.exists() else {}))
    return reqs


def is_subagent(r: Request) -> bool:
    return subagent_body(r.body)


def main_request(reqs: list[Request]) -> Request | None:
    """The first request that carries the user's 'hi' (interactive sessions send a quota probe before it; later ones
    are retries and a fallback). Stream-json step scenarios send other text: their first main request."""
    return next((r for r in reqs if r.user_text.strip() == "hi"), next(iter(main_requests(reqs)), None))


# --------------------------------------------------------------------------- markdown helpers

def chars(n: int) -> str:
    return f"{n:,}"


def tok(n: int) -> str:
    return f"~{round(n / 4 / 100) / 10:g}k" if n >= 400 else f"~{round(n / 4)}"


def fence(text: str) -> str:
    ticks = "````" if "```" in text else "```"
    return f"{ticks}text\n{text}\n{ticks}"


def part_summary(parts: list[Part]) -> str:
    return ", ".join(f"{p.key} ({chars(len(p.text))})" for p in parts) or "—"


def tool_chars(r: Request) -> tuple[int, int]:
    return (sum(len(t.get("description", "")) for t in r.tools),
            sum(len(json.dumps(t.get("input_schema", {}))) for t in r.tools))


# --------------------------------------------------------------------------- summarize

def render_matrix(version: str, model: str, runs: dict[str, list[Request]], scs: dict[str, Scenario],
                  statuses: dict[str, dict] | None = None) -> str:
    statuses = statuses or {}
    out = [f"# Request matrix — Claude Code {version}", "",
           f"Model `{model}` unless the flags name another. Prompt `hi` (stream-json step scenarios: the first main "
           "request of the scripted session). One row per scenario; sizes are characters, tokens ≈ chars/4.",
           "Generated by `pico-dev/scripts/capture.py summarize`, redacted. Markers: "
           f"`{CUSTOM}` = text passed to `--system-prompt`, `{APPEND}` = `--append-system-prompt`, "
           f"`{FILE_PROMPT}` = `--system-prompt-file`, `--settings MEMORY` / `MEMORY-OFF` = auto-memory on / off "
           "in a seeded folder ([memory.md](memory.md)), `--agents JSON` = the probe agent's definition "
           "([agents.md](agents.md)).", "",
           "| Scenario | Flags | `system[]` blocks (chars) | Main prompt | Tools up front (n · desc+schema) "
           "| Added / deferred | CLAUDE.md | Git status | Requests |",
           "|---|---|---|---|---|---|---|---|---|"]
    for name, reqs in runs.items():
        r = main_request(reqs)
        if r is None:
            continue
        sc = scs[name]
        memory = {"on": ("--settings", "MEMORY"), "off": ("--settings", "MEMORY-OFF")}.get(sc.memory, ())
        args = (("--model", sc.model) if sc.model else ()) + sc.args + memory
        flags = " ".join("JSON" if a.startswith("{") else a or '""' for a in args)
        flags = flags.replace(CUSTOM, "X").replace(APPEND, "Y")
        flags = redact(flags).replace(str(CAPTURES), "…")
        flags = re.sub(r"\S*system-prompt-file\.md", "FILE", flags) or "—"
        main = r.main_prompt
        kind = ("custom" if any(m in main for m in (CUSTOM, FILE_PROMPT, AGENT_PROMPT)) else "default") + (
            " + append" if APPEND in main else "")
        d, s = tool_chars(r)
        n_def = len(deferred_names(r))
        out.append(f"| `{name}` | `{flags}` | {' · '.join(chars(len(b.get('text', ''))) for b in r.system)} "
                   f"| {kind} ({chars(len(main))}) | {len(r.tools)} · {chars(d + s)} "
                   f"| {len(r.added_tools)} / {n_def} | {'yes' if r.has('claude-md') else 'no'} "
                   f"| {'yes' if r.has_git_status else 'no'} | {len(reqs)} |")
    missing = [n for n in scs if main_request(runs.get(n, [])) is None]
    failed = [(n, st) for n, st in statuses.items() if n in scs and not st.get("ok", True)]
    if missing or failed:
        out += ["", "## Not captured or failed", ""]
        out += [f"- `{n}`: not captured" for n in missing]
        out += [f"- `{n}`: failed: {redact('; '.join(st.get('problems') or ['see status.json']))}" for n, st in failed]
    out += ["", "## Context parts per scenario", "",
            "Parts of the mid-conversation `role: \"system\"` turn and of the `<system-reminder>` blocks in the "
            "first user message, with their sizes.", ""]
    for name, reqs in runs.items():
        r = main_request(reqs)
        if r is None:
            continue
        out += [f"### `{name}` — {scs[name].note}", "",
                f"- Identity block: {redact(r.identity) or '—'}",
                f"- Tools up front: {', '.join(t.get('name', '?') for t in r.tools) or '—'}",
                f"- Tools added in the system turn: {', '.join(r.added_tools) or '—'}",
                f"- System turn: {part_summary(r.turn_parts)}",
                f"- Reminders: {part_summary(r.reminder_parts)}",
                f"- Params: {request_params(r)}",
                f"- `anthropic-beta`: {r.headers.get('anthropic-beta', '—')}", ""]
    default = runs.get("print-default")
    if default:
        out += ["## Retries and fallback (`print-default`)", "",
                "The stub answers every request with HTTP 400. What Claude Code sent next:", "",
                "| # | Tools up front | System turn | Reminder parts | Main prompt chars |", "|---|---|---|---|---|"]
        for i, r in enumerate(default):
            out.append(f"| {i} | {len(r.tools)} | {'yes' if r.turn_parts else 'no'} "
                       f"| {', '.join(p.key for p in r.reminder_parts) or '—'} | {chars(len(r.main_prompt))} |")
        out.append("")
    return "\n".join(out)


def request_params(r: Request) -> str:
    keep = ("max_tokens", "thinking", "output_config", "context_management", "stream", "temperature")
    return "; ".join(f"`{k}`={json.dumps(r.body[k])}" for k in keep if k in r.body) or "—"


def render_system(version: str, mode: str, runs: dict[str, list[Request]]) -> str:
    out = [f"# System prompt — {mode} mode, Claude Code {version}", "",
           f"Verbatim `system[]` blocks of the first request of `{mode}-default` (redacted). "
           "Block order matters: Anthropic caches the prefix tools → system → messages.", ""]
    r = main_request(runs.get(f"{mode}-default", []))
    if r is None:
        return "\n".join(out + ["_No capture._", ""])
    for i, b in enumerate(r.system):
        text = b.get("text", "")
        out += [f"## `system[{i}]` — {chars(len(text))} chars ({tok(len(text))} tokens), "
                f"cache_control `{json.dumps(b.get('cache_control'))}`", "", fence(redact(text)), ""]
    out += render_diffs(mode, r, runs)
    custom = main_request(runs.get(f"{mode}-system-prompt", []))
    if custom:
        out += ["## With `--system-prompt`", "",
                "Only the last block changes; the billing header and identity block stay:", ""]
        out += [f"- `system[{i}]`: {redact(b.get('text', ''))[:90]!r}" for i, b in enumerate(custom.system)]
        out.append("")
    return "\n".join(out)


def _diff(a: str, b: str, label_a: str, label_b: str) -> str:
    lines = difflib.unified_diff(a.splitlines(), b.splitlines(), label_a, label_b, n=1, lineterm="")
    return "\n".join(lines)


def render_diffs(mode: str, base: Request, runs: dict[str, list[Request]]) -> list[str]:
    """What each flag changes in the default main prompt and identity block (custom prompts skipped)."""
    out = ["## What flags change in these blocks", "",
           f"Unified diffs against `{mode}-default` (identity block and main prompt). Scenarios that replace the "
           "prompt are left out; see the matrix for them.", ""]
    other = "print" if mode == "interactive" else None
    names = [n for n in runs if n.startswith(f"{mode}-") and n != f"{mode}-default"
             and not any(x in n for x in ("-model-", "-mode-", "-switch-", "-memory", "-agent", "-nested"))]
    if other and f"{other}-default" in runs:
        names.insert(0, f"{other}-default")
    for name in names:
        r = main_request(runs[name])
        if r is None or CUSTOM in r.main_prompt or FILE_PROMPT in r.main_prompt:
            continue
        d = "\n".join(x for x in (_diff(base.identity, r.identity, "identity", name),
                                   _diff(base.main_prompt, r.main_prompt, "main prompt", name)) if x)
        out += [f"### `{name}`", "", fence(redact(d)) if d else "_No change._", ""]
    return out


def render_part(p: Part) -> str:
    """Redacted text of one context part, condensed where it holds the user's or third-party text: skill and MCP
    lists to names and sizes, CLAUDE.md bodies to their sizes, the userEmail block to a placeholder."""
    return redact(_condense(p))


def _condense(p: Part) -> str:
    if p.key == "skills" or p.key == "mcp-skills":
        entries = [(m.group(1), len(ln)) for ln in p.text.splitlines() if (m := NAME_LINE_RE.match(ln))]
        listing = "\n".join(f"- {name}: {chars(n)} chars" for name, n in entries)
        return f"{p.text.splitlines()[0]}\n\n{listing}\n\n(descriptions omitted; {len(entries)} skills)"
    if p.key == "mcp-instructions":
        heads = re.split(r"^## ", p.text, flags=re.M)
        listing = "\n".join(f"## {h.splitlines()[0]} — {chars(len(h))} chars" for h in heads[1:])
        return f"{heads[0].strip()}\n\n{listing}\n\n(server instructions omitted)"
    if p.key == "claude-md":
        chunks = re.split(r"^(Contents of .*?:)\n", p.text, flags=re.M)
        body = [chunks[0].strip()]
        for head, content in zip(chunks[1::2], chunks[2::2]):
            body.append(f"{head}\n\n<CLAUDE_MD: {chars(len(content.strip()))} chars>")
        return "\n\n".join(body)
    if p.key == "user-context":
        return re.sub(r"(# userEmail\n).*?(?=\n# |\Z)", r"\1<USER_EMAIL_CONTEXT>", p.text, flags=re.S)
    if p.key == "auto-memory":
        return _condense_memory(p.text)
    return p.text


def _condense_memory(text: str) -> str:
    """The user's memory index, hidden by default: the opening line, the reminder's known lines, blank lines and the
    line capture.py seeds stay; any other line becomes its size, keeping a leading "> " (2.1.357 quotes each line)."""
    lines = text.splitlines()
    out = lines[:1]
    for ln in lines[1:]:
        quoted = ln.startswith("> ")
        if not ln.strip() or MEMORY_BOILERPLATE_RE.fullmatch(ln) or ln.removeprefix("> ") == MEMORY_LINE:
            out.append(ln)
        else:
            out.append(f"{'> ' if quoted else ''}<MEMORY_LINE: {chars(len(ln) - 2 * quoted)} chars>")
    return "\n".join(out)


def unrecognised_memory(runs: dict[str, list[Request]]) -> list[str]:
    """Context parts that no marker names but that mention auto-memory: a reworded reminder opening would file the
    user's memory index there, where _condense doesn't reach it and render_context prints it whole."""
    return sorted({f"{name}: an unrecognised context part mentions auto-memory" for name, reqs in runs.items()
                   for r in reqs for p in r.turn_parts + r.reminder_parts
                   if p.key == "other" and MEMORY_MENTION_RE.search(p.text)})


def render_context(version: str, mode: str, runs: dict[str, list[Request]]) -> str:
    r = main_request(runs.get(f"{mode}-default", []))
    out = [f"# Context outside the system prompt — {mode} mode, Claude Code {version}", "",
           f"From the first request of `{mode}-default`, redacted. Skill and MCP descriptions are reduced to "
           "names and sizes; CLAUDE.md bodies to their sizes.", ""]
    if r is None:
        return "\n".join(out + ["_No capture._", ""])
    for title, parts in (("Mid-conversation system turn (`role: \"system\"`)", r.turn_parts),
                         ("`<system-reminder>` blocks in the first user message", r.reminder_parts)):
        out += [f"## {title}", ""]
        if not parts:
            out += ["_None in this request._", ""]
        for p in parts:
            out += [f"### `{p.key}` — {chars(len(p.text))} chars ({tok(len(p.text))} tokens)", "",
                    fence(render_part(p)), ""]
    if r.added_tools:
        out += ["## Tools added in the system turn (`tool_addition` blocks)", "",
                ", ".join(f"`{n}`" for n in r.added_tools), ""]
    return "\n".join(out)


def render_tools(version: str, mode: str, runs: dict[str, list[Request]]) -> str:
    r = main_request(runs.get(f"{mode}-default", []))
    out = [f"# Tool definitions — {mode} mode, Claude Code {version}", "",
           f"The `tools` array of the first request of `{mode}-default`. Built-in descriptions are verbatim "
           "(redacted); MCP tools are reduced to sizes. Tools Claude Code defers are not in this array: "
           "their names arrive in the context (see `context-*.md`) and their schemas load through ToolSearch.", ""]
    if r is None:
        return "\n".join(out + ["_No capture._", ""])
    out += ["| Tool | Description chars | Schema chars | Parameters |", "|---|---|---|---|"]
    for t in r.tools:
        props = ", ".join(f"`{p}`" for p in (t.get("input_schema", {}).get("properties") or {}))
        out.append(f"| `{t.get('name')}` | {chars(len(t.get('description', '')))} "
                   f"| {chars(len(json.dumps(t.get('input_schema', {}))))} | {props or '—'} |")
    d, s = tool_chars(r)
    out += ["", f"Total: {len(r.tools)} tools, {chars(d)} description + {chars(s)} schema chars "
                f"({tok(d + s)} tokens).", ""]
    for t in r.tools:
        name = t.get("name", "?")
        if name.startswith("mcp__"):
            continue
        out += [f"## `{name}`", "", fence(redact(t.get("description", ""))), ""]
    return "\n".join(out + render_coverage(mode, runs))


def render_coverage(mode: str, runs: dict[str, list[Request]]) -> list[str]:
    """How much of each built-in tool description the catalog holds, line by line."""
    reqs = runs.get(f"{mode}-default", [])
    corpus = "\n".join(load_catalog().values())
    if not reqs or not corpus:
        return []
    tools: dict[str, dict] = {}  # each tool as the main request sends it, else as the first request that has it
    for r in [main_request(reqs), *reqs]:
        for t in r.tools if r else []:
            tools.setdefault(str(t.get("name", "")), t)
    # The catalog writes tool names (and other values) as ${…} template variables: compare with both sides masked too.
    masked_corpus = TEMPLATE_VAR_RE.sub("§", corpus)
    names = sorted(tools, key=len, reverse=True)
    name_re = re.compile(r"\b(?:" + "|".join(map(re.escape, filter(None, names))) + r")\b") if names else None

    def found(line: str) -> bool:
        return line in corpus or bool(name_re and name_re.sub("§", line) in masked_corpus)

    out = ["## Catalog coverage of the descriptions", "",
           f"Every tool any request of `{mode}-default` declares up front ({len(tools)}: the fallback request also "
           "sends the deferred ones), as the main request has it where it does. For each built-in, the lines of "
           f"{COVERAGE_MIN}+ characters in its description, and how many "
           "of them appear whole (whitespace-normalised) in some page of the catalog (`system-prompts/`), either "
           "as they are or with tool names standing in for the catalog's `${…}` template variables.", "",
           "| Tool | Lines in catalog |", "|---|---|"]
    for name, t in sorted(tools.items()):
        if name.startswith("mcp__"):
            continue
        lines = [ln for ln in map(_norm, str(t.get("description", "")).splitlines()) if len(ln) >= COVERAGE_MIN]
        out.append(f"| `{name}` | {sum(map(found, lines))}/{len(lines)} |")
    return out + [""]


# --------------------------------------------------------------------------- print vs interactive

# "- name: description" lines of the skill and agent lists. A name has no spaces but may hold colons (plugin:skill) and
# end in an alias, "ship-local (ship)"; a description line that starts with "- " has spaces before its first colon.
NAME_LINE_RE = re.compile(r"^- ([^\s:][^\s]*?(?: \([^)\s]+\))?):(?: |$)")


def listed_names(part_text: str) -> list[str]:
    """Names from '- name: description' lines (skills and agent lists)."""
    return [m.group(1) for ln in part_text.splitlines() if (m := NAME_LINE_RE.match(ln))]


def deferred_names(r: Request) -> list[str]:
    parts = r.parts("deferred-tools")
    if not parts:
        return []
    names = []
    for ln in parts[0].text.splitlines()[1:]:
        if ln.startswith("The following MCP"):  # "servers still connecting" note: server names, not tools
            break
        if ln.strip():
            names.append(ln.split(":", 1)[0].strip())
    return names


def available(r: Request, tool: str) -> str:
    if any(t.get("name") == tool for t in r.tools):
        return "up front"
    if tool in deferred_names(r):
        return "deferred"
    if tool in r.added_tools:
        return "added"
    return "absent"


def _only(a: list[str], b: list[str]) -> tuple[str, str]:
    fmt = lambda xs: ", ".join(f"`{x}`" for x in xs) or "—"  # noqa: E731
    return fmt(sorted(set(a) - set(b))), fmt(sorted(set(b) - set(a)))


def mentions(r: Request, phrase: str) -> list[str]:
    where = [f"system[{i}]" for i, b in enumerate(r.system) if phrase in b.get("text", "")]
    where += [f"tool `{t.get('name')}`" for t in r.tools if phrase in t.get("description", "")]
    where += [f"{p.key} part" for p in r.turn_parts + r.reminder_parts if phrase in p.text]
    return where


def render_modes(version: str, runs: dict[str, list[Request]]) -> str:
    out = [f"# Print (`-p`) vs interactive — Claude Code {version}", "",
           "Generated from the first request of `print-default` and `interactive-default` (plus the plan-mode and "
           "stream-json scenarios), redacted. Compared: the items below, the `user-agent` and `anthropic-beta` "
           "headers and `thinking`; other headers and body parameters are not.", ""]
    P = main_request(runs.get("print-default", []))
    I = main_request(runs.get("interactive-default", []))
    if P is None or I is None:
        return "\n".join(out + ["_Needs both `print-default` and `interactive-default` captures._", ""])
    pb, ib = set(P.headers.get("anthropic-beta", "").split(",")), set(I.headers.get("anthropic-beta", "").split(","))
    rows = [
        ("Billing header", P.system[0].get("text", "") if P.system else "", I.system[0].get("text", "") if I.system else ""),
        ("Identity line (`system[1]`)", P.identity, I.identity),
        ("Main prompt (`system[2]`) chars", chars(len(P.main_prompt)), chars(len(I.main_prompt))),
        ("Tools up front, only in this mode", *_only([t["name"] for t in P.tools], [t["name"] for t in I.tools])),
        ("Deferred tools, only in this mode", *_only(deferred_names(P), deferred_names(I))),
        ("Skills listed, only in this mode", *_only(listed_names("\n".join(p.text for p in P.parts("skills"))),
                                                    listed_names("\n".join(p.text for p in I.parts("skills"))))),
        ("Agent types, only in this mode", *_only(listed_names("\n".join(p.text for p in P.parts("agent-types"))),
                                                  listed_names("\n".join(p.text for p in I.parts("agent-types"))))),
        ("`thinking`", json.dumps(P.body.get("thinking")), json.dumps(I.body.get("thinking"))),
        ("`user-agent`", P.headers.get("user-agent", "—"), I.headers.get("user-agent", "—")),
        ("`anthropic-beta`, only in this mode", *_only(sorted(pb), sorted(ib))),
    ]
    out += ["## At a glance", "", "| Item | `-p` | interactive |", "|---|---|---|"]
    out += [f"| {k} | {redact(a)} | {redact(b)} |" for k, a, b in rows]
    out += ["", "## Who can the model ask?", "",
            "| Tool | `-p` | interactive |", "|---|---|---|"]
    for tool in ("AskUserQuestion", "EnterPlanMode", "ExitPlanMode", "EndConversation"):
        out.append(f"| `{tool}` | {available(P, tool)} | {available(I, tool)} |")
    out += ["", "Where the request text names `AskUserQuestion` (besides the tool's own definition):", "",
            f"- `-p`: {', '.join(mentions(P, 'AskUserQuestion')) or 'nowhere'}",
            f"- interactive: {', '.join(mentions(I, 'AskUserQuestion')) or 'nowhere'}", ""]
    out += ["## Main prompt diff (`system[2]`)", "",
            fence(_diff(redact(P.main_prompt), redact(I.main_prompt), "print", "interactive") or "(identical)"), ""]
    out += ["## Tool descriptions that differ", ""]
    common = [t["name"] for t in P.tools if any(x["name"] == t["name"] for x in I.tools)]
    any_diff = False
    for name in common:
        a = next(t for t in P.tools if t["name"] == name)
        b = next(t for t in I.tools if t["name"] == name)
        if a == b:
            continue
        any_diff = True
        pa = (a.get("input_schema") or {}).get("properties") or {}
        pb_ = (b.get("input_schema") or {}).get("properties") or {}
        only_p, only_i = _only(list(pa), list(pb_))
        changed = [k for k in sorted(set(pa) & set(pb_)) if pa[k] != pb_[k]]
        out += [f"### `{name}`", "",
                f"- Parameters only in `-p`: {only_p}; only interactive: {only_i}; "
                f"changed: {', '.join(f'`{k}`' for k in changed) or '—'}", "",
                fence(_diff(redact(a.get("description", "")), redact(b.get("description", "")), "print",
                            "interactive") or "(description identical)"), ""]
        for k in changed:
            out += [f"`{k}` parameter description:", "",
                    fence(_diff(redact(pa[k].get("description", "")), redact(pb_[k].get("description", "")),
                                       "print", "interactive")), ""]
    if not any_diff:
        out += ["_None._", ""]
    out += ["## Context parts", "", "| Part | Status |", "|---|---|"]
    for key in [k for k, _ in PART_MARKERS]:
        a = "\n".join(p.text for p in P.parts(key))
        b = "\n".join(p.text for p in I.parts(key))
        if not a and not b:
            continue
        status = "identical" if a == b else ("only `-p`" if not b else "only interactive" if not a else
                                             f"differs ({chars(len(a))} vs {chars(len(b))} chars)")
        out.append(f"| `{key}` | {status} |")
    out.append("")
    checks = [(n, main_request(runs.get(n, []))) for n in ("print-stream-json", "print-permission-prompts-none")]
    if any(r is not None for _, r in checks):
        out += ["## Other `-p` variants compared with plain `-p`", "",
                "| Scenario | Identity, main prompt, deferred list, context parts | Tool definitions "
                "| `thinking` and `anthropic-beta` |", "|---|---|---|---|"]
        details = []
        for name, r in checks:
            if r is None:
                continue
            same = (r.identity == P.identity and r.main_prompt == P.main_prompt
                    and deferred_names(r) == deferred_names(P)
                    and [x.key for x in r.turn_parts + r.reminder_parts] == [x.key for x in P.turn_parts + P.reminder_parts])
            base = {t["name"]: t for t in P.tools}
            changed = [t["name"] for t in r.tools if base.get(t["name"]) != t]
            changed += [n for n in base if n not in {t["name"] for t in r.tools}]
            rb = set(r.headers.get("anthropic-beta", "").split(","))
            params = [f"`thinking` {json.dumps(r.body.get('thinking'))}"] if r.body.get("thinking") != P.body.get(
                "thinking") else []
            gone, new = _only(sorted(pb), sorted(rb))
            params += [f"beta only here: {new}"] if new != "—" else []
            params += [f"beta only in plain `-p`: {gone}"] if gone != "—" else []
            out.append(f"| `{name}` | {'same as plain `-p`' if same else '**differs** (see matrix)'} "
                       f"| {', '.join(f'`{n}` differs' for n in changed) or 'same'} | {'; '.join(params) or 'same'} |")
            for n in changed:
                x, y = base.get(n), next((t for t in r.tools if t["name"] == n), None)
                if x is None or y is None:
                    continue
                d = _diff(redact(x.get("description", "")), redact(y.get("description", "")), "print-default", name)
                d2 = _diff(redact(json.dumps(x.get("input_schema", {}), indent=1)),
                           redact(json.dumps(y.get("input_schema", {}), indent=1)), "print-default schema",
                           f"{name} schema")
                details += [f"`{n}` in `{name}`:", "", fence("\n".join(z for z in (d, d2) if z)), ""]
        out += [""] + details
    PP = main_request(runs.get("print-plan-mode", []))
    IP = main_request(runs.get("interactive-plan-mode", []))
    if PP is not None or IP is not None:
        out += ["## Plan mode (`--permission-mode plan`)", ""]
        for label, r in (("`-p`", PP), ("interactive", IP)):
            if r is None:
                continue
            text = "\n".join(p.text for p in r.parts("plan-mode"))
            out += [f"- {label}: plan-mode note {chars(len(redact(text)))} chars; mentions AskUserQuestion: "
                    f"{'yes' if 'AskUserQuestion' in text else 'no'} (tool {available(r, 'AskUserQuestion')}); "
                    f"mentions ExitPlanMode: {'yes' if 'ExitPlanMode' in text else 'no'} "
                    f"(tool {available(r, 'ExitPlanMode')})"]
        out.append("")
        if PP is not None and IP is not None:
            a = "\n".join(p.text for p in PP.parts("plan-mode"))
            b = "\n".join(p.text for p in IP.parts("plan-mode"))
            out += ["Plan-mode note, `-p` → interactive:", "", fence(_diff(redact(a), redact(b), "print", "interactive")
                                                                  or "(identical)"), ""]
        for label, r in (("`-p`", PP), ("interactive", IP)):
            if r is not None and r.parts("plan-mode"):
                out += [f"Full plan-mode note ({label}):", "", fence(redact(r.parts("plan-mode")[0].text)), ""]
    return "\n".join(out)


# --------------------------------------------------------------------------- per model

def paragraphs(text: str) -> list[str]:
    """Blank-line separated blocks of a prompt (a heading stays with the text under it)."""
    return [p for p in re.split(r"\n{2,}", text.strip("\n")) if p.strip()]


def _norm(text: str) -> str:
    return " ".join(text.split())


COVERAGE_MIN = 20  # shorter lines ("Usage:", "## Examples") match by chance
TEMPLATE_VAR_RE = re.compile(r"\$\{[^{}]*\}")


def load_catalog() -> dict[str, str]:
    """Upstream prompt pages, whitespace-normalised, keyed by file name."""
    if not CATALOG.is_dir():
        return {}
    return {f.name: _norm(f.read_text(errors="replace")) for f in sorted(CATALOG.glob("*.md"))}


def catalog_source(paragraph: str, corpus: dict[str, str]) -> str:
    """The catalog page that holds this paragraph whole, or else the most of its sentences (40+ chars)."""
    whole = _norm(paragraph)
    for name, text in corpus.items():
        if whole in text:
            return f"`{name}`"
    sentences = [x for x in re.split(r"(?<=[.!?:])\s+", whole) if len(x) >= 40]
    hits = {name: sum(x in text for x in sentences) for name, text in corpus.items()}
    best = max(hits, key=lambda n: hits[n], default="")
    if best and hits[best]:
        return f"`{best}` ({hits[best]} of {len(sentences)} sentences)"
    return "not in catalog"


def model_runs(runs: dict[str, list[Request]], mode: str) -> list[tuple[str, Request]]:
    """Baseline (`<mode>-default`) first, then each `<mode>-model-*` capture, labelled by the model sent."""
    names = [f"{mode}-default"] + [f"{mode}-model-{m.removeprefix('claude-')}" for m in MODELS]
    out = []
    for name in names:
        r = main_request(runs.get(name, []))
        if r is not None:
            out.append((str(r.body.get("model", "?")), r))
    return out


def _part_text(r: Request, key: str) -> str:
    return "\n".join(p.text for p in r.parts(key))


def _rendered(r: Request, key: str) -> str:
    return "\n".join(render_part(p) for p in r.parts(key))


def _delta(base: Request, r: Request) -> tuple[list[str], list[str]]:
    a, b = paragraphs(base.main_prompt), paragraphs(r.main_prompt)
    return [p for p in b if p not in a], [p for p in a if p not in b]


def render_models(version: str, runs: dict[str, list[Request]]) -> str:
    out = [f"# Prompt by model — Claude Code {version}", "",
           "Generated from the first request of `<mode>-default` (the baseline model) and of each "
           "`<mode>-model-*` scenario, redacted. Same machine, settings and flags: only `--model` changes. The stub "
           "sees what Claude Code sends, not anything the API adds on its side.", ""]
    by_mode = {mode: rows for mode in ("print", "interactive") if len(rows := model_runs(runs, mode)) >= 2}
    if not by_mode:
        return "\n".join(out + ["_Needs `<mode>-default` plus at least one `<mode>-model-*` capture._", ""])
    corpus = load_catalog()
    ids: dict[str, int] = {}
    variable: dict[str, list[str]] = {}
    for mode, rows in by_mode.items():
        sets = [set(paragraphs(r.main_prompt)) for _, r in rows]
        shared = sets[0].intersection(*sets[1:])
        variable[mode] = []
        for _, r in rows:
            for para in paragraphs(r.main_prompt):
                if para not in shared and para not in variable[mode]:
                    variable[mode].append(para)
                    ids.setdefault(para, len(ids) + 1)
    sources = {para: catalog_source(para, corpus) for para in ids}
    for mode, rows in by_mode.items():
        base_id, base = rows[0]
        bb = set(base.headers.get("anthropic-beta", "").split(","))
        out += [f"## {'`-p`' if mode == 'print' else 'Interactive'} mode — baseline `{base_id}`", "",
                "### Request", "",
                "| Model | Identity line | Main prompt chars | Effort | `thinking` | `max_tokens` "
                "| `anthropic-beta` vs baseline | Tool definitions | Context parts that differ from baseline |",
                "|---|---|---|---|---|---|---|---|---|"]
        for mid, r in rows:
            rb = set(r.headers.get("anthropic-beta", "").split(","))
            gone, new = _only(sorted(bb), sorted(rb))
            betas = "same" if bb == rb else f"only baseline: {gone}; only this: {new}"
            tools = "same" if r.tools == base.tools else "differ: " + ", ".join(
                f"`{t.get('name')}`" for t in r.tools if t not in base.tools)
            parts = [k for k, _ in PART_MARKERS if _part_text(r, k) != _part_text(base, k)]
            out.append(f"| `{mid}` | {'same' if r.identity == base.identity else redact(r.identity)} "
                       f"| {chars(len(r.main_prompt))} | {(r.body.get('output_config') or {}).get('effort', '—')} "
                       f"| {json.dumps(r.body.get('thinking'))} | {r.body.get('max_tokens', '—')} | {betas} | {tools} "
                       f"| {', '.join(f'`{k}`' for k in parts) or '—'} |")
        out += ["", "### Text that names the model", "",
                "| Model | Model line (system turn) | `Co-Authored-By` (attribution reminder) |", "|---|---|---|"]
        for mid, r in rows:
            m = re.search(r"Co-Authored-By: ([^<\n]+)", _part_text(r, "attribution"))
            by = redact(m.group(1).strip()) if m else "—"
            out.append(f"| `{mid}` | {redact(_norm(_part_text(r, 'model'))) or '—'} | {by} |")
        heads = " | ".join(f"`{mid.removeprefix('claude-')}`" for mid, _ in rows)
        out += ["", "### Main prompt paragraphs that not every model gets", "",
                "Blank-line separated blocks of `system[2]` missing from at least one model. ✓ = sent. "
                "Full text below, under the same P-number.", "",
                f"| # | Opening | Chars | {heads} | Catalog |", "|---|---|---|" + "---|" * len(rows) + "---|"]
        have = [set(paragraphs(r.main_prompt)) for _, r in rows]
        for para in variable[mode]:
            opening = redact(_norm(para))
            opening = (opening[:80] + "…" if len(opening) > 80 else opening).replace("|", "\\|")
            marks = " | ".join("✓" if para in h else "" for h in have)
            out.append(f"| P{ids[para]} | {opening} | {chars(len(para))} | {marks} | {sources[para]} |")
        out.append("")
        extra = []
        for mid, r in rows[1:]:
            for key in [k for k, _ in PART_MARKERS if k not in ("model", "attribution")]:
                if _part_text(base, key) == _part_text(r, key):
                    continue
                # condensed: a CLAUDE.md body, skill description or server instruction that changed between the two
                # captures shows as a size, never as text
                a, b = _rendered(base, key), _rendered(r, key)
                if a != b:
                    d = difflib.unified_diff(a.splitlines(), b.splitlines(), base_id, mid, n=0, lineterm="")
                    extra += [f"`{key}` on `{mid}`:", "", fence("\n".join(d)), ""]
        if extra:
            out += ["### Other context parts that differ (changed lines only)", ""] + extra
    if len(by_mode) == 2:
        out += ["## Same per-model changes in both modes?", "",
                "For each model: the paragraphs it adds to and drops from its mode's baseline, `-p` vs interactive.",
                "", "| Model | Added (`-p` / interactive) | Dropped (`-p` / interactive) | Same in both modes |",
                "|---|---|---|---|"]
        p_rows, i_rows = by_mode["print"], dict(by_mode["interactive"])
        for mid, r in p_rows[1:]:
            if mid not in i_rows:
                continue
            (pa, pd), (ia, idr) = _delta(p_rows[0][1], r), _delta(by_mode["interactive"][0][1], i_rows[mid])
            fmt = lambda xs: ", ".join(f"P{ids[x]}" for x in xs) or "—"  # noqa: E731
            out.append(f"| `{mid}` | {fmt(pa)} / {fmt(ia)} | {fmt(pd)} / {fmt(idr)} "
                       f"| {'yes' if (pa, pd) == (ia, idr) else 'no'} |")
        out.append("")
    out += ["## Full text of those paragraphs", ""]
    for para, i in ids.items():
        out += [f"### P{i} — {chars(len(para))} chars; catalog: {sources[para]}", "", fence(redact(para)), ""]
    return "\n".join(out)


# --------------------------------------------------------------------------- permission modes

def mode_note(r: Request) -> str:
    return "\n\n".join(p.text for p in r.parts("plan-mode") + r.parts("permission-mode"))


def main_requests(reqs: list[Request]) -> list[Request]:
    """Requests that carry the whole system prompt and the tools: side calls (titles, probes) left out."""
    return [r for r in reqs if is_main(r.body)]


def _as_blocks(message: dict) -> list[dict]:
    content = message.get("content")
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])
    return [{k: v for k, v in b.items() if k != "cache_control"} for b in blocks]


def same_history(before: list[dict], after: list[dict]) -> bool:
    """Whether `after` starts with `before`, ignoring cache_control markers and string-vs-list content, which carry no
    text."""
    return len(after) >= len(before) and all(
        x.get("role") == y.get("role") and _as_blocks(x) == _as_blocks(y) for x, y in zip(before, after))


def _appended(messages: list[dict]) -> str:
    out: list[str] = []
    for m in messages:
        for b in _as_blocks(m):
            kind = b.get("type", "?")
            text = b.get("text") if kind == "text" else b.get("name") if kind == "tool_use" else (
                redact(json.dumps(b.get("content")))[:40] if kind == "tool_result" else "")
            opening = _norm(redact(str(text or "")))  # redact first: a cut or joined line can hide a pattern
            opening = (opening[:60] + "…" if len(opening) > 60 else opening).replace("|", "\\|")
            size = f" ({chars(len(redact(b.get('text', ''))))} chars)" if m.get("role") == "system" and kind == "text" else ""
            out.append(f"{m.get('role')}/{kind}" + (f": {opening}" if opening else "") + size)
    merged: list[str] = []  # "x; x; x" → "x ×3"
    for item in out:
        if merged and merged[-1].split(" ×")[0] == item:
            head, _, n = merged[-1].partition(" ×")
            merged[-1] = f"{head} ×{int(n or 1) + 1}"
        else:
            merged.append(item)
    return "; ".join(merged) or "—"


def prompt_changes(base: Request, r: Request) -> str:
    """How `r` differs from `base` in system[2] and the tool definitions (names, descriptions, input_schema): changed
    lines, redacted. Empty: none of those changed."""
    out = []
    pairs = [("`system[2]`", base.main_prompt, r.main_prompt)]
    tools_a, tools_b = {t.get("name"): t for t in base.tools}, {t.get("name"): t for t in r.tools}
    out += [f"tool `{n}` added" for n in tools_b if n not in tools_a]
    out += [f"tool `{n}` removed" for n in tools_a if n not in tools_b]
    for n in (n for n in tools_a if n in tools_b and tools_a[n] != tools_b[n]):
        pairs.append((f"`{n}` description", str(tools_a[n].get("description", "")), str(tools_b[n].get("description", ""))))
        if tools_a[n].get("input_schema") != tools_b[n].get("input_schema"):
            out.append(f"`{n}` schema changed")
    for label, a, b in pairs:
        lines = [x for x in difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0)
                 if x[:1] in "+-" and not x.startswith(("---", "+++"))]
        if lines:
            out.append(f"{label} ({len(b) - len(a):+,} chars):\n" + "\n".join(redact(x) for x in lines))
    return "\n".join(out)


def _step(kind: str, value: str) -> str:
    return f"{kind} {value!r}" if value else kind


def render_steps(sc: Scenario, status: dict | None) -> list[str]:
    """The scenario's steps with what each one did, as recorded by `run` (status.json)."""
    if status is None:
        return [f"Steps (outcomes not recorded): {' → '.join(_step(k, v) for k, v in sc.steps)}.", ""]
    outcomes = status.get("steps") or []
    marks = []
    for i, (kind, value) in enumerate(sc.steps):
        o = outcomes[i] if i < len(outcomes) else {"ok": False, "detail": "not run"}
        marks.append(f"{_step(kind, value)} " + ("✓" if o.get("ok") else f"✗ ({redact(str(o.get('detail')))})"))
    out = [f"Steps: {' → '.join(marks)}.", ""]
    if not status.get("ok", True):
        why = redact("; ".join(status.get("problems") or ["see status.json"]))
        out += [f"**This run failed ({why}): the table shows what Claude Code sent, not the planned session.**", ""]
    return out


def render_permission_modes(version: str, runs: dict[str, list[Request]], scs: dict[str, Scenario],
                            statuses: dict[str, dict] | None = None) -> str:
    statuses = statuses or {}
    out = [f"# Permission modes — Claude Code {version}", "",
           "Generated from the `print-mode-*`, `print-plan-mode` and `print-switch-*` scenarios, redacted. The mode "
           "note is the part of the system turn that starts \"Plan mode is active\" or \"While … mode is active\".", ""]
    base = main_request(runs.get("print-default", []))
    base_model = str(base.body.get("model", "baseline")) if base else "baseline"
    models = [("", base_model, base)] + [
        (m.removeprefix("claude-"), m, main_request(runs.get(model_run_name("print", m), []))) for m in MODELS]
    notes: dict[str, int] = {}
    where: dict[str, list[str]] = {}
    changes: dict[str, list[str]] = {}  # change text → the cells with it
    not_compared: list[str] = []
    shown: set[str] = set()

    def note_id(note: str, label: str) -> str:
        key = redact(note)
        notes.setdefault(key, len(notes) + 1)
        where.setdefault(key, []).append(label)
        return f"{chars(len(key))} (N{notes[key]})"

    out += ["## Start-up note by mode (`--permission-mode`)", "",
            "Characters of the mode note; N1… name its text, below. — = not captured.", "",
            "| Mode | " + " | ".join(f"`{m.removeprefix('claude-')}`" for _, m, _ in models) + " |",
            "|---|" + "---|" * len(models)]
    for mode in MODES:
        cells = []
        for short, model, default in models:
            if short and mode not in NOTE_MODES:  # only the baseline model is captured in every mode
                cells.append("—")
                continue
            name = mode_run_name(mode, short)
            r = main_request(runs.get(name, []))
            if r is None:
                cells.append("—")
                continue
            shown.add(name)
            label = f"`{mode}` on `{model}`"
            if default is None:
                not_compared.append(label)
            elif change := prompt_changes(default, r):
                changes.setdefault(change, []).append(label)
            note = mode_note(r)
            cells.append((note_id(note, label) if note else "none") + (", not compared" if default is None else ""))
        out.append(f"| `{mode}` | " + " | ".join(cells) + " |")
    out += [""]
    skipped = (f" (not compared, no default capture of that model: {', '.join(not_compared)})"
               if not_compared else "")
    baseline = "the same model's default capture (`print-default` / `print-model-*`, which starts in the user's " \
               "default mode)"
    if not changes:
        out += [f"`system[2]` and the tool definitions equal {baseline} in every captured cell above{skipped}.", ""]
    else:
        out += ["### Changes to `system[2]` or the tools", "",
                f"Against {baseline}; no other captured cell above changes them{skipped}.", ""]
        for change, cells in changes.items():
            out += [f"Sent for {', '.join(cells)}:", "", fence(change), ""]
    others = []
    for name, reqs in runs.items():
        r = main_request(reqs)
        if name in shown or name.startswith("print-switch-") or r is None or not mode_note(r):
            continue
        others.append(f"`{name}` {note_id(mode_note(r), f'`{name}`')}")
    if others:
        out += ["Mode notes in the other scenarios (their start-up mode comes from the flags or the settings they "
                f"load): {', '.join(others)}.", ""]
    for key, n in notes.items():
        out += [f"### N{n} — {chars(len(key))} chars", "", f"Sent for {', '.join(where[key])}.", "", fence(key), ""]
    out += ["## Switching mode in a running `-p` session", "",
            "`--input-format stream-json`; the mode changes through a `set_permission_mode` control request on stdin. "
            "The stub answers each request (text, or the Bash call the scenario scripts), so the session reaches later "
            "turns. \"History kept\" ignores `cache_control` markers and string-vs-list content, which carry no text. "
            "✓ / ✗ = what each step got back.", ""]
    for name in ("print-switch-between-turns", "print-switch-mid-turn", "print-switch-into-bypass"):
        reqs = main_requests(runs.get(name, []))
        sc = scs.get(name)
        if not reqs or sc is None:
            continue
        out += [f"### `{name}` — {sc.note}", "", f"Flags: `{' '.join(sc.args)}`.", ""]
        out += render_steps(sc, statuses.get(name))
        out += ["| Request | History kept | `system[]` same | Tools same | Appended |", "|---|---|---|---|---|"]
        prev: list[dict] = []
        for i, r in enumerate(reqs, 1):
            msgs = r.body.get("messages", [])
            kept = same_history(prev, msgs)
            new = msgs[len(prev):] if kept else msgs
            out.append(f"| {i} | {'yes' if kept else '**no**'} | {'yes' if r.system == reqs[0].system else '**no**'} "
                       f"| {'yes' if r.tools == reqs[0].tools else '**no**'} | {_appended(new)} |")
            prev = msgs
        out.append("")
    return "\n".join(out)


def memory_section(main_prompt: str) -> str:
    """The `# Memory` section of a main prompt, up to the next top-level heading; "" if it has none."""
    m = re.search(r"^# Memory\n.*?(?=^# |\Z)", main_prompt, re.M | re.S)
    return m.group(0).strip("\n") if m else ""


def places(r: Request, needle: str) -> list[str]:
    """Where `needle` occurs in a request: a `system[]` block, a context part, the user's text, the tools, or another
    message block (a tool call or result)."""
    out = [f"`system[{i}]`" for i, b in enumerate(r.system) if needle in b.get("text", "")]
    out += [f"system turn `{p.key}`" for p in r.turn_parts if needle in p.text]
    out += [f"reminder `{p.key}`" for p in r.reminder_parts if needle in p.text]
    out += ["user text"] if needle in r.user_text else []
    out += ["tools"] if needle in json.dumps(r.tools) else []
    blocks = [b for m in r.body.get("messages", []) for b in _as_blocks(m) if b.get("type") != "text"]
    out += ["other message block"] if needle in json.dumps(blocks) else []
    return list(dict.fromkeys(out))


def render_memory(version: str, runs: dict[str, list[Request]], scs: dict[str, Scenario],
                  statuses: dict[str, dict] | None = None) -> str:
    statuses = statuses or {}
    names = [n for n, sc in scs.items() if sc.memory]
    out = [f"# Auto-memory — Claude Code {version}", "",
           "Generated from the `*-memory*` scenarios, redacted. Each run passes flag settings of its own, "
           "`--settings '{\"autoMemoryEnabled\": true, \"autoMemoryDirectory\": <folder>}'` (`false` in "
           "`*-memory-off`), so the user's own `autoMemoryEnabled` and memory files play no part. The folder is new "
           "for each run. Its "
           f"`MEMORY.md` index has one line, carrying `{MEMORY_INDEX}`, which links to a topic file carrying "
           f"`{MEMORY_TOPIC}`.", "",
           "## Where the memory text goes", "",
           "The first main request of each scenario. In `print-memory-agent-*` the stub answers it with an Agent call, "
           "and the next row is the first request of that subagent (Claude Code marks it `cc_is_subagent=true` in "
           "`system[0]`). \"Same as main\" = the main agent's `system[2]`, byte for byte. A fork's first request "
           "starts with a copy of its parent's conversation, so the index it carries is the parent's reminder, not "
           "one added for the fork.", "",
           f"| Scenario | Auto-memory | Request | `system[2]` | `# Memory` section | `{SUBAGENT_HEADING}` "
           "| `MEMORY.md` index | Topic file | Read, Write, Edit |",
           "|---|---|---|---|---|---|---|---|---|"]
    for name in names:
        sc, reqs = scs[name], runs.get(name, [])
        main = main_request(reqs)
        rows: list[tuple[str, Request | None]] = [("main", main)]
        fresh = fresh_subagent_requests(reqs)  # in start order, which is reply order for one or foreground subagents
        types = [x.split(":")[1] for x in sc.replies if x.startswith("agent:")]
        rows += [(f"subagent `{t}`", fresh[i] if i < len(fresh) else None) for i, t in enumerate(types)]
        for label, r in rows:
            if r is None:
                out.append(f"| `{name}` | {sc.memory} | {label}: not captured | — | — | — | — | — | — |")
                continue
            prompt = r.main_prompt
            if label != "main" and main is not None and prompt == main.main_prompt:
                kind = "same as main"
            elif label != "main":
                kind = "its own"
            else:
                kind = "custom" if CUSTOM in prompt or FILE_PROMPT in prompt else "default"
            section = memory_section(prompt)
            tools = {t.get("name") for t in r.tools}
            have = [t for t in ("Read", "Write", "Edit") if t in tools]
            out.append(f"| `{name}` | {sc.memory} | {label} | {kind} ({chars(len(prompt))}) "
                       f"| {f'yes ({chars(len(section))})' if section else 'no'} "
                       f"| {'yes' if re.search(rf'^{re.escape(SUBAGENT_HEADING)}$', prompt, re.M) else 'no'} "
                       f"| {', '.join(places(r, MEMORY_INDEX)) or 'no'} | {', '.join(places(r, MEMORY_TOPIC)) or 'no'} "
                       f"| {', '.join(have) or 'none'} (of {len(r.tools)} tools) |")
    failed = [n for n in names if not statuses.get(n, {}).get("ok", True)]
    if failed:
        out += ["", "Failed runs (see `matrix.md`): " + ", ".join(f"`{n}`" for n in failed) + "."]
    out.append("")
    base, mem = main_request(runs.get("print-default", [])), main_request(runs.get("print-memory", []))
    if mem is not None:
        section, prompt = memory_section(mem.main_prompt), mem.main_prompt
        out += ["## The `# Memory` section (`print-memory`)", ""]
        if section:
            start = prompt.find(section)
            before = re.findall(r"^# .+$", prompt[:start], re.M)
            after = re.search(r"^# .+$", prompt[start + len(section):], re.M)
            spot = ", ".join(x for x in (f"after `{before[-1]}`" if before else "",
                                         f"before `{after.group(0)}`" if after else "") if x)
            out += [f"{chars(len(section))} chars of `system[2]`{f', {spot}' if spot else ''}.", "",
                    fence(redact(section)), ""]
        else:
            out += ["_`system[2]` has no `# Memory` section._", ""]
        if base is not None:
            state = "on" if memory_section(base.main_prompt) else "off"
            out += [f"Tool definitions {'equal' if mem.tools == base.tools else '**differ from**'} `print-default`'s "
                    f"(auto-memory {state} there, by the capturing machine's settings).", ""]
        for p in mem.parts("auto-memory"):
            out += ["## The `auto-memory` reminder (`print-memory`)", "",
                    f"A `<system-reminder>` block of the first user message, {chars(len(p.text))} chars. Lines of a "
                    "memory index other than the seeded one would show as their sizes.", "", fence(render_part(p)), ""]
    return "\n".join(out)


def fresh_subagent_requests(reqs: list[Request]) -> list[Request]:
    """The first request of each subagent, forks included, in capture order (see first_subagent_body)."""
    return [r for r in main_requests(reqs) if first_subagent_body(r.body)]


def _prompt_kind(r: Request, native: str) -> str:
    p = r.main_prompt
    if p == AGENT_PROMPT:
        kind = f"`{AGENT_PROMPT}`"
    elif p.startswith(AGENT_PROMPT + "\n\n") and APPEND in p:
        kind = f"`{AGENT_PROMPT}` + appended text"
    elif p.startswith(AGENT_PROMPT):
        kind = f"`{AGENT_PROMPT}` + more"
    elif FILE_PROMPT in p:
        kind = "the `--system-prompt-file` file"
    elif native and p == native:
        kind = "native"
    else:
        kind = "other"
    return f"{kind} ({chars(len(p))})"


def _names(r: Request) -> list[str]:
    return [str(t.get("name", "?")) for t in r.tools]


def _tool_delta(r: Request, base: Request | None) -> str:
    if base is None:
        return str(len(r.tools))
    a, b = _names(r), _names(base)
    if a == b:
        return f"{len(a)}, same" + ("" if r.tools == base.tools else " names, other definitions")
    if sorted(a) == sorted(b):
        return f"{len(a)}, same names, other order"
    added = [f"+{n}" for n in a if n not in b]
    removed = [f"−{n}" for n in b if n not in a]
    return f"{len(a)}: {' '.join(added + removed)}"


def _agent_types(r: Request) -> str:
    part = r.parts("agent-types")
    if not part:
        return "—"
    names = listed_names(part[0].text)
    if len(names) <= 3:
        return ", ".join(f"`{n}`" for n in names) or "none"
    return f"{len(names)}" + (f", incl. `{AGENT_NAME}`" if AGENT_NAME in names else "")


def _mcp(r: Request) -> str:
    tools = [n for n in _names(r) + deferred_names(r) + r.added_tools if n.startswith("mcp__")]
    return f"{len(tools)} · {chars(sum(len(p.text) for p in r.parts('mcp-instructions')))}"


def request_differences(a: Request, b: Request) -> list[str]:
    """How request `a` differs from `b` outside `system[2]`: blocks, tools, context parts, user text, parameters."""
    out = []
    if a.identity != b.identity:
        out.append(f"identity line: {redact(a.identity)!r} vs {redact(b.identity)!r}")
    if [x.get("text") for x in a.system[:-1]] != [x.get("text") for x in b.system[:-1]]:
        out.append("`system[]` blocks before the main prompt differ")
    if (delta := _tool_delta(a, b)).split(", ")[-1] != "same":
        out.append(f"tools: {delta}")
    for label, pa, pb in (("system turn", a.turn_parts, b.turn_parts),
                          ("reminders", a.reminder_parts, b.reminder_parts)):
        keys_a, keys_b = [p.key for p in pa], [p.key for p in pb]
        if keys_a != keys_b:
            out.append(f"{label} parts: {', '.join(keys_a)} vs {', '.join(keys_b)}")
        for x, y in zip(pa, pb):
            if x.key == y.key and x.text != y.text:
                extra = ""
                if x.key == "agent-types":
                    more = [n for n in listed_names(x.text) if n not in listed_names(y.text)]
                    fewer = [n for n in listed_names(y.text) if n not in listed_names(x.text)]
                    extra = "; " + " ".join([f"+`{n}`" for n in more] + [f"−`{n}`" for n in fewer])
                out.append(f"{label} `{x.key}`: {chars(len(x.text))} vs {chars(len(y.text))} chars{extra}")
    if a.user_text != b.user_text:
        out.append("user text differs")
    for k in ("model", "max_tokens", "thinking", "output_config", "context_management", "temperature"):
        if a.body.get(k) != b.body.get(k):
            out.append(f"`{k}`: {json.dumps(a.body.get(k))} vs {json.dumps(b.body.get(k))}")
    if a.headers.get("anthropic-beta") != b.headers.get("anthropic-beta"):
        out.append("`anthropic-beta` header differs")
    return out


def render_agents(version: str, runs: dict[str, list[Request]], scs: dict[str, Scenario],
                  statuses: dict[str, dict] | None = None) -> str:
    statuses = statuses or {}
    definition = json.dumps({"description": "Capture probe agent", "prompt": AGENT_PROMPT})
    out = [f"# Agents as the main session, and nested subagents — Claude Code {version}", "",
           "Generated from the `*-agent-*` and `print-nested-agents*` scenarios, redacted. The custom agent is "
           f"`{AGENT_NAME}`, defined with `--agents` as `{definition}` plus the fields each scenario names, and "
           f"selected with `--agent {AGENT_NAME}`. `{AGENT_PROMPT}` in `system[2]` is that prompt, or in the "
           "baselines the same text passed with `--system-prompt`. Every run also passes `--model` (capture.py pins "
           "it).", "",
           "## The session as an agent (`--agent`)", "",
           "First main request of each scenario. Tools are compared with the same mode's `*-agent-baseline`, which "
           "passes the agent's prompt text with `--system-prompt` in the same run. MCP = MCP tools (up front, "
           "deferred or added) · chars of MCP server instructions.", "",
           "| Scenario | `system[2]` | Model | Tools up front | Agent types offered | Skills list | MCP | CLAUDE.md "
           "| Git status | Attribution |", "|---|---|---|---|---|---|---|---|---|---|"]
    names = [n for n in scs if (("-agent-" in n and not n.startswith("print-memory-")) and n not in
                                ("print-agent-custom-as-subagent",))]
    names.sort(key=lambda n: (n.startswith("interactive-"), not n.endswith("-baseline")))
    for name in names:
        r = main_request(runs.get(name, []))
        if r is None:
            out.append(f"| `{name}` | not captured | | | | | | | | |")
            continue
        mode = "interactive" if name.startswith("interactive-") else "print"
        default = main_request(runs.get(f"{mode}-default", []))
        native = default.main_prompt if default else ""  # nothing to compare with: "other", never a guessed "native"
        base = None if name.endswith("-baseline") else main_request(runs.get(f"{mode}-agent-baseline", []))
        skills = r.parts("skills")
        out.append(f"| `{name}` | {_prompt_kind(r, native)} | `{r.body.get('model', '?')}` | {_tool_delta(r, base)} "
                   f"| {_agent_types(r)} | {chars(len(skills[0].text)) if skills else '—'} | {_mcp(r)} "
                   f"| {'yes' if r.has('claude-md') else 'no'} | {'yes' if r.has_git_status else 'no'} "
                   f"| {'yes' if r.has('attribution') else 'no'} |")
    out.append("")
    out += ["## `--agent` against `--system-prompt`", "",
            "Everything outside `system[2]`, compared between the custom agent with no `tools` field and the same "
            "text passed with `--system-prompt`, captured in the same run.", ""]
    for mode in ("print", "interactive"):
        a, b = (main_request(runs.get(f"{mode}-agent-{x}", [])) for x in ("custom", "baseline"))
        if a is None or b is None:
            out += [f"- `{mode}`: not captured", ""]
            continue
        diffs = request_differences(a, b)
        out += [f"`{mode}-agent-custom` vs `{mode}-agent-baseline`:", ""]
        out += [f"- {d}" for d in diffs] if diffs else ["- no difference"]
        out.append("")
    out += ["## Preloaded skills", ""]
    plain, skilled = (main_request(runs.get(f"print-agent-custom{x}", [])) for x in ("", "-skills"))
    if plain is not None and skilled is not None:
        same = json.dumps({k: v for k, v in skilled.body.items() if k != "metadata"}, sort_keys=True) == json.dumps(
            {k: v for k, v in plain.body.items() if k != "metadata"}, sort_keys=True)
        out += [f"As the main session, `skills: [simplify]` (`print-agent-custom-skills`) "
                + ("sends the same request as `print-agent-custom`, `metadata` aside: nothing is preloaded."
                   if same else "changes the request: " + "; ".join(request_differences(skilled, plain) or
                                                                     ["only `system[2]` differs"])), ""]
    else:
        out += ["As the main session: not captured (`print-agent-custom` and `print-agent-custom-skills`).", ""]
    sub_reqs = fresh_subagent_requests(runs.get("print-agent-custom-as-subagent", []))
    if not sub_reqs:
        out += ["Spawned as a subagent: not captured (`print-agent-custom-as-subagent`).", ""]
    else:
        r = sub_reqs[0]
        blocks = [b.get("text", "") for m in r.body.get("messages", []) if m.get("role") == "user"
                  for b in _as_blocks(m) if b.get("type") == "text" and "<system-reminder>" not in b.get("text", "")]
        out += ["Spawned as a subagent (`print-agent-custom-as-subagent`), the same agent's first request has these "
                "user text blocks after its reminders (the task first):", "",
                "| Chars | Opens with |", "|---|---|"]
        for t in blocks:
            opening = _norm(redact(t))
            opening = opening[:80] + "…" if len(opening) > 80 else opening
            out.append(f"| {chars(len(t))} | {opening.replace('|', '/')} |")
        out.append("")
        rest = r.main_prompt.removeprefix(AGENT_PROMPT)
        if r.main_prompt.startswith(AGENT_PROMPT) and rest.strip():
            out += [f"Its `system[2]` is the agent's prompt followed by {chars(len(rest.strip()))} chars that Claude "
                    "Code appends for subagents (not sent when the agent is the main session):", "",
                    fence(redact(rest.strip("\n"))), ""]
    out += ["## Nested subagents", "",
            "The stub answers the main agent with a foreground `general-purpose` Agent call, and each new subagent's "
            "first request with another, while scripted replies last. Foreground runs make the layers start in "
            f"order, so the n-th subagent request below is layer n. `{SPAWN_DEPTH}` caps the layers below the main "
            "conversation.", "",
            f"| Scenario | `{SPAWN_DEPTH}` | Layer | `system[2]` | Agent tool | Tools up front |",
            "|---|---|---|---|---|---|"]
    for name in ("print-nested-agents", "print-nested-agents-depth-1"):
        sc, reqs = scs.get(name), runs.get(name, [])
        main = main_request(reqs)
        if sc is None or main is None:
            out.append(f"| `{name}` | | not captured | | | |")
            continue
        depth = dict(sc.env).get(SPAWN_DEPTH, "unset (3)")
        for layer, r in enumerate([main, *fresh_subagent_requests(reqs)]):
            label = "main" if layer == 0 else str(layer)
            kind = "native" if layer == 0 else ("same as layer 1" if layer > 1 and r.main_prompt ==
                                                fresh_subagent_requests(reqs)[0].main_prompt else "its own")
            out.append(f"| `{name}` | {depth} | {label} | {kind} ({chars(len(r.main_prompt))}) "
                       f"| {'yes' if 'Agent' in _names(r) else '**no**'} | {len(r.tools)} |")
    shown = [*names, "print-agent-custom-as-subagent", "print-nested-agents", "print-nested-agents-depth-1"]
    failed = [n for n in shown if not statuses.get(n, {}).get("ok", True)]
    if failed:
        out += ["", "Failed runs (see `matrix.md`): " + ", ".join(f"`{n}`" for n in failed) + "."]
    out.append("")
    return "\n".join(out)


def cmd_summarize(ns: argparse.Namespace) -> int:
    version = ns.version or cc_version()
    root = CAPTURES / version
    if not root.is_dir():
        print(f"no captures in {root}; run `capture.py run` first", file=sys.stderr)
        return 2
    meta = json.loads((root / "meta.json").read_text()) if (root / "meta.json").exists() else {}
    scs = {s.name: s for s in scenarios(root / "system-prompt-file.md")}
    runs = {name: load_requests(root / name) for name in scs if (root / name).is_dir()}
    missing = [n for n in scs if main_request(runs.get(n, [])) is None]
    if len(missing) == len(scs):
        print(f"nothing captured in {root}: no scenario has a main request; run `capture.py run` first",
              file=sys.stderr)
        return 2
    statuses = {name: st for name in runs if (st := load_status(root / name)) is not None}
    base = main_request(runs.get("print-default", []))
    model = str(base.body.get("model")) if base else meta.get("model", "?")  # what was sent, not the last --model
    files = {"matrix.md": render_matrix(version, model, runs, scs, statuses),
             "modes.md": render_modes(version, runs),
             "models.md": render_models(version, runs),
             "permission-modes.md": render_permission_modes(version, runs, scs, statuses),
             "memory.md": render_memory(version, runs, scs, statuses),
             "agents.md": render_agents(version, runs, scs, statuses)}
    for mode in ("print", "interactive"):
        files[f"system-prompt-{mode}.md"] = render_system(version, mode, runs)
        files[f"context-{mode}.md"] = render_context(version, mode, runs)
        files[f"tools-{mode}.md"] = render_tools(version, mode, runs)
    leaks = sorted({f"{name}: {leak}" for name, text in files.items() for leak in find_leaks(text)})
    leaks += unrecognised_memory(runs)
    if leaks:
        print("possible personal data, nothing written:\n  " + "\n  ".join(leaks), file=sys.stderr)
        return 1
    dest = EVIDENCE / version
    dest.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (dest / name).write_text(text.rstrip("\n") + "\n")
    print(f"wrote {len(files)} files to {dest.relative_to(REPO_ROOT)}")
    failed = [n for n, st in statuses.items() if not st.get("ok", True)]
    unrecorded = [n for n in runs if n not in statuses]
    trees = {st["tree"] for st in statuses.values() if st.get("tree")}
    if missing:
        print(f"warning: not captured: {', '.join(missing)}", file=sys.stderr)
    if failed:
        print(f"warning: failed (marked in the evidence): {', '.join(failed)}", file=sys.stderr)
    if unrecorded:
        print(f"note: {len(unrecorded)} scenario(s) have no status.json (captured by an older capture.py), so a "
              "failed run can't be told from a good one there", file=sys.stderr)
    if len(trees) > 1:
        print(f"warning: the captures come from {len(trees)} working-tree states, so `user-context` (git status) "
              "may differ between scenarios", file=sys.stderr)
    return 0


def cmd_check_leaks(ns: argparse.Namespace) -> int:
    paths = []
    for arg in ns.paths or [str(PICO_DEV)]:
        p = Path(arg)
        if not p.exists() and not p.is_absolute() and (REPO_ROOT / p).exists():
            p = REPO_ROOT / p
        if not p.exists():
            print(f"no such file or folder: {arg}", file=sys.stderr)
            return 2
        paths.append(p)
    found, scanned = [], 0
    for base in paths:
        for f in [base] if base.is_file() else sorted(base.rglob("*")):
            if not f.is_file() or {".captures", "__pycache__", ".git"} & set(f.relative_to(base).parts):
                continue
            data = f.read_bytes()
            if b"\0" in data:  # binary
                continue
            scanned += 1
            found += [f"{f}: {leak}" for leak in find_leaks(data.decode(errors="replace"))]
    print("\n".join(found) or "no personal data patterns found")
    print(f"({scanned} files scanned)")
    return 1 if found else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("scenarios", help="list scenarios")
    run = sub.add_parser("run", help="capture requests for scenarios (all by default)")
    run.add_argument("--scenario", action="append", help="scenario name; repeatable")
    run.add_argument("--model", default="claude-opus-5-5",
                     help="baseline model (default: %(default)s); scenarios that pin a model ignore it")
    run.add_argument("--timeout", type=int, default=90,
                     help="seconds per scenario; in print-switch-*, per step (default: %(default)s)")
    run.add_argument("--prompt-file", help="send this file in the *-system-prompt-file scenarios (only those run); "
                                           "captures go to .captures/custom/<version>/, which summarize ignores")
    summ = sub.add_parser("summarize", help="write redacted evidence from raw captures")
    summ.add_argument("--version", help="Claude Code version folder (default: installed version)")
    leaks = sub.add_parser("check-leaks", help="scan files for emails, ids, home and temp paths, git user names and "
                                               "the local username")
    leaks.add_argument("paths", nargs="*", help="files or folders (default: pico-dev/)")
    ns = ap.parse_args(argv)
    if ns.cmd == "scenarios":
        for s in scenarios(Path("FILE")):
            print(f"{s.name:36} {s.note}")
        return 0
    return {"run": cmd_run, "summarize": cmd_summarize, "check-leaks": cmd_check_leaks}[ns.cmd](ns)


if __name__ == "__main__":
    sys.exit(main())
