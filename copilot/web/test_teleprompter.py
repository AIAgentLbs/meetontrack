"""MEETONTRACK-234: when the teleprompter asks, what it sends and what it shows."""
import json
import unittest
from types import SimpleNamespace

import teleprompter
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
    now = 1765188000.0 + 600  # 10:10 UTC on 2026-12-08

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


class TeleprompterTests(unittest.TestCase):
    def test_asks_once_when_their_turn_ends_and_sends_only_new_lines_after(self):
        session = FakeSession([answer(), answer(show=False), answer()])
        tp, clock = prompter(FakeAI(session))
        first = call(line("microphone", "Добрый день", 0), line("system", "Здравствуйте, расскажите о продукте", 5))
        tp.observe(call(*first["segments"][:1]))  # I spoke last: nothing
        settle(tp)
        self.assertEqual(session.asked, [])
        tp.observe(first)
        tp.observe(first)  # the same line asks once
        settle(tp)
        self.assertEqual(len(session.asked), 1)
        self.assertIn("Цель: пилот на 30 дней.", session.asked[0])
        self.assertIn("Собеседник: Здравствуйте", session.asked[0])
        phrase = tp.snapshot("m1")["phrase"]
        self.assertEqual((phrase["say"], phrase["mode"]), ("Что для вас главное в этом пилоте?", "warm"))
        # Within the pace only their question asks; it sends the new lines, not the pack again.
        second = call(*first["segments"], line("microphone", "Конечно", 8), line("system", "Понятно", 12))
        tp.observe(second)
        settle(tp)
        self.assertEqual(len(session.asked), 1)
        third = call(*second["segments"], line("system", "А это работает без облака?", 15))
        tp.observe(third)
        settle(tp)
        self.assertEqual(len(session.asked), 2)
        self.assertNotIn("Цель: пилот", session.asked[1])
        self.assertIn("Я: Конечно", session.asked[1])
        self.assertIn("вопрос", session.asked[1])
        self.assertEqual(tp.snapshot("m1")["phrase"]["say"], "Что для вас главное в этом пилоте?")  # show=false keeps it
        clock.now += teleprompter.SHOW_FOR
        self.assertIsNone(tp.snapshot("m1")["phrase"])

    def test_not_while_provisional_speech_or_turned_off_or_not_recording(self):
        session = FakeSession([answer()])
        tp, _ = prompter(FakeAI(session))
        tp.observe(call(line("system", "Вопрос?", 5), line("microphone", "Я", 6, provisional=True)))
        tp.observe({**call(line("system", "Вопрос?", 5)), "status": "idle"})
        tp.set_enabled("m1", False)
        tp.observe(call(line("system", "Вопрос?", 5)))
        settle(tp)
        self.assertEqual(session.asked, [])
        self.assertFalse(tp.snapshot("m1")["enabled"])

    def test_falls_back_to_one_request_per_phrase(self):
        ai = FakeAI(open_error=RuntimeError("app-server missing"))
        tp, _ = prompter(ai)
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
        self.assertEqual(tp.snapshot("m1")["phrase"]["mode"], "per-request")
        self.assertEqual(len(ai.runs), 1)
        tp.observe(call(line("system", "Сколько стоит?", 5), line("system", "А скидки есть?", 9)))
        settle(tp)
        self.assertEqual((ai.opened, len(ai.runs)), (1, 2))  # a failed open is not retried per phrase
        # A warm session that fails mid-call answers this phrase per request, then reopens.
        session = FakeSession([RuntimeError("turn failed")])
        ai = FakeAI(session)
        tp, _ = prompter(ai)
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
        self.assertTrue(session.closed)
        self.assertEqual(tp.snapshot("m1")["phrase"]["mode"], "per-request")

    def test_a_number_from_nowhere_becomes_a_promise_to_clarify(self):
        tp, _ = prompter(FakeAI(FakeSession([answer(say="Пилот стоит 500 евро в месяц")])))
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
        self.assertEqual(tp.snapshot("m1")["phrase"]["say"], teleprompter.FALLBACK_SAY)
        self.assertTrue(grounded("Пилот на 30 дней", "Цель: пилот на 30 дней."))

    def test_a_failure_blanks_the_slot(self):
        tp, _ = prompter(FakeAI(FakeSession([answer(), "not json"])))
        tp.observe(call(line("system", "Сколько стоит?", 5)))
        settle(tp)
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


if __name__ == "__main__":
    unittest.main()
