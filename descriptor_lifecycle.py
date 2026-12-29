"""Offline #673 reference contract. Supply the unmodified #715 checkout on sys.path.

Only the application supplies bundled bytes, authenticated fetches and revocations.
No network, activation, on-drive receipts or persistent verification cache.
"""
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
from urllib.parse import urlsplit
import uuid
import zipfile
import zlib

from engine import compact_national as compact
from engine.compact_national import NationalError
from engine.setup import download, install, manifest

NATIONAL = Path("derived/geo/national.sqlite")
FIELD = "national_descriptor"
LIBRARIES = ("packs", "maps")
UNKNOWN = ("Unknown compact map or damaged copy. Update Lastbook or use an app "
           "that includes this map revision, then retry offline.")
_verify_gate = threading.Lock()


def _require(ok, message):
    if not ok:
        raise NationalError(message)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _descriptor(raw):
    _require(type(raw) is dict and set(raw) == {"format", "version", "size", "sha256", "pages"}
             and raw["format"] == "ZR01", "Invalid national descriptor")
    # #715 checks exact integer types, alignment, limits and lowercase hex.
    return compact.Descriptor(raw["version"], raw["size"], raw["sha256"], raw["pages"])


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _origin(url, hosts):
    # Reject even empty credentials, empty ports and controls stripped by urlsplit.
    if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 for c in url):
        return False
    parsed = urlsplit(url)
    return parsed.scheme == "https" and any(
        parsed.netloc.lower() in (host, host + ":443") for host in hosts
    )


def _remember(pins, descriptor):
    _require(pins.setdefault(descriptor.sha256, descriptor) == descriptor,
             "Conflicting descriptors for one database")


def validate(raw, *, bundled=False):
    """Extend Setup's clean result without accepting its permissive coercions for pins."""
    try:
        if isinstance(raw, (str, bytes)):
            raw = json.loads(raw, object_pairs_hook=_unique)
        if type(raw) is not dict or type(raw.get("version")) is not int or FIELD in raw:
            return None
        for section in (*LIBRARIES, "address_indexes", "models"):
            entries = raw.get(section, [])
            if type(entries) is not list:
                return None
            seen = set()
            for row in entries:
                if type(row) is not dict or not _matches(manifest.NAME, row.get("id")):
                    return None
                if row["id"] in seen or type(row.get("available", False)) is not bool:
                    return None
                seen.add(row["id"])
                if FIELD in row and section not in LIBRARIES:
                    return None
                if "parts" in row:
                    if not (bundled and section == "packs" and type(row["parts"]) is list):
                        return None
                    if any(type(p) is not dict or FIELD in p or not _origin(p.get("url"), manifest.LIBRARY_HOSTS)
                           for p in row["parts"]):
                        return None
                files = [row] if section == "models" else row.get("files", [])
                if type(files) is not list:
                    return None
                name = "file" if section == "models" else "name"
                hosts = manifest.MODEL_HOSTS if section == "models" else manifest.LIBRARY_HOSTS
                for f in files:
                    if (type(f) is not dict or not _matches(manifest.NAME, f.get(name))
                            or not _matches(manifest.SHA, f.get("sha256"))
                            or not _origin(f.get("url"), hosts) or FIELD in f
                            or (FIELD in row and f.get("kind", "zip") != "zip")):
                        return None
        # Includes library vs model HTTPS hosts, port, sizes, parts and model pins.
        clean = manifest.validate(raw, bundled=bundled)
        if clean is None:
            return None
        pins, archives = {}, {}
        for section in LIBRARIES:
            for original, row in zip(raw.get(section, []), clean[section], strict=True):
                descriptor = None
                if FIELD in original:
                    descriptor = _descriptor(original[FIELD])
                    _remember(pins, descriptor)
                    row[FIELD] = dict(original[FIELD])
                    files = row["files"]
                    if not files and not bundled:
                        return None
                    if files and (len(files) != 1 or not files[0]["size"]):
                        return None
                for f in row["files"]:
                    if archives.setdefault(f["sha256"], descriptor) != descriptor:
                        return None
        return clean
    except (ValueError, TypeError, AttributeError, RecursionError, NationalError):
        return None


def load_bundled(raw):
    """Accept only the raw app-authenticated resource, before Setup discards unknown fields."""
    clean = validate(raw, bundled=True)
    _require(clean is not None, "Invalid bundled manifest. Repair or update Lastbook.")
    return clean


def _candidate(base, fetched, source):
    remote = validate(fetched) if source == manifest.REMOTE else None
    if remote is None:
        return None
    # Setup.merge already protects files, parts, models and absent entries.
    # Also pin descriptor-only entries, which have nothing to download.
    for section in LIBRARIES:
        by_id = {row["id"]: row for row in base[section]}
        for i, row in enumerate(remote[section]):
            old = by_id.get(row["id"])
            if old and FIELD in old and not old["files"]:
                remote[section][i] = old
    merged = manifest.merge(base, remote)
    # Recheck cross-source conflicts and eligibility after availability changes.
    return validate(merged, bundled=True)


def merge(bundled, fetched, *, source=None):
    """source is the authenticated transport's endpoint, never a field from JSON."""
    base = load_bundled(bundled)
    return _candidate(base, fetched, source) or base


@contextmanager
def _errors():
    try:
        yield
    except NationalError:
        raise
    except (OSError, sqlite3.Error, ValueError, TypeError, EOFError, zipfile.BadZipFile,
            zlib.error, install.Refused) as exc:
        raise NationalError("Cannot verify national map. Check the drive or reinstall.") from exc


def _marker(path):
    with path.open("rb") as stream:
        header = stream.read(100)
    _require(len(header) == 100 and header.startswith(b"SQLite format 3\0"), "Invalid SQLite header")
    return int.from_bytes(header[68:72], "big")


def _standalone(path):
    _require(not any(os.path.lexists(str(path) + suffix) for suffix in install.SQLITE_SIDES),
             "Compact map must be self-contained")


def _digest(path):
    size = path.stat().st_size
    _require(0 < size <= compact.MAX_FILE, "Invalid compact map size")
    with path.open("rb") as stream:
        return size, hashlib.file_digest(stream, "sha256").hexdigest()


def _strict(path, descriptor):
    _standalone(path)
    # The unmodified reader caches by stat identity. Serialize all companion
    # opens and force both passes even on a same-process, same-identity reopen.
    with _verify_gate:
        compact._verify.cache_clear()
        try:
            return compact.open_national(path, descriptor)
        finally:
            compact._verify.cache_clear()


@contextmanager
def _snapshot(archive, pin=None):
    """Verify and unpack the same bytes, even if the download is replaced."""
    with Path(archive).open("rb") as src, tempfile.TemporaryFile() as copy:
        digest = hashlib.sha256()
        while chunk := src.read(1 << 20):
            if pin:
                _require(copy.tell() + len(chunk) <= pin["size"], "ZIP too large")
            digest.update(chunk)
            copy.write(chunk)
        size, sha = copy.tell(), digest.hexdigest()
        if pin:
            _require((size, sha) == (pin["size"], pin["sha256"]), "ZIP size or checksum mismatch")
        copy.seek(0)
        yield copy, size, sha


def _unpack(snapshot, into, section, installed_bytes):
    allowed = install.map_member if section == "maps" else None
    return install.unpack(snapshot, into, installed_bytes, download.Control(),
                          lambda done, total: None, allowed=allowed)


def mint(archive, section, entry_id):
    """Release only. Build an entry from one finalized, producer-checked ZIP."""
    with _errors(), _snapshot(archive) as (snapshot, size, sha), tempfile.TemporaryDirectory() as tmp:
        _require(section in LIBRARIES, "Unknown library collection")
        allowed = install.map_member if section == "maps" else None
        _, total = install.check_zip(snapshot, allowed=allowed)
        path = _unpack(snapshot, Path(tmp), section, total) / NATIONAL
        _standalone(path)
        _require(_marker(path) == compact.APPLICATION_ID, "Expected ZR01")
        length, checksum = _digest(path)
        with closing(compact._connect(path, True)) as db:
            pages, = db.execute("SELECT count(*) FROM page").fetchone()
        descriptor = compact.Descriptor(1, length, checksum, pages)
        with closing(_strict(path, descriptor)):
            pass
        name = Path(archive).name
        row = {"id": entry_id, "available": True, "installed_bytes": total,
               "files": [{"name": name, "url": f"https://downloads.lastbook.org/{name}",
                          "size": size, "sha256": sha, "kind": "zip"}],
               FIELD: {"format": "ZR01", **asdict(descriptor)}}
        load_bundled({"version": 1, section: [row]})
        return row


class Registry:
    """One trusted app session. Drain requests before switching policy or libraries."""

    def __init__(self, bundled=None, *, revoked=(), history=()):
        self._gate = threading.Lock()
        self._current = None
        self._pins = {}
        self._revoked = set()
        for sha in revoked:
            self.revoke(sha)
        # Only app-protected, previously authenticated snapshots are history.
        for snapshot in history:
            self._retain(load_bundled(snapshot))
        if bundled is not None:
            self.replace_bundle(bundled)

    def _retain(self, clean):
        pins = self._pins.copy()
        for section in LIBRARIES:
            for row in clean[section]:
                if FIELD in row:
                    _remember(pins, _descriptor(row[FIELD]))
        self._pins = pins

    def _accept(self, clean):
        self._retain(clean)
        self._current = clean

    def replace_bundle(self, bundled):
        """Only an authenticated app update can replace an existing pin by ID."""
        with self._gate:
            self._accept(load_bundled(bundled))

    def refresh(self, fetched, *, source):
        with self._gate:
            candidate = self._current and _candidate(self._current, fetched, source)
            if candidate is None:
                return False
            try:
                self._accept(candidate)
            except NationalError:  # Conflicts with an archived revision.
                return False
            return True

    def revoke(self, sha):
        """Independent authenticated deny-list, sticky across manifest replacements."""
        with self._gate:
            _require(_matches(manifest.SHA, sha), "Invalid revocation")
            self._revoked.add(sha)

    def _trusted(self, sha):
        _require(sha not in self._revoked, "Map revision revoked. Install a replacement.")
        _require(sha in self._pins, UNKNOWN)
        return self._pins[sha]

    def _offer(self, section, entry_id):
        _require(section in LIBRARIES and self._current is not None, UNKNOWN)
        row = next((r for r in self._current[section] if r["id"] == entry_id), None)
        _require(row and row["available"] and FIELD in row, "No available compact download")
        return row, self._trusted(row[FIELD]["sha256"])

    def _open(self, library, enabled, expected):
        path = Path(library) / NATIONAL
        marker = _marker(path)
        if marker == 0 and expected is None:
            # #715 checks for conflicting compact tables/views even with a cleared ID.
            return compact.open_national(path, None)
        _require(marker == compact.APPLICATION_ID, "Unexpected national format")
        _require(enabled is True, "Compact reader disabled. Use a compatible Lastbook app.")
        if expected is None:
            # Portable drive: the observed digest is a lookup key only.
            _, expected = _digest(path)
        return _strict(path, self._trusted(expected))

    @contextmanager
    def open_library(self, library, *, enabled=False, expected=None):
        """Hold the policy gate through the complete read. Never use a drive-side hint."""
        with self._gate, _errors(), closing(self._open(library, enabled, expected)) as db:
            yield db


@dataclass(frozen=True)
class Installation:
    """Logical directory swap via a private selector for one national layer.

    generations is a dedicated staging/publication root. private is a trusted,
    pre-existing, per-slot app settings directory outside removable storage.
    """
    registry: Registry
    generations: Path
    private: Path

    def __post_init__(self):
        a, b = self.generations.resolve(), self.private.resolve()
        _require(a != b and a not in b.parents and b not in a.parents,
                 "Keep app state separate from library generations")

    @property
    def selector(self):
        return self.private / "active-national"

    def _locate(self, token):
        _require(isinstance(token, str) and re.fullmatch(r"[a-f0-9]{32}\.[a-f0-9]{64}", token),
                 "Invalid app selection")
        name, sha = token.split(".")
        return self.generations / name / install.DATA_NAME, sha

    def _select(self, token):
        # Only this same-volume replace changes which generation is live.
        out = tempfile.NamedTemporaryFile(dir=self.private, delete=False)
        try:
            with out:
                out.write(token.encode("ascii"))
                out.flush()
                os.fsync(out.fileno())
            os.replace(out.name, self.selector)
        except BaseException:
            Path(out.name).unlink(missing_ok=True)
            raise

    def publish(self, archive, section, entry_id):
        """New install or upgrade. Return an app-owned rollback token."""
        with self.registry._gate, _errors():
            row, descriptor = self.registry._offer(section, entry_id)
            token = f"{uuid.uuid4().hex}.{descriptor.sha256}"
            target, _ = self._locate(token)
            with _snapshot(archive, row["files"][0]) as (snapshot, _, _):
                with tempfile.TemporaryDirectory(dir=self.generations) as stage:
                    lib = _unpack(snapshot, Path(stage), section, row["installed_bytes"])
                    with closing(_strict(lib / NATIONAL, descriptor)):
                        pass
                    target.parent.mkdir()
                    os.replace(lib, target)
            self._select(token)
            return token

    def rollback(self, token):
        """Select a retained installed copy only after reauthentication."""
        with self.registry._gate, _errors():
            library, sha = self._locate(token)
            with closing(_strict(library / NATIONAL, self.registry._trusted(sha))):
                pass
            self._select(token)

    @contextmanager
    def open_active(self, *, enabled=False):
        with self.registry._gate, _errors():
            token = self.selector.read_text(encoding="ascii")
            library, sha = self._locate(token)
            with closing(self.registry._open(library, enabled, sha)) as db:
                yield db
