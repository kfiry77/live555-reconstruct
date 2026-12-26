import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from release_history.inventory import InventoryError
from release_history.supplement import combine
from test_snapshot import archive_bytes, fixture_entry


def release_archive(release, content, mode="w"):
    return archive_bytes({
        "live/liveMedia/include/liveMedia_version.hh":
            f'#define LIVEMEDIA_LIBRARY_VERSION_STRING "{release}"\n'.encode(),
        "live/file": content,
    }, mode)


class SupplementTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cache = Path(temp.name)

    def candidate(self, release, payload, address="source"):
        return {
            "date": release,
            "url": f"https://example.invalid/{address}",
            "evidence": "https://example.invalid/checksums",
            "algorithm": "sha512",
            "checksum": hashlib.sha512(payload).hexdigest(),
        }

    def test_adds_verified_gap_and_coalesces_matching_baseline(self):
        late = "2014.05.27"
        early = "2013.12.05"
        baseline = fixture_entry(self.cache, release_archive(late, b"same"), late)
        early_bytes = release_archive(early, b"new")
        late_bytes = release_archive(late, b"same", "w:gz")
        a = self.candidate(early, early_bytes, "early")
        b = self.candidate(late, late_bytes, "late")
        downloads = {a["url"]: early_bytes, b["url"]: late_bytes}
        with patch("release_history.supplement._download",
                   side_effect=lambda url, stream: stream.write(downloads[url])):
            entries = combine([baseline], self.cache, [b, a])
        self.assertEqual([entry["date"] for entry in entries], [early, late])
        self.assertEqual(entries[0]["source"]["evidence"], a["evidence"])
        self.assertEqual(entries[1], baseline)

    def test_rejects_conflicting_snapshots_and_wrong_release_metadata(self):
        release = "2014.05.27"
        baseline = fixture_entry(self.cache, release_archive(release, b"original"), release)
        for payload, error in [
            (release_archive(release, b"different"), "conflicting snapshots"),
            (release_archive("2014.05.28", b"original"), "metadata does not match"),
        ]:
            with patch("release_history.supplement._download",
                       side_effect=lambda url, stream: stream.write(payload)):
                with self.assertRaisesRegex(InventoryError, error):
                    combine([baseline], self.cache, [self.candidate(release, payload)])
