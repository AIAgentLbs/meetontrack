import json
import tempfile
import unittest
from pathlib import Path

from interface_preferences import best_owner_name, fill_owner_name, interface_preferences, save_preferences


class InterfacePreferencesTests(unittest.TestCase):
    def test_glossary_seeds_only_from_active_names_until_edited(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "config.json"
        (root / "repos.json").write_text('{"repositories":[{"name":"Unchosen"}]}')
        active = root / "active-repos.json"
        active.write_text(json.dumps({"repositories": [
            {"name": "Zelmap", "path": "/unused"}, {"name": "zelmap"}, {}, None, {"name": "Фиксю"}]}))
        self.assertEqual(interface_preferences(path), {"glossary": [{"name": "Zelmap"}, {"name": "Фиксю"}]})
        self.assertFalse(path.exists())
        other = {"ai": {"choice": {"provider": "fixture"}}, "untouched": [1]}
        path.write_text(json.dumps(other))
        save_preferences(path, {"transcript_hidden": True})
        self.assertNotIn("glossary", json.loads(path.read_text()))
        for entries in (interface_preferences(path)["glossary"], [{"name": "Зилва", "mishearings": ["зил ва"]}, {"name": "Qoqri"}], []):
            save_preferences(path, {"glossary": entries})
            self.assertEqual(interface_preferences(path)["glossary"], entries)
            self.assertEqual(json.loads(path.read_text()), {**other, "transcript_hidden": True, "glossary": entries})

    def test_malformed_glossary_is_ignored_on_read_and_refused_on_save(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = root / "config.json"
        for bad in ("Zelmap", {}, [None], [{"name": " "}], [{"name": "A\nB"}],
                    [{"name": "Zelmap", "mishearings": "zel map"}], [{"name": "Zelmap", "mishearings": [2]}],
                    [{"name": "Zelmap", "mishearings": [""]}], [{"name": "Zelmap", "other": 1}]):
            data = {"glossary": bad, "interface_language": "en"}
            path.write_text(json.dumps(data))
            self.assertEqual(interface_preferences(path), {"interface_language": "en"})
            with self.assertRaises(ValueError):
                save_preferences(path, {"glossary": bad})
            self.assertEqual(json.loads(path.read_text()), data)
        path.write_text('{"glossary":[null, {"name":"Zelmap"}]}')
        self.assertEqual(interface_preferences(path), {"glossary": [{"name": "Zelmap"}]})
        for invalid in ("not json", "null", '{"repositories":42}'):
            (root / "active-repos.json").write_text(invalid)
            path.write_text("{}")
            self.assertEqual(interface_preferences(path), {})
        path.write_text("broken")
        with self.assertRaises(ValueError):
            save_preferences(path, {"glossary": [{"name": "Zelmap"}]})
        self.assertEqual(path.read_text(), "broken")

    def test_explicit_choice_only_and_no_other_config_is_exposed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            for language in ("en", "ru"):
                settings = {"interface_language": language, "transcription": {"language": "de"},
                            "private_setting": "synthetic-secret"}
                path.write_text(json.dumps(settings), encoding="utf-8")
                self.assertEqual(interface_preferences(path), {"interface_language": language})
                self.assertEqual(json.loads(path.read_text()), settings)

    def test_missing_automatic_unknown_or_invalid_config_keeps_legacy_behaviour(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            self.assertEqual(interface_preferences(path), {})
            for value in ('{}', '{"interface_language":"auto"}', '{"interface_language":"de"}',
                          '{"interface_language":null}', '{"transcript_hidden":1}', '{"transcript_hidden":"true"}',
                          '{"call_overview_statuses":"open"}', '{"call_overview_statuses":["open","open"]}',
                          '{"call_overview_statuses":["done"]}', '{"call_overview_statuses":[{}]}',
                          '[]', 'null', 'not json'):
                path.write_text(value, encoding="utf-8")
                self.assertEqual(interface_preferences(path), {})

    def test_settings_save_changes_only_given_keys_and_is_read_back(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            others = {"ai": {"choice": {"provider": "x"}}, "interface_language": "ru", "keep_audio": True}
            path.write_text(json.dumps(others), encoding="utf-8")
            self.assertEqual(save_preferences(path, {"interface_language": "en"}), {"interface_language": "en"})
            self.assertEqual(json.loads(path.read_text()), {**others, "interface_language": "en"})
            save_preferences(path, {"transcript_hidden": True})
            self.assertEqual(json.loads(path.read_text()),
                             {**others, "interface_language": "en", "transcript_hidden": True})
            self.assertEqual(interface_preferences(path), {"interface_language": "en", "transcript_hidden": True})
            save_preferences(path, {"call_overview_statuses": ["clarify"]})
            self.assertEqual(interface_preferences(path)["call_overview_statuses"], ["clarify"])
            save_preferences(path, {"call_overview_statuses": []})  # every status off is a valid choice
            self.assertEqual(json.loads(path.read_text()),
                             {**others, "interface_language": "en", "transcript_hidden": True, "call_overview_statuses": []})
            path.unlink()
            save_preferences(path, {"transcript_hidden": False})  # a missing file becomes the first setting
            self.assertEqual(json.loads(path.read_text()), {"transcript_hidden": False})

    def test_settings_save_refuses_unknown_values_and_broken_config(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            for change in ({}, [], None, {"interface_language": "auto"}, {"interface_language": 1},
                           {"transcript_hidden": 1}, {"transcript_hidden": "true"}, {"keep_audio": False},
                           {"call_overview_statuses": ["open", "maybe"]}, {"call_overview_statuses": "open"},
                           {"call_overview_statuses": [["open"]]},
                           {"interface_language": "en", "recordings_dir": "/elsewhere"}):
                with self.assertRaises(ValueError):
                    save_preferences(path, change)
            self.assertFalse(path.exists())
            for broken in ("not json", "[]"):
                path.write_text(broken, encoding="utf-8")
                with self.assertRaises(ValueError):
                    save_preferences(path, {"interface_language": "en"})
                self.assertEqual(path.read_text(), broken)


class OwnerNameTests(unittest.TestCase):
    """MEETONTRACK-246: Settings get the owner's name once, from Gmail send-as names; theirs is never replaced."""
    NAMES = ["Михаил", "Michael CTO", "Michael S", "Michael S", "Михаил Садофьев", "SM", "Michael S",
             "Михаил Садофьев", "Beauty Sleep"]

    def test_full_name_used_most_wins(self):
        self.assertEqual(best_owner_name(self.NAMES), "Михаил Садофьев")
        self.assertEqual(best_owner_name(["Michael S", "SM"]), "")

    def test_filled_once_and_never_over_the_persons_choice(self):
        import tempfile
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / "config.json"
            path.write_text('{"ai": {"choice": "x"}}', encoding="utf-8")
            self.assertEqual(fill_owner_name(path, self.NAMES), "Михаил Садофьев")
            save_preferences(path, {"user_name": "Миша"})
            self.assertEqual(fill_owner_name(path, self.NAMES), "")
            save_preferences(path, {"user_name": ""})
            self.assertEqual(fill_owner_name(path, self.NAMES), "")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["ai"], {"choice": "x"})


if __name__ == "__main__":
    unittest.main()
