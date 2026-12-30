import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class ReleaseGateTests(unittest.TestCase):
    def test_step_three_requires_one_minute_before_speaking(self):
        script = Path(__file__).resolve().parents[2] / "scripts/release-gate-after-call.py"
        spec = importlib.util.spec_from_file_location("after_call_gate", script)
        gate = importlib.util.module_from_spec(spec)
        with patch("sys.path", sys.path.copy()):
            spec.loader.exec_module(gate)
        with tempfile.TemporaryDirectory() as tmp:
            gate.CONFIG = Path(tmp) / "config.json"
            gate.STATE = Path(tmp) / "state.json"
            for settings, valid in [({}, False), ({"silence_stop_seconds": 300}, False),
                                    ({"silence_stop_seconds": 90, "silence_stop_minutes": 1}, False),
                                    ({"silence_stop_seconds": 60}, True), ({"silence_stop_minutes": 1}, True)]:
                gate.CONFIG.write_text(json.dumps({"auto_record": settings}))
                gate.state(failed=[])
                with self.subTest(settings=settings), patch.object(gate, "say_for", side_effect=StopIteration), \
                        patch("builtins.print"):
                    with self.assertRaises(StopIteration if valid else SystemExit) as stopped:
                        gate.step3()
                    if not valid:
                        self.assertEqual(stopped.exception.code, 1)
                        self.assertIn("3 no-call-audio veto", gate.failed())
