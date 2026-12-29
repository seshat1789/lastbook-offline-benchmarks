"""Offline fault-injection tests for #715 descriptor-trust binding.

Runs with Python stdlib only (`python -B -S`) against PR #715's unmodified
`engine/compact_national.py` and `server.py`. Pass `--repo PATH` or set
`LASTBOOK_REPO` to the #715 worktree root.
"""
from contextlib import closing
from dataclasses import replace
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

REPO = Path(os.environ.get('LASTBOOK_REPO') or Path.cwd())
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(REPO))

import server  # noqa: E402
from app.tests.compact_national_fixture import BOX, PLACES, build, receipt  # noqa: E402
from app.tests.test_compact_national_reader import tile  # noqa: E402
from engine import compact_national as compact  # noqa: E402
from tools.build_map import MAP_SCHEMA  # noqa: E402
import binding  # noqa: E402

WORLD = (-180, 180, -90, 90, 18)


def _preserve_stat_overwrite(path: Path, mutate_fn):
    """Apply an in-place SQLite edit while restoring exact mtime/atime to simulate forged timestamps."""
    st = path.stat()
    mutate_fn(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert path.stat().st_size == st.st_size


class TrustBindingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.lib = self.root / 'removable_drive' / 'LastbookData'
        self.geo = self.lib / 'derived' / 'geo'
        self.geo.mkdir(parents=True)
        self.legacy_lib = self.root / 'legacy_drive' / 'LastbookData'
        self.original = self.legacy_lib / 'derived' / 'geo' / 'national.sqlite'
        self.original.parent.mkdir(parents=True)
        self.compact_path = self.geo / 'national.sqlite'
        self.store = self.root / 'app_local_data' / 'verified-national'
        self.trusted = build(self.original, self.compact_path)
        self.good_bytes = self.compact_path.read_bytes()
        compact._verify.cache_clear()
        self.addCleanup(compact._verify.cache_clear)

    def _expected_rows(self):
        with closing(compact.open_national(self.original)) as old:
            return old.execute(BOX, WORLD).fetchall()

    def test_01_default_disabled_and_untrusted_map_folder_ignored(self):
        self.assertIsNone(server.NATIONAL_DESCRIPTOR)
        # Unpinned ZR01 fails closed on #715.
        with self.assertRaises(compact.NationalError):
            compact.open_national(self.compact_path, None)
        # Refuses placing the verification store inside the untrusted map folder.
        with self.assertRaises(compact.NationalError):
            binding.open_bound(self.compact_path, self.trusted, self.geo, mode='bound-fast')
        with self.assertRaises(compact.NationalError):
            binding.open_bound(self.compact_path, self.trusted, self.geo / 'cache', mode='bound-fast')
        # A forged .nv1 sitting beside national.sqlite is ignored completely.
        (self.geo / f'{self.trusted.sha256}.nv1').write_bytes(b'NV01forged')
        with closing(binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')[0]) as r:
            self.assertEqual(r.rows(WORLD), self._expected_rows())

    def test_02_install_bind_then_fast_open_and_support_open_match_original(self):
        expected = self._expected_rows()
        # Cold first open: no binding yet -> runs full #715 2-pass verification and writes NV01.
        r1, t1 = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        with closing(r1):
            self.assertIsInstance(r1, compact.Reader)
            self.assertFalse(t1.used_binding)
            self.assertTrue(t1.reverified)
            self.assertEqual(t1.reason, 'missing-binding')
            self.assertEqual(r1.rows(WORLD), expected)
        self.assertTrue(binding.record_path_for(self.store, self.trusted).is_file())

        # Fresh process simulation (clear in-memory _verify cache): hits bound NV01 without full hash.
        compact._verify.cache_clear()
        with patch.object(compact, '_verify', side_effect=AssertionError('should not re-verify')) as m:
            r2, t2 = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
            with closing(r2):
                self.assertTrue(t2.used_binding)
                self.assertFalse(t2.reverified)
                self.assertEqual(t2.reason, 'binding-hit')
                self.assertEqual(r2.rows(WORLD), expected)
            r3, t3 = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-support')
            with closing(r3):
                self.assertTrue(t3.used_binding)
                self.assertFalse(t3.reverified)
                self.assertGreaterEqual(t3.support_check_s, 0.0)
                self.assertEqual(r3.rows(WORLD), expected)
            m.assert_not_called()

    def test_03_mtime_touch_triggers_reverification_and_rebinds_if_intact(self):
        r1, _ = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        r1.close()
        st = self.compact_path.stat()
        os.utime(self.compact_path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        compact._verify.cache_clear()
        r2, t2 = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        with closing(r2):
            self.assertFalse(t2.used_binding)
            self.assertTrue(t2.reverified)
            self.assertEqual(t2.reason, 'stat-identity-changed')
            self.assertEqual(r2.rows(WORLD), self._expected_rows())
        # Subsequent open hits the freshly rebound identity.
        compact._verify.cache_clear()
        r3, t3 = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        with closing(r3):
            self.assertTrue(t3.used_binding)

    def test_04_drive_or_path_move_triggers_reverification_and_rebinds(self):
        r1, _ = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        r1.close()
        moved_dir = self.root / 'remounted_drive_E' / 'LastbookData' / 'derived' / 'geo'
        moved_dir.mkdir(parents=True)
        moved = moved_dir / 'national.sqlite'
        shutil.copy2(self.compact_path, moved)
        compact._verify.cache_clear()
        r2, t2 = binding.open_bound(moved, self.trusted, self.store, mode='bound-fast')
        with closing(r2):
            self.assertFalse(t2.used_binding)
            self.assertTrue(t2.reverified)
            self.assertEqual(t2.reason, 'path-or-device-changed')
            self.assertEqual(r2.rows(WORLD), self._expected_rows())

    def test_05_corrupt_or_truncated_local_binding_triggers_reverify_and_repair(self):
        r1, _ = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        r1.close()
        rec = binding.record_path_for(self.store, self.trusted)
        raw = bytearray(rec.read_bytes())
        raw[-1] ^= 0xFF  # Flip trailer bit
        rec.write_bytes(raw)
        compact._verify.cache_clear()
        r2, t2 = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        with closing(r2):
            self.assertFalse(t2.used_binding)
            self.assertTrue(t2.reverified)
            self.assertEqual(t2.reason, 'corrupt-binding-checksum')
            self.assertEqual(r2.rows(WORLD), self._expected_rows())
        # Repaired binding now hits cleanly.
        compact._verify.cache_clear()
        r3, t3 = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        with closing(r3):
            self.assertTrue(t3.used_binding)

    def test_06_descriptor_upgrade_rejects_old_binding(self):
        r1, _ = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        r1.close()
        other = replace(self.trusted, sha256='0' * 64)
        compact._verify.cache_clear()
        with self.assertRaises(compact.NationalError):
            binding.open_bound(self.compact_path, other, self.store, mode='bound-fast')
        self.assertFalse(binding.record_path_for(self.store, other).exists())

    def test_07_truncated_file_refused_and_invalidates_binding(self):
        r1, _ = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        r1.close()
        self.compact_path.write_bytes(self.good_bytes[:-4096])
        compact._verify.cache_clear()
        with self.assertRaises(compact.NationalError):
            binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        self.assertFalse(binding.record_path_for(self.store, self.trusted).exists())

    def test_08_same_length_forged_mtime_page_bitflip_caught_invalidated_and_refused(self):
        """Even if a writer flips a page blob in place AND restores exact mtime, per-page SHA-256 catches it."""
        r1, _ = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        r1.close()
        rec = binding.record_path_for(self.store, self.trusted)
        self.assertTrue(rec.is_file())

        # Mutate page 1 blob bytes in place (same length) and restore exact mtime.
        def corrupt_page(p: Path):
            with closing(sqlite3.connect(p)) as db:
                blob, = db.execute('SELECT data FROM page WHERE id=1').fetchone()
            raw = bytearray(p.read_bytes())
            idx = raw.find(blob)
            self.assertGreater(idx, 0)
            raw[idx + len(blob) // 2] ^= 0x01
            p.write_bytes(raw)

        _preserve_stat_overwrite(self.compact_path, corrupt_page)
        compact._verify.cache_clear()

        # Check end-to-end through unmodified server.map_tile(): tile fails, binding is deleted, no cache pollution.
        local_map = sqlite3.connect(':memory:')
        self.addCleanup(local_map.close)
        local_map.executescript(MAP_SCHEMA)
        reader, tel = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        self.assertTrue(tel.used_binding)
        key = tile(12)
        with patch.multiple(server, HERE=self.lib, LIB=self.lib, _tls=threading.local(),
                            NATIONAL_DESCRIPTOR=self.trusted, _socal={'cells': set()},
                            MAPDB=self.lib / 'map', CROPDB=self.lib / 'crop',
                            TERRAINDB=self.lib / 'terrain', WATERDB=self.lib / 'water',
                            BLDGDB=self.lib / 'buildings'), \
             patch.object(server, 'mapdb', return_value=local_map), \
             patch.object(server, 'national_mapdb', return_value=reader):
            server._map_tile.cache_clear()
            with self.assertRaises(compact.NationalError):
                server.map_tile(*key)
            # Handle closed, tile cache untouched, and NV01 binding deleted.
            self.assertIsNone(reader.db)
            self.assertFalse(rec.exists())
            self.assertFalse((self.lib / 'derived/geo/tilecache').exists())

        # Next open is forced into full re-verification and refuses before any tile query.
        with self.assertRaises(compact.NationalError):
            binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        self.assertFalse(rec.exists())

    def test_09_same_length_forged_mtime_swapped_pages_caught_and_invalidated(self):
        r1, _ = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        r1.close()

        def swap_pages(p: Path):
            with closing(sqlite3.connect(p)) as db, db:
                db.executescript('PRAGMA synchronous=OFF; PRAGMA journal_mode=MEMORY;')
                b1, = db.execute('SELECT data FROM page WHERE id=1').fetchone()
                b2, = db.execute('SELECT data FROM page WHERE id=2').fetchone()
                db.execute('UPDATE page SET data=? WHERE id=1', (b2,))
                db.execute('UPDATE page SET data=? WHERE id=2', (b1,))

        _preserve_stat_overwrite(self.compact_path, swap_pages)
        compact._verify.cache_clear()
        reader, tel = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        self.assertTrue(tel.used_binding)
        with self.assertRaises(compact.NationalError):
            reader.rows(WORLD)
        self.assertIsNone(reader.db)
        self.assertFalse(binding.record_path_for(self.store, self.trusted).exists())
        # Follow-up open refuses on full checksum.
        with self.assertRaises(compact.NationalError):
            binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')

    def test_10_forged_mtime_boxes_rtree_tamper_caught_by_bound_support_and_strict_full(self):
        """Demonstrate the exact boundary: forged-mtime RTree tamper escapes bound-fast open,
        but is caught on open by bound-support (support_sha256) and strict-full (whole-file SHA-256)."""
        r1, _ = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-support')
        r1.close()

        def tamper_boxes(p: Path):
            with closing(sqlite3.connect(p)) as db, db:
                db.executescript('PRAGMA synchronous=OFF; PRAGMA journal_mode=MEMORY;')
                # Shrink box 1 bounds slightly (completeness attack: hides a valid feature without touching `page`).
                db.execute('UPDATE boxes SET r=l WHERE id=1')

        _preserve_stat_overwrite(self.compact_path, tamper_boxes)
        compact._verify.cache_clear()

        # Residual gap (explicitly documented): bound-fast accepts the forged stat identity on open.
        r_fast, t_fast = binding.open_bound(self.compact_path, self.trusted, self.store,
                                            mode='bound-fast', allow_reverify=False)
        with closing(r_fast):
            self.assertTrue(t_fast.used_binding)

        # bound-support catches the tampered boxes_node/rowid on open via support_sha256 even before re-verify.
        with self.assertRaisesRegex(compact.NationalError, 'support digest mismatch'):
            binding.open_bound(self.compact_path, self.trusted, self.store,
                               mode='bound-support', allow_reverify=False)
        self.assertFalse(binding.record_path_for(self.store, self.trusted).exists())

        # With allow_reverify=True, bound-support falls back to full #715 verification and still refuses.
        with self.assertRaises(compact.NationalError):
            binding.open_bound(self.compact_path, self.trusted, self.store,
                               mode='bound-support', allow_reverify=True)
        self.assertFalse(binding.record_path_for(self.store, self.trusted).exists())

        # strict-full catches it before opening SQLite via whole-file SHA-256.
        with self.assertRaises(compact.NationalError):
            binding.open_bound(self.compact_path, self.trusted, self.store, mode='strict-full')

    def test_11_forged_mtime_header_tamper_caught_on_open(self):
        r1, _ = binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        r1.close()

        def clear_app_id(p: Path):
            raw = bytearray(p.read_bytes())
            raw[68:72] = b'\x00\x00\x00\x00'  # Clear SQLite application_id in header
            p.write_bytes(raw)

        _preserve_stat_overwrite(self.compact_path, clear_app_id)
        compact._verify.cache_clear()
        with self.assertRaises(compact.NationalError):
            binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        self.assertFalse(binding.record_path_for(self.store, self.trusted).exists())

    def test_12_failed_compact_open_preserves_legacy_original_coexistence(self):
        # Corrupt compact file; legacy original national.sqlite stays completely usable.
        self.compact_path.write_bytes(self.good_bytes[:-4096])
        with self.assertRaises(compact.NationalError):
            binding.open_bound(self.compact_path, self.trusted, self.store, mode='bound-fast')
        with closing(compact.open_national(self.original, None)) as old:
            self.assertEqual(len(old.execute(BOX, WORLD).fetchall()), 6)
            self.assertEqual(len(old.execute(PLACES).fetchall()), 3)


if __name__ == '__main__':
    unittest.main()
