import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import compat  # noqa: E402


class TestCompat(unittest.TestCase):
    def test_plan_routes_entry_kinds(self):
        meta = {"exists": True, "latest_tag": "v0.1.0", "default_branch": "main"}
        pkg = {"kind": "package", "repo": "https://github.com/a/b", "import": {"name": "b"}}
        self.assertEqual(compat.plan(pkg, meta), ("probe", "v0.1.0"))

        sub = {"kind": "package", "repo": "https://github.com/a/b", "import": {"name": "b", "subdir": "pkg"}}
        self.assertEqual(compat.plan(sub, meta)[0], "skip")

        app = {"kind": "app", "repo": "https://github.com/a/b"}
        self.assertEqual(compat.plan(app, meta), ("program", "v0.1.0"))

        ed = {"kind": "editor", "repo": "https://github.com/a/b"}
        self.assertEqual(compat.plan(ed, meta)[0], "skip")

        skipped = {"kind": "package", "repo": "https://github.com/a/b", "compat": {"skip": "needs gpu"}}
        self.assertEqual(compat.plan(skipped, meta), ("skip", "needs gpu"))

        self.assertEqual(compat.plan(pkg, {"exists": False})[0], "skip")

    def test_first_error_skips_generic_wrapper_line(self):
        log = "compiling foo.c failed\nfoo.c:12:5: fatal error: 'uring.h' file not found\nexit status 1"
        self.assertEqual(compat.first_error(log), "foo.c:12:5: fatal error: 'uring.h' file not found")

    def test_clean_result_sanitizes_and_clamps_future_stamp(self):
        raw = {
            "status": "fail",
            "stage": "check",
            "detail": "bad\x00line",
            "requires": [
                {"name": "ok_pkg", "source": "github.com/a/b@v1"},
                {"name": "bad;name", "source": "github.com/a/b@v1"},
            ],
            "ran_at": "2099-01-01T00:00:00Z",
        }
        cleaned = compat.clean_result(raw, "v2026.6", "2026-12-17T12:00:00Z")
        self.assertEqual(cleaned["detail"], "badline")
        self.assertEqual(cleaned["requires"], [{"name": "ok_pkg", "source": "github.com/a/b@v1"}])
        self.assertEqual(cleaned["ran_at"], "2026-12-17T12:00:00Z")
        self.assertIsNone(compat.clean_result({"status": "bogus"}, "v2026.6", "2026-12-17T12:00:00Z"))

    def test_select_ids_stale_filters_only_missing_or_older_non_skip(self):
        es = {"fresh": {}, "old": {}, "skipped": {}, "missing": {}}
        prev = {
            "fresh": {"linux": {"status": "pass", "goose": "v2026.6"}},
            "old": {"linux": {"status": "pass", "goose": "v2026.5"}},
            "skipped": {"linux": {"status": "skip", "goose": "v2026.5"}},
        }
        with mock.patch.object(compat, "OS", "linux"), mock.patch.object(compat, "load_compat", return_value=prev):
            got = compat.select_ids(es, "0/1", "", stale=True, version="v2026.6")
        self.assertEqual(set(got), {"old", "missing"})

    def test_history_snapshot_and_regression_diff(self):
        doc1 = {
            "goose": "v2026.5",
            "ran_at": "2026-12-07T00:00:00Z",
            "results": {
                "a": {"linux": {"status": "pass", "goose": "v2026.5"}, "macos": {"status": "pass", "goose": "v2026.5"}, "windows": {"status": "pass", "goose": "v2026.5"}},
                "b": {"linux": {"status": "fail", "goose": "v2026.5"}, "macos": {"status": "fail", "goose": "v2026.5"}, "windows": {"status": "fail", "goose": "v2026.5"}},
            },
        }
        doc2 = {
            "goose": "v2026.6",
            "ran_at": "2026-12-14T00:00:00Z",
            "results": {
                "a": {"linux": {"status": "fail", "goose": "v2026.6"}, "macos": {"status": "pass", "goose": "v2026.6"}, "windows": {"status": "pass", "goose": "v2026.6"}},
                "b": {"linux": {"status": "pass", "goose": "v2026.6"}, "macos": {"status": "pass", "goose": "v2026.5"}, "windows": {"status": "pass", "goose": "v2026.6"}},
            },
        }
        rels = [compat.snap_of(doc1), compat.snap_of(doc2)]
        compat.recompute_diffs(rels)
        self.assertEqual(rels[1]["statuses"]["b"], "p-p")
        self.assertEqual(rels[1]["regressed"], [{"id": "a", "oses": ["linux"], "from": "ppp", "to": "fpp"}])
        self.assertEqual(rels[1]["fixed"], [{"id": "b", "oses": ["linux", "windows"], "from": "fff", "to": "p-p"}])


if __name__ == "__main__":
    unittest.main()
