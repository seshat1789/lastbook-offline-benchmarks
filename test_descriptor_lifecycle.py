"""Offline #673 adversarial lifecycle tests. Set LASTBOOK_REPO to the #715 checkout."""
from contextlib import closing
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import zipfile

REPO = Path(os.environ["LASTBOOK_REPO"]).resolve()
sys.path.insert(0, str(REPO))

import server
from app.tests.compact_national_fixture import BOX, PLACES, build
from app.tests.test_compact_national_reader import WORLD, tile
from engine import compact_national as compact
from engine.setup import manifest
from tools.build_map import MAP_SCHEMA
import descriptor_lifecycle as life
from descriptor_lifecycle import FIELD, NATIONAL, NationalError, Registry

SOURCE = manifest.REMOTE
D = dict(format="ZR01", version=1, size=4096, sha256="a" * 64, pages=1)
ZIP = dict(name="area.zip", size=123, sha256="b" * 64, url="https://downloads.lastbook.org/area.zip")


def row(**overrides):
    return {"id": "area", "available": True, "installed_bytes": 4096,
            "files": [dict(ZIP)], FIELD: dict(D), **overrides}


def manifest_for(*rows, section="maps"):
    return {"version": 1, section: list(rows)}


class ManifestTests(unittest.TestCase):
    def test_setup_contract_and_legacy(self):
        for section in life.LIBRARIES:
            raw = manifest_for(row(), {"id": "original", "files": []}, section=section)
            self.assertNotIn(FIELD, manifest.validate(raw)[section][0])
            clean = life.load_bundled(json.dumps(raw).encode("ascii"))
            self.assertEqual(clean[section][0][FIELD], D)
            self.assertNotIn(FIELD, clean[section][1])
            self.assertEqual(clean[section][0]["files"][0]["kind"], "zip")
        self.assertIsNone(life.validate({"version": True}))

    def test_exact_descriptor_shape_and_bounds(self):
        bad = [None, [], {}, dict(D, extra=0)]
        for field in D:
            bad.append({k: v for k, v in D.items() if k != field})
        for key, values in {
            "version": [True, 1.0, "1", 0, 2],
            "format": [None, 1, "zr01", "ZR02", "ZR01\n"],
            "size": [False, True, 4096.0, "4096", -4096, 0, 4097, compact.MAX_FILE + 4096],
            "pages": [True, 1.0, "1", -1, 0, compact.MAX_PAGES + 1],
            "sha256": [1, "a" * 63, "a" * 65, "G" * 64, "A" * 64, "0" * 64 + "\n"],
        }.items():
            bad.extend({**D, key: v} for v in values)
        for value in bad:
            with self.subTest(value=value):
                self.assertIsNone(life.validate(manifest_for(row(national_descriptor=value))))
        high = dict(D, size=compact.MAX_FILE, pages=compact.MAX_PAGES)
        self.assertIsNotNone(life.validate(manifest_for(row(national_descriptor=high))))

    def test_duplicate_keys_ids_conflicts_and_wrong_placement(self):
        raw = json.dumps(manifest_for(row()))
        self.assertIsNone(life.validate(raw.replace('"pages": 1', '"pages": 2, "pages": 1')))
        self.assertIsNone(life.validate(manifest_for(row(), row())))
        self.assertIsNone(life.validate(manifest_for(row(), row(id="x", files=[],
                                                               national_descriptor=dict(D, pages=2)))))
        other = row(id="other", national_descriptor=dict(D, sha256="c" * 64))
        self.assertIsNone(life.validate({"version": 1, "packs": [row()], "maps": [other]}))
        self.assertIsNone(life.validate(manifest_for(row(id="RI"), section="address_indexes")))
        self.assertIsNone(life.validate(manifest_for(row(files=[dict(ZIP, national_descriptor=D)]))))

    def test_host_port_type_name_and_archive_pin_checks(self):
        for url in (None, "http://downloads.lastbook.org/a.zip", "https://downloads.lastbook.org.evil/a",
                    "https://downloads.lastbook.org:444/a", "https://x@downloads.lastbook.org/a",
                    "https://huggingface.co/a", "https://[broken", "https://@downloads.lastbook.org/a",
                    "https://downloads.las\ntbook.org/a", "https://downloads.lastbook.org:/a"):
            with self.subTest(url=url):
                self.assertIsNone(life.validate(manifest_for(row(files=[dict(ZIP, url=url)]))))
        for values in (dict(size=True), dict(kind=False), dict(size=0), dict(sha256="F" * 64), dict(name="../x"),
                       dict(kind="exe"), dict(name="a\n"), dict(sha256="b" * 64 + "\n")):
            self.assertIsNone(life.validate(manifest_for(row(files=[{**ZIP, **values}]))))
        self.assertIsNone(life.validate(manifest_for(row(files=[ZIP, ZIP]))))

    def test_only_availability_can_change_on_a_bundled_pin(self):
        for section in life.LIBRARIES:
            bundled = manifest_for(row(title="pinned"), section=section)
            before = life.load_bundled(bundled)
            override = row(available=False, title="remote", files=[dict(ZIP, sha256="d" * 64)],
                           national_descriptor=dict(D, sha256="c" * 64))
            for remote in (override, {k: v for k, v in override.items() if k != FIELD}):
                clean = life.merge(bundled, manifest_for(remote, section=section), source=SOURCE)
                self.assertEqual(clean[section][0], {**before[section][0], "available": False})
            self.assertEqual(life.merge(bundled, {"version": 1}, source=SOURCE), before)
            self.assertEqual(life.load_bundled(bundled), before)

    def test_files_only_and_descriptor_only_are_both_pins(self):
        for pin in ({"id": "area", "files": [ZIP], "installed_bytes": 4096},
                    {"id": "area", FIELD: D}):
            base = manifest_for(pin)
            merged = life.merge(base, manifest_for(row()), source=SOURCE)["maps"][0]
            self.assertEqual(merged.get(FIELD), pin.get(FIELD))
            self.assertEqual(merged["available"], bool(pin.get("files")))
            self.assertEqual(len(merged["files"]), len(pin.get("files", [])))

    def test_new_and_empty_ids_only_from_authenticated_endpoint(self):
        for base in (manifest_for(), manifest_for({"id": "area"})):
            remote = manifest_for(row())
            for source in (None, "http://downloads.lastbook.org/manifest-v1.json", "https://other.invalid"):
                self.assertEqual(life.merge(base, remote, source=source), life.load_bundled(base))
            merged = life.merge(base, remote, source=SOURCE)
            remote["maps"][0][FIELD]["pages"] = 20
            self.assertEqual(merged["maps"][0][FIELD], D)

    def test_bad_fetch_rejected_as_a_unit_even_across_collections(self):
        base = manifest_for(row())
        toggle = row(available=False)
        for other in ({"models": [{}]}, {"packs": [row(files=[dict(ZIP, url="https://evil.invalid")])]},
                      {"packs": [row(files=[])]}, {"packs": [row(national_descriptor=None)]}, {"maps": False}):
            remote = {**manifest_for(toggle, {"id": "new"}), **other}
            self.assertEqual(life.merge(base, remote, source=SOURCE), life.load_bundled(base))
        # Valid in isolation. Same database digest, conflicting counts only after merge.
        conflict = row(files=[dict(ZIP, sha256="d" * 64)], national_descriptor=dict(D, pages=9))
        remote = manifest_for(conflict, section="packs")
        self.assertIsNotNone(life.validate(remote))
        self.assertEqual(life.merge(base, remote, source=SOURCE), life.load_bundled(base))
        self.assertFalse(Registry(base).refresh("{", source=SOURCE))
        self.assertFalse(Registry().refresh(base, source=SOURCE))
        with self.assertRaises(NationalError):
            life.merge('{"version":false}', base, source=SOURCE)

    def test_bundled_split_parts_survive_merge(self):
        parts = [dict(ZIP, name=f"{i}.bin", size=n) for i, n in enumerate((60, 63))]
        base = manifest_for(row(parts=parts), section="packs")
        self.assertIsNone(life.validate(base))
        merged = life.merge(base, manifest_for(row(available=False), section="packs"), source=SOURCE)
        self.assertEqual(merged["packs"][0]["parts"], parts)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.library = self.root / "D #1%" / "LastbookData"
        self.original = self.root / "original" / NATIONAL
        self.path = self.library / NATIONAL
        for path in (self.path, self.original):
            path.parent.mkdir(parents=True)
        self.pin = build(self.original, self.path)
        self.good = self.path.read_bytes()
        self.entry = {"id": "area", FIELD: {"format": "ZR01", **asdict(self.pin)}}
        self.registry = Registry(manifest_for(self.entry))
        self.addCleanup(compact._verify.cache_clear)

    def damage(self, offset):
        stat = self.path.stat()
        changed = bytearray(self.good)
        changed[offset] ^= 1
        self.path.write_bytes(changed)
        os.utime(self.path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(self.path.stat().st_size, stat.st_size)
        self.assertEqual(self.path.stat().st_mtime_ns, stat.st_mtime_ns)
        return bytes(changed)

    def released(self, path):
        # A leaked SQLite handle prevents this rename on Windows.
        other = path.with_suffix(".probe")
        path.rename(other)
        other.rename(path)


class ReaderTests(Fixture):
    def test_real_checkout_and_default_disabled_before_sqlite(self):
        self.assertEqual(Path(compact.__file__).resolve(), REPO / "engine/compact_national.py")
        self.assertEqual(Path(server.__file__).resolve(), REPO / "server.py")
        self.assertIsNone(server.NATIONAL_DESCRIPTOR)
        with patch.object(sqlite3, "connect", side_effect=AssertionError):
            for registry in (self.registry, Registry()):
                with self.assertRaisesRegex(NationalError, "disabled"), registry.open_library(self.library):
                    self.fail()
        self.released(self.path)

    def test_legacy_identical_with_and_without_pins(self):
        for registry in (Registry(), self.registry):
            for enabled in (False, True):
                with registry.open_library(self.root / "original", enabled=enabled) as db:
                    self.assertIs(type(db), sqlite3.Connection)
                    self.assertEqual(db.execute("PRAGMA query_only").fetchone(), (1,))
                    self.assertEqual(len(db.execute(BOX, WORLD).fetchall()), 6)
                    self.assertEqual(len(db.execute(PLACES).fetchall()), 3)
                with self.assertRaises(sqlite3.ProgrammingError):
                    db.execute("SELECT 1")
        self.released(self.original)

    def test_cleared_marker_unknown_marker_and_truncation(self):
        for data in (self.good[:68] + bytes(4) + self.good[72:], self.good[:68] + b"ZR02" + self.good[72:],
                     self.good[:72], self.good[:-1]):
            self.path.write_bytes(data)
            for expected in (None, self.pin.sha256):
                with self.assertRaises(NationalError), self.registry.open_library(
                        self.library, enabled=True, expected=expected):
                    self.fail()
            self.released(self.path)
        with self.registry.open_library(self.root / "original") as db:
            self.assertEqual(len(db.execute(PLACES).fetchall()), 3)

    def test_sidecar_matching_modified_database_has_no_authority(self):
        changed = self.damage(self.good.index(b"Clinic"))
        forged = dict(self.entry[FIELD], sha256=hashlib.sha256(changed).hexdigest())
        for path in (self.library / "map-set.json", self.path.with_suffix(".json"),
                     self.library / "manifest-v1.json"):
            path.write_text(json.dumps({"name": "area", FIELD: forged}), encoding="ascii")
        with patch.object(sqlite3, "connect", side_effect=AssertionError):
            with self.assertRaisesRegex(NationalError, "Update Lastbook"), self.registry.open_library(
                    self.library, enabled=True):
                self.fail()
        self.assertEqual(self.path.read_bytes(), changed)
        self.path.write_bytes(self.good)
        with self.registry.open_library(self.library, enabled=True) as db:
            self.assertEqual(db.descriptor, self.pin)
            self.assertEqual(len(db.rows(WORLD)), 6)

    def test_portable_and_local_missing_revoked_or_mismatched_pin(self):
        for registry in (Registry(), Registry(manifest_for()), Registry(manifest_for(self.entry),
                                                                      revoked=[self.pin.sha256])):
            with patch.object(sqlite3, "connect", side_effect=AssertionError):
                with self.assertRaises(NationalError), registry.open_library(self.library, enabled=True):
                    self.fail()
        for bad in (dict(pages=5), dict(size=len(self.good) + 4096), dict(sha256="1" * 64)):
            pin = {**self.entry[FIELD], **bad}
            registry = Registry(manifest_for({"id": "area", FIELD: pin}))
            with self.assertRaises(NationalError), registry.open_library(
                    self.library, enabled=True, expected=pin["sha256"]):
                self.fail()
            self.released(self.path)

    def test_structural_pass_runs_even_after_matching_hash(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM boxes WHERE id=2")
        sha = hashlib.sha256(self.path.read_bytes()).hexdigest()
        pin = dict(self.entry[FIELD], sha256=sha)
        registry = Registry(manifest_for({"id": "area", FIELD: pin}))
        with self.assertRaisesRegex(NationalError, "missing box"), registry.open_library(
                self.library, enabled=True):
            self.fail()
        self.released(self.path)

    def test_stale_identity_cache_never_skips_complete_verification(self):
        identity = compact._identity(self.path)
        with closing(compact.open_national(self.path, self.pin)):
            pass
        self.assertEqual(compact._verify.cache_info().currsize, 1)
        self.damage(self.good.index(b"Clinic"))
        with patch.object(compact, "_identity", return_value=identity), \
                patch.object(sqlite3, "connect", side_effect=AssertionError), \
                self.assertRaisesRegex(NationalError, "file checksum"), \
                self.registry.open_library(self.library, enabled=True, expected=self.pin.sha256):
            self.fail()
        self.assertEqual(compact._verify.cache_info().currsize, 0)
        self.released(self.path)

    def test_each_physical_tamper_fails_before_sqlite_despite_forged_mtime(self):
        offsets = {"header": 60, "schema": self.good.index(b"CREATE TABLE styles")}
        with closing(sqlite3.connect(self.path)) as db:
            blob, = db.execute("SELECT data FROM page WHERE id=1").fetchone()
            offsets["blob"] = self.good.index(blob) + len(blob) // 2
            for name in ("styles", "meta", "poi", "rankplace", "boxes_node", "boxes_rowid", "boxes_parent",
                         "poi_lonlat", "poi_cls", "rankplace_name"):
                kind, page = db.execute("SELECT type,rootpage FROM sqlite_master WHERE name=?", (name,)).fetchone()
                start = (page - 1) * 4096
                leaf = self.good[start:start + 4096]
                self.assertEqual(leaf[0], 10 if kind == "index" else 13)
                count = int.from_bytes(leaf[3:5], "big")
                if name == "boxes_parent":  # Tiny tree has no parents. Edit the shadow page header.
                    offsets[name] = start + 7
                    continue
                self.assertGreater(count, 0)
                # Change the payload of a populated leaf cell, never just index padding.
                cell = int.from_bytes(leaf[8:10], "big")
                self.assertTrue(8 + 2 * count <= cell < 4096 - 3)
                if kind == "index":
                    # Synthetic keys use single-byte payload and record-header lengths.
                    self.assertLess(leaf[cell], 128)
                    self.assertLess(leaf[cell + 1], leaf[cell])
                    offsets[name] = start + cell + 1 + leaf[cell + 1]
                elif name == "boxes_node":
                    node, = db.execute("SELECT data FROM boxes_node WHERE nodeno=1").fetchone()
                    offsets[name] = start + leaf.index(node) + 12  # first bounding coordinate
                elif name in ("styles", "meta", "poi", "rankplace"):
                    value = {"styles": b"primary", "meta": b"synthetic", "poi": b"Clinic", "rankplace": b"West"}
                    offsets[name] = start + leaf.index(value[name])
                else:
                    offsets[name] = start + cell + 3
        self.assertEqual(len(set(offsets.values())), len(offsets))
        for name, offset in offsets.items():
            with self.subTest(name=name):
                changed = self.damage(offset)
                with patch.object(sqlite3, "connect", side_effect=AssertionError), \
                        self.assertRaisesRegex(NationalError, "file checksum"), \
                        self.registry.open_library(self.library, enabled=True, expected=self.pin.sha256):
                    self.fail()
                self.assertEqual(self.path.read_bytes(), changed)
                self.released(self.path)

    def assert_http_refusal(self, render):
        request = Mock(path="/api/map/tile/8/135/96?v=test")
        with patch.object(server, "map_tile", render):
            server.Handler.do_GET(request)
        request.send_json.assert_called_once_with({"error": "National map unavailable."}, 503, cache="no-store")

    def test_gate_precedes_even_a_cache_hit(self):
        cache = self.path.parent / "tilecache/n0/8/135/96.json"
        cache.parent.mkdir(parents=True)
        cache.write_bytes(b"untrusted drive tile")
        before = server._map_tile.cache_info()
        for registry, enabled in ((self.registry, False), (Registry(), True),
                                  (Registry(manifest_for(self.entry), revoked=[self.pin.sha256]), True)):
            def gated(*args):
                with registry.open_library(self.library, enabled=enabled):
                    self.fail("Reached the tile cache")
            with patch.object(sqlite3, "connect", side_effect=AssertionError):
                self.assert_http_refusal(gated)
        self.assertEqual(cache.read_bytes(), b"untrusted drive tile")
        self.assertEqual(server._map_tile.cache_info(), before)
        self.released(self.path)

    def test_second_page_failure_is_503_closes_and_publishes_nothing(self):
        local = self.enterContext(closing(sqlite3.connect(":memory:")))
        local.executescript(MAP_SCHEMA)
        server._map_tile.cache_clear()
        self.addCleanup(server._map_tile.cache_clear)
        with closing(sqlite3.connect(self.path)) as conn:
            blob, = conn.execute("SELECT data FROM page WHERE id=2").fetchone()
        render = server.map_tile
        failures = []

        def actual_tile(*args):
            try:
                return render(*args)
            except NationalError as exc:
                failures.append(str(exc))
                raise

        with self.registry.open_library(self.library, enabled=True) as db:
            handle = db.db
            changed = self.damage(self.good.index(blob) + len(blob) // 2)
            with patch.multiple(server, HERE=self.library, LIB=self.library, _tls=threading.local(),
                                NATIONAL_DESCRIPTOR=self.pin, _socal={"cells": set()},
                                MAPDB=self.root / "map", CROPDB=self.root / "crop", WATERDB=self.root / "water",
                                TERRAINDB=self.root / "terrain", BLDGDB=self.root / "buildings"), \
                    patch.object(server, "national_status", return_value={"state": "complete"}), \
                    patch.object(server, "mapdb", return_value=local), \
                    patch.object(compact, "_identity", return_value=db.identity), \
                    patch.object(server, "national_mapdb", return_value=db):
                self.assertEqual(tile(8), (8, 135, 96))
                self.assert_http_refusal(actual_tile)
            self.assertIsNone(db.db)
            with self.assertRaises(sqlite3.ProgrammingError):
                handle.execute("SELECT 1")
        self.assertEqual(server._map_tile.cache_info().currsize, 0)
        self.assertFalse((self.path.parent / "tilecache").exists())
        self.assertEqual(len(failures), 1)
        self.assertIn("page checksum", failures[0])
        self.assertEqual(self.path.read_bytes(), changed)
        self.released(self.path)


class InstallTests(Fixture):
    def setUp(self):
        super().setUp()
        self.zip = self.archive("v1", self.good)
        self.v1 = life.mint(self.zip, "maps", "area")
        self.registry = Registry(manifest_for(self.v1))
        self.slot = life.Installation(self.registry, self.root / "media", self.root / "app")
        self.slot.generations.mkdir()
        self.slot.private.mkdir()
        self.first = self.slot.publish(self.zip, "maps", "area")

    def archive(self, name, data, *, pack=False, extra=None):
        path = self.root / f"{name}.zip"
        prefix = "LastbookData/" if pack else ""
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(prefix + NATIONAL.as_posix(), data)
            if pack:
                z.writestr(prefix + life.install.CATALOG.as_posix(), "{}")
            else:
                z.writestr("map-set.json", json.dumps({"name": "area", "files": {NATIONAL.as_posix(): len(data)}}))
            if extra:
                z.writestr(prefix + extra, b"fault")
        return path

    def revision(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE poi SET name='Second' WHERE id=1")
        archive = self.archive("v2", self.path.read_bytes())
        return archive, life.mint(archive, "maps", "area")

    def live(self, token):
        return self.slot._locate(token)[0]

    def assert_first(self):
        self.assertEqual(self.slot.selector.read_text(), self.first)
        self.assertEqual((self.live(self.first) / NATIONAL).read_bytes(), self.good)
        with self.slot.open_active(enabled=True) as db:
            self.assertEqual(db.descriptor, self.pin)
            self.assertEqual(db.execute("SELECT name FROM poi").fetchone(), ("Clinic",))
        self.released(self.live(self.first) / NATIONAL)

    def test_deterministic_release_pins_exact_zip_and_unpacked_member(self):
        for pack in (False, True):
            section = "packs" if pack else "maps"
            archive = self.archive(section, self.good, pack=pack)
            entry = life.mint(archive, section, "area")
            self.assertEqual(entry, life.mint(archive, section, "area"))
            self.assertEqual(entry[FIELD], self.entry[FIELD])
            self.assertEqual(entry["files"][0]["sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())
            self.assertEqual(entry["files"][0]["size"], archive.stat().st_size)
            self.registry.replace_bundle(manifest_for(entry, section=section))
            self.slot.publish(archive, section, "area")
            with self.slot.open_active(enabled=True) as reader:
                self.assertEqual(reader.descriptor, self.pin)

    def test_mint_rejects_legacy_or_non_standalone_database(self):
        for archive in (self.archive("legacy", self.original.read_bytes(), pack=True),
                        self.archive("wal", self.good, pack=True, extra=NATIONAL.as_posix() + "-wal")):
            with self.assertRaises(NationalError):
                life.mint(archive, "packs", "area")
            self.released(archive)

    def test_archive_mismatch_stops_before_unpack(self):
        for raw in (self.zip.read_bytes()[:-1], self.zip.read_bytes()[:-1] + b"!"):
            self.zip.write_bytes(raw)
            with patch.object(life.install, "unpack", side_effect=AssertionError), self.assertRaisesRegex(
                    NationalError, "ZIP"):
                self.slot.publish(self.zip, "maps", "area")
            self.released(self.zip)
            self.assert_first()

    def test_verified_zip_bad_database_or_wrong_count_never_published(self):
        archive, other = self.revision()
        for pin in (self.v1[FIELD], dict(other[FIELD], pages=5)):
            self.registry.replace_bundle(manifest_for({**other, FIELD: pin}))
            with patch.object(life.Installation, "_select", side_effect=AssertionError), \
                    self.assertRaises(NationalError):
                self.slot.publish(archive, "maps", "area")
            self.assertEqual(len(list(self.slot.generations.iterdir())), 1)
            self.assert_first()

    def test_staging_tamper_after_unpack_prevents_upgrade(self):
        unpack = life.install.unpack

        def damaged(*args, **kwargs):
            lib = unpack(*args, **kwargs)
            data = bytearray(self.good)
            data[68:72] = bytes(4)
            (lib / NATIONAL).write_bytes(data)
            return lib

        with patch.object(life.install, "unpack", damaged), self.assertRaisesRegex(NationalError, "file checksum"):
            self.slot.publish(self.zip, "maps", "area")
        self.assert_first()

    def test_selector_replace_failure_preserves_prior_generation_and_user_files(self):
        extra = self.live(self.first) / "notes.txt"
        extra.write_bytes(b"mine")
        replace = os.replace

        def fail_at_commit(src, dst):
            if dst == self.slot.selector:
                raise PermissionError
            replace(src, dst)

        archive, other = self.revision()
        self.registry.replace_bundle(manifest_for(other))
        with patch.object(os, "replace", fail_at_commit), self.assertRaises(NationalError):
            self.slot.publish(archive, "maps", "area")
        self.assert_first()
        self.assertEqual(extra.read_bytes(), b"mine")
        self.assertEqual(list(self.slot.private.iterdir()), [self.slot.selector])

    def test_upgrade_same_size_move_older_app_and_explicit_rollback(self):
        archive, other = self.revision()
        self.assertEqual(other[FIELD]["size"], self.pin.size)
        self.assertNotEqual(other[FIELD]["sha256"], self.pin.sha256)
        self.registry.replace_bundle(manifest_for(other))
        second = self.slot.publish(archive, "maps", "area")
        with self.assertRaisesRegex(NationalError, "disabled"), self.slot.open_active():
            self.fail()
        with self.slot.open_active(enabled=True) as db:
            self.assertEqual(db.execute("SELECT name FROM poi").fetchone(), ("Second",))
        moved = self.root / "E" / "LastbookData"
        shutil.copytree(self.live(second), moved)
        old = Registry(manifest_for(self.v1))
        with self.assertRaisesRegex(NationalError, "Update Lastbook"), old.open_library(moved, enabled=True):
            self.fail()
        with self.registry.open_library(moved, enabled=True) as db:
            self.assertEqual(db.descriptor.sha256, other[FIELD]["sha256"])
        self.slot.rollback(self.first)
        self.assert_first()
        self.slot.rollback(second)
        self.assertEqual(self.slot.selector.read_text(), second)

    def test_no_whole_revision_substitution_or_corrupt_rollback(self):
        archive, other = self.revision()
        self.registry.replace_bundle(manifest_for(other))
        second = self.slot.publish(archive, "maps", "area")
        (self.live(self.first) / NATIONAL).write_bytes((self.live(second) / NATIONAL).read_bytes())
        with self.assertRaisesRegex(NationalError, "file checksum"):
            self.slot.rollback(self.first)
        self.assertEqual(self.slot.selector.read_text(), second)
        (self.live(second) / NATIONAL).write_bytes(self.good)
        with self.assertRaisesRegex(NationalError, "file checksum"), self.slot.open_active(enabled=True):
            self.fail()

    def test_withdrawal_or_removal_blocks_download_retains_offline_read(self):
        self.assertTrue(self.registry.refresh(manifest_for(dict(self.v1, available=False)), source=SOURCE))
        for removed in (False, True):
            if removed:
                self.registry.replace_bundle(manifest_for())
            with self.assertRaisesRegex(NationalError, "available"):
                self.slot.publish(self.zip, "maps", "area")
            self.assert_first()
        fresh = Registry(manifest_for())
        with self.assertRaises(NationalError), fresh.open_library(self.live(self.first), enabled=True):
            self.fail()

    def test_explicit_revocation_blocks_alias_download_read_and_rollback(self):
        self.registry.revoke(self.pin.sha256)
        alias = dict(self.v1, id="alias")
        self.registry.replace_bundle(manifest_for(self.v1, alias))
        with self.assertRaisesRegex(NationalError, "revoked"):
            self.slot.publish(self.zip, "maps", "alias")
        with self.assertRaisesRegex(NationalError, "revoked"):
            self.slot.rollback(self.first)
        with self.assertRaisesRegex(NationalError, "revoked"), self.slot.open_active(enabled=True):
            self.fail()
        self.assertEqual((self.live(self.first) / NATIONAL).read_bytes(), self.good)
        self.released(self.live(self.first) / NATIONAL)

    def test_authenticated_fetch_adds_portable_revision_offline(self):
        archive, other = self.revision()
        incoming = manifest_for(dict(other, id="new"))
        self.assertTrue(self.registry.refresh(incoming, source=SOURCE))
        self.assertFalse(self.registry.refresh(b"bad json", source=SOURCE))
        self.slot.publish(archive, "maps", "new")
        with self.slot.open_active(enabled=True) as db:
            self.assertEqual(db.descriptor.sha256, other[FIELD]["sha256"])

    def test_cold_restart_retains_only_authenticated_history_and_denials(self):
        archive, other = self.revision()
        fetched = manifest_for(dict(other, id="added"))
        old = manifest_for(self.v1)
        self.assertTrue(self.registry.refresh(fetched, source=SOURCE))
        self.slot.publish(archive, "maps", "added")
        history = [life.merge(old, fetched, source=SOURCE)]
        for denied in (False, True):
            registry = Registry(old, history=history, revoked=[other[FIELD]["sha256"]] if denied else [])
            restarted = life.Installation(registry, self.slot.generations, self.slot.private)
            if denied:
                with self.assertRaisesRegex(NationalError, "revoked"), restarted.open_active(enabled=True):
                    self.fail()
            else:
                with restarted.open_active(enabled=True) as db:
                    self.assertEqual(db.descriptor.sha256, other[FIELD]["sha256"])
            with self.assertRaisesRegex(NationalError, "available"):
                restarted.publish(archive, "maps", "added")

    def test_app_selector_is_separate_and_constrained(self):
        with self.assertRaises(NationalError):
            life.Installation(self.registry, self.slot.generations, self.live(self.first))
        self.slot.selector.write_text("../escape", encoding="ascii")
        with self.assertRaises(NationalError), self.slot.open_active(enabled=True):
            self.fail()


if __name__ == "__main__":
    unittest.main()
