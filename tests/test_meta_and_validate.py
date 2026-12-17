import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import fetch_meta  # noqa: E402
import validate  # noqa: E402


class TestFetchMeta(unittest.TestCase):
    def test_latest_tag_prefers_highest_semver_over_newer_backport_or_prerelease(self):
        nodes = [
            {"name": "v2.0.0-rc1", "target": {"oid": "aaa"}},
            {"name": "v1.2.9", "target": {"oid": "bbb"}},
            {"name": "v1.10.0", "target": {"oid": "ccc"}},
            {"name": "v1.9.1", "target": {"oid": "ddd"}},
        ]
        self.assertEqual(fetch_meta.latest_tag(nodes)["name"], "v1.10.0")

    def test_latest_tag_falls_back_to_newest_non_version_tag(self):
        nodes = [
            {"name": "nightly-2026-12", "target": {"oid": "aaa"}},
            {"name": "alpha", "target": {"oid": "bbb"}},
        ]
        self.assertEqual(fetch_meta.latest_tag(nodes)["name"], "nightly-2026-12")
        self.assertIsNone(fetch_meta.latest_tag([]))

    def test_commit_of_handles_lightweight_and_annotated_tags(self):
        self.assertEqual(fetch_meta.commit_of({"target": {"oid": "111"}}), "111")
        self.assertEqual(fetch_meta.commit_of({"target": {"oid": "tagobj", "target": {"oid": "222"}}}), "222")
        self.assertIsNone(fetch_meta.commit_of(None))

    def test_to_meta_tracks_rename_delete_and_hijack(self):
        node = {
            "id": "R_123",
            "url": "https://github.com/owner/new-name",
            "isArchived": False,
            "stargazerCount": 7,
            "createdAt": "2026-11-01T00:00:00Z",
            "description": "Some repo",
            "licenseInfo": {"spdxId": "NOASSERTION"},
            "defaultBranchRef": {"name": "main", "target": {"committedDate": "2026-12-01T00:00:00Z"}},
            "tags": {"totalCount": 1, "nodes": [{"name": "v0.2.0", "target": {"oid": "abc"}}]},
        }
        m = fetch_meta.to_meta("https://github.com/owner/old-name", node, {"repo_id": "R_123"})
        self.assertTrue(m["exists"])
        self.assertEqual(m["canonical_repo"], "https://github.com/owner/new-name")
        self.assertEqual(m["license"], "other")
        self.assertEqual(m["latest_tag"], "v0.2.0")
        self.assertEqual(m["latest_tag_commit"], "abc")

        gone = fetch_meta.to_meta("https://github.com/owner/old-name", None, {"repo_id": "R_123"})
        self.assertEqual(gone, {"exists": False, "repo_id": "R_123"})

        hijacked = fetch_meta.to_meta("https://github.com/owner/old-name", node, {"repo_id": "R_OTHER"})
        self.assertFalse(hijacked["exists"])
        self.assertEqual(hijacked["replaced_by"], "R_123")


class TestValidate(unittest.TestCase):
    def test_shingles_detects_six_word_overlap(self):
        a = "Fast HTTP/2 server for Goose written in pure C."
        b = "A fast HTTP 2 server for Goose with TLS support."
        self.assertTrue(validate.shingles(a) & validate.shingles(b))

    def test_shingles_short_text_is_empty(self):
        self.assertEqual(validate.shingles("only five words right here"), set())
        self.assertEqual(validate.shingles(None), set())


if __name__ == "__main__":
    unittest.main()
