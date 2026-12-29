import hashlib
import os
import re
import tarfile
import zlib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from shutil import copyfileobj
from tempfile import TemporaryDirectory

from .inventory import InventoryError, sha256

VERSION_HEADER = b"liveMedia/include/liveMedia_version.hh"
VERSION = re.compile(rb'(?m)^#define[ \t]+LIVEMEDIA_LIBRARY_VERSION_STRING[ \t]+"([^"]+)"')


def verify_version(files, entry):
    header = files.get(VERSION_HEADER)
    match = VERSION.search(header.content.read_bytes()) if header and isinstance(header.content, Path) else None
    if not match or match.group(1) != entry["date"].encode("ascii"):
        raise InventoryError(f"{entry['source']['url']}: upstream metadata does not match {entry['date']}")


def _parts(path):
    parts = tuple(part for part in path.split("/") if part not in {"", "."})
    if path.startswith("/") or any(
        part == ".." or part.lower() == ".git" or "\0" in part for part in parts
    ):
        raise InventoryError(f"unsafe archive path: {path!r}")
    return parts


def _hardlink(member, members, prefix):
    seen = set()
    while member.islnk():
        target = _parts(member.linkname)
        if target[:len(prefix)] != prefix or target in seen:
            raise InventoryError(f"invalid hardlink target: {member.linkname!r}")
        seen.add(target)
        member = members.get(target[len(prefix):])
        if member is None or not (member.isreg() or member.islnk()):
            raise InventoryError(f"hardlink has no regular target: {'/'.join(target)!r}")
    return member


def _preflight(archive):
    raw = {}
    for member in archive:
        path = _parts(member.name)
        if not path and member.isdir():
            continue
        if not path or path in raw:
            raise InventoryError(f"empty or duplicate archive path: {member.name!r}")
        if not (member.isdir() or member.isreg() or member.issym() or member.islnk()):
            raise InventoryError(f"unsupported archive entry: {member.name!r}")
        if member.issym() and (not member.linkname or "\0" in member.linkname):
            raise InventoryError(f"invalid symlink target: {member.name!r}")
        raw[path] = member

    # tarfile can interpret a corrupt subsequent header as EOF.
    archive.fileobj.seek(archive.offset)
    trailer = 0
    while chunk := archive.fileobj.read(65536):
        if chunk.strip(b"\0"):
            raise InventoryError("invalid tar end marker or member header")
        trailer += len(chunk)
    if trailer < 1024:
        raise InventoryError("truncated tar end marker")

    if not raw:
        raise InventoryError("archive is empty")
    first = (next(iter(raw))[0],)
    prefix = first if (
        all(path[:1] == first for path in raw)
        and any(len(path) > 1 for path in raw)
        and (first not in raw or raw[first].isdir())
    ) else ()
    members = {path[len(prefix):]: member for path, member in raw.items() if path != prefix}
    if not any(not member.isdir() for member in members.values()):
        raise InventoryError("archive has no source files")
    for path, member in members.items():
        for depth in range(1, len(path)):
            parent = members.get(path[:depth])
            if parent is not None and not parent.isdir():
                raise InventoryError(f"non-directory ancestor of {member.name!r}")
    hardlinks = {
        path: _hardlink(member, members, prefix)
        for path, member in members.items()
        if member.islnk()
    }
    return members, hardlinks


@contextmanager
def extracted(cache, entry):
    digest = entry["sha256"]
    source = entry["source"].get("path", entry["source"]["url"])
    try:
        with (cache / digest).open("rb") as stream, TemporaryDirectory(prefix="live555-") as temp:
            if sha256(stream) != digest:
                raise InventoryError("archive SHA-256 mismatch")
            stream.seek(0)
            root = Path(temp)
            with tarfile.open(fileobj=stream, mode="r:*") as archive:
                members, hardlinks = _preflight(archive)
                for path, member in members.items():
                    target = root.joinpath(*path)
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                    elif not member.issym():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        original = hardlinks.get(path, member)
                        with archive.extractfile(original) as data, target.open("xb") as dest:
                            copyfileobj(data, dest)
                        target.chmod(0o700 if original.mode & 0o111 else 0o600)
                links = {
                    os.fsencode("/".join(path)): _blob("120000", os.fsencode(member.linkname))
                    for path, member in members.items() if member.issym()
                }
            files = _regular_files(root)
            files.update(links)
            yield files
    except (tarfile.TarError, EOFError, zlib.error, OSError, RecursionError, InventoryError) as exc:
        raise InventoryError(f"{entry['date']} ({source}): {exc}") from exc


@dataclass(frozen=True)
class Blob:
    mode: str
    oid: str
    size: int
    content: Path | bytes


def _blob(mode, content):
    size = len(content) if isinstance(content, bytes) else content.stat().st_size
    digest = hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False)
    if isinstance(content, bytes):
        digest.update(content)
    else:
        with content.open("rb") as stream:
            while chunk := stream.read(65536):
                digest.update(chunk)
    return Blob(mode, digest.hexdigest(), size, content)


def _regular_files(root):
    files = {}
    for directory, _, names in os.walk(root):
        for name in names:
            path = Path(directory) / name
            mode = "100755" if path.stat().st_mode & 0o111 else "100644"
            files[os.fsencode(path.relative_to(root))] = _blob(mode, path)
    return files


def fingerprint(files):
    return {path: (blob.mode, blob.oid) for path, blob in files.items()}
