import datetime
import json
import pathlib
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import build  # noqa: E402
import archive_swh  # noqa: E402


def make_entry(id_, name, kind="package", category="databases", tags=(), repo=None,
               stars=0, latest_tag="v0.1.0", available=True, requires=(), compat=None,
               license_="MIT"):
    repo = repo if repo is not None else f"https://github.com/alice/{name}"
    return {
        "id": id_, "name": name, "kind": kind, "category": category,
        "tags": list(tags), "description": f"Description of {name} for testing.",
        "repo": repo, "url": repo, "page": f"{build.SITE}p/{id_}/",
        "available": available, "archived": False, "latest_tag": latest_tag,
        "tag_count": 1 if latest_tag else 0, "default_branch": "main",
        "last_commit": "2026-12-15T10:00:00Z", "created": "2026-12-10T10:00:00Z",
        "stars": stars, "license": license_, "license_source": "github",
        "platforms": ["linux", "macos", "windows"],
        "native": {"c": False, "cmake": False, "system_libs": {"linux": [], "macos": [], "windows": []}, "tools": []},
        "upstream_fork": None,
        "import": {"name": name.replace("-", "_"), "source": repo.removeprefix("https://"),
                   "ref": latest_tag or "main", "pinned": bool(latest_tag), "commit": "deadbeef",
                   "line": f'import {name.replace("-", "_")} from "{repo.removeprefix("https://")}@{latest_tag or "main"}";',
                   "modules": [], "subdir": None} if kind in ("package", "binding") else None,
        "compat": compat,
        "requires": list(requires),
    }


class TestBuild(unittest.TestCase):
    def test_dep_graph_resolves_short_and_renamed_sources(self):
        base = make_entry("sorins-asn1goose", "goose-asn1", repo="https://github.com/SorinS/goose-asn1")
        user = make_entry("sorins-x509", "goose-x509", repo="https://github.com/SorinS/goose-x509",
                          requires=[{"name": "asn1", "source": "SorinS/asn1goose@v0.9.5"}])
        resolve, used_by = build.build_dep_graph([base, user])
        self.assertEqual(resolve("SorinS/asn1goose@v0.9.5")["id"], "sorins-asn1goose")
        self.assertEqual(resolve("github.com/SorinS/goose-asn1@v0.9.9")["id"], "sorins-asn1goose")
        self.assertEqual([e["id"] for e in used_by["sorins-asn1goose"]], ["sorins-x509"])

    def test_find_similar_ranks_same_name_and_shared_tags_first(self):
        a = make_entry("a-goose-sqlite", "goose-sqlite", kind="binding", tags=["sqlite", "sql"])
        b = make_entry("b-goose-sqlite", "goose-sqlite", kind="binding", tags=["sqlite"])
        c = make_entry("c-goose-pg", "goose-postgres", kind="package", tags=["postgres", "sql"])
        gone = make_entry("d-goose-sqlite", "goose-sqlite", kind="binding", tags=["sqlite"], available=False)
        sim = build.find_similar(a, [a, c, b, gone])
        self.assertEqual([e["id"] for e in sim], ["b-goose-sqlite", "c-goose-pg"])

    def test_badge_svg_produces_valid_xml(self):
        e_tested = make_entry("alice-http", "goose-http", compat={
            "linux": {"status": "pass"}, "macos": {"status": "check"}, "windows": {"status": "fail"},
        })
        svg1 = build.badge_svg(e_tested, {"goose": "v2026.6"})
        root1 = ET.fromstring(svg1)
        self.assertEqual(root1.attrib["height"], "20")

        e_untested = make_entry("alice-ed", "a & b", kind="editor", latest_tag=None)
        svg2 = build.badge_svg(e_untested, {"goose": "v2026.6"})
        self.assertIn("listed", ET.tostring(ET.fromstring(svg2), encoding="unicode"))

    def test_feeds_and_llms_and_search_json(self):
        cats = [{"id": "databases", "title": "Databases", "scope": "DB drivers.", "count": 1}]
        e = make_entry("alice-db", "goose-db", tags=["sql"], license_="none",
                       compat={"linux": {"status": "pass", "goose": "v2026.6"}})
        at = "2026-12-17T12:00:00Z"
        compat_doc = {"goose": "v2026.6", "ran_at": at}

        f1 = ET.fromstring(build.feed_new_xml(cats, [e], compat_doc, at))
        f2 = ET.fromstring(build.feed_releases_xml(cats, [e], compat_doc, at))
        ns = {"a": "http://www.w3.org/2005/Atom"}
        self.assertEqual(len(f1.findall("a:entry", ns)), 1)
        self.assertTrue(f2.findtext("a:entry/a:id", namespaces=ns).endswith("#v0.1.0"))

        summary = build.llms_txt(cats, [e], compat_doc, at)
        full = build.llms_full_txt(cats, [e], compat_doc, at)
        self.assertIn("llms-full.txt", summary)
        self.assertIn("License: none (do not reuse)", full)
        self.assertIn("Import: `import goose_db", full)

        sdoc = json.loads(build.search_json(cats, [e], datetime.datetime(2026, 12, 17, tzinfo=datetime.timezone.utc), compat_doc))
        self.assertEqual(sdoc["entries"][0]["id"], "alice-db")
        self.assertEqual(sdoc["entries"][0]["pu"], 1)

    def test_swh_helpers_and_license_gate(self):
        self.assertTrue(archive_swh.is_open_licensed({"kind": "package"}, {"license": "MIT"}))
        self.assertFalse(archive_swh.is_open_licensed({"kind": "package"}, {"license": "none"}))
        self.assertFalse(archive_swh.is_open_licensed({"kind": "package"}, {"license": "other"}))
        self.assertTrue(archive_swh.is_open_licensed({"license_override": "Apache-2.0"}, {"license": "none"}))

        now = datetime.datetime(2026, 12, 17, tzinfo=datetime.timezone.utc)
        # Unlicensed live repo is never queued for submission
        self.assertIsNone(archive_swh.needs_check(
            "a", {"kind": "package", "repo": "https://github.com/a/b"}, {"exists": True, "license": "none"}, None, now))
        # Gone repo IS queued (read-only check for pre-existing snapshot)
        self.assertIsNotNone(archive_swh.needs_check(
            "a", {"kind": "package", "repo": "https://github.com/a/b"}, {"exists": False, "license": "none"}, None, now))

        url = build.swh_browse_url({"status": "archived", "url": "https://github.com/a/b", "snapshot": "deadbeef"})
        self.assertIn("/browse/snapshot/deadbeef/directory/", url)
        self.assertIsNone(build.swh_browse_url({"status": "pending", "url": "https://github.com/a/b"}))


if __name__ == "__main__":
    unittest.main()
