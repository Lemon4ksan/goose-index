import pathlib
import sys
import tomllib
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import judge  # noqa: E402


class TestJudge(unittest.TestCase):
    def test_clean_tags_filters_generic_and_normalizes(self):
        got = judge.clean_tags(["Goose", "goose-lang", "HTTP_2", "io uring", "HTTP_2", "library"])
        self.assertEqual(got, ["http-2", "io-uring"])

    def test_build_entry_and_toml_roundtrip(self):
        signals = {
            "meta": {"nameWithOwner": "Alice/goose-demo", "description": "demo"},
            "sidecars": {"demo.build": {"c_sources": '["a.c"]'}},
            "goose_paths": ["demo.goose"],
        }
        answer = {
            "verdict": "include",
            "confidence": "high",
            "entry": {
                "name": "goose-demo",
                "kind": "package",
                "category": "networking",
                "tags": ["http", "goose", "client"],
                "description": "A compact HTTP client written for testing the TOML roundtrip in Goose.",
                "platforms": ["linux", "macos"],
                "import_name": "demo",
                "import_subdir": "",
                "import_modules": ["demo.tls"],
                "upstream_fork": "",
                "system_libs_linux": ["libssl-dev"],
                "system_libs_macos": [],
                "system_libs_windows": [],
                "tools": ["gcc", "python3"],
                "compat_skip": "",
            },
        }
        entry = judge.build_entry(answer, signals)
        self.assertEqual(entry["id"], "alice-goose-demo")
        self.assertEqual(entry["tags"], ["http", "client"])
        self.assertTrue(entry["native"]["c"])
        self.assertEqual(entry["native"]["tools"], ["python3"])
        self.assertEqual(tomllib.loads(judge.toml_entry(entry)), entry)

    def test_plain_neutralizes_mentions_and_html(self):
        out = judge.plain("Hi @alice see #42 <script>[link](x)</script>")
        self.assertNotIn("<script>", out)
        self.assertNotIn("@alice", out)
        self.assertNotIn("#42", out)

    def test_fit_respects_budget(self):
        kept, dropped = judge.fit(["aaaa", "bbbb", "cccc"], 10)
        self.assertEqual(kept, ["aaaa", "bbbb"])
        self.assertEqual(dropped, 1)


if __name__ == "__main__":
    unittest.main()
