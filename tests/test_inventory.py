import gzip
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from release_history.inventory import InventoryError, freeze, mirror_entries


class InventoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.mirror = self.root / "mirror"
        self.mirror.mkdir()
        self.cache = self.root / "cache"
        self.git("init", "-q")

    def git(self, *args):
        return subprocess.check_output([
            "git", "-C", str(self.mirror), "-c", "user.name=Test",
            "-c", "user.email=test@example.invalid", *args,
        ], text=True).strip()

    def add(self, path, payload):
        archive = self.mirror / "yearly" / path
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_bytes(payload)

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "archive inventory fixture")
        return self.git("rev-parse", "HEAD")

    def test_inventory_reads_pinned_blobs_in_date_order_and_freezes(self):
        plain = b"plain archive bytes"
        compressed = gzip.compress(b"compressed archive bytes")
        late = "2020/live.2020.01.01a.tar.gz"
        self.add(late, compressed)
        self.add("2006/live.2006.03.16.tar", plain)
        revision = self.commit()
        self.add(late, gzip.compress(b"a change after the pinned revision"))
        self.commit()
        entries = mirror_entries(self.mirror, self.cache, revision)
        self.assertEqual([e["date"] for e in entries], ["2006.03.16", "2020.01.01"])
        self.assertEqual([e["source"]["revision"] for e in entries], [revision, revision])
        self.assertEqual(entries[1]["source"]["path"], f"yearly/{late}")
        for entry, expected in zip(entries, [plain, compressed], strict=True):
            self.assertEqual(entry["sha256"], hashlib.sha256(expected).hexdigest())
            self.assertEqual((self.cache / entry["sha256"]).read_bytes(), expected)
        manifest = self.root / "manifest.json"
        freeze(manifest, entries)
        with self.assertRaisesRegex(InventoryError, "refusing to replace"):
            freeze(manifest, [])
        self.assertEqual(json.loads(manifest.read_text())["releases"], entries)

    def test_invalid_and_duplicate_dates_stop_before_caching(self):
        self.add("2021/live.2021.02.29.tar", b"impossible date")
        with self.assertRaisesRegex(InventoryError, "invalid release date"):
            mirror_entries(self.mirror, self.cache, self.commit())
        (self.mirror / "yearly/2021/live.2021.02.29.tar").unlink()
        self.add("2020/live.2020.01.01.tar", b"one candidate")
        self.add("2020/live.2020.01.01.tar.gz", b"another candidate")
        with self.assertRaisesRegex(InventoryError, "ambiguous release 2020.01.01"):
            mirror_entries(self.mirror, self.cache, self.commit())
        self.assertFalse(self.cache.exists())
