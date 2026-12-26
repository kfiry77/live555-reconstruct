import hashlib
import re
from datetime import date
from urllib.parse import urlsplit
from urllib.request import urlopen

from .inventory import InventoryError, cache_archive
from .snapshot import extracted, fingerprint

VERSION = re.compile(rb'(?m)^#define[ \t]+LIVEMEDIA_LIBRARY_VERSION_STRING[ \t]+"([^"]+)"')


def _https(url):
    if isinstance(url, str):
        parsed = urlsplit(url)
        if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password:
            return url
    raise InventoryError("supplement and checksum evidence must use HTTPS URLs without credentials")


def _download(url, stream):
    limit = 64 * 1024 * 1024
    with urlopen(url, timeout=30) as response:
        _https(response.geturl())
        while chunk := response.read(65536):
            limit -= len(chunk)
            if limit < 0:
                raise InventoryError(f"{url}: archive exceeds 64 MiB")
            stream.write(chunk)


def _candidate(cache, item):
    if not isinstance(item, dict):
        raise InventoryError("supplement entries must be objects")
    release = item.get("date")
    if not isinstance(release, str) or not re.fullmatch(r"[0-9]{4}\.[0-9]{2}\.[0-9]{2}", release):
        raise InventoryError(f"invalid supplemental date: {release!r}")
    try:
        date.fromisoformat(release.replace(".", "-"))
    except ValueError as exc:
        raise InventoryError(f"invalid supplemental date: {release}") from exc
    url = _https(item.get("url"))
    evidence = _https(item.get("evidence"))
    algorithm = item.get("algorithm")
    expected = item.get("checksum")
    length = {"sha256": 64, "sha512": 128}.get(algorithm) if isinstance(algorithm, str) else None
    if not isinstance(expected, str) or not length or not re.fullmatch(f"[0-9a-f]{{{length}}}", expected):
        raise InventoryError(f"{url}: expected a published SHA-256 or SHA-512 checksum")
    try:
        digest = cache_archive(cache, lambda stream: _download(url, stream))
        with (cache / digest).open("rb") as stream:
            if hashlib.file_digest(stream, algorithm).hexdigest() != expected:
                raise InventoryError("published checksum does not match the downloaded archive")
    except (InventoryError, OSError) as exc:
        raise InventoryError(f"{url}: {exc}") from exc
    return {
        "date": release,
        "source": {"url": url, "evidence": evidence, "algorithm": algorithm, "checksum": expected},
        "sha256": digest,
    }


def combine(baseline, cache, candidates):
    if not isinstance(candidates, list):
        raise InventoryError("supplement file must contain an array of candidates")
    entries = {entry["date"]: entry for entry in baseline}
    for item in candidates:
        entry = _candidate(cache, item)
        release = entry["date"]
        with extracted(cache, entry) as files:
            header = files.get(b"liveMedia/include/liveMedia_version.hh")
            match = (
                VERSION.search(header.content.read_bytes())
                if header is not None and not isinstance(header.content, bytes) else None
            )
            if not match or match.group(1) != release.encode("ascii"):
                raise InventoryError(f"{entry['source']['url']}: upstream metadata does not match {release}")
            existing = entries.get(release)
            if existing is None:
                entries[release] = entry
            else:
                with extracted(cache, existing) as other:
                    if fingerprint(files) != fingerprint(other):
                        source = existing["source"]
                        raise InventoryError(
                            f"conflicting snapshots for {release}: {source.get('path', source['url'])}"
                            f" and {entry['source']['url']}"
                        )
    return [entries[release] for release in sorted(entries)]
