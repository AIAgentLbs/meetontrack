import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import server
from calendar_meetings import CalendarMeetings
from call_plan import CallPlans
from google_context import run_gws


def response(method, path, disconnect=None, headers="", body=None):
    payload = json.dumps(body or {}).encode()
    raw = (f"{method} {path} HTTP/1.0\r\nHost: localhost:8000\r\n{headers}"
           f"Content-Length: {len(payload)}\r\n\r\n").encode() + payload
    output = io.BytesIO()

    def send(data):
        if disconnect:
            raise disconnect()
        output.write(data)

    connection = SimpleNamespace(makefile=lambda *args: io.BytesIO(raw), sendall=send)
    server.Handler(connection, ("127.0.0.1", 1), SimpleNamespace(server_port=8000))
    return output.getvalue()


def request(method, path, disconnect=None):
    raw = response(method, path, disconnect)
    if not disconnect:
        return json.loads(raw.split(b"\r\n\r\n")[1])


class PollTests(unittest.TestCase):
    def test_windows_setup_saves_only_the_explicit_shared_choice(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "config.json"
        original = {"summary": {"backend": "ollama", "ollama_model": "local"}, "ai": {"live_effort": "x"}}
        path.write_text(json.dumps(original))
        from test_ai_providers import FakeAdapter
        choice = dict(provider="fake", model="m2", effort="", speed="")
        ai = server.AIService(path, {}, adapters=[FakeAdapter()])
        with patch.object(server, "AI", ai):
            def save(**fields):
                return response("POST", "/api/ai/choice", body={"choice": choice, **fields}).splitlines()[0]
            self.assertIn(b" 200 ", save())
            original["ai"]["choice"] = choice
            self.assertEqual(json.loads(path.read_text()), original)
            choice["model"] = "missing"
            self.assertIn(b" 400 ", save(windows_recorder=True))
            choice["model"] = "m2"
            self.assertEqual(json.loads(path.read_text()), original)
            self.assertIn(b" 200 ", save(windows_recorder=True))
            original["ai"]["windows_choice_confirmed"] = True
            self.assertEqual(json.loads(path.read_text()), original)

    def test_recorder_refuses_changed_provider_or_model_before_dispatch(self):
        payload = dict(task="speaker_names", system="rules", prompt="speech", provider="fixture", model="demo")
        ticket = SimpleNamespace(state="ready", choice={"provider": "fixture", "model": "demo"})
        with patch.object(server.AI, "resolve", return_value=ticket), \
                patch.dict(server.AI.adapters, {"fixture": Mock(spec=server.ApiKeyAdapter)}), \
                patch.object(server.AI, "run", return_value=SimpleNamespace(text="ok", model="demo")) as run:
            for change in ({"provider": "other"}, {"model": "other"}, {"model": None}):
                result = response("POST", "/api/ai/recorder", body={**payload, **change})
                self.assertIn(b" 409 ", result.splitlines()[0])
                run.assert_not_called()
            for body in (payload, dict(system="rules", prompt="speech")):
                self.assertIn(b" 200 ", response("POST", "/api/ai/recorder", body=body).splitlines()[0])
                self.assertIs(run.call_args.args[2], ticket)

    def test_recorder_pins_custom_endpoint_through_dispatch(self):
        from ai_providers import CustomApiAdapter
        from test_ai_providers import MemoryStore
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "config.json"
        local, remote = "http://localhost:9000/v1", "https://other.invalid/v1"
        custom = CustomApiAdapter(MemoryStore(), path)
        service = server.AIService(path, {}, adapters=[custom])
        service.settings.set_choice(dict(provider="custom", model="demo", effort="", speed=""))
        custom.set_base_url(remote)
        payload = dict(task="speaker_names", system="rules", prompt="speech", provider="custom", model="demo")
        route = "/api/ai/recorder"
        def reply(request, **kwargs):
            return io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')

        with patch.object(server, "AI", service), patch.object(custom, "discover", return_value={
                "state": "available", "models": [{"id": "demo", "efforts": [], "speeds": []}]}), \
                patch("urllib.request.urlopen", side_effect=reply) as send:
            for expected in (local, None, ""):
                result = response("POST", route, body={**payload, "custom_base_url": expected})
                self.assertIn(b" 409 ", result.splitlines()[0])
                send.assert_not_called()
            self.assertIn(b" 200 ", response("POST", route, body=payload).splitlines()[0])
            self.assertEqual(send.call_args.args[0].full_url, remote + "/chat/completions")
            custom.set_base_url(local)
            run = service.run
            def change_after_check(*args, **kwargs):
                custom.set_base_url(remote)
                return run(*args, **kwargs)
            with patch.object(service, "run", side_effect=change_after_check):
                result = response("POST", route, body={**payload, "custom_base_url": local + "/"})
            self.assertIn(b" 200 ", result.splitlines()[0])
            self.assertEqual(send.call_args.args[0].full_url, local + "/chat/completions")

    def test_recorder_fits_whole_names_in_hint_token_budget(self):
        glossary = [{"name": "ゼルマップ", "mishearings": ["xel"]}, {"name": "ヌヴォロ"}]
        body = "\n\n---\nme: xel"
        first = server.glossary_hint(glossary[:1])
        with patch.object(server, "ARCHIVE", SimpleNamespace(glossary=glossary)):
            for budget, expected in ((len(first.encode()), first), (len(first.encode()) - 1, ""), (0, "")):
                payload = dict(task="summary", system="rules", prompt=body, phase="before_split", hint_tokens=str(budget))
                result = response("POST", "/api/ai/recorder/prepare", body=payload)
                self.assertEqual(json.loads(result.split(b"\r\n\r\n")[1])["text"],
                                 expected + body.replace("xel", "ゼルマップ"))

    def test_prepared_chunks_and_merges_keep_one_hint_and_one_correction(self):
        glossary = [{"name": "Zelmap", "mishearings": ["xel"]}, {"name": "Zelmora", "mishearings": ["Zelmap"]}]
        hint = server.glossary_hint(glossary)
        with patch.object(server, "ARCHIVE", SimpleNamespace(glossary=glossary)), \
                patch.object(server.AI, "resolve"), \
                patch.object(server.AI, "run", return_value=SimpleNamespace(text="ok", model="fixture")) as run:
            for prompt in ("Transcript:\n**[0:12] them:** xel", "\n\n---\nme: xel"):
                payload = dict(task="summary", system="rules", prompt=prompt, phase="before_split")
                raw = response("POST", "/api/ai/recorder/prepare", body=payload)
                prepared = json.loads(raw.split(b"\r\n\r\n")[1])["text"]
                self.assertEqual(prepared, hint + prompt.replace("xel", "Zelmap"))
                for phase in ("transcript", "merge"):
                    response("POST", "/api/ai/recorder", body={**payload, "phase": phase, "prepared": "true", "prompt": prepared})
                    self.assertEqual(run.call_args.args[1], prepared)

    def test_offline_recorder_matches_local_server(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        root = home / ".config/meeting-copilot"
        root.mkdir(parents=True)
        archive = server.MeetingArchive(home / "recordings", home / "archive", home / "reports", root)
        (root / "active-repos.json").write_text('{"repositories":[{"name":"Qoqri"}]}')
        entries = [{"name": "Зилва", "mishearings": ["sil", "sil va", "vex"]},
                   {"name": "Nuvoro", "mishearings": ["Зилва", "vex"]}]
        with patch.object(server, "ARCHIVE", archive):
            for glossary in (None, entries, []):
                if glossary is not None:
                    server.save_preferences(root / "config.json", {"glossary": glossary})
                for phase, prompt, args in [
                    ("before_split", "\n\n---\nsil: SIL va, sil, vex, silos", ["0"]),
                    ("before_split", "Transcript:\n**[0:12] sil:** SIL va, sil, vex, silos\r\n", []),
                    ("merge", "sil: SIL va, sil, vex, silos", []),
                ]:
                    payload = dict(task="summary", system="rules", prompt=prompt, phase=phase)
                    if args:
                        payload["hint_tokens"] = args[0]
                    result = response("POST", "/api/ai/recorder/prepare", body=payload)
                    offline = subprocess.check_output(
                        [sys.executable, "-B", str(Path(__file__).with_name("recorder_prompt.py")), phase, *args],
                        input=prompt.encode(), env={**os.environ, "HOME": str(home), "USERPROFILE": str(home)})
                    self.assertEqual(offline.decode(), json.loads(result.split(b"\r\n\r\n")[1])["text"])
                    if glossary and phase != "merge":
                        self.assertIn("Зилва, Зилва, vex, silos", offline.decode())

    def test_recorder_prepares_seeded_glossary_until_cleared(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
        (root / "active-repos.json").write_text('{"repositories":[{"name":"Zelmap"}]}')
        config = root / "config.json"
        config.write_text('{"untouched":true}')
        with patch.multiple(server, ARCHIVE=archive, CAPTURE_CONFIG_FILE=config):
            def prepared():
                return response("POST", "/api/ai/recorder/prepare",
                                body=dict(task="summary", system="rules", prompt="Transcript:\nspeech"))
            before = prepared()
            self.assertIn(b"Zelmap", before)
            for entries in (archive.glossary, []):
                result = response("POST", "/api/preferences", body={"glossary": entries})
                self.assertIn(b" 200 ", result.splitlines()[0])
                self.assertEqual(json.loads(config.read_text()), {"untouched": True, "glossary": entries})
                if entries:
                    self.assertEqual(prepared().split(b"\r\n\r\n")[1], before.split(b"\r\n\r\n")[1])
                else:
                    self.assertNotIn(b"Zelmap", prepared())

    def test_recorder_keeps_expanded_lines_and_merges_notes_verbatim(self):
        glossary = [{"name": "Zelmap", "mishearings": ["xel"]}, {"name": "Zelmora", "mishearings": ["Zelmap"]}]
        line = "**[0:12] them:** xel\r\n"
        transcript = "Transcript:\n" + line * (60000 // len(line))
        notes = "Owner: Zelmap\n\n---\n\nOwner: Zelmap"
        with patch.object(server, "ARCHIVE", SimpleNamespace(glossary=glossary)), \
                patch.object(server.AI, "resolve"), \
                patch.object(server.AI, "run", return_value=SimpleNamespace(text="ok", model="fixture")) as run:
            for prompt, fields, expected in ((transcript, {}, transcript.replace("xel", "Zelmap")),
                                             (transcript, {"phase": "before_split"},
                                              server.glossary_hint(glossary) + transcript.replace("xel", "Zelmap")),
                                             (notes, {"phase": "merge"}, server.glossary_hint(glossary) + notes)):
                with self.subTest(phase=fields):
                    payload = dict(task="summary", system="rules", prompt=prompt, **fields)
                    result = response("POST", "/api/ai/recorder/prepare", body=payload)
                    self.assertEqual(json.loads(result.split(b"\r\n\r\n")[1])["text"], expected)
                    response("POST", "/api/ai/recorder", body=payload)
                    self.assertEqual(run.call_args.args[1], expected)

    def test_recorder_summary_has_spelling_hints_but_speaker_identification_is_unchanged(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
        system = "You are taking notes on a meeting from its transcript."
        prompt = "Meeting notes\n\n---\nme: Xelmap arrived."
        with patch.object(server, "ARCHIVE", archive), patch.object(server.AI, "resolve") as resolve, \
                patch.object(server.AI, "run", return_value=SimpleNamespace(text="ok", model="fixture")) as run:
            def sent(rules, **fields):
                result = response("POST", "/api/ai/recorder", body={"system": rules, "prompt": prompt, **fields})
                self.assertIn(b" 200 ", result.splitlines()[0])
                if fields:
                    resolve.assert_called_with(fields["task"])
                    self.assertEqual(run.call_args.args[0], fields["task"])
                self.assertEqual(run.call_args.kwargs["rules"], rules)
                return run.call_args.args[1]

            self.assertEqual(sent(system), prompt)
            server.save_preferences(root / "config.json", {"glossary": [{"name": "Zelmap", "mishearings": ["xelmap"]},
                                                                        {"name": "Nuvoro", "mishearings": ["me"]}]})
            summary = sent(system)
            self.assertIn("Names that may appear", summary)
            self.assertIn("Nuvoro", summary)
            self.assertIn("me: Zelmap arrived.", summary)
            self.assertEqual(sent("Revised instructions", task="summary"), summary)
            self.assertEqual(sent(system, task="speaker_names"), prompt)
            prompt = "Meeting notes\n\n---\nNadia Vell: Xelmap arrived."
            self.assertIn("Nadia Vell: Zelmap arrived.", sent(system))
            self.assertEqual(sent("You are identifying who spoke in a meeting transcript."), prompt)
            prompt = "Meeting notes\n\n---\nme: " + "x" * 59996
            self.assertEqual(sent(system), prompt)

    def test_windows_summary_and_local_preparation_correct_only_speech(self):
        markdown = ("Transcript:\n# Xelmap\r\n\r\nengine: Xelmap (demo)\r\nspeakers: them → Xelmap\r\n\r\n"
                    "**[1:02:03] Xelmap:** Xelmap arrived.\r\n\r\n")
        payload = {"task": "summary", "system": "Fixture template", "prompt": markdown}
        glossary = [{"name": "Zelmap", "mishearings": ["xelmap"]}]
        with patch.object(server, "ARCHIVE", SimpleNamespace(glossary=glossary)), \
                patch.object(server.AI, "resolve") as resolve, \
                patch.object(server.AI, "run", return_value=SimpleNamespace(text="ok", model="fixture")) as run:
            path = "/api/ai/recorder"
            for prompt in (markdown, "Transcript:\n**[0:12] them:** Xelmap arrived.\r\n",
                           "Instructions\n\n---\nme: Xelmap arrived."):
                payload["prompt"] = prompt
                expected = server.glossary_hint(glossary) + prompt.replace("Xelmap arrived", "Zelmap arrived")
                result = response("POST", path + "/prepare", body=payload)
                self.assertIn(b" 200 ", result.splitlines()[0])
                self.assertEqual(json.loads(result.split(b"\r\n\r\n")[1])["text"], expected)
                resolve.assert_not_called()
                run.assert_not_called()
                self.assertIn(b" 200 ", response("POST", path, body=payload).splitlines()[0])
                self.assertEqual(run.call_args.args[1], expected)
                run.reset_mock()
                resolve.reset_mock()
            for task in ("other", [], None):
                self.assertIn(b" 400 ", response("POST", path, body={**payload, "task": task}).splitlines()[0])
            run.assert_not_called()

    def test_live_glossary_changes_the_view_and_analysis_but_not_the_recording(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
        state = server.TranscriptState(root / "live.json")
        state.meeting_id, state.status = "spell", "recording"
        line = {"source": "system", "timestamp": "2026-09-29T10:00:25+02:00", "text": "Xelmap, Xelmap."}
        state.segments = [line]
        config = root / "config.json"
        session = server.CodexSession(None)
        with patch.multiple(server, TRANSCRIPT=state, ARCHIVE=archive, COPILOT=session,
                            FRAMES=server.MeetingFrames(root / "frames.json"), ANNOTATED_CACHE=server.AnnotationCache(),
                            CAPTURE_CONFIG_FILE=config, JOURNAL=server.MeetingJournal(root / "journal.json")), \
                patch.object(server.LOCAL_CONTEXT, "augment", return_value=""), \
                patch.object(server.GOOGLE_CONTEXT, "augment", return_value=""), \
                patch.object(server.TWENTY_CONTEXT, "augment", return_value=""), \
                patch.object(server.REBUILDS, "analysed"), \
                patch.object(server, "apply_analysis", return_value="НЕТ НОВОГО СИГНАЛА") as apply, \
                patch.object(session, "_run_ai", return_value="НЕТ НОВОГО СИГНАЛА") as run:
            def analyze():
                raw = response("POST", "/api/analyze", body={"force": True})
                self.assertIn(b" 200 ", raw.splitlines()[0])
                return run.call_args.args[0]

            self.assertEqual(server.annotated_snapshot()["segments"][0]["text"], line["text"])
            before = analyze()
            self.assertNotIn("Names that may appear", before)
            server.save_preferences(config, {"glossary": [{"name": "Zelmap", "mishearings": ["xelmap"]},
                                                           {"name": "Nuvoro"}]})
            shown = server.annotated_snapshot()["segments"][0]
            self.assertEqual((shown["text"], shown["original_text"]), ("Zelmap, Zelmap.", "Xelmap, Xelmap."))
            prompt = analyze()
            self.assertIn("Zelmap, Zelmap.", prompt)
            self.assertIn("Names that may appear", prompt)
            self.assertIn("Nuvoro", prompt)
            self.assertNotIn("xelmap", prompt.casefold())
            self.assertEqual(apply.call_args.args[0]["segments"][0]["text"], shown["text"])
            stored = json.loads((root / "archive/spell/meeting.json").read_text())["segments"][0]
            self.assertEqual(stored["text"], "Xelmap, Xelmap.")
            self.assertNotIn("original_text", stored)
            server.save_preferences(config, {"glossary": []})
            self.assertEqual(server.annotated_snapshot()["segments"][0]["text"], "Xelmap, Xelmap.")
            self.assertEqual(analyze(), before)

    def test_api_get_allows_native_same_origin_and_top_level_navigation(self):
        def status(headers, path="/api/health?test=1"):
            return int(response("GET", path, headers=headers).split()[1])

        for site in ("cross-site", "same-site"):
            headers = f"Sec-Fetch-Site: {site}\r\n"
            self.assertEqual(status(headers), 403)
            self.assertEqual(status(headers + "Sec-Fetch-Mode: no-cors\r\n"), 403)
            self.assertEqual(status(headers, "/"), 200)
            navigate = headers + "Sec-Fetch-Mode: navigate\r\n"
            self.assertEqual(status(navigate), 200)
            self.assertEqual(status(navigate + "Sec-Fetch-Dest: iframe\r\n"), 403)
        for headers in ("", "Sec-Fetch-Site: same-origin\r\n", "Sec-Fetch-Site: none\r\n"):
            self.assertEqual(status(headers), 200)

    def test_report_and_frame_links_open_but_cross_site_embeds_do_not(self):
        fixture = Path(__file__).with_name("fixture_shared_config.json")
        with patch.object(server.ARCHIVE, "report_path", return_value=fixture), \
                patch.object(server.ARCHIVE, "frame_path", return_value=fixture), \
                patch.object(server.FRAMES, "path_for", return_value=fixture):
            for path in ("/api/frames/f", "/api/archive/frame/f", "/api/archive/report/m/index.html",
                         "/api/archive/report/m/meeting-report.pdf"):
                site = "Sec-Fetch-Site: cross-site\r\n"
                link = site + "Sec-Fetch-Mode: navigate\r\nSec-Fetch-Dest: document\r\n"
                self.assertIn(b" 200 ", response("GET", path, headers=link).splitlines()[0])
                self.assertIn(b" 403 ", response("GET", path, headers=site).splitlines()[0])

    def test_first_minute_analysis_uses_live_call_evidence(self):
        started = "2026-09-29T10:00:00+02:00"
        line = {"source": "system", "timestamp": "2026-09-29T10:00:25+02:00", "text": "When is the pilot?"}
        event = {"id": "pilot", "start": started, "end": "2026-09-29T10:30:00+02:00",
                 "attendees": [{"self": True, "email": "me@example.org"}, {"email": "guest@example.org"}]}
        solo = {**event, "attendees": event["attendees"][:1]}
        link = "https://meet.google.com/abc-defg-hij"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive = server.MeetingArchive(root / "recordings", root / "archive", root / "reports", root)
            calendar = CalendarMeetings(executable="")
            plans = CallPlans(root / "plans.json", root / "state.json", calendar=calendar)
            for name, trigger, events, extra, expected in (
                ("dictation", "mic-activity", [], {}, False),
                ("solo", "calendar", [solo], {"meeting_link": "Office"}, False),
                ("manual", "manual", [], {}, True),
                ("link", "mic-activity", [], {"meeting_link": link}, True),
                ("native", "calendar", [], {"remote_attendees": ["Guest"]}, True),
                ("calendar", "mic-activity", [event], {}, True),
                ("concurrent", "mic-activity", [event, {**event, "id": "other"}], {}, True),
                ("finished", "mic-activity", [event], {"status": "finished", "meeting_link": link}, False),
            ):
                with self.subTest(name=name):
                    directory = root / "recordings" / name
                    directory.mkdir(parents=True)
                    (directory / ".recording.json").write_text(json.dumps({"started": started, "trigger": trigger}))
                    snap = {"meeting_id": name, "meeting": "Browser tab", "recording_dir": str(directory),
                            "started_at": started, "latest_at": line["timestamp"], "status": "recording",
                            "segments": [line], **extra}
                    session = server.CodexSession(None)
                    with patch.multiple(server, ARCHIVE=archive, PLANS=plans, COPILOT=session), \
                            patch.object(server.TRANSCRIPT, "snapshot", return_value=snap), \
                            patch.object(calendar, "_day", return_value=events), \
                            patch.object(session, "ask", return_value="НЕТ НОВОГО СИГНАЛА") as ask, \
                            patch.object(server.REBUILDS, "analysed"):
                        result = request("POST", "/api/analyze")
                    self.assertTrue(result["ok"], result)
                    self.assertEqual(ask.called, expected)
                    if not expected:
                        self.assertEqual(result["reason"], "short_automatic_recording")

    def test_invitees_reach_the_call_screen_and_teleprompter_without_another_line(self):
        state = server.TranscriptState()
        state.meeting_id, state.started_at, state.status = "call", "2026-09-29T10:00:00+02:00", "recording"
        calendar = CalendarMeetings(executable="")
        event = {"id": "pilot", "start": state.started_at, "end": "2026-09-29T10:30:00+02:00",
                 "attendees": [{"name": "Guest", "email": "guest@example.org"}]}
        memo = {"id": "one", "event_id": "pilot", "written_by": "app", "starts_at": state.started_at,
                "memo_markdown": "Pilot agenda", "items": [{"id": "q1", "kind": "question", "text": "Who signs?"}]}
        with tempfile.TemporaryDirectory() as folder, patch.object(calendar, "_day", return_value=[event]), \
                patch.multiple(server, TRANSCRIPT=state, ANNOTATED_CACHE=server.AnnotationCache(),
                               COPILOT=server.CodexSession(None),
                               PLANS=CallPlans(Path(folder) / "plans.json", Path(folder) / "state.json",
                                               calendar=calendar, app_plans=lambda: [memo])), \
                patch.object(server.TWENTY_CONTEXT, "augment", return_value=""):
            self.assertFalse(server.annotated_snapshot()["remote_attendees"])
            self.assertEqual(request("GET", "/api/state")["call_plan"]["memo_markdown"], "Pilot agenda")
            state._invite("call", state.started_at, "")
            snap = server.annotated_snapshot()
            context = server.teleprompter_context(snap)
            self.assertIn("Guest", context)
            self.assertIn("Pilot agenda", context)
            self.assertIn("Who signs?", server.analysis_question(snap, "")[0])
            self.assertEqual(snap["analysis_plan_id"], "one")

    def test_abandoned_gets_share_one_successor_after_post(self):
        started, release = threading.Event(), threading.Event()
        joined = threading.Barrier(31)
        builds = []
        version = 0

        def build():
            builds.append(version)
            started.set()
            self.assertTrue(release.wait(3))
            return {"version": builds[-1]}

        def post(_):
            nonlocal version
            version += 1
            return {}

        def registered(*args, **kwargs):
            joined.wait(3)
            return wait(*args, **kwargs)

        with patch.dict(server.POLLS, {"/api/state": server.SharedPoll(build)}), \
                patch.object(server.UPDATES, "configure", post), patch.object(server, "wait", registered), \
                ThreadPoolExecutor(30) as pool:
            first = pool.submit(request, "GET", "/api/state")
            self.assertTrue(started.wait(2))
            request("POST", "/api/updates/settings")
            errors = [BrokenPipeError, ConnectionResetError] + [None] * 27
            others = [pool.submit(request, "GET", "/api/state", error) for error in errors]
            joined.wait(3)
            self.assertEqual(builds, [0])
            release.set()
            self.assertEqual(first.result(2), {"version": 0})
            for error, future in zip(errors, others):
                self.assertEqual(future.result(2), None if error else {"version": 1})
            self.assertEqual(builds, [0, 1])

    def test_failure_releases_waiters_and_next_build_recovers(self):
        started, release = threading.Event(), threading.Event()
        joined = threading.Barrier(4)

        def build():
            if not started.is_set():
                started.set()
                self.assertTrue(release.wait(3))
                return {}
            raise ValueError("failed")

        def registered(*args, **kwargs):
            joined.wait(3)
            return wait(*args, **kwargs)

        poll = server.SharedPoll(build)
        with ThreadPoolExecutor(3) as pool, patch.object(server, "wait", registered):
            first = pool.submit(poll.get)
            self.assertTrue(started.wait(2))
            others = [pool.submit(poll.get) for _ in range(2)]
            joined.wait(3)
            release.set()
            first.result(2)
            for future in others:
                with self.assertRaisesRegex(ValueError, "failed"):
                    future.result(2)
        poll.build = lambda: {"ok": True}
        self.assertTrue(json.loads(poll.get())["ok"])

    def test_timeout_checks_logical_meeting(self):
        current = "physical"
        release, checked = threading.Event(), threading.Event()

        def identity():
            checked.set()
            return current

        def build():
            self.assertTrue(release.wait(3))
            return {"transcript": {"meeting_id": current}}

        poll = server.SharedPoll(build, identity)
        release.set()
        old = poll.get()
        release.clear()
        self.assertEqual(poll.get(timeout=0), old)
        current = "logical"
        checked.clear()
        with ThreadPoolExecutor(1) as pool:
            fresh = pool.submit(poll.get, 0)
            self.assertTrue(checked.wait(2))
            release.set()
            self.assertEqual(json.loads(fresh.result(2))["transcript"]["meeting_id"], current)

    def test_calendar_decides_before_time_fallback_binds(self):
        started, release = threading.Event(), threading.Event()
        at = "2026-09-29T10:00:00+02:00"
        live = {"meeting_id": "call", "meeting": "Zoom", "started_at": at}
        tentative = {"id": "tentative", "starts_at": at, "items": [], "title": "Tentative"}
        actual = {**tentative, "id": "actual", "title_aliases": ["Pilot review"],
                  "starts_at": "2026-09-29T10:30:00+02:00"}

        def read(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(3))
            event = {"summary": "Pilot review", "start": {"dateTime": at},
                     "end": {"dateTime": "2026-09-29T11:00:00+02:00"}}
            return SimpleNamespace(returncode=0, stdout=json.dumps({"items": [event]}))

        with tempfile.TemporaryDirectory() as root, patch("calendar_meetings.run_gws", side_effect=read) as run:
            config = Path(root) / "plans.json"
            config.write_text(json.dumps({"version": 1, "plans": [tentative, actual]}))
            calendar = CalendarMeetings(executable="fake")
            plans = CallPlans(config, Path(root) / "state.json", calendar=calendar)
            self.assertIsNone(plans.snapshot(live))
            self.assertTrue(started.wait(2))
            self.assertIsNone(plans.snapshot(live))
            self.assertFalse(plans.state_path.exists())
            release.set()
            calendar.for_day(datetime.fromisoformat(at).astimezone().date())
            self.assertEqual(plans.snapshot(live)["id"], "actual")
            run.assert_called_once()

    def test_failed_calendar_still_leaves_the_time_fallback(self):
        at = "2026-09-29T10:00:00+02:00"
        live = {"meeting_id": "call", "meeting": "Zoom", "started_at": at}
        plan = {"id": "planned", "starts_at": at, "items": [], "title": "Planned"}
        failed = SimpleNamespace(returncode=1, stdout="")
        with tempfile.TemporaryDirectory() as root, patch("calendar_meetings.run_gws", return_value=failed):
            config = Path(root) / "plans.json"
            config.write_text(json.dumps({"version": 1, "plans": [plan]}))
            plans = CallPlans(config, Path(root) / "state.json", calendar=CalendarMeetings(executable="fake"))
            deadline = time.monotonic() + 3
            while (found := plans.snapshot(live)) is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(found["id"], "planned")

    @unittest.skipUnless(os.name == "posix", "POSIX process groups")
    def test_timeout_kills_child(self):
        import fcntl
        # The child alone holds this lock. Even an unreaped zombie has released it.
        child = """import fcntl, sys, time
f = open(sys.argv[1], 'w')
fcntl.flock(f, fcntl.LOCK_EX)
f.write('ready')
f.flush()
time.sleep(10)"""
        parent = "import subprocess, sys; subprocess.run([sys.executable, '-c', sys.argv[1], sys.argv[2]])"
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root) / "child"
            with self.assertRaises(subprocess.TimeoutExpired):
                run_gws([sys.executable, "-c", parent, child, str(marker)], timeout=2)
            with marker.open() as stream:
                self.assertEqual(stream.read(), "ready")
                deadline = time.monotonic() + 1
                while True:
                    try:
                        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        if time.monotonic() >= deadline:
                            self.fail("child still holds its lock after timeout")
                        time.sleep(0.01)
