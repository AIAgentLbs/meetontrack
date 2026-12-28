"""MEETONTRACK-234: when the teleprompter asks, what it sends and what it shows."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import teleprompter
import teleprompter_replay
from teleprompter import Teleprompter, grounded, talk_share, turn_ended

TICKET = SimpleNamespace(key="k1", state="ready")


def line(source, text, at, provisional=False):
    return {"source": source, "text": text, "timestamp": f"2026-12-08T10:{at // 60:02d}:{at % 60:02d}+00:00",
            "provisional": provisional}


def answer(show=True, say="Что для вас главное в этом пилоте?"):
    return json.dumps({"show": show, "move": "ask", "say": say, "cue": "главное в пилоте", "why": "цель",
                       "state": "on_track", "outcome": "критерии", "source": ""})


class FakeSession:
    def __init__(self, replies):
        self.replies, self.asked, self.closed = replies, [], False

    def ask(self, text, *, timeout, schema=None):
        self.asked.append(text)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def close(self):
        self.closed = True


class FakeAI:
    def __init__(self, session=None, open_error=None):
        self.session, self.open_error, self.opened, self.runs = session, open_error, 0, []

    def resolve(self, purpose):
        return TICKET

    def open_live(self, ticket, rules):
        self.opened += 1
        if self.open_error:
            raise self.open_error
        return self.session

    def run(self, purpose, prompt, ticket, **options):
        self.runs.append(prompt)
        return SimpleNamespace(text="Вот: " + answer(say="Сколько у вас звонков в неделю?"))


class Clock:
    now = 1796724000.0 + 600  # 10:10 UTC on 2026-12-08

    def __call__(self):
        return self.now


def prompter(ai):
    clock = Clock()
    tp = Teleprompter(ai, lambda transcript: "Цель: пилот на 30 дней.", clock=clock, log=lambda *_: None)
    return tp, clock


def call(*segments):
    return {"meeting_id": "m1", "status": "recording", "segments": list(segments)}


def settle(tp):
    tp.pool.submit(lambda: None).result(5)


WARM = answer(show=False)


class TeleprompterTests(unittest.TestCase):
    def setUp(self):  # these tests are about a call with the switch on; the default is off
        original = teleprompter.ON_BY_DEFAULT
        teleprompter.ON_BY_DEFAULT = True
        self.addCleanup(setattr, teleprompter, "ON_BY_DEFAULT", original)

    def test_a_call_starts_switched_off(self):
        teleprompter.ON_BY_DEFAULT = False
        prompter = Teleprompter(FakeAI(), lambda _: "")
        self.assertFalse(prompter.enabled("call"))
        self.assertTrue(prompter._excluded("call", {"timestamp": "2026-12-08T10:00:00Z"}))
        prompter.set_enabled("call", True)
        self.assertTrue(prompter.enabled("call"))

    def test_warms_at_call_start_then_asks_once_per_turn_with_only_new_lines(self):
        session = FakeSession([WARM, answer(), answer()])
        tp, clock = prompter(FakeAI(session))
        greeting = line("microphone", "Добрый день", 0)
        tp.observe(call(greeting))  # call start: the pack goes in, nothing shows
        settle(tp)
        self.assertEqual(len(session.asked), 1)
        self.assertIn("Цель: пилот на 30 дней.", session.asked[0])
        self.assertIsNone(tp.snapshot("m1")["phrase"])
        first = call(greeting, line("system", "Здравствуйте, расскажите о продукте", 5))
        tp.observe(first)
        tp.observe(first)  # the same line asks once
        settle(tp)
        self.assertEqual(len(session.asked), 2)
        self.assertNotIn("Цель: пилот", session.asked[1])
        self.assertIn("Собеседник: Здравствуйте", session.asked[1])
        self.assertNotIn("Добрый день", session.asked[1])
        phrase = tp.snapshot("m1")["phrase"]
        self.assertEqual((phrase["say"], phrase["mode"]), ("Что для вас главное в этом пилоте?", "warm"))
        # Within the pace a statement is consumed without asking, and never asked later.
        second = call(*first["segments"], line("system", "Понятно", 12))
        tp.observe(second)
        settle(tp)
        clock.now += teleprompter.PACE
        tp.observe(second)
        settle(tp)
        self.assertEqual(len(session.asked), 2)
        third = call(*second["segments"], line("system", "А это работает без облака?", 15))
        tp.observe(third)
        settle(tp)
        self.assertEqual(len(session.asked), 3)
        self.assertIn("Собеседник: Понятно", session.asked[2])
        self.assertIn("вопрос", session.asked[2])
        # The person says it: the phrase goes once their turn is a final line.
        said = call(*third["segments"], line("microphone", "Да, полностью локально", 20, provisional=True))
        tp.observe(said)
        self.assertIsNotNone(tp.snapshot("m1")["phrase"])
        said["segments"][-1]["provisional"] = False
        tp.observe(said)
        self.assertIsNone(tp.snapshot("m1")["phrase"])

    def test_switched_off_lines_are_never_sent_and_an_answer_in_flight_is_dropped(self):
        session = FakeSession([WARM, answer(), answer()])
        tp, clock = prompter(FakeAI(session))
        tp.observe(call(line("system", "Привет", 0)))
        settle(tp)
        tp.set_enabled("m1", False)
        private = line("microphone", "Это между нами", 602)  # said after the switch went off at 600
        tp.observe(call(line("system", "Привет", 0), private, line("system", "Вопрос?", 605)))
        settle(tp)
        self.assertEqual(len(session.asked), 1)
        self.assertFalse(tp.snapshot("m1")["enabled"])
        clock.now = Clock.now + 10
        tp.set_enabled("m1", True)
        tp.observe(call(line("system", "Привет", 0), private, line("system", "Вопрос?", 605),
                        line("system", "А теперь?", 615)))
        settle(tp)
        self.assertTrue(all("между нами" not in text for text in session.asked))
        # Not while recording stopped either.
        tp.observe({**call(line("system", "Еще вопрос?", 700)), "status": "idle"})
        settle(tp)
        self.assertTrue(session.closed)

    def test_falls_back_to_one_request_per_phrase(self):
        ai = FakeAI(open_error=RuntimeError("app-server missing"))
        tp, _ = prompter(ai)
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)  # the warm-up found no session; it asks nothing per request
        self.assertEqual(len(ai.runs), 0)
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
        self.assertEqual(tp.snapshot("m1")["phrase"]["mode"], "per-request")
        self.assertEqual((ai.opened, len(ai.runs)), (1, 1))  # a failed open is not retried per phrase
        tp.observe({**call(line("system", "Новый звонок?", 5)), "meeting_id": "m2"})
        settle(tp)
        self.assertEqual(ai.opened, 2)  # nor kept cold for the next call
        # A warm answer that is not the contract is retried per request.
        session = FakeSession([WARM, json.dumps({"show": "false", "say": "x"})])
        ai = FakeAI(session)
        tp, _ = prompter(ai)
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
        self.assertTrue(session.closed)
        self.assertEqual((tp.snapshot("m1")["phrase"]["mode"], len(ai.runs)), ("per-request", 1))

    def test_a_number_from_nowhere_becomes_a_promise_to_clarify(self):
        tp, _ = prompter(FakeAI(FakeSession([WARM, answer(say="Пилот стоит 500 евро в месяц")])))
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
        self.assertEqual(tp.snapshot("m1")["phrase"]["say"], teleprompter.FALLBACK_SAY)
        self.assertTrue(grounded("Пилот на 30 дней, 1 500 евро", "Цель: пилот на 30 дней за 1500 евро."))
        self.assertFalse(grounded("Скидка 50%", "бюджет 1500 USD"))
        self.assertFalse(grounded("Скидка 15", "бюджет 1500 USD"))

    def test_a_failure_blanks_the_slot(self):
        ai = FakeAI(FakeSession([WARM, answer(), "not json"]))
        ai.run = lambda *args, **options: SimpleNamespace(text="still not json")
        tp, clock = prompter(ai)
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
        self.assertIsNotNone(tp.snapshot("m1")["phrase"])
        clock.now += teleprompter.MIN_READ
        tp.observe(call(line("system", "Сколько стоит?", 5), line("system", "А когда?", 9)))
        settle(tp)
        self.assertIsNone(tp.snapshot("m1")["phrase"])
        self.assertTrue(tp.snapshot("m1")["error"])

    def test_cues(self):
        now = Clock.now
        segments = [line("microphone", "раз два три", 590), line("system", "раз", 595)]
        self.assertAlmostEqual(talk_share(segments, now), 0.75)
        self.assertIsNone(turn_ended(segments[:1]))
        self.assertEqual(turn_ended(segments), segments[1])

    def test_remote_final_asks_on_first_tick_despite_stale_mic_partial(self):
        session = FakeSession([WARM, answer()])
        tp, _ = prompter(FakeAI(session))
        mic = line("microphone", "Hello", 1, provisional=True)
        question = line("system", "Ready?", 10)
        tp.observe(call(mic))
        settle(tp)
        tp.observe(call(mic, question))
        settle(tp)
        self.assertEqual(len(session.asked), 2)
        self.assertIn("Ready?", session.asked[-1])
        self.assertNotIn("Hello", session.asked[-1])
        self.assertTrue(tp.snapshot("m1")["phrase"]["question"])

    def test_current_speech_still_blocks_a_prompt(self):
        question = line("system", "Ready?", 10)
        mic = line("microphone", "Wait", 12, provisional=True)
        self.assertIsNone(turn_ended([{**question, "provisional": True}]))
        self.assertIsNone(turn_ended([question, mic]))
        overlap = dict(line("microphone", "Wait", 8, provisional=True), end_timestamp=mic["timestamp"])
        self.assertIsNone(turn_ended([overlap, question]))

    def test_replay_delays_text_but_the_mic_still_takes_the_floor(self):
        greeting = line("microphone", "Hello", 0)
        question = dict(line("system", "Ready?", 5), end_timestamp=line("system", "", 8)["timestamp"])
        reply = line("microphone", "Yes", 12)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "call.json"
            path.write_text(json.dumps(call(greeting, question, reply)))
            for delay in (13, 4, 1.2, 0):
                session = FakeSession([WARM, answer()])
                args = ["replay", str(path)] + (["--final-delay", str(delay)] if delay else [])
                with patch("sys.argv", args), patch("sys.stdout", new_callable=io.StringIO) as out, \
                        patch("sys.stderr", new_callable=io.StringIO), \
                        patch.object(teleprompter_replay, "AIService", return_value=FakeAI(session)):
                    teleprompter_replay.main()
                if delay >= 4:  # The reply starts at or before the final.
                    self.assertEqual(len(session.asked), 1)  # warm-up only
                    self.assertEqual(out.getvalue(), "")
                else:
                    result = json.loads(out.getvalue())
                    self.assertEqual(result["at"], teleprompter._seconds(question["end_timestamp"]) + delay)
                    self.assertIn("Ready?", result["line"])
                    self.assertTrue(result["show"])

    def test_replay_rejects_invalid_delays_before_opening_a_call(self):
        for delay in ("-1", "nan", "inf"):
            with patch("sys.argv", ["replay", "unused", "--final-delay", delay]), \
                    patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit) as error:
                teleprompter_replay.main()
            self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
