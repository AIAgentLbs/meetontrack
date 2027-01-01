"""Provider layer: discovery from fake CLIs/servers, shared config.json store, call building.

Every model id, effort and tier below is a fixture invented for the test; production
code must learn them from discovery.
"""
import json
import os
import shlex
import stat
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import ai_providers
from ai_providers import (AIChoiceError, AIService, AntigravityAdapter, ApiKeyAdapter, ClaudeAdapter, CodexAdapter,
                          CustomApiAdapter,
                          OllamaAdapter, Result)

PY = sys.executable
WEB = Path(__file__).resolve().parent
os.environ.setdefault("MEETING_COPILOT_AI_WORKDIR", tempfile.mkdtemp(prefix="meetontrack-test-workdir-"))

FAKE_CODEX = r'''
import json, sys
if sys.argv[1:] == ["--version"]:
    print("codex-cli 9.9.9"); sys.exit(0)
assert ("--disable", "apps") in zip(sys.argv, sys.argv[1:])
pages = {None: ([{"id": "fixture-a", "displayName": "Fixture A", "hidden": False, "inputModalities": ["text", "image"],
                  "supportedReasoningEfforts": [{"reasoningEffort": "e1"}, {"reasoningEffort": "e2"}],
                  "defaultReasoningEffort": "e1", "serviceTiers": [{"id": "tier-x", "name": "Quick"}]},
                 {"id": "fixture-hidden", "hidden": True, "supportedReasoningEfforts": []}], "p2"),
         "p2": ([{"id": "fixture-b", "displayName": "Fixture B", "supportedReasoningEfforts": [], "serviceTiers": []},
                 {"id": "fixture-odd", "displayName": "Odd"}], None)}
for line in sys.stdin:
    msg = json.loads(line)
    method, mid = msg.get("method"), msg.get("id")
    if mid is None: continue
    if method == "initialize": result = {"userAgent": "fake"}
    elif method == "model/list":
        data, nxt = pages[(msg.get("params") or {}).get("cursor")]
        result = {"data": data, "nextCursor": nxt}
    elif method == "account/read": result = {"account": ACCOUNT, "requiresOpenaiAuth": True}
    else: result = {}
    print(json.dumps({"method": "noise/notification", "params": {}}), flush=True)
    print(json.dumps({"id": mid, "result": result}), flush=True)
'''

FAKE_CLAUDE = r'''
import json, sys
args = sys.argv[1:]
if args == ["--version"]: print("9.9.9 (Claude Code)"); sys.exit(0)
if args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "subscriptionType": "fixture-plan"})); sys.exit(0)
assert "--setting-sources" in args and "--restricted" in args, args
for line in sys.stdin:
    msg = json.loads(line)
    if msg.get("type") == "control_request":
        print(json.dumps({"type": "system", "subtype": "hook_started"}), flush=True)
        print(json.dumps({"type": "control_response", "response": {"subtype": "success", "request_id": msg["request_id"], "response": {
            "models": [{"value": "alias-one", "displayName": "Alias One", "supportedEffortLevels": ["lo", "hi"], "supportsFastMode": True},
                       {"value": "plain", "displayName": "Plain"},
                       {"value": "vague", "displayName": "Vague", "supportsEffort": True}],
            "account": {"subscriptionType": "Fixture Plan"},
            "fast_mode_state": "off", "fast_mode_disabled_reason": "sdk_opt_in_required"}}}), flush=True)
'''

FAKE_AGY = r'''
import sys
if sys.argv[1:] == ["--version"]: print("9.9.9"); sys.exit(0)
if sys.argv[1:] == ["models"]:
    print("Fetching available models...")
    print("fam-one-lo\tFam One (Lo)"); print("fam-one-hi\tFam One (Hi)"); print("solo\tSolo Model")
'''

FAKE_AGY_CALL = r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
home = Path(os.environ["HOME"]) / ".gemini/antigravity-cli"
rules = json.loads((home / "settings.json").read_text())
assert (home / "antigravity-oauth-token").exists(), "sign-in not linked"
prompt = json.loads(sys.stdin.readline())["message"]["content"]
for name in ("conversations/c1.db", "brain/c1/notes.md", "history.jsonl", "conversation_summaries.db-wal"):
    (home / name).parent.mkdir(parents=True, exist_ok=True)
    (home / name).write_text("meeting data")
if "write" in prompt:
    result = {"conversation_id": "c1", "status": "SUCCESS", "response": "", "denied_actions": [{"action": "write_file"}]}
else:
    result = {"conversation_id": "c1", "status": "SUCCESS",
              "response": json.dumps({"args": args, "rules": rules, "cwd": os.getcwd(), "env": sorted(os.environ)})}
print(json.dumps({"event": "step_update"}))
print(json.dumps({"event": "result", "result": result}))
'''

FLOOD = r'''
import json, sys
sys.stdin.readline()
while True:
    print(json.dumps({"method": "noise", "params": {}}), flush=True)
'''


def fake_cli(directory, name, source, **values):
    path = Path(directory) / name
    for key, value in values.items():
        source = source.replace(key, value)
    # A shebang cannot hold the packaged interpreter's path ("Meeting Copilot Capture.app" has
    # spaces), so a sh launcher runs the source with it (MEETONTRACK-115).
    path.with_suffix(".py").write_text(source)
    path.write_text(f'#!/bin/sh\nexec {shlex.quote(PY)} -B {shlex.quote(str(path.with_suffix(".py")))} "$@"\n')
    path.chmod(0o755)
    return path


def codex_call(choice, **options):
    event = '{"type":"thread.started","thread_id":"t1"}\n{"type":"item.completed","item":{"type":"agent_message","text":"OK"}}'
    with patch.object(ai_providers, "_run", return_value=Result(0, event, "")) as run:
        reply = CodexAdapter(lambda: "/fake/codex").call(choice, "prompt", executable="/fake/pkg/bin/codex",
                                                          env={}, timeout=5, **options)
    return reply, run.call_args.args[0]


class CodexDiscoveryTests(unittest.TestCase):
    def test_pages_models_skips_hidden_and_reads_account_and_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_cli(tmp, "codex", FAKE_CODEX, ACCOUNT='{"type": "chatgpt", "planType": "fixture-plan"}')
            found = CodexAdapter(lambda: binary).discover()
        self.assertEqual(found["state"], "available", found)
        self.assertEqual((found["plan"], found["executable"]), ("fixture-plan", str(binary)))
        self.assertEqual([m["id"] for m in found["models"]], ["fixture-a", "fixture-b", "fixture-odd"])
        first, second, odd = found["models"]
        self.assertEqual((first["efforts"], first["speeds"], first["image"]), (["e1", "e2"], [{"id": "tier-x", "label": "Quick"}], True))
        self.assertIsNone(second["image"])  # not reported: unknown, never assumed
        self.assertTrue(odd["problem"])  # no effort list at all: capability unknown

    def test_api_key_account_gets_no_fast_tier_with_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_cli(tmp, "codex", FAKE_CODEX, ACCOUNT='{"type": "apiKey"}')
            first = CodexAdapter(lambda: binary).discover()["models"][0]
        self.assertEqual(first["speeds"], [])
        self.assertIn("sign", first["speed_reason"].lower())

    def test_signed_out_is_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_cli(tmp, "codex", FAKE_CODEX, ACCOUNT="None")
            found = CodexAdapter(lambda: binary).discover()
        self.assertEqual(found["state"], "unavailable")
        self.assertIn("sign", found["reason"].lower())

    def test_missing_binary_hang_and_flood_stop_at_the_deadline(self):
        self.assertEqual(CodexAdapter(lambda: None).discover()["state"], "unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            for source, reason in (("import time\ntime.sleep(30)\n", "respond"), (FLOOD, "")):
                binary = fake_cli(tmp, "codex", source)
                started = time.monotonic()
                with patch.object(ai_providers, "DISCOVERY_TIMEOUT", 1):
                    found = CodexAdapter(lambda: binary).discover()
                self.assertEqual(found["state"], "unavailable")
                self.assertIn(reason, found["reason"])
                self.assertLess(time.monotonic() - started, 5)


class CodexCallTests(unittest.TestCase):
    def test_call_uses_choice_and_a_read_only_profile_without_tools(self):
        reply, args = codex_call({"provider": "codex", "model": "fixture-a", "effort": "e2", "speed": "tier-x"},
                                 keep_session=True)
        self.assertEqual((reply.text, reply.model, reply.session), ("OK", "fixture-a", "t1"))
        self.assertEqual((args[0], args[args.index("-m") + 1]), ("/fake/pkg/bin/codex", "fixture-a"))
        self.assertIn('model_reasoning_effort="e2"', args)
        self.assertIn('service_tier="tier-x"', args)
        self.assertEqual(args[args.index("--ask-for-approval") + 1], "never")
        self.assertIn('default_permissions="meetontrack"', args)
        profile = next(a for a in args if a.startswith("permissions.meetontrack.filesystem="))
        self.assertNotIn('"write"', profile)
        self.assertIn('"/fake/pkg"="read"', profile)  # Codex re-executes its own package
        self.assertNotIn(str(Path.home()) + '"', profile)
        self.assertIn("--ignore-user-config", args)
        self.assertIn("shell_tool", args)
        self.assertNotIn("--ephemeral", args)
        self.assertLess(args.index("-m"), args.index("exec"))

    def test_windows_uses_the_sandbox_set_up_in_codex(self):
        # MEETONTRACK-86: user config is ignored, but only Codex's elevated Windows sandbox can keep
        # reads to the profile; without it Codex refuses to read files at all.
        choice = {"provider": "codex", "model": "fixture-a", "effort": "", "speed": ""}
        with tempfile.TemporaryDirectory() as home, patch.object(ai_providers, "WINDOWS", True), \
                patch.dict(os.environ, {"CODEX_HOME": home}):
            _, args = codex_call(choice, roots=["/repos/one"])
            self.assertFalse(any(a.startswith("windows.sandbox") for a in args))  # nothing set up: Codex decides
            Path(home, "config.toml").write_text('model = "x"\n[windows]\nsandbox = "elevated"\n', encoding="utf-8")
            _, args = codex_call(choice, roots=["/repos/one"])
            self.assertIn('windows.sandbox="elevated"', args)
            self.assertLess(args.index('windows.sandbox="elevated"'), args.index("exec"))
            Path(home, "config.toml").write_text("not = [toml", encoding="utf-8")
            _, args = codex_call(choice)
            self.assertFalse(any(a.startswith("windows.sandbox") for a in args))
        with tempfile.TemporaryDirectory() as home, patch.object(ai_providers, "WINDOWS", False), \
                patch.dict(os.environ, {"CODEX_HOME": home}):
            Path(home, "config.toml").write_text('[windows]\nsandbox = "elevated"\n', encoding="utf-8")
            _, args = codex_call(choice)
            self.assertFalse(any(a.startswith("windows.sandbox") for a in args))  # other systems: unchanged

    def test_roots_are_the_only_extra_readable_paths_and_standard_sends_no_tier(self):
        _, args = codex_call({"provider": "codex", "model": "fixture-a", "effort": "e1", "speed": "standard"},
                             roots=["/repos/one", "/repos/two"])
        profile = next(a for a in args if a.startswith("permissions.meetontrack.filesystem="))
        self.assertIn('"/repos/one"="read"', profile)
        self.assertIn('"/repos/two"="read"', profile)
        self.assertNotIn("shell_tool", args)  # reading repositories needs its tools, inside the profile
        self.assertFalse(any(a.startswith("service_tier") for a in args))
        self.assertIn("--ephemeral", args)

    def test_resume_keeps_the_profile(self):
        _, args = codex_call({"provider": "codex", "model": "fixture-a", "effort": "e1", "speed": "standard"},
                             roots=["/repos/one"], resume="t0")
        self.assertEqual(args[args.index("exec") + 1], "resume")
        self.assertIn('default_permissions="meetontrack"', args)
        self.assertLess(args.index('default_permissions="meetontrack"'), args.index("exec"))

    def test_isolation_on_first_and_resumed_turns_with_and_without_roots(self):
        choice = {"provider": "codex", "model": "fixture-a", "effort": "e1", "speed": "standard"}
        common = ["multi_agent", "apps", "enable_mcp_apps", "skill_search", "skill_mcp_dependency_install", "tool_suggest"]
        for roots in ([], ["/repos/one"]):
            for resume in ("", "t0"):
                with self.subTest(roots=roots, resume=resume):
                    _, args = codex_call(choice, keep_session=True, roots=roots, resume=resume)
                    tail = args[args.index("exec"):]
                    disabled = [name for flag, name in zip(tail, tail[1:]) if flag == "--disable"]
                    self.assertEqual(disabled, ([] if roots else ["shell_tool", "unified_exec"]) + common)
                    self.assertIn('web_search="disabled"', tail)
                    self.assertIn("project_doc_max_bytes=0", tail)
                    self.assertIn("skills.include_instructions=false", tail)


class ClaudeTests(unittest.TestCase):
    def test_initialize_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_cli(tmp, "claude", FAKE_CLAUDE)
            found = ClaudeAdapter(lambda: binary).discover()
        self.assertEqual(found["state"], "available", found)
        self.assertEqual(found["plan"], "Fixture Plan")
        one, plain, vague = found["models"]
        self.assertEqual((one["id"], one["efforts"], [s["id"] for s in one["speeds"]]), ("alias-one", ["lo", "hi"], ["fastMode"]))
        self.assertEqual((plain["efforts"], plain["speeds"], plain["problem"]), ([], [], ""))
        self.assertTrue(plain["speed_reason"])
        self.assertTrue(one["image"])  # Claude models read images via the Read tool
        self.assertTrue(vague["problem"])

    def test_a_claude_code_older_than_restricted_is_unavailable_and_never_started(self):
        """MEETONTRACK-6: the file boundary is --restricted; an older CLI must not run unbounded."""
        for version in ("2.1.303 (Claude Code)", "garbled"):
            with tempfile.TemporaryDirectory() as tmp:
                marker = Path(tmp) / "ran"
                binary = fake_cli(tmp, "claude", FAKE_CLAUDE.replace(
                    "args = sys.argv[1:]\n", f"args = sys.argv[1:]\nopen({str(marker)!r}, 'a').write(repr(args))\n"),
                    **{"9.9.9 (Claude Code)": version})
                found = ClaudeAdapter(lambda: binary).discover()
                self.assertEqual(found["state"], "unavailable", found)
                self.assertIn("Update Claude Code", found["reason"])
                self.assertEqual(marker.read_text(), "['--version']")  # no sign-in check, no session

    def run_call(self, choice, **options):
        stream = "\n".join(json.dumps(x) for x in (
            {"type": "system", "subtype": "init", "model": "reported-model", "session_id": "s1"},
            {"type": "result", "subtype": "success", "is_error": False, "result": "OK", "session_id": "s1"}))
        seen = {}

        def run(argv, prompt, env, timeout, cwd):
            seen.update(argv=argv, prompt=prompt, cwd=cwd, files=sorted(os.listdir(cwd)))
            return Result(0, stream, "")
        with patch.object(ai_providers, "_run", side_effect=run):
            reply = ClaudeAdapter(lambda: "/fake/claude").call(choice, "p", executable="/fake/claude", env={},
                                                                timeout=5, **options)
        return reply, seen

    def test_call_parses_reported_model_and_has_no_tools(self):
        reply, seen = self.run_call({"provider": "claude", "model": "alias-one", "effort": "hi", "speed": "fastMode"})
        args = seen["argv"]
        self.assertEqual((reply.text, reply.model), ("OK", "reported-model"))
        self.assertEqual(args[args.index("--model") + 1], "alias-one")
        self.assertEqual(args[args.index("--effort") + 1], "hi")
        self.assertEqual(json.loads(args[args.index("--settings") + 1]), {"fastMode": True})
        self.assertEqual(args[args.index("--tools") + 1], "")
        self.assertIn("--restricted", args)
        self.assertIn("--no-session-persistence", args)
        self.assertNotEqual(seen["cwd"], str(Path.home()))

    def test_roots_become_add_dirs_and_the_only_file_tools(self):
        _, seen = self.run_call({"provider": "claude", "model": "plain", "effort": "", "speed": ""},
                                roots=["/repos/one", "/repos/two"], keep_session=True)
        args = seen["argv"]
        self.assertEqual([a for a in args if a.startswith("--add-dir")], ["--add-dir=/repos/one", "--add-dir=/repos/two"])
        self.assertEqual(args[args.index("--tools") + 1], "Read,Grep,Glob")
        self.assertIn("--restricted", args)

    def test_screenshot_is_read_from_a_directory_holding_only_a_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "frame.jpg"
            image.write_bytes(b"jpeg")
            (Path(tmp) / "secret.txt").write_text("x")
            _, seen = self.run_call({"provider": "claude", "model": "plain", "effort": "", "speed": ""}, image=image)
        self.assertEqual(seen["files"], ["frame.jpg"])
        self.assertNotEqual(seen["cwd"], tmp)
        self.assertEqual(seen["argv"][seen["argv"].index("--tools") + 1], "Read")
        self.assertNotIn(tmp, seen["prompt"])

    def test_isolation_on_first_and_resumed_turns(self):
        choice = {"provider": "claude", "model": "plain", "effort": "", "speed": ""}
        for options in ({"keep_session": True}, {"resume": "s0", "keep_session": True}):
            _, seen = self.run_call(choice, **options)
            args = seen["argv"]
            for flag in ("--restricted", "--strict-mcp-config", "--setting-sources"):
                self.assertIn(flag, args, options)
            self.assertEqual(args[args.index("--setting-sources") + 1], "")
            self.assertEqual(args[args.index("--tools") + 1], "", options)
            self.assertFalse(any(a.startswith("--add-dir") for a in args))
        self.assertEqual(args[args.index("--resume") + 1], "s0")

    def test_switching_account_changes_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter, config = ClaudeAdapter(lambda: "/fake/claude"), Path(tmp) / ".claude.json"
            env = {"CLAUDE_CONFIG_DIR": tmp}
            config.write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-1", "organizationUuid": "org-1"}}))
            first = adapter.identity(env)
            config.write_text(json.dumps({"oauthAccount": {"accountUuid": "acct-2", "organizationUuid": "org-1"},
                                          "padding": "x"}))
            second = adapter.identity(env)
            keyed = adapter.identity({**env, "ANTHROPIC_API_KEY": "secret-value"})
        self.assertNotEqual(first, second)
        self.assertNotEqual(second, keyed)
        self.assertNotIn("secret-value", keyed)


class AntigravityTests(unittest.TestCase):
    @contextmanager
    def signed_in(self, signed=True):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(os.environ, {"MEETING_COPILOT_AI_WORKDIR": str(Path(tmp) / "cache/ai-workdir")}):
            home = Path(tmp) / "home"
            if signed:
                token = home / AntigravityAdapter.TOKEN
                token.parent.mkdir(parents=True)
                token.write_text(json.dumps({"token": {}, "id_token_email": "person@example.test"}))
            yield Path(tmp), {"HOME": str(home), "PATH": os.environ.get("PATH", "")}

    def test_models_are_listed_and_every_purpose_is_available(self):
        with self.signed_in() as (tmp, env):
            binary = fake_cli(tmp, "agy", FAKE_AGY)
            adapter = AntigravityAdapter(lambda: binary)
            found = adapter.discover(env)
            self.assertEqual([(m["id"], m["label"], m["efforts"]) for m in found["models"]],
                             [("fam-one", "Fam One", ["lo", "hi"]), ("solo", "Solo Model", [])])
            self.assertEqual((found["state"], found["needs_sign_in"]), ("available", False))
            path = tmp / "config.json"
            path.write_text(json.dumps({"ai": {"choice": {"provider": "antigravity", "model": "solo", "effort": "",
                                                          "speed": ""}}}))
            service = AIService(path, env, adapters=[adapter])
            states = {purpose: service.status(purpose)["state"] for purpose in ai_providers.PURPOSES}
        self.assertEqual(states.pop("frame_relevance"), "unavailable")  # agy reads no files, so no screenshots
        for purpose in ai_providers.RECORDER_TASKS:  # the Mac recorder runs agy (MEETONTRACK-106); Windows does not
            self.assertEqual(states.pop(purpose), "unavailable" if ai_providers.WINDOWS else "ready", purpose)
        self.assertEqual(set(states.values()), {"ready"})

    @unittest.skipUnless(ai_providers.MACOS or ai_providers.WINDOWS, "agy sign-in opens a window only on macOS and Windows")
    def test_without_a_saved_sign_in_it_asks_for_one_without_running_agy(self):
        with self.signed_in(False) as (tmp, env):
            binary = fake_cli(tmp, "agy", "raise SystemExit('agy must not run')")
            found = AntigravityAdapter(lambda: binary).discover(env)
        self.assertEqual((found["state"], found["needs_sign_in"]), ("unavailable", True))

    def test_call_runs_isolated_strict_and_leaves_no_meeting_text(self):
        with self.signed_in() as (tmp, env):
            binary = fake_cli(tmp, "agy", FAKE_AGY_CALL)
            adapter = AntigravityAdapter(lambda: binary)
            home = tmp / "cache/antigravity"
            left = lambda: sorted(str(path.relative_to(home)) for path in home.rglob("*") if not path.is_dir())
            clean = [".gemini/antigravity-cli/antigravity-oauth-token", ".gemini/antigravity-cli/settings.json"]
            choice = {"provider": "antigravity", "model": "fam-one", "effort": "hi", "speed": ""}
            env = {**env, "AGY_ACCOUNT": "other", "ANTIGRAVITY_PROJECT_ID": "p", "GEMINI_API_KEY": "k"}
            reply = adapter.call(choice, "/plan hello", executable=str(binary), env=env, timeout=20, keep_session=True)
            seen = json.loads(reply.text)
            self.assertEqual(seen["args"][seen["args"].index("--model") + 1], "fam-one-hi")
            for flag in ("--sandbox", "--disable-slash-commands"):
                self.assertIn(flag, seen["args"])
            self.assertNotIn("/plan hello", seen["args"])  # the prompt goes through stdin
            self.assertEqual(seen["rules"]["toolPermission"], "strict")
            self.assertEqual(set(seen["rules"]["permissions"]["deny"]), {"command(*)", "read_url(*)"})
            self.assertNotIn("allow", seen["rules"]["permissions"])
            self.assertEqual(Path(seen["cwd"]).resolve(), (tmp / "cache/ai-workdir").resolve())
            self.assertFalse({"AGY_ACCOUNT", "ANTIGRAVITY_PROJECT_ID", "GEMINI_API_KEY"} & set(seen["env"]))
            self.assertEqual(reply.session, "")  # no sessions: nothing is kept to resume
            self.assertEqual(left(), clean)  # conversations, brain, history and summaries are gone
            web = json.loads(adapter.call(choice, "p", executable=str(binary), env=env, timeout=20, web=True).text)
            self.assertEqual(web["rules"]["permissions"]["allow"], ["read_url(*)"])
            self.assertEqual(left(), clean)
            with self.assertRaisesRegex(RuntimeError, r"blocked action \(write_file\)"):
                adapter.call(choice, "write a file", executable=str(binary), env=env, timeout=20)
            with self.assertRaises(AIChoiceError):
                adapter.call(choice, "p", executable=str(binary), env=env, timeout=20, roots=[str(tmp)])

            def crash(argv, prompt, run_env, timeout, cwd):
                (Path(run_env["HOME"]) / ".gemini/antigravity-cli/conversations").mkdir(parents=True)
                (Path(run_env["HOME"]) / ".gemini/antigravity-cli/conversations/c2.db").write_text("meeting data")
                raise RuntimeError("AI_NETWORK: x")
            with patch.object(ai_providers, "_invoke", crash), self.assertRaises(RuntimeError):
                adapter.call(choice, "p", executable=str(binary), env=env, timeout=20)
            self.assertEqual(left(), clean)  # wiped even when the call fails
        self.assertFalse((Path(env["HOME"]) / ".gemini/antigravity-cli/settings.json").exists())  # theirs untouched

    def test_a_link_to_the_previous_account_is_replaced_or_the_call_refused(self):
        with self.signed_in() as (tmp, env):
            adapter = AntigravityAdapter(lambda: "/fake/agy")
            choice = {"provider": "antigravity", "model": "solo", "effort": "", "speed": ""}
            old = tmp / "account-a-token"
            old.write_text("{}")
            link = tmp / "cache/antigravity" / AntigravityAdapter.TOKEN
            link.parent.mkdir(parents=True)
            link.symlink_to(old)
            token = Path(env["HOME"]) / AntigravityAdapter.TOKEN
            runs = []
            invoke = lambda argv, prompt, run_env, timeout, cwd: runs.append(1) or Result(1, "", "stop")
            with patch.object(ai_providers, "_invoke", invoke), \
                    patch.object(Path, "unlink", side_effect=PermissionError("in use")):
                with self.assertRaisesRegex(RuntimeError, "^AI_FAILED: Antigravity could not use the current sign-in"):
                    adapter.call(choice, "p", executable="/fake/agy", env=env, timeout=5)
            self.assertEqual(runs, [], "never run under the previous account")
            with patch.object(ai_providers, "_invoke", invoke), self.assertRaises(RuntimeError):
                adapter.call(choice, "p", executable="/fake/agy", env=env, timeout=5)
            self.assertEqual(runs, [1])
            self.assertTrue(os.path.samefile(link, token))

    def test_waiting_for_another_call_uses_up_the_same_time_budget(self):
        with self.signed_in() as (tmp, env):
            adapter = AntigravityAdapter(lambda: "/fake/agy")
            choice = {"provider": "antigravity", "model": "solo", "effort": "", "speed": ""}
            budgets = []
            invoke = lambda argv, prompt, run_env, timeout, cwd: budgets.append(timeout) or Result(1, "", "stop")
            with patch.object(ai_providers, "_invoke", invoke):
                with ai_providers.RUN_LOCK:
                    started = time.monotonic()
                    with self.assertRaisesRegex(RuntimeError, "^AI_NETWORK:"):
                        adapter.call(choice, "p", executable="/fake/agy", env=env, timeout=0.2)
                    self.assertLess(time.monotonic() - started, 2)
                self.assertEqual(budgets, [])
                with self.assertRaises(RuntimeError):
                    adapter.call(choice, "p", executable="/fake/agy", env=env, timeout=5)
            self.assertTrue(0 < budgets[0] <= 5)
            self.assertFalse(ai_providers.RUN_LOCK.locked())

    def test_signed_out_call_asks_for_sign_in(self):
        with self.signed_in(False) as (tmp, env):
            with self.assertRaisesRegex(RuntimeError, "^AI_LOGIN:"):
                AntigravityAdapter(lambda: "/fake/agy").call({"model": "solo", "effort": ""}, "p",
                                                              executable="/fake/agy", env=env, timeout=5)


class BinaryLookupTests(unittest.TestCase):
    def test_codex_lookup_uses_the_list_shared_with_swift(self):
        listed = json.loads((WEB / "tool_locations.json").read_text())["codex"]
        self.assertIn("/Applications/ChatGPT.app/Contents/Resources/codex", listed)
        candidates = [str(path) for path in ai_providers.CODEX.candidates() if path]
        for place in listed:
            self.assertIn(os.path.expanduser(place), candidates)

    def test_every_copy_on_path_and_the_codex_desktop_app_are_candidates(self):
        """MEETONTRACK-250: an old shim first on PATH hid the Codex desktop app's newer CLI on Windows."""
        with tempfile.TemporaryDirectory() as root:
            old, new, app = Path(root, "old"), Path(root, "new"), Path(root, "OpenAI/Codex/bin/5449c1f0/codex.exe")
            for folder in (old, new, app.parent):
                folder.mkdir(parents=True)
            for tool in (old / "codex", new / "codex", app):
                tool.write_text("")
                tool.chmod(0o755)
            env = {"PATH": os.pathsep.join([str(old), str(new)]), "LOCALAPPDATA": root}
            with patch.dict(os.environ, env), patch.object(ai_providers, "WINDOWS", True):
                candidates = [str(path) for path in ai_providers.CODEX.candidates() if path]
        for tool in (old / "codex", new / "codex", app):
            self.assertIn(str(tool), candidates)


class MemoryStore:
    def __init__(self): self.value = ""
    def get(self): return self.value
    def set(self, value): self.value = value
    def delete(self): self.value = ""


class ApiKeyTests(unittest.TestCase):
    """MEETONTRACK-7: OpenAI-compatible providers, models read with the person's key."""
    def test_windows_recorder_can_use_key_and_custom_adapters(self):
        import runpy
        from types import SimpleNamespace

        # The platform flag is evaluated when the adapter class is defined.
        with patch.dict(sys.modules, os=SimpleNamespace(name="nt")):
            windows = runpy.run_path(ai_providers.__file__)
        self.assertTrue(windows["ApiKeyAdapter"].recorder)
        self.assertTrue(windows["CustomApiAdapter"].recorder)

    def test_key_models_chat_and_a_kept_conversation(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def reply(self, payload, status=200):
                body = json.dumps(payload).encode(); self.send_response(status); self.end_headers(); self.wfile.write(body)
            def do_GET(self):
                if self.headers.get("Authorization") != "Bearer good":
                    return self.reply({"error": "bad key"}, 401)
                self.reply({"data": [{"id": "chat-b"}, {"id": "text-embedding-x"}, {"id": "chat-a", "name": "Chat A",
                            "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}},
                            {"id": "painter", "architecture": {"output_modalities": ["image"]}}]})
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append(body)
                self.reply({"model": body["model"], "choices": [{"message": {"content": f"OK {len(body['messages'])}"}}]})
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            adapter = ApiKeyAdapter("demo", "Demo", f"http://127.0.0.1:{httpd.server_port}/v1/", MemoryStore())
            self.assertTrue(adapter.discover()["needs_key"])
            adapter.set_key("wrong")
            found = adapter.discover()
            self.assertEqual((found["state"], found["needs_key"]), ("unavailable", True))
            before = adapter.identity()
            adapter.set_key(" good ")
            self.assertNotEqual(adapter.identity(), before)  # a new key is discovered again
            found = adapter.discover()
            self.assertEqual([(m["id"], m["label"], m["image"]) for m in found["models"]],
                             [("chat-a", "Chat A", True), ("chat-b", "chat-b", None)])
            choice = {"provider": "demo", "model": "chat-a", "effort": "", "speed": ""}
            first = adapter.call(choice, "hi", timeout=5, rules="be brief", keep_session=True)
            second = adapter.call(choice, "again", timeout=5, resume=first.session)
            self.assertEqual((first.text, second.text, second.session), ("OK 2", "OK 4", first.session))
            self.assertEqual(seen[-1]["messages"][0], {"role": "system", "content": "be brief"})
            with self.assertRaises(AIChoiceError):
                adapter.call(choice, "x", timeout=5, roots=("/repo",))
        finally:
            httpd.shutdown(); httpd.server_close()

    def test_custom_provider_is_chosen_by_its_base_url_without_a_key(self):  # MEETONTRACK-255
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def do_GET(self):
                body = json.dumps({"data": [{"id": "local-llama"}]} if "Authorization" not in self.headers
                                  else {"error": "no key expected"}).encode()
                self.send_response(200 if self.path == "/v1/models" else 404); self.end_headers(); self.wfile.write(body)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "config.json"
            config.write_text(json.dumps({"ai": {"choice": {"provider": "codex"}}, "other": 1}))
            adapter = CustomApiAdapter(MemoryStore(), config)
            try:
                self.assertTrue(adapter.discover()["needs_base_url"])
                for bad in ("ftp://host/v1", "http://user:pw@host/v1", "localhost:4000"):
                    with self.assertRaises(ValueError):
                        adapter.set_base_url(bad)
                adapter.set_base_url(f"http://127.0.0.1:{httpd.server_port}/v1/")
                found = adapter.discover()
                self.assertEqual([m["id"] for m in found["models"]], ["local-llama"])
                saved = json.loads(config.read_text())
                self.assertEqual((saved["other"], saved["ai"]["choice"], saved["ai"]["custom_base_url"]),
                                 (1, {"provider": "codex"}, f"http://127.0.0.1:{httpd.server_port}/v1"))
            finally:
                httpd.shutdown(); httpd.server_close()


CTX = {"model_info": {"general.architecture": "a1", "a1.context_length": 8192}}


class OllamaTests(unittest.TestCase):
    def test_not_running_is_unavailable(self):
        found = OllamaAdapter("http://127.0.0.1:9").discover()
        self.assertEqual(found["state"], "unavailable")
        self.assertIn("not running", found["reason"])

    @contextmanager
    def server(self, show, delay=0.0):
        chats = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass
            def reply(self, payload, status=200):
                body = json.dumps(payload).encode(); self.send_response(status); self.end_headers(); self.wfile.write(body)
            def do_GET(self): self.reply({"models": [{"name": "local-a"}, {"name": "local-b"}, {"name": "local-c"}]})
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/api/show":
                    time.sleep(delay)
                    answer = show.get(body["model"])
                    return self.reply(answer) if answer is not None else self.reply({"error": "boom"}, 500)
                chats.append(body)
                self.reply({"model": body["model"], "message": {"content": f"OK {body.get('think')} {len(body['messages'])}"}})
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            yield OllamaAdapter(f"http://127.0.0.1:{httpd.server_port}"), chats
        finally:
            httpd.shutdown(); httpd.server_close()

    def test_thinking_vision_and_isolated_failures(self):
        show = {"local-a": {**CTX, "thinking": {"values": ["t1", "t2"]}, "capabilities": ["completion", "vision"]},
                "local-b": {**CTX, "thinking": {"values": [False]}, "capabilities": ["completion"]}}
        with self.server(show) as (adapter, _):
            found = adapter.discover()
        a, b, c = found["models"]
        self.assertEqual((a["efforts"], a["image"], b["efforts"], b["image"]), (["t1", "t2"], True, [], False))
        self.assertTrue(c["problem"])  # one model failing does not hide the others
        self.assertEqual(found["state"], "available")

    def test_thinking_without_levels_is_unknown_not_none(self):
        show = {"local-a": {**CTX, "capabilities": ["completion", "thinking"]},
                "local-b": {**CTX, "thinking": {}, "capabilities": ["completion"]},
                "local-c": {**CTX, "capabilities": ["completion"]}}
        with self.server(show) as (adapter, _):
            a, b, c = adapter.discover()["models"]
        self.assertIn("levels", a["problem"])
        self.assertIn("levels", b["problem"])
        self.assertEqual((c["problem"], c["efforts"]), ("", []))
        state, _ = ai_providers.choice_problem({"state": "available", "models": [a]},
                                               {"provider": "ollama", "model": "local-a", "effort": "", "speed": ""})
        self.assertEqual(state, "unavailable")

    def test_embedding_only_or_unknown_context_is_not_offered(self):
        show = {"local-a": {**CTX, "capabilities": ["embedding"]},
                "local-b": {"capabilities": ["completion"]},
                "local-c": {**CTX, "capabilities": ["completion"]}}
        with self.server(show) as (adapter, _):
            a, b, c = adapter.discover()["models"]
        self.assertIn("completion", a["problem"])
        self.assertIn("context length", b["problem"])
        self.assertEqual(c["problem"], "")
        for model in (a, b):
            state, _ = ai_providers.choice_problem({"state": "available", "models": [model]},
                                                   {"provider": "ollama", "model": model["id"], "effort": "", "speed": ""})
            self.assertEqual(state, "unavailable")

    def test_context_is_sized_and_history_trimmed_never_cut(self):
        small = {"model_info": {"general.architecture": "a1", "a1.context_length": 4096 + 100}}
        choice = {"provider": "ollama", "model": "local-a", "effort": "", "speed": ""}
        with self.server({"local-a": small, "local-b": {"capabilities": ["completion"]}}) as (adapter, chats):
            first = adapter.call(choice, "x" * 30, timeout=5, rules="r" * 10, keep_session=True)
            second = adapter.call(choice, "y" * 30, timeout=5, resume=first.session, keep_session=True)
            adapter.call(choice, "z" * 30, timeout=5, resume=second.session, keep_session=True)
            with self.assertRaises(RuntimeError):
                adapter.call(choice, "w" * 101, timeout=5)
            with self.assertRaises(RuntimeError):  # the rules plus the prompt cannot fit: rejected, not cut
                adapter.call(choice, "v" * 95, timeout=5, resume=second.session, keep_session=True)
            with self.assertRaises(AIChoiceError):
                adapter.call({**choice, "model": "local-b"}, "p", timeout=5)
        self.assertEqual(chats[0]["options"]["num_ctx"], 40 + 4096)
        # the oldest turn no longer fits: dropped whole; the session rules stay as the system message
        self.assertEqual([(m["role"], m["content"]) for m in chats[2]["messages"]],
                         [("system", "r" * 10), ("assistant", "OK None 2"), ("user", "y" * 30),
                          ("assistant", "OK None 4"), ("user", "z" * 30)])
        self.assertLessEqual(chats[2]["options"]["num_ctx"], 4096 + 100)
        self.assertEqual(len(chats), 3)

    def test_an_old_meeting_snapshot_makes_room_the_rules_stay(self):
        # MEETONTRACK-50: the first question carries a long transcript; on a small context the
        # next question must drop that snapshot, not be rejected because it was pinned.
        small = {"model_info": {"general.architecture": "a1", "a1.context_length": 4096 + 100}}
        choice = {"provider": "ollama", "model": "local-a", "effort": "", "speed": ""}
        with self.server({"local-a": small}) as (adapter, chats):
            first = adapter.call(choice, "s" * 80, timeout=5, rules="RULES", keep_session=True)
            adapter.call(choice, "q" * 60, timeout=5, resume=first.session, keep_session=True)
        sent = chats[-1]["messages"]
        self.assertEqual(sent[0], {"role": "system", "content": "RULES"})
        self.assertNotIn("s" * 80, [m["content"] for m in sent])
        self.assertEqual(sent[-1]["content"], "q" * 60)

    def test_context_counts_wide_scripts_by_their_bytes(self):
        # MEETONTRACK-8: a CJK character may take several tokens; Latin and Cyrillic take one at most.
        context = OllamaAdapter.REPLY_TOKENS + 100
        self.assertEqual(OllamaAdapter.fit(None, [], "ж" * 100, context)[1], context)
        with self.assertRaises(RuntimeError):
            OllamaAdapter.fit(None, [], "漢" * 40, context)

    def test_history_cap_keeps_the_session_rules(self):
        choice = {"provider": "ollama", "model": "local-a", "effort": "", "speed": ""}
        with self.server({"local-a": CTX}) as (adapter, chats), patch.object(OllamaAdapter, "HISTORY", 4):
            session = adapter.call(choice, "hello", timeout=5, rules="RULES", keep_session=True).session
            for turn in range(5):
                adapter.call(choice, f"q{turn}", timeout=5, resume=session, keep_session=True)
        sent = chats[-1]["messages"]
        self.assertEqual(sent[0], {"role": "system", "content": "RULES"})
        self.assertEqual([m["content"] for m in sent[1:]][-1], "q4")
        self.assertEqual(len(sent), 1 + 4 + 1)  # rules + capped turns + the new prompt

    def test_one_budget_for_all_model_probes(self):
        show = {name: {"capabilities": ["completion"]} for name in ("local-a", "local-b", "local-c")}
        with self.server(show, delay=0.6) as (adapter, _), patch.object(ai_providers, "DISCOVERY_TIMEOUT", 1):
            started = time.monotonic()
            found = adapter.discover()
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertTrue(found["models"][-1]["problem"])

    def test_chat_keeps_its_own_history_and_reads_no_files(self):
        choice = {"provider": "ollama", "model": "local-a", "effort": "t2", "speed": ""}
        with self.server({"local-a": CTX}) as (adapter, chats):
            first = adapter.call(choice, "one", timeout=5, keep_session=True)
            second = adapter.call(choice, "two", timeout=5, resume=first.session, keep_session=True)
            fresh = adapter.call(choice, "three", timeout=5)
            with self.assertRaises(AIChoiceError):
                adapter.call(choice, "p", timeout=5, roots=["/repos/one"])
        self.assertEqual((first.text, second.text, fresh.text), ("OK t2 1", "OK t2 3", "OK t2 1"))
        self.assertEqual(second.session, first.session)
        self.assertEqual([m["content"] for m in chats[1]["messages"]], ["one", "OK t2 1", "two"])
        self.assertEqual(fresh.session, "")


class FakeAdapter:
    name, label, reads_files = "fake", "Fake", True

    def __init__(self, state="available"):
        self.state, self.calls, self.discoveries, self.version = state, [], 0, "v1"

    def identity(self, env=None):
        return self.version

    def discover(self, env=None):
        self.discoveries += 1
        if self.state != "available":
            return {"provider": self.name, "label": self.label, "state": "unavailable", "reason": "fixture offline", "models": []}
        return {"provider": self.name, "label": self.label, "state": "available", "reason": "",
                "executable": f"/fake/{self.version}", "models": [
                    ai_providers._model("m1", "M1", ["x", "y"], [{"id": "quick", "label": "Quick"}], image=True),
                    ai_providers._model("m2", "M2", [], [], "no tiers", image=False),
                    ai_providers._model("m3", "M3", problem="fixture schema unknown")]}

    def call(self, choice, prompt, **options):
        self.calls.append((choice, prompt, options))
        return ai_providers.Reply("READY", choice["model"] + "-reported", "")


@contextmanager
def chosen_codex(directory, server):
    """A real CodexAdapter with fixture discovery and a saved choice, patched into server.AI."""
    adapter = CodexAdapter(lambda: "/fake/codex")
    offered = {"provider": "codex", "label": "Codex", "state": "available", "reason": "", "executable": "/fake/codex",
               "models": [ai_providers._model("fixture-model", "F", ["fixture-effort"], [], "none")]}
    service = AIService(Path(directory) / "config.json", {}, adapters=[adapter])
    with patch.object(adapter, "discover", return_value=offered), patch.object(adapter, "identity", return_value="id"), \
            patch.object(server, "AI", service):
        service.save({"provider": "codex", "model": "fixture-model", "effort": "fixture-effort", "speed": ""})
        yield service


M1 = {"provider": "fake", "model": "m1", "effort": "y", "speed": "quick"}
M2 = {"provider": "fake", "model": "m2", "effort": "", "speed": ""}


class SettingsStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "config.json"
        self.adapter = FakeAdapter()
        self.service = AIService(self.path, {}, adapters=[self.adapter])

    def write(self, choice):
        self.path.write_text(json.dumps({"ai": {"choice": choice}}))

    def test_missing_or_partial_choice_needs_choice_and_call_refuses(self):
        self.assertEqual(self.service.status("summary_rewrite")["state"], "needs_choice")
        with self.assertRaises(AIChoiceError) as raised:
            self.service.run("summary_rewrite", "p")
        self.assertEqual(raised.exception.state, "needs_choice")
        self.assertTrue(str(raised.exception).startswith("AI_CHOICE"))
        self.write({"provider": "fake", "model": "m1"})  # e.g. migrated without effort and speed
        status = self.service.status("summary")
        self.assertEqual(status["state"], "needs_choice")
        self.assertIn("effort", status["reason"])

    def test_speed_and_effort_must_be_chosen_explicitly(self):
        for choice, state in (({**M1, "speed": ""}, "needs_choice"), ({**M1, "effort": ""}, "needs_choice"),
                              ({**M1, "speed": "standard"}, "ready"), (M1, "ready"),
                              ({**M2, "speed": "standard"}, "needs_choice"),
                              ({"provider": "fake", "model": "m3", "effort": "", "speed": ""}, "unavailable")):
            with self.subTest(choice=choice):
                self.write(choice)
                self.assertEqual(self.service.status("live_translation")["state"], state)

    def test_screenshots_need_a_model_reported_to_accept_images(self):
        self.write(M2)
        self.assertIn("images", self.service.status("frame_relevance")["reason"])
        self.write(M1)
        self.assertEqual(self.service.status("frame_relevance")["state"], "ready")

    def test_a_task_the_choice_cannot_do_is_unavailable_alone(self):
        """One choice, no image input: screenshots alone are unavailable with the reason; every
        other task is ready and runs on that choice, nothing falls back to another model."""
        self.service.save(M2)
        statuses = self.service.status_all()
        self.assertEqual(statuses.pop("frame_relevance")["state"], "unavailable")
        self.assertIn("screenshots are not analysed", self.service.status("frame_relevance")["reason"])
        self.assertEqual({purpose: status["state"] for purpose, status in statuses.items()},
                         dict.fromkeys(statuses, "ready"))
        self.assertEqual(self.service.status()["state"], "ready")
        with self.assertRaises(AIChoiceError):
            self.service.run("frame_relevance", "p")
        self.assertEqual(self.adapter.calls, [])
        self.service.run("live_translation", "p")
        self.assertEqual(self.adapter.calls[-1][0], M2)

    def test_every_task_resolves_to_the_one_choice(self):
        self.service.save(M1)
        tickets = self.service.tickets()
        self.assertEqual(set(tickets), set(ai_providers.PURPOSES))
        self.assertEqual({ticket.choice["model"] for ticket in tickets.values()}, {"m1"})
        self.assertEqual(len({ticket.key for ticket in tickets.values()}), 1)

    def test_save_preserves_other_sections_and_writes_private_files(self):
        swift_written = {"auto_record": {"enabled": True, "min_duration_seconds": 30},
                         "live_transcription": {"enabled": False}, "recordings_dir": "~/x", "unknown": [1, 2.5, None]}
        self.path.write_text(json.dumps(swift_written, indent=2, sort_keys=True))
        self.path.chmod(0o644)
        self.service.save(M1)
        saved = json.loads(self.path.read_text())
        self.assertEqual({k: v for k, v in saved.items() if k != "ai"}, swift_written)
        self.assertEqual(saved["ai"], {"choice": M1})
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.service.save(M2)
        self.assertEqual(json.loads(self.path.read_text())["ai"], {"choice": M2})

    def test_shared_config_contract_with_swift_writer(self):
        """fixture_shared_config.json is shaped like Swift Config.write output (sorted keys,
        pretty-printed, escaped slashes). Python must keep every key outside `ai` and must
        leave the other purposes alone; the schema lists every purpose and choice key."""
        fixture = json.loads((WEB / "fixture_shared_config.json").read_text())
        self.path.write_text(json.dumps(fixture))
        self.service.save(M2)
        saved = json.loads(self.path.read_text())
        self.assertEqual({k: v for k, v in saved.items() if k != "ai"}, {k: v for k, v in fixture.items() if k != "ai"})
        self.assertEqual(saved["ai"]["choice"], M2)
        self.assertEqual(saved["ai"]["purposes"], fixture["ai"]["purposes"])  # not ours any more, kept untouched
        if WEB.parent.name == "payload":  # the app ships web/ without the repository docs
            self.skipTest("docs/config.schema.json is checked in the repository, not in the package")
        schema = json.loads((WEB.parents[1] / "docs/config.schema.json").read_text())
        keys = set(schema["$defs"]["choice"]["properties"])
        self.assertEqual(keys, set(ai_providers.CHOICE_KEYS))
        self.assertEqual(schema["properties"]["ai"]["properties"]["choice"], {"$ref": "#/$defs/choice"})
        self.assertEqual(set(saved["ai"]["choice"]), keys)  # Python always writes a complete choice
        self.assertEqual(set(schema["$defs"]["task"]["enum"]), set(ai_providers.PURPOSES))

    def test_malformed_config_is_never_overwritten(self):
        self.path.write_text("{not json")
        with self.assertRaises(ValueError):
            self.service.save(M2)
        self.assertEqual(self.path.read_text(), "{not json")

    def test_rejects_choices_the_provider_does_not_offer(self):
        for bad in ({**M2, "model": "absent"}, {**M1, "effort": ""}, {**M1, "effort": "z"},
                    {**M2, "speed": "quick"}, {**M2, "provider": "nobody"}, {**M1, "speed": ""}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.service.save(bad)

    def test_stored_choice_no_longer_offered_is_unavailable_with_reason(self):
        self.write({**M2, "model": "gone"})
        status = self.service.status("frame_relevance")
        self.assertEqual(status["state"], "unavailable")
        self.assertIn("gone", status["reason"])
        with self.assertRaisesRegex(AIChoiceError, "AI_UNAVAILABLE"):
            self.service.run("frame_relevance", "p")
        offline = AIService(self.path, {}, adapters=[FakeAdapter("down")])
        self.write(M2)
        self.assertIn("fixture offline", offline.status("live_translation")["reason"])

    def test_run_routes_choice_to_the_discovered_executable_and_caches_discovery(self):
        self.service.save({**M1, "effort": "x"})
        reply = self.service.run("live_analysis", "hello", roots=["/r"])
        self.service.run("live_analysis", "again")
        self.assertEqual(reply.model, "m1-reported")
        self.assertEqual(self.adapter.calls[0][0]["effort"], "x")
        self.assertEqual(self.adapter.calls[0][2]["roots"], ["/r"])
        self.assertEqual(self.adapter.calls[0][2]["executable"], "/fake/v1")
        self.assertEqual(self.adapter.discoveries, 1)

    def test_executable_change_rediscovers_and_changes_the_key(self):
        self.service.save(M1)
        before = self.service.resolve("live_analysis")
        self.adapter.version = "v2"
        after = self.service.resolve("live_analysis")
        self.assertEqual(self.adapter.discoveries, 2)
        self.assertNotEqual(before.key, after.key)
        self.assertEqual(after.executable, "/fake/v2")

    def test_a_ticket_is_a_snapshot(self):
        self.service.save(M1)
        ticket = self.service.resolve("live_analysis")
        self.service.save(M2)
        self.service.run("live_analysis", "p", ticket=ticket)
        self.assertEqual(self.adapter.calls[-1][0], M1)

    def test_concurrent_threads_do_not_lose_updates(self):
        names = [f"t{n}" for n in range(18)]
        threads = [threading.Thread(target=self.service.settings._update, args=(lambda s, n=n: s.__setitem__(n, 1),))
                   for n in names]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(set(json.loads(self.path.read_text())["ai"]), set(names))

    def test_processes_python_and_native_style_writers_do_not_lose_updates(self):
        """A native-style writer (the Swift protocol: flock on config.json.lock held across
        read-modify-replace) and the Python writer, in separate processes, at once."""
        python_writer = textwrap.dedent(f"""
            import sys; sys.path.insert(0, {str(WEB)!r})
            from ai_providers import AISettings
            settings = AISettings(sys.argv[1])
            for n in range(15):
                settings._update(lambda section: section.__setitem__(f"p{{sys.argv[2]}}_{{n}}", 1))
        """)
        native_writer = textwrap.dedent("""
            import fcntl, json, os, sys, tempfile, time
            path = sys.argv[1]
            for n in range(15):
                fd = os.open(path + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
                fcntl.flock(fd, fcntl.LOCK_EX)
                try:
                    data = json.load(open(path)) if os.path.exists(path) else {}
                    time.sleep(0.002)
                    data[f"native{sys.argv[2]}_{n}"] = n
                    handle, temp = tempfile.mkstemp(dir=os.path.dirname(path))
                    os.fchmod(handle, 0o600)
                    with os.fdopen(handle, "w") as stream:
                        json.dump(data, stream)
                    os.replace(temp, path)
                finally:
                    os.close(fd)
        """)
        workers = [subprocess.Popen([PY, "-c", source, str(self.path), str(n)])
                   for n in range(3) for source in (python_writer, native_writer)]
        self.assertEqual([w.wait(60) for w in workers], [0] * len(workers))
        saved = json.loads(self.path.read_text())
        self.assertEqual(len(saved["ai"]), 45)
        self.assertEqual(len([k for k in saved if k.startswith("native")]), 45)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)


class MigrationTests(unittest.TestCase):
    """`ai.choice` is carried over once from the per-task choices (and the legacy summary
    settings); the cases are shared with the Swift tests (fixture_ai_choice_migration.json)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "config.json"

    def test_shared_cases(self):
        cases = json.loads((WEB / "fixture_ai_choice_migration.json").read_text())
        for case in cases:
            with self.subTest(case["name"]):
                self.assertEqual(ai_providers.migrated_choice(case["config"]), case["choice"])

    def test_the_owner_file_shape_adopts_live_analysis_once_and_keeps_purposes(self):
        owner = {"provider": "codex", "model": "fixture-sol", "effort": "high", "speed": "standard"}
        data = {"ai": {"purposes": {"live_analysis": owner, "summary": {"provider": "claude", "model": "x"}}},
                "summary": {"backend": "claude-cli", "model": "x"}, "recordings_dir": "~/r"}
        self.path.write_text(json.dumps(data))
        settings = ai_providers.AISettings(self.path)
        self.assertEqual(settings.choice(), owner)
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved["ai"]["choice"], owner)
        self.assertEqual(saved["ai"]["purposes"], data["ai"]["purposes"])
        self.assertEqual({k: v for k, v in saved.items() if k != "ai"}, {k: v for k, v in data.items() if k != "ai"})
        # once: afterwards purposes are not read, even when they change
        saved["ai"]["purposes"]["live_analysis"] = {**owner, "model": "other"}
        self.path.write_text(json.dumps(saved))
        self.assertEqual(settings.choice(), owner)

    def test_legacy_backend_feeds_a_partial_choice_that_needs_effort_and_speed(self):
        self.path.write_text(json.dumps({"summary": {"backend": "codex-cli", "openai_model": "picked"}}))
        service = AIService(self.path, {}, adapters=[FakeAdapter()])
        status = service.status("summary")
        self.assertEqual((status["state"], status["choice"]), ("needs_choice", {"provider": "codex", "model": "picked"}))
        self.assertEqual(json.loads(self.path.read_text())["ai"]["choice"], {"provider": "codex", "model": "picked"})

    def test_no_default_when_keys_are_missing(self):
        for data in ({}, {"ai": {}}, {"ai": {"choice": {}}}, {"ai": {"choice": {"provider": "fake"}}},
                     {"ai": {"choice": {"provider": "fake", "model": "m2", "effort": ""}}},
                     {"ai": {"purposes": {"live_analysis": {"provider": "fake", "model": "m2"}}}}):
            with self.subTest(data=data):
                self.path.write_text(json.dumps(data))
                adapter = FakeAdapter()
                service = AIService(self.path, {}, adapters=[adapter])
                self.assertEqual({s["state"] for s in service.status_all().values()}, {"needs_choice"})
                self.assertEqual(adapter.discoveries, 0)
                with self.assertRaises(AIChoiceError):
                    service.run("live_analysis", "p")
                self.assertEqual(adapter.calls, [])

    def test_a_choice_saved_meanwhile_is_never_overwritten_by_the_migration(self):
        mine = {"provider": "fake", "model": "m2", "effort": "", "speed": ""}
        self.path.write_text(json.dumps({"ai": {"purposes": {"live_analysis": M1}}}))
        settings = ai_providers.AISettings(self.path)
        real_update = settings._update

        def racing(change):
            settings._update = real_update
            settings.set_choice(mine)  # another writer gets in before the migration's write
            return real_update(change)
        settings._update = racing
        self.assertEqual(settings.choice(), mine)
        self.assertEqual(json.loads(self.path.read_text())["ai"]["choice"], mine)


class SessionOwnershipTests(unittest.TestCase):
    def test_a_session_is_resumed_only_by_the_choice_that_opened_it(self):
        import server
        with tempfile.TemporaryDirectory() as tmp, chosen_codex(tmp, server):
            current = server.AI.resolve("live_analysis").key
            for key, expected in (("another-choice", ""), (current, "old-thread")):
                session = server.CodexSession(Path(tmp) / "s.json")
                session.thread_id, session.thread_key = "old-thread", key
                session.folder_generation = server.LOCAL_CONTEXT.generation()
                session.google_generation = server.GOOGLE_CONTEXT._generation
                seen = []
                def model(prompt, planning=False):
                    seen.append((session.thread_id, session._ticket.key, session._roots))
                    return "answer"
                with patch.object(session, "_run_ai", side_effect=model), \
                     patch.object(server.GOOGLE_CONTEXT, "augment", return_value=""), \
                     patch.object(server.LOCAL_CONTEXT, "augment", return_value=""):
                    session.ask("q", "", "m", "", {"repositories": [{"name": "r", "path": "/repos/r"}]})
                self.assertEqual(seen[-1], (expected, current, ["/repos/r"]))

    def test_answers_read_only_the_scope_repositories(self):
        import server
        with tempfile.TemporaryDirectory() as tmp, chosen_codex(tmp, server):
            session = server.CodexSession(Path(tmp) / "s.json")
            event = '{"type":"item.completed","item":{"type":"agent_message","text":"FACT"}}'
            with patch.object(ai_providers, "_run", return_value=Result(0, event, "")) as run, \
                 patch.object(server.GOOGLE_CONTEXT, "augment", return_value=""), \
                 patch.object(server.LOCAL_CONTEXT, "augment", return_value=""):
                session.ask("q", "", "m", "", {"repositories": [{"name": "r", "path": "/repos/r"}]})
            argv, prompt = run.call_args.args[0], run.call_args.args[1]
        profile = next(a for a in argv if a.startswith("permissions.meetontrack.filesystem="))
        self.assertIn('"/repos/r"="read"', profile)
        self.assertNotIn(".config/meeting-copilot", profile)
        self.assertIn("<session_rules>", prompt)


class GitMetadataTests(unittest.TestCase):
    def test_the_app_supplies_head_and_working_tree_state(self):
        import server, subprocess as sp
        with tempfile.TemporaryDirectory() as tmp, chosen_codex(tmp, server):
            repo = Path(tmp) / "repo"
            repo.mkdir()
            env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
            for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q",
                                          "--allow-empty", "-m", "x"]):
                sp.run(["git", "-C", str(repo), *args], check=True, env=env)
            head = sp.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True,
                          env=env).stdout.strip()
            (repo / "dirty.txt").write_text("x")
            session = server.CodexSession(Path(tmp) / "s.json")
            seen = []
            with patch.object(session, "_run_ai", side_effect=lambda prompt, planning=False: seen.append(prompt) or "a"), \
                 patch.object(server.GOOGLE_CONTEXT, "augment", return_value=""), \
                 patch.object(server.LOCAL_CONTEXT, "augment", return_value=""):
                session.ask("q", "", "m", "", {"repositories": [{"name": "r", "path": str(repo)}]})
        self.assertIn("<git_metadata>", seen[-1])
        self.assertIn(f"HEAD: {head}", seen[-1])
        self.assertIn("?? dirty.txt", seen[-1])
        self.assertEqual(server.git_metadata([]), "")


class StructuredStateTests(unittest.TestCase):
    def test_screenshots_are_not_taken_or_judged_without_a_choice(self):
        import server
        with tempfile.TemporaryDirectory() as tmp:
            service = AIService(Path(tmp) / "config.json", {}, adapters=[FakeAdapter()])
            with patch.object(server, "AI", service), \
                 patch.object(server.subprocess, "run", side_effect=AssertionError("no screenshot")):
                with self.assertRaises(AIChoiceError):
                    server.FRAMES.capture({"meeting_id": "m"})
            self.assertTrue(server.FRAMES.last_error.startswith("AI_CHOICE"))

    def test_relevance_gate_does_not_call_a_missing_choice_irrelevant(self):
        from frame_relevance import frame_relevance
        def run(prompt):
            raise AIChoiceError("needs_choice", "choose")
        with self.assertRaises(AIChoiceError):
            frame_relevance("x.jpg", {"image_digest": "a"}, {}, None, run)

    def test_translation_reports_the_choice_state(self):
        from live_translation import LiveTranslation
        def run(prompt):
            raise AIChoiceError("needs_choice", "choose")
        translation = LiveTranslation(run)
        translation.meeting_id = "m"
        with patch.object(LiveTranslation, "_language", return_value=("de", 0.99)):
            translation._work(("m", "s", "t"), "Guten Tag")
        self.assertTrue(translation.error.startswith("AI_CHOICE"))
        self.assertEqual(translation.error_state, "needs_choice")


class NoHardcodedModelsTests(unittest.TestCase):
    def test_production_sources_hold_no_model_ids(self):
        import re
        pattern = re.compile(r"gpt-[0-9]|claude-(opus|sonnet|haiku)|gemini-[0-9]")
        hits = [f"{p.name}:{n}" for p in sorted(WEB.iterdir()) if p.suffix in {".py", ".js", ".html"} and not p.name.startswith("test_")
                for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if pattern.search(line)]
        self.assertEqual(hits, [])



class RestoredAnalysisErrorTests(unittest.TestCase):
    def test_saved_analysis_error_is_not_restored(self):
        import tempfile, json as _json
        from server import CodexSession
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.json"
            path.write_text(_json.dumps({"version": 1, "last_analyzed_fingerprint": "f",
                "last_analyzed_at": 5, "analysis": {
                "state": "error", "at": "x", "message": "AI_MISSING: old"}}))
            restored = CodexSession(path)
            self.assertEqual(restored.analysis["state"], "idle")
            self.assertEqual((restored.last_analyzed_fingerprint, restored.last_analyzed_at), ("", 0.0))
            path.write_text(_json.dumps({"version": 1, "analysis": {
                "state": "signal", "at": "x", "message": ""}}))
            self.assertEqual(CodexSession(path).analysis["state"], "signal")

class RejectedSignInTests(unittest.TestCase):
    def test_revoked_sign_in_is_flagged_for_the_sign_in_button(self):
        # 2026-10-28: Codex printed "workspace routing discovery unauthorized (401)" for a revoked token.
        def body(binary):
            raise RuntimeError("workspace routing discovery unauthorized (401)")
        adapter = ai_providers.CodexAdapter(binary=lambda: sys.executable)
        found = ai_providers._discovery(adapter, body)
        self.assertEqual((found["state"], found["needs_sign_in"]), ("unavailable", True))
        self.assertIn("rejected the saved one", found["reason"])
        self.assertNotIn("login", found["reason"])  # a button signs in, no command to type
        def offline(binary):
            raise RuntimeError("connection refused")
        self.assertFalse(ai_providers._discovery(adapter, offline)["needs_sign_in"])
        self.assertFalse(ai_providers._unavailable(FakeAdapter(), "signed out", needs_sign_in=True)["needs_sign_in"])

    def test_401_counts_only_as_a_status(self):
        from first_run import ai_failure
        self.assertTrue(ai_failure("HTTP 401 Unauthorized").startswith("AI_LOGIN:"))
        self.assertTrue(ai_failure("discovery failed (401)").startswith("AI_LOGIN:"))
        for text in ("connect to 127.0.0.1:40123 refused", "port 1401 busy", "took 4015 ms", "build 2.401.3"):
            self.assertFalse(ai_failure(text).startswith("AI_LOGIN:"), text)

    def test_sign_in_commands_use_the_resolved_binary(self):
        self.assertEqual(CodexAdapter(lambda: "/x/codex").sign_in_command(), ["/x/codex", "login"])
        self.assertEqual(ClaudeAdapter(lambda: "/x/claude").sign_in_command(), ["/x/claude", "auth", "login"])
        self.assertIsNone(CodexAdapter(lambda: None).sign_in_command())
        if sys.platform == "darwin":  # SignIns runs it in a Terminal window
            self.assertEqual(AntigravityAdapter(lambda: "/x/agy").sign_in_command(), ["/x/agy"])


class SignInTests(unittest.TestCase):
    class Process:
        def __init__(self):
            self.released, self.code, self.pid, self.killed = threading.Event(), 0, 4242, False

        def wait(self, timeout=None):
            if not self.released.wait(timeout):
                raise subprocess.TimeoutExpired("fake", timeout)
            return self.code

    def test_an_abandoned_sign_in_times_out_is_stopped_and_can_start_again(self):
        adapter = FakeAdapter()
        adapter.sign_in_command = lambda: ["/x/fake", "login"]
        with tempfile.TemporaryDirectory() as tmp:
            sign_ins = ai_providers.SignIns(AIService(Path(tmp) / "c.json", {}, adapters=[adapter]), tmp)
            sign_ins.WINDOW = 0.2
            with patch.object(ai_providers.subprocess, "Popen", side_effect=lambda *a, **k: self.Process()) as popen, \
                    patch.object(ai_providers.os, "killpg") as killpg:
                self.assertTrue(sign_ins.start("fake"))
                for _ in range(100):
                    if not sign_ins.state()["running"]:
                        break
                    time.sleep(0.05)
                self.assertEqual(sign_ins.state(), {"running": [], "failed": {"fake": "timed out"}})
                if not ai_providers.WINDOWS:
                    killpg.assert_called_once_with(4242, ai_providers.signal.SIGKILL)
                self.assertTrue(sign_ins.start("fake"))  # a new request starts fresh
                self.assertEqual((popen.call_count, sign_ins.state()["failed"]), (2, {}))
            with patch.object(ai_providers.subprocess, "Popen", side_effect=TypeError("bad argument")):
                with self.assertRaises(ValueError):
                    ai_providers.SignIns(AIService(Path(tmp) / "d.json", {}, adapters=[adapter]), tmp).start("fake")

    def test_an_open_sign_in_stops_with_the_server(self):
        """MEETONTRACK-124: the sign-in runs in its own session, so shutdown stops it explicitly."""
        adapter = FakeAdapter()
        adapter.sign_in_command = lambda: ["/x/fake", "login"]
        process = self.Process()
        process.kill = lambda: setattr(process, "killed", True)
        with tempfile.TemporaryDirectory() as tmp:
            sign_ins = ai_providers.SignIns(AIService(Path(tmp) / "c.json", {}, adapters=[adapter]), tmp)
            with patch.object(ai_providers.subprocess, "Popen", return_value=process), \
                    patch.object(ai_providers.os, "killpg") as killpg:
                self.assertTrue(sign_ins.start("fake"))
                sign_ins.stop_all()
                if ai_providers.WINDOWS:
                    self.assertTrue(process.killed)
                else:
                    killpg.assert_called_once_with(4242, ai_providers.signal.SIGTERM)
                process.released.set()
                for _ in range(100):
                    if not sign_ins.state()["running"]:
                        break
                    time.sleep(0.05)
                killpg.reset_mock()
                sign_ins.stop_all()  # a finished sign-in is forgotten
                killpg.assert_not_called()

    @unittest.skipUnless(sys.platform == "darwin", "macOS Terminal sign-in")
    def test_an_abandoned_terminal_sign_in_stops_only_its_own_process(self):
        """MEETONTRACK-108: `open -a Terminal` gives no PID; the wrapper records agy's own PID, and
        only that process is stopped when the window ends. Terminal is simulated by running the script."""
        adapter, real_run, started = FakeAdapter("unavailable"), subprocess.run, []

        def run(argv, **options):  # `open -a Terminal script` runs the script in a new window
            if argv[0] != "/usr/bin/open":
                return real_run(argv, **options)
            self.assertEqual(argv[:3], ["/usr/bin/open", "-a", "Terminal"])
            started.append(subprocess.Popen(["/bin/sh", argv[3]]))
            return subprocess.CompletedProcess(argv, 0)
        with tempfile.TemporaryDirectory() as tmp:
            agy = fake_cli(tmp, "agy", "import time\ntime.sleep(60)\n")
            adapter.sign_in_command, adapter.sign_in_window = lambda: [str(agy)], True
            bystander = subprocess.Popen(["/bin/sleep", "60"])  # another session in Terminal
            sign_ins = ai_providers.SignIns(AIService(Path(tmp) / "c.json", {}, adapters=[adapter]), Path(tmp) / "logs")
            sign_ins.POLL, sign_ins.WINDOW = 0.1, 3
            try:
                with patch.object(ai_providers, "MACOS", True), patch.object(ai_providers.subprocess, "run", run):
                    self.assertTrue(sign_ins.start("fake"))
                    for _ in range(200):
                        if not sign_ins.state()["running"]:
                            break
                        time.sleep(0.05)
                    self.assertEqual(sign_ins.state()["failed"], {"fake": "timed out"})
                    started[0].wait(10)  # agy (exec'd by the wrapper) was stopped
                    self.assertIsNone(bystander.poll())
                    # a recorded PID now used by another program is never stopped
                    terminal = ai_providers._TerminalSignIn([str(agy)], Path(tmp) / "other")
                    terminal.pidfile.write_text(str(bystander.pid))
                    terminal.stop(ai_providers.signal.SIGKILL)
                    self.assertIsNone(bystander.poll())
            finally:
                bystander.kill()
                for process in started:
                    process.kill()

    @unittest.skipUnless(sys.platform == "darwin", "macOS Terminal sign-in")
    def test_a_terminal_sign_in_that_exited_is_noticed_at_once(self):
        """MEETONTRACK-108: an agy that already exited is not shown as signing in until the deadline."""
        with tempfile.TemporaryDirectory() as tmp:
            terminal = ai_providers._TerminalSignIn(["/usr/bin/true"], Path(tmp) / "quick")
            subprocess.run(["/bin/sh", str(terminal.script)], check=True)  # Terminal ran it; it ended
            started = time.monotonic()
            self.assertEqual(terminal.wait(5), 0)
            self.assertLess(time.monotonic() - started, 3)

    def test_a_sign_in_window_left_open_succeeds_once_signed_in(self):
        adapter = FakeAdapter("unavailable")
        adapter.sign_in_command, adapter.sign_in_window = lambda: ["/x/fake"], True
        done, process = [], self.Process()  # the console stays open: wait() never returns
        with tempfile.TemporaryDirectory() as tmp:
            sign_ins = ai_providers.SignIns(AIService(Path(tmp) / "c.json", {}, adapters=[adapter]), tmp, done.append)
            sign_ins.POLL, sign_ins.WINDOW = 0.05, 10
            with patch.object(ai_providers.subprocess, "Popen", return_value=process), \
                    patch.object(ai_providers, "MACOS", False), \
                    patch.object(ai_providers.os, "killpg") as killpg:  # a console window (Windows)
                self.assertTrue(sign_ins.start("fake"))
                time.sleep(0.2)
                self.assertEqual(sign_ins.state()["running"], ["fake"])
                adapter.state = "available"
                for _ in range(100):
                    if done:
                        break
                    time.sleep(0.05)
            self.assertEqual(done, ["fake"])
            self.assertEqual(sign_ins.state(), {"running": [], "failed": {}})
            killpg.assert_not_called()

    def test_one_detached_sign_in_per_provider_then_discovery_and_done(self):
        adapter = FakeAdapter()
        adapter.sign_in_command = lambda: ["/x/fake", "login"]
        done, process = [], self.Process()
        with tempfile.TemporaryDirectory() as tmp:
            service = AIService(Path(tmp) / "config.json", {}, adapters=[adapter])
            sign_ins = ai_providers.SignIns(service, Path(tmp) / "logs", done.append)
            with patch.object(ai_providers.subprocess, "Popen", return_value=process) as popen:
                self.assertTrue(sign_ins.start("fake"))
                self.assertFalse(sign_ins.start("fake"))  # the first one is still open
                self.assertEqual(popen.call_count, 1)
                argv, options = popen.call_args.args[0], popen.call_args.kwargs
                self.assertEqual(argv, ["/x/fake", "login"])
                self.assertTrue(options.get("start_new_session") or options.get("creationflags"))
                self.assertNotIn("shell", options)
                self.assertEqual(sign_ins.state()["running"], ["fake"])
                discovered = adapter.discoveries
                process.released.set()
                for _ in range(100):
                    if done:
                        break
                    time.sleep(0.05)
            self.assertEqual(done, ["fake"])
            self.assertGreater(adapter.discoveries, discovered)  # read again after the sign-in
            self.assertEqual(sign_ins.state(), {"running": [], "failed": {}})
            with self.assertRaises(ValueError):
                sign_ins.start("nobody")
            with self.assertRaises(ValueError):
                ai_providers.SignIns(AIService(Path(tmp) / "c.json", {}, adapters=[FakeAdapter()]), tmp).start("fake")


if __name__ == "__main__":
    unittest.main()



FAKE_APP_SERVER = r'''
import json, sys
log = open(sys.argv[0] + ".log", "a")
log.write(json.dumps(sys.argv[1:]) + "\n"); log.flush()
for line in sys.stdin:
    msg = json.loads(line)
    log.write(line); log.flush()
    method, mid = msg.get("method"), msg.get("id")
    if mid is None: continue
    result = ({"thread": {"id": "th1"}} if method == "thread/start" else
              {"config": {"mcp_servers": {"crm-tool": {"command": "x"}}}} if method == "config/read" else {})
    print(json.dumps({"id": mid, "result": result}), flush=True)
    if method == "turn/start":
        text = msg["params"]["input"][0]["text"]
        print(json.dumps({"method": "item/agentMessage/delta", "params": {"delta": "x"}}), flush=True)
        print(json.dumps({"method": "item/completed", "params": {"item": {"type": "agentMessage", "text": "re:" + text}}}), flush=True)
        status = "failed" if text == "fail" else "completed"
        print(json.dumps({"method": "turn/completed", "params": {"turn": {"status": status, "error": {"message": "boom"} if status == "failed" else None}}}), flush=True)
'''


class LiveSessionTests(unittest.TestCase):
    """MEETONTRACK-234: one warm Codex app-server thread per call, at the live effort."""
    def test_warm_session_keeps_one_thread_and_sends_effort_per_turn(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = fake_cli(tmp, "codex", FAKE_APP_SERVER)
            live = CodexAdapter(lambda: binary).open_live(
                {"provider": "codex", "model": "fixture-a", "effort": "low", "speed": "tier-x"}, "RULES",
                executable=str(binary), env=None)
            try:
                self.assertEqual(live.ask("pack", timeout=5, schema={"type": "object"}), "re:pack")
                self.assertEqual(live.ask("delta", timeout=5), "re:delta")
                with self.assertRaises(RuntimeError):
                    live.ask("fail", timeout=5)
            finally:
                live.close()
            lines = [json.loads(line) for line in (Path(tmp) / "codex.py.log").read_text().splitlines()]
            starts = [line for line in lines if isinstance(line, list)]
            self.assertEqual(len(starts), 2)  # one to read the config, the live one with its MCP servers off
            for args in starts:
                self.assertIn(("--disable", "apps"), zip(args, args[1:]))
                self.assertIn("shell_tool", args)
            self.assertEqual(starts[1][-1], "app-server")
            self.assertIn("mcp_servers.crm-tool.enabled=false", starts[1])
            sent = [line for line in lines if isinstance(line, dict)]
            start = next(m["params"] for m in sent if m.get("method") == "thread/start")
            self.assertEqual((start["model"], start["serviceTier"], start["sandbox"], start["developerInstructions"],
                              start["ephemeral"]), ("fixture-a", "tier-x", "read-only", "RULES", True))
            turns = [m["params"] for m in sent if m.get("method") == "turn/start"]
            self.assertEqual([t["threadId"] for t in turns], ["th1"] * 3)
            self.assertEqual({t["effort"] for t in turns}, {"low"})
            self.assertEqual(turns[0]["outputSchema"], {"type": "object"})
            self.assertNotIn("outputSchema", turns[1])

    def test_live_tasks_run_at_the_live_effort(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            service = AIService(path, {}, adapters=[FakeAdapter()])
            service.save(M1)  # effort y; the model offers x and y, no "low"
            self.assertEqual(service.resolve("teleprompter").choice["effort"], "y")
            service.settings.set_live_effort("x")
            self.assertEqual(service.resolve("teleprompter").choice["effort"], "x")
            self.assertEqual(service.resolve("summary").choice["effort"], "y")
            service.settings.set_live_effort("unknown")
            self.assertEqual(service.resolve("teleprompter").choice["effort"], "y")
            self.assertEqual(json.loads(path.read_text())["ai"]["choice"]["effort"], "y")
        found = {"models": [ai_providers._model("m", "M", ["minimal", "low", "medium"], [])]}
        self.assertEqual(ai_providers.live_effort(found, {"model": "m", "effort": "medium"}, ""), "low")
        self.assertIsNone(AIService(Path("/nonexistent/c.json"), {}, adapters=[FakeAdapter()]).open_live(
            ai_providers.Ticket("teleprompter", "ready", "", M1, "k", "/fake")))
