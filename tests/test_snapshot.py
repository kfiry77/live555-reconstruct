import hashlib
import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from release_history.inventory import InventoryError, cache_archive
from release_history.snapshot import extracted, fingerprint


def archive_bytes(entries, mode="w"):
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode=mode) as archive:
        for name, content in entries.items():
            member = tarfile.TarInfo(name)
            if isinstance(content, bytes):
                member.size = len(content)
                member.mode = 0o755 if name.endswith(".sh") else 0o644
                archive.addfile(member, io.BytesIO(content))
            else:
                member.type, member.linkname = content
                archive.addfile(member)
    return payload.getvalue()


def fixture_entry(cache, payload, release="2006.03.16"):
    return {
        "date": release,
        "source": {"url": "https://example.invalid/fixture.tar"},
        "sha256": cache_archive(cache, lambda stream: stream.write(payload)),
    }


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_snapshot_preserves_bytes_and_modes_without_wrapper(self):
        entry = fixture_entry(self.root, archive_bytes({
            "live/bin/run.sh": b"binary\x00\xff\r\n",
            "live/bin/copy": (tarfile.LNKTYPE, "live/bin/run.sh"),
            "live/data/link": (tarfile.SYMTYPE, "../bin/run.sh"),
        }, "w:gz"))
        with extracted(self.root, entry) as files:
            expected = {b"bin/run.sh": b"binary\x00\xff\r\n", b"data/link": b"../bin/run.sh"}
            tree = fingerprint(files)
            staged_file = files[b"bin/run.sh"].content
            self.assertEqual(set(tree), {b"bin/run.sh", b"bin/copy", b"data/link"})
            self.assertEqual(tree[b"bin/run.sh"][0], "100755")
            self.assertEqual(tree[b"bin/copy"], tree[b"bin/run.sh"])
            self.assertEqual(tree[b"data/link"][0], "120000")
            for path, content in expected.items():
                oid = hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
                self.assertEqual(tree[path][1], oid)
        self.assertFalse(staged_file.exists())

    def test_external_symlinks_are_bytes_and_never_materialized(self):
        external = self.root / "external"
        external.write_bytes(b"must not read or modify")
        paths = {"absolute": str(external), "relative": "../../outside"}
        entry = fixture_entry(self.root, archive_bytes({
            f"live/test/{key}": (tarfile.SYMTYPE, value) for key, value in paths.items()
        }))
        with patch.object(Path, "symlink_to", side_effect=AssertionError("materialized a symlink")):
            with extracted(self.root, entry) as files:
                for key, value in paths.items():
                    blob = files[f"test/{key}".encode()]
                    self.assertEqual((blob.mode, blob.content), ("120000", value.encode()))
        self.assertEqual(external.read_bytes(), b"must not read or modify")

    def test_rejects_escape_metadata_symlink_ancestor_and_corruption(self):
        escape = self.root / "escape"
        fixtures = [
            archive_bytes({str(escape): b"outside"}),
            archive_bytes({"live/.git/config": b"metadata"}),
            archive_bytes({"live/link": (tarfile.SYMTYPE, "."), "live/link/child": b"child"}),
            archive_bytes({"live/link": (tarfile.LNKTYPE, "../escape")}),
            archive_bytes({"live/file": b"truncated"})[:1030],
            archive_bytes({"live/file": b"valid header, corrupt trailer"})[:1024] + b"X" * 1024,
        ]
        for payload in fixtures:
            with self.subTest(prefix=payload[:20]):
                with self.assertRaisesRegex(InventoryError, "2006.03.16"):
                    with extracted(self.root, fixture_entry(self.root, payload)):
                        self.fail("invalid archive passed preflight")
        self.assertFalse(escape.exists())
