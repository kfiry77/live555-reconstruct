import tarfile
import tempfile
import unittest
from pathlib import Path

from release_history.importer import audit_history, import_history
from release_history.inventory import InventoryError, git
from test_snapshot import archive_bytes, fixture_entry


class ImporterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "cache"
        self.repo = self.root / "release.git"

    def entry(self, release, files):
        return fixture_entry(self.cache, archive_bytes(files), release)

    def test_one_commit_and_tag_per_snapshot_including_deletions_and_empty_diffs(self):
        first = self.entry("2010.04.09", {"live/deleted": b"old", "live/same": b"same"})
        files = {
            "live/.gitignore": b"*.hidden\n",
            "live/.gitattributes": b"*.hidden text\n",
            "live/file.hidden": b"intentional\r\n",
            "live/same": b"same",
            'live/bin/spaced "name".sh': b"#!/bin/sh\n",
            "live/alias": (tarfile.SYMTYPE, "/original/location"),
        }
        second = self.entry("2013.12.05", files)
        third = self.entry("2014.05.27", files)
        import_history(self.repo, self.cache, [first, second, third], lambda _: None)
        self.assertEqual(git(self.repo, "rev-list", "--count", "import").strip(), b"3")
        self.assertEqual(git(self.repo, "tag", "--list").splitlines(),
                         [b"live.2010.04.09", b"live.2013.12.05", b"live.2014.05.27"])
        self.assertIn(b"D\tdeleted", git(self.repo, "diff", "--name-status", "import~2", "import~1"))
        self.assertEqual(git(self.repo, "diff", "import~1", "import"), b"")
        self.assertEqual(git(self.repo, "show", "import:file.hidden"), b"intentional\r\n")
        self.assertEqual(git(self.repo, "show", "import:alias"), b"/original/location")
        self.assertRegex(git(self.repo, "ls-tree", "-r", "import"), rb"120000 blob.*alias")
        self.assertRegex(git(self.repo, "ls-tree", "-r", "import"), rb"100755 blob.*spaced")
        self.assertEqual(git(self.repo, "for-each-ref", "refs/live555"), b"")

    def test_invalid_archive_never_publishes_its_commit_or_tag(self):
        first = self.entry("2010.04.09", {"live/file": b"original"})
        invalid = self.entry("2013.12.05", {"../escape": b"invalid"})
        with self.assertRaisesRegex(InventoryError, "unsafe archive path"):
            import_history(self.repo, self.cache, [first, invalid], lambda _: None)
        self.assertEqual(git(self.repo, "tag", "--list").splitlines(), [b"live.2010.04.09"])
        self.assertEqual(git(self.repo, "rev-list", "--count", "import").strip(), b"1")

    def test_resume_checks_prefix_and_does_not_rewrite_releases(self):
        first = self.entry("2010.04.09", {"live/file": b"original"})
        second = self.entry("2013.12.05", {"live/file": b"new"})
        original = (self.cache / second["sha256"]).read_bytes()
        (self.cache / second["sha256"]).write_bytes(b"interrupted download")
        with self.assertRaisesRegex(InventoryError, "SHA-256 mismatch"):
            import_history(self.repo, self.cache, [first, second], lambda _: None)
        old = git(self.repo, "rev-parse", "import")
        (self.cache / second["sha256"]).write_bytes(original)
        with self.assertRaisesRegex(InventoryError, "import is incomplete"):
            audit_history(self.repo, self.cache, [first, second])
        import_history(self.repo, self.cache, [first, second], lambda _: None)
        self.assertEqual(git(self.repo, "rev-parse", "import~1"), old)
        self.assertEqual(git(self.repo, "rev-parse", "refs/tags/live.2010.04.09"), old)
        self.assertEqual(audit_history(self.repo, self.cache, [first, second]), 2)

    def test_resume_rejects_changed_provenance_or_conflicting_tag(self):
        first = self.entry("2010.04.09", {"live/file": b"original"})
        second = self.entry("2013.12.05", {"live/file": b"new"})
        import_history(self.repo, self.cache, [first], lambda _: None)
        changed = {**first, "source": {"url": "https://example.invalid/other.tar"}}
        with self.assertRaisesRegex(InventoryError, "provenance mismatch"):
            import_history(self.repo, self.cache, [changed, second], lambda _: None)
        git(self.repo, "update-ref", "-d", "refs/tags/live.2010.04.09")
        with self.assertRaisesRegex(InventoryError, "conflicting or missing tag"):
            import_history(self.repo, self.cache, [first, second], lambda _: None)
        self.assertEqual(git(self.repo, "rev-list", "--count", "import").strip(), b"1")
        self.assertEqual(git(self.repo, "tag", "--list"), b"")
