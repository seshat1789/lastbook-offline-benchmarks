"""Descriptor-trust binding and verification modes for #715 (source-only research).

Wraps unmodified engine.compact_national from PR #715 (90d0603) without altering
#715, server.py, #610, or catalog/activation behavior. Uses Python stdlib only.
"""
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile
import threading
import time
import zlib

from engine import compact_national as compact

NV01_MAGIC = b'NV01'
NV01_HEADER = struct.Struct('<4sII')
NV01_MAX_HEADER = 1 << 20  # 1 MiB cap for JSON metadata + up to 4,096 styles
MODES = ('strict-full', 'bound-fast', 'bound-support')
_bind_lock = threading.Lock()


@dataclass(frozen=True)
class OpenTelemetry:
    mode: str
    used_binding: bool
    reverified: bool
    reason: str
    pass1_hash_s: float = 0.0
    pass2_sqlite_s: float = 0.0
    bind_load_s: float = 0.0
    support_check_s: float = 0.0
    total_open_s: float = 0.0


def _ensure_store_isolated(path: Path, store_dir: Path) -> None:
    """App-local verification records must never live inside the untrusted map folder."""
    map_dir = path.resolve().parent
    store = store_dir.resolve()
    compact._check(store != map_dir and map_dir not in store.parents and store not in map_dir.parents,
                   'verification store must be separate from map folder')


def _file_binding_identity(path: Path):
    """Capture canonical path + OS stat tuple for binding checks."""
    resolved = str(path.resolve())
    ident = compact._identity(path)
    return resolved, ident


def _hash_value(digest, value):
    if value is None:
        digest.update(b'N')
    elif isinstance(value, int):
        digest.update(b'I' + struct.pack('<q', value))
    elif isinstance(value, float):
        digest.update(b'F' + struct.pack('<d', value))
    elif isinstance(value, str):
        raw = value.encode('utf-8')
        digest.update(b'S' + struct.pack('<I', len(raw)) + raw)
    elif isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        digest.update(b'B' + struct.pack('<I', len(raw)) + raw)
    else:
        raise compact.NationalError(f'Invalid national map: unsupported support value {type(value).__name__}')


def compute_support_sha256(db: sqlite3.Connection) -> str:
    """Cryptographically digest schema SQL, styles, RTree shadow tables, poi, meta, and rankplace.

    Excludes compressed geometry blobs in `page` (which are verified individually per
    page via `page_hashes` before zlib inflation on every tile request).
    """
    digest = hashlib.sha256()
    queries = (
        ('sqlite_master', "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name"),
        ('styles', 'SELECT id,layer,cls,z FROM styles ORDER BY id'),
        ('boxes_node', 'SELECT nodeno,data FROM boxes_node ORDER BY nodeno'),
        ('boxes_rowid', 'SELECT rowid,nodeno FROM boxes_rowid ORDER BY rowid'),
        ('boxes_parent', 'SELECT nodeno,parentnode FROM boxes_parent ORDER BY nodeno'),
        ('poi', 'SELECT id,cls,name,lon,lat FROM poi ORDER BY id'),
        ('meta', 'SELECT key,value FROM meta ORDER BY key'),
        ('rankplace', 'SELECT id,cls,name,minx,miny,minz FROM rankplace ORDER BY id'),
    )
    for label, sql in queries:
        tag = label.encode('ascii')
        digest.update(b'T' + struct.pack('<I', len(tag)) + tag)
        count = 0
        for row in db.execute(sql):
            count += 1
            digest.update(b'R' + struct.pack('<H', len(row)))
            for value in row:
                _hash_value(digest, value)
        digest.update(b'E' + struct.pack('<Q', count))
    return digest.hexdigest()


def record_path_for(store_dir: Path, descriptor: compact.Descriptor) -> Path:
    return store_dir / f'{descriptor.sha256}.nv1'


def write_binding(store_dir: Path, path: Path, descriptor: compact.Descriptor,
                  identity, styles, hashes: bytes, support_sha256: str) -> Path:
    """Atomically write an integrity-checked NV01 binding into app-owned local storage."""
    _ensure_store_isolated(path, store_dir)
    compact._check(len(hashes) == 32 * descriptor.pages, 'page hash count')
    store_dir.mkdir(parents=True, exist_ok=True)
    resolved = str(path.resolve())
    header_obj = {
        'format': 'NV01',
        'version': 1,
        'descriptor': {
            'version': descriptor.version,
            'size': descriptor.size,
            'sha256': descriptor.sha256,
            'pages': descriptor.pages,
        },
        'identity': {
            'canonical_path': resolved,
            'st_dev': identity[0],
            'st_ino': identity[1],
            'st_size': identity[2],
            'st_mtime_ns': identity[3],
            'st_ctime_ns': identity[4],
        },
        'support_sha256': support_sha256,
        'styles': [list(s) for s in styles],
    }
    header_bytes = json.dumps(header_obj, separators=(',', ':'), sort_keys=True).encode('utf-8')
    compact._check(len(header_bytes) <= NV01_MAX_HEADER, 'binding header too large')
    prefix = NV01_HEADER.pack(NV01_MAGIC, len(header_bytes), len(hashes))
    trailer = hashlib.sha256(prefix + header_bytes + hashes).digest()

    target = record_path_for(store_dir, descriptor)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode='wb', dir=store_dir, prefix=target.name + '.', suffix='.tmp',
                                         delete=False) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(prefix)
            tmp.write(header_bytes)
            tmp.write(hashes)
            tmp.write(trailer)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, target)
        tmp_path = None
        return target
    finally:
        if tmp_path is not None:
            with suppress(OSError):
                tmp_path.unlink(missing_ok=True)


def _load_binding(record_path: Path, descriptor: compact.Descriptor, resolved: str, identity):
    """Load and authenticate an NV01 binding. Returns (styles, hashes, support_sha256) or (None, reason)."""
    if not record_path.is_file():
        return None, 'missing-binding'
    max_total = NV01_HEADER.size + NV01_MAX_HEADER + 32 * compact.MAX_PAGES + 32
    try:
        size = record_path.stat().st_size
        if size < NV01_HEADER.size + 32 or size > max_total:
            return None, 'corrupt-binding-size'
        raw = record_path.read_bytes()
    except OSError:
        return None, 'unreadable-binding'
    if len(raw) != size:
        return None, 'short-binding-read'
    magic, header_len, hashes_len = NV01_HEADER.unpack_from(raw, 0)
    if magic != NV01_MAGIC or header_len == 0 or header_len > NV01_MAX_HEADER:
        return None, 'corrupt-binding-header'
    if hashes_len != 32 * descriptor.pages:
        return None, 'descriptor-page-mismatch'
    expected_len = NV01_HEADER.size + header_len + hashes_len + 32
    if len(raw) != expected_len:
        return None, 'corrupt-binding-length'
    body = memoryview(raw)[:-32]
    trailer = raw[-32:]
    if hashlib.sha256(body).digest() != trailer:
        return None, 'corrupt-binding-checksum'
    try:
        header = json.loads(raw[NV01_HEADER.size:NV01_HEADER.size + header_len].decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        return None, 'corrupt-binding-json'
    if header.get('format') != 'NV01' or header.get('version') != 1:
        return None, 'unsupported-binding-version'
    expected_desc = {
        'version': descriptor.version,
        'size': descriptor.size,
        'sha256': descriptor.sha256,
        'pages': descriptor.pages,
    }
    if header.get('descriptor') != expected_desc:
        return None, 'descriptor-mismatch'
    bound = header.get('identity') or {}
    expected_ident = {
        'canonical_path': resolved,
        'st_dev': identity[0],
        'st_ino': identity[1],
        'st_size': identity[2],
        'st_mtime_ns': identity[3],
        'st_ctime_ns': identity[4],
    }
    if bound != expected_ident:
        if bound.get('canonical_path') != resolved or bound.get('st_dev') != identity[0]:
            return None, 'path-or-device-changed'
        if bound.get('st_size') != identity[2]:
            return None, 'size-changed'
        return None, 'stat-identity-changed'
    support_sha256 = header.get('support_sha256')
    if not (isinstance(support_sha256, str) and len(support_sha256) == 64):
        return None, 'corrupt-support-digest'
    raw_styles = header.get('styles')
    if not (isinstance(raw_styles, list) and 0 < len(raw_styles) <= compact.MAX_STYLES):
        return None, 'corrupt-styles'
    styles = []
    for entry in raw_styles:
        if not (isinstance(entry, list) and len(entry) == 3 and isinstance(entry[0], str)
                and isinstance(entry[1], str) and type(entry[2]) is int and 0 <= entry[2] <= 30):
            return None, 'corrupt-style-entry'
        styles.append((entry[0], entry[1], entry[2]))
    hashes_start = NV01_HEADER.size + header_len
    hashes = raw[hashes_start:hashes_start + hashes_len]
    return (tuple(styles), hashes, support_sha256), 'binding-hit'


def invalidate_binding(store_dir: Path, descriptor: compact.Descriptor) -> None:
    """Remove any cached app-local binding and in-process verification cache."""
    compact._verify.cache_clear()
    with suppress(OSError):
        record_path_for(store_dir, descriptor).unlink(missing_ok=True)


class BoundReader(compact.Reader):
    """Subclass of #715's Reader that invalidates the app-local NV01 binding on any read failure."""

    def __init__(self, path: Path, descriptor: compact.Descriptor, identity,
                 styles, hashes: bytes, db: sqlite3.Connection, store_dir: Path):
        self.path = path
        self.descriptor = descriptor
        self.identity = identity
        self.styles = styles
        self.hashes = hashes
        self.db = db
        self._store_dir = store_dir

    @contextmanager
    def _read(self):
        compact._check(self.db is not None, 'closed reader')
        try:
            compact._check(compact._identity(self.path) == self.identity, 'file changed')
            yield self.db
            compact._check(compact._identity(self.path) == self.identity, 'file changed during read')
        except GeneratorExit:
            raise
        except BaseException as exc:
            self.close()
            # Any read/checksum/decode failure invalidates the local binding so the next
            # open cannot skip full re-verification against the trusted Descriptor.
            invalidate_binding(self._store_dir, self.descriptor)
            if isinstance(exc, (OSError, UnicodeError, zlib.error, sqlite3.Error)):
                raise compact.NationalError(f'National map read failed: {exc}') from exc
            raise


def _timed_full_verify(path: Path, descriptor: compact.Descriptor, identity):
    """Run #715's exact two-pass verification while recording Pass 1 vs Pass 2 wall times."""
    checkpoints = []
    orig_connect = compact._connect

    def tracked_connect(*args, **kwargs):
        checkpoints.append(time.perf_counter())
        return orig_connect(*args, **kwargs)

    t0 = time.perf_counter()
    compact._connect = tracked_connect
    try:
        styles, hashes = compact._verify(path, descriptor, identity)
    finally:
        compact._connect = orig_connect
    t1 = time.perf_counter()
    if checkpoints:
        pass1 = checkpoints[0] - t0
        pass2 = t1 - checkpoints[0]
    else:
        pass1 = 0.0
        pass2 = 0.0
    return styles, hashes, pass1, pass2


def open_bound(path: Path, descriptor: compact.Descriptor, store_dir: Path, *,
               mode: str = 'bound-fast', allow_reverify: bool = True):
    """Open a pinned ZR01 national.sqlite using the selected trust/verification policy.

    Returns (reader, OpenTelemetry). Raises compact.NationalError on refusal.
    """
    t_start = time.perf_counter()
    compact._check(mode in MODES, f'unsupported verification mode: {mode}')
    compact._check(isinstance(descriptor, compact.Descriptor), 'descriptor')
    compact._check(sys.byteorder == 'little', 'unsupported coordinate byte order')
    path = Path(path)

    if mode == 'strict-full':
        try:
            identity = compact._identity(path)
            with compact._verify_lock:
                styles, hashes, p1, p2 = _timed_full_verify(path, descriptor, identity)
            db = compact._connect(path, True)
            reader = BoundReader(path, descriptor, identity, styles, hashes, db, store_dir)
            if not reader.current(path, descriptor):
                reader.close()
                raise compact.NationalError('National map changed while opening')
            return reader, OpenTelemetry(
                mode=mode, used_binding=False, reverified=(p1 > 0 or p2 > 0),
                reason='strict-full', pass1_hash_s=p1, pass2_sqlite_s=p2,
                total_open_s=time.perf_counter() - t_start,
            )
        except (OSError, sqlite3.Error) as exc:
            if isinstance(exc, compact.NationalError):
                raise
            raise compact.NationalError(f'Cannot open national map: {exc}') from exc

    _ensure_store_isolated(path, store_dir)
    try:
        resolved, identity = _file_binding_identity(path)
    except OSError as exc:
        invalidate_binding(store_dir, descriptor)
        raise compact.NationalError(f'Cannot open national map: {exc}') from exc

    if identity[2] != descriptor.size:
        invalidate_binding(store_dir, descriptor)
        raise compact.NationalError('Invalid national map: length')

    record_path = record_path_for(store_dir, descriptor)
    t_bind0 = time.perf_counter()
    loaded, reason = _load_binding(record_path, descriptor, resolved, identity)
    bind_load_s = time.perf_counter() - t_bind0

    if loaded is not None:
        styles, hashes, expected_support = loaded
        db = None
        try:
            db = compact._connect(path, True)
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4096)
            compact._schema(db, descriptor)
            support_s = 0.0
            if mode == 'bound-support':
                t_sup0 = time.perf_counter()
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, compact.MAX_BLOCK + 1024)
                actual_support = compute_support_sha256(db)
                support_s = time.perf_counter() - t_sup0
                compact._check(actual_support == expected_support, 'support digest mismatch')
            else:
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, compact.MAX_BLOCK + 1024)
            reader = BoundReader(path, descriptor, identity, styles, hashes, db, store_dir)
            if not reader.current(path, descriptor):
                reader.close()
                raise compact.NationalError('National map changed while opening')
            return reader, OpenTelemetry(
                mode=mode, used_binding=True, reverified=False, reason=reason,
                bind_load_s=bind_load_s, support_check_s=support_s,
                total_open_s=time.perf_counter() - t_start,
            )
        except (OSError, sqlite3.Error) as exc:
            if db is not None:
                with suppress(sqlite3.Error):
                    db.close()
            invalidate_binding(store_dir, descriptor)
            reason = f'fast-check-failed:{exc}'
            if not allow_reverify:
                if isinstance(exc, compact.NationalError):
                    raise
                raise compact.NationalError(f'Cannot open national map: {exc}') from exc

    if not allow_reverify:
        invalidate_binding(store_dir, descriptor)
        raise compact.NationalError(f'Invalid national map: binding required ({reason})')

    # Full #715 re-verification path (install time, first open, or after any mismatch/invalidation).
    with _bind_lock:
        invalidate_binding(store_dir, descriptor)
        try:
            with compact._verify_lock:
                styles, hashes, p1, p2 = _timed_full_verify(path, descriptor, identity)
            db = compact._connect(path, True)
            try:
                t_sup0 = time.perf_counter()
                support_sha256 = compute_support_sha256(db)
                support_s = time.perf_counter() - t_sup0
                compact._check(compact._identity(path) == identity, 'file changed during binding')
                write_binding(store_dir, path, descriptor, identity, styles, hashes, support_sha256)
                reader = BoundReader(path, descriptor, identity, styles, hashes, db, store_dir)
                if not reader.current(path, descriptor):
                    reader.close()
                    invalidate_binding(store_dir, descriptor)
                    raise compact.NationalError('National map changed while opening')
                return reader, OpenTelemetry(
                    mode=mode, used_binding=False, reverified=True, reason=reason,
                    pass1_hash_s=p1, pass2_sqlite_s=p2, bind_load_s=bind_load_s,
                    support_check_s=support_s, total_open_s=time.perf_counter() - t_start,
                )
            except BaseException:
                db.close()
                invalidate_binding(store_dir, descriptor)
                raise
        except (OSError, sqlite3.Error) as exc:
            if isinstance(exc, compact.NationalError):
                raise
            raise compact.NationalError(f'Cannot open national map: {exc}') from exc
