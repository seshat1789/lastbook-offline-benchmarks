"""Cold vs. warmed OS-cache benchmark on slow removable storage for #673 / #715.

Runs each timed trial in a fresh isolated `python -B -S` subprocess against
unmodified PR #715 (`engine/compact_national.py`, 90d0603).

On Windows, cold trials write a fresh sector-aligned copy to the removable
volume using Win32 FILE_FLAG_NO_BUFFERING | FILE_FLAG_WRITE_THROUGH so zero
bytes enter Windows's OS file cache, and verify physical disk traffic via
Win32_PerfRawData_PerfDisk_PhysicalDisk read-byte counters.
"""
import argparse
from contextlib import closing
import ctypes
from ctypes import wintypes
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import zlib

BOX_SQL = (
    'SELECT f.id,f.layer,f.cls,f.name,f.minz,f.geom FROM feat_idx i JOIN feat f ON f.id=i.id '
    'WHERE i.maxx>=? AND i.minx<=? AND i.maxy>=? AND i.miny<=? AND i.minz<=? ORDER BY f.id'
)


def tile_bounds(z: int, x: int, y: int):
    n = 1 << z
    lon0 = x / n * 360.0 - 180.0
    lon1 = (x + 1) / n * 360.0 - 180.0
    lat1 = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    lat0 = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    pad = (lon1 - lon0) * 0.04
    return (lon0 - pad, lon1 + pad, lat0 - pad, lat1 + pad, z)


def lonlat_to_tile(z: int, lon: float, lat: float):
    n = 1 << z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return z, x, y


def peak_working_set_mib() -> float:
    if sys.platform == 'win32':
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ('cb', wintypes.DWORD),
                ('PageFaultCount', wintypes.DWORD),
                ('PeakWorkingSetSize', ctypes.c_size_t),
                ('WorkingSetSize', ctypes.c_size_t),
                ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                ('PagefileUsage', ctypes.c_size_t),
                ('PeakPagefileUsage', ctypes.c_size_t),
            ]

        psapi = ctypes.WinDLL('psapi', use_last_error=True)
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(pmc)
        if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            raise OSError(ctypes.get_last_error(), 'GetProcessMemoryInfo failed')
        return pmc.PeakWorkingSetSize / (1024.0 * 1024.0)
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / (1024.0 * 1024.0) if sys.platform == 'darwin' else rss / 1024.0


def physical_disk_read_bytes(drive_letter: str) -> int | None:
    if sys.platform != 'win32':
        return None
    letter = drive_letter.rstrip(':\\/').upper()
    out = subprocess.check_output(
        [
            'powershell', '-NoProfile', '-Command',
            f"(Get-CimInstance Win32_PerfRawData_PerfDisk_PhysicalDisk | Where-Object Name -like '*{letter}:*').DiskReadBytesPersec",
        ],
        text=True,
    ).strip()
    return int(out) if out else None


def copy_unbuffered_windows(src: Path, dst: Path) -> float:
    """Copy a 4096-byte-aligned file to dst bypassing Windows's OS file cache completely."""
    size = src.stat().st_size
    if size == 0 or size % 4096 != 0:
        raise ValueError(f'{src} size {size} is not a positive multiple of 4096')
    GENERIC_WRITE = 0x40000000
    CREATE_ALWAYS = 2
    FILE_FLAG_NO_BUFFERING = 0x20000000
    FILE_FLAG_WRITE_THROUGH = 0x80000000
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    CHUNK = 4 * 1024 * 1024

    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
    ]
    kernel32.WriteFile.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p,
    ]
    kernel32.WriteFile.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.VirtualAlloc.restype = ctypes.c_void_p
    kernel32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32]
    kernel32.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32]

    buf = kernel32.VirtualAlloc(None, CHUNK, 0x3000, 0x04)
    if not buf:
        raise OSError(ctypes.get_last_error(), 'VirtualAlloc failed')
    h = INVALID_HANDLE_VALUE
    t0 = time.perf_counter()
    try:
        h = kernel32.CreateFileW(
            str(dst), GENERIC_WRITE, 0, None, CREATE_ALWAYS,
            FILE_FLAG_NO_BUFFERING | FILE_FLAG_WRITE_THROUGH, None,
        )
        if h == INVALID_HANDLE_VALUE:
            raise OSError(ctypes.get_last_error(), f'CreateFileW failed for {dst}')
        written = ctypes.c_uint32(0)
        with src.open('rb') as fin:
            while True:
                data = fin.read(CHUNK)
                if not data:
                    break
                n = len(data)
                assert n % 4096 == 0
                ctypes.memmove(buf, data, n)
                ok = kernel32.WriteFile(h, buf, n, ctypes.byref(written), None)
                if not ok or written.value != n:
                    raise OSError(ctypes.get_last_error(), 'WriteFile failed')
        return time.perf_counter() - t0
    finally:
        if h != INVALID_HANDLE_VALUE:
            kernel32.CloseHandle(h)
        kernel32.VirtualFree(buf, 0, 0x8000)


def rows_digest(rows) -> str:
    h = hashlib.sha256()
    for ident, layer, cls, name, minz, geom in rows:
        h.update(f'{ident}|{layer}|{cls}|{"" if name is None else name}|{minz}|'.encode('utf-8'))
        h.update(geom)
        h.update(b'\n')
    return h.hexdigest()


def run_worker(args) -> None:
    """Isolated fresh-process worker executed with `python -B -S`."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.path.insert(0, str(Path(args.repo)))
    from engine import compact_national as compact
    import binding

    path = Path(args.db)
    tile1 = tuple(json.loads(args.tile1))
    tile2 = tuple(json.loads(args.tile2))
    store_dir = Path(args.store)
    mode = args.mode
    drive = path.drive or 'D:'

    if mode == 'legacy':
        d0 = physical_disk_read_bytes(drive) if args.track_phases else None
        t0 = time.perf_counter()
        db = compact.open_national(path, None)
        t_open = time.perf_counter() - t0
        t1 = time.perf_counter()
        r1 = db.execute(BOX_SQL, tile1).fetchall()
        t_tile1 = time.perf_counter() - t1
        d1 = physical_disk_read_bytes(drive) if args.track_phases else None
        db.close()

        t2 = time.perf_counter()
        db2 = compact.open_national(path, None)
        t_reopen = time.perf_counter() - t2
        t3 = time.perf_counter()
        r2 = db2.execute(BOX_SQL, tile2).fetchall()
        t_tile2 = time.perf_counter() - t3
        db2.close()

        out = {
            'mode': mode,
            'first_open_ms': t_open * 1000.0,
            'first_tile_ms': t_tile1 * 1000.0,
            'first_open_plus_tile_ms': (t_open + t_tile1) * 1000.0,
            'repeat_open_ms': t_reopen * 1000.0,
            'repeat_tile_ms': t_tile2 * 1000.0,
            'tile1_rows': len(r1),
            'tile1_sha256': rows_digest(r1),
            'tile2_rows': len(r2),
            'tile2_sha256': rows_digest(r2),
            'peak_rss_mib': peak_working_set_mib(),
        }
        if d0 is not None and d1 is not None:
            out['open_plus_tile1_disk_mb'] = (d1 - d0) / 1e6
        print(json.dumps(out), flush=True)
        return

    desc_json = json.loads(args.descriptor)
    desc = compact.Descriptor(1, desc_json['bytes'], desc_json['sha256'], desc_json['pages'])

    if mode == 'cold-pass2-only':
        # Measure Pass 2 (schema + styles + boxes + rtreecheck + all page SHA-256) on an uncached file
        # WITHOUT Pass 1 warming OS cache first, modeling a RAM-constrained host where Pass 1 evicts.
        t0 = time.perf_counter()
        with closing(compact._connect(path, True)) as db:
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4096)
            compact._schema(db, desc)
            styles = list(db.execute('SELECT id,layer,cls,z FROM styles ORDER BY id'))
            assert styles
            boxes = list(db.execute('SELECT * FROM boxes'))
            assert len(boxes) == desc.pages
            assert db.execute("SELECT rtreecheck('boxes')").fetchone() == ('ok',)
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, compact.MAX_BLOCK + 1024)
            hashes = bytearray()
            for i, block in db.execute('SELECT id,data FROM page ORDER BY id'):
                hashes.extend(hashlib.sha256(block).digest())
            assert len(hashes) == 32 * desc.pages
        dt = time.perf_counter() - t0
        out = {
            'mode': mode,
            'pass2_cold_ms': dt * 1000.0,
            'peak_rss_mib': peak_working_set_mib(),
        }
        print(json.dumps(out), flush=True)
        return

    reader, tel = binding.open_bound(
        path, desc, store_dir, mode=mode,
        allow_reverify=(mode == 'strict-full'),
    )

    t1 = time.perf_counter()
    r1 = reader.rows(tile1)
    t_tile1 = time.perf_counter() - t1
    reader.close()

    # Repeat open in the same process
    reader2, tel2 = binding.open_bound(
        path, desc, store_dir, mode=mode,
        allow_reverify=(mode == 'strict-full'),
    )
    t3 = time.perf_counter()
    r2 = reader2.rows(tile2)
    t_tile2 = time.perf_counter() - t3
    reader2.close()

    out = {
        'mode': mode,
        'used_binding': tel.used_binding,
        'reverified': tel.reverified,
        'reason': tel.reason,
        'pass1_hash_ms': tel.pass1_hash_s * 1000.0,
        'pass2_sqlite_ms': tel.pass2_sqlite_s * 1000.0,
        'bind_load_ms': tel.bind_load_s * 1000.0,
        'support_check_ms': tel.support_check_s * 1000.0,
        'first_open_ms': tel.total_open_s * 1000.0,
        'first_tile_ms': t_tile1 * 1000.0,
        'first_open_plus_tile_ms': tel.total_open_s * 1000.0 + t_tile1 * 1000.0,
        'repeat_open_ms': tel2.total_open_s * 1000.0,
        'repeat_tile_ms': t_tile2 * 1000.0,
        'tile1_rows': len(r1),
        'tile1_sha256': rows_digest(r1),
        'tile2_rows': len(r2),
        'tile2_sha256': rows_digest(r2),
        'peak_rss_mib': peak_working_set_mib(),
    }
    print(json.dumps(out), flush=True)


def inspect_descriptor(repo: Path, compact_path: Path):
    """Run #715 verification once on the master compact file and capture styles, hashes, support_sha256."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.path.insert(0, str(repo))
    from engine import compact_national as compact
    import binding

    size = compact_path.stat().st_size
    with compact_path.open('rb') as f:
        sha = hashlib.file_digest(f, 'sha256').hexdigest()
    with closing(sqlite3.connect(compact_path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        pages, = db.execute('SELECT COUNT(*) FROM page').fetchone()
        support_sha = binding.compute_support_sha256(db)
    desc = compact.Descriptor(1, size, sha, pages)
    ident = compact._identity(compact_path)
    compact._verify.cache_clear()
    styles, hashes = compact._verify(compact_path, desc, ident)
    return {'bytes': size, 'sha256': sha, 'pages': pages}, desc, styles, hashes, support_sha


def spawn_worker(repo: Path, db: Path, mode: str, desc_dict, store_dir: Path,
                 tile1, tile2, drive: str, track_phases: bool = False):
    cmd = [
        sys.executable, '-B', '-S', str(Path(__file__).resolve()), 'worker',
        '--repo', str(repo),
        '--db', str(db),
        '--mode', mode,
        '--store', str(store_dir),
        '--tile1', json.dumps(list(tile1)),
        '--tile2', json.dumps(list(tile2)),
    ]
    if desc_dict is not None:
        cmd += ['--descriptor', json.dumps(desc_dict)]
    if track_phases:
        cmd += ['--track-phases']
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'ascii:strict'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    d0 = physical_disk_read_bytes(drive)
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, check=True)
    d1 = physical_disk_read_bytes(drive)
    res = json.loads(proc.stdout.strip())
    res['total_disk_read_mb'] = None if (d0 is None or d1 is None) else (d1 - d0) / 1e6
    return res


def benchmark_region(name: str, original_src: Path, compact_src: Path, tile1, tile2,
                     repo: Path, work_dir: Path, local_store_dir: Path, trials: int):
    print(f'\n=== Region {name} ===', flush=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.path.insert(0, str(repo))
    import binding

    desc_dict, desc, styles, hashes, support_sha = inspect_descriptor(repo, compact_src)
    orig_size = original_src.stat().st_size
    print(f'{name}: original={orig_size:,} B | compact={desc_dict["bytes"]:,} B ({100*(1-desc_dict["bytes"]/orig_size):.2f}% saved) | pages={desc_dict["pages"]:,}', flush=True)

    drive = work_dir.drive or 'D:'
    results = {
        'region': name,
        'original_bytes': orig_size,
        'compact_bytes': desc_dict['bytes'],
        'compact_pages': desc_dict['pages'],
        'compact_sha256': desc_dict['sha256'],
        'support_sha256': support_sha,
        'tile1': list(tile1),
        'tile2': list(tile2),
        'modes': {},
    }

    expected_t1 = expected_t2 = None

    for mode in ('legacy', 'strict-full', 'bound-fast', 'bound-support'):
        src = original_src if mode == 'legacy' else compact_src
        cold_runs = []
        warm_runs = []
        for k in range(1, trials + 1):
            trial_db = work_dir / f'{name.lower()}_{mode}_{k}.sqlite'
            copy_s = copy_unbuffered_windows(src, trial_db)
            try:
                if mode in ('bound-fast', 'bound-support'):
                    # Pre-bind app-local NV01 on local SSD using stat metadata ONLY (zero bytes read from D:).
                    ident = binding.compact._identity(trial_db)
                    binding.write_binding(local_store_dir, trial_db, desc, ident, styles, hashes, support_sha)
                else:
                    binding.invalidate_binding(local_store_dir, desc)

                cold = spawn_worker(repo, trial_db, mode, None if mode == 'legacy' else desc_dict,
                                    local_store_dir, tile1, tile2, drive, track_phases=False)
                cold['copy_unbuffered_s'] = copy_s
                warm = spawn_worker(repo, trial_db, mode, None if mode == 'legacy' else desc_dict,
                                    local_store_dir, tile1, tile2, drive, track_phases=False)

                if expected_t1 is None:
                    expected_t1 = (cold['tile1_rows'], cold['tile1_sha256'])
                    expected_t2 = (cold['tile2_rows'], cold['tile2_sha256'])
                for tag, run in (('cold', cold), ('warm', warm)):
                    assert (run['tile1_rows'], run['tile1_sha256']) == expected_t1, f'{name} {mode} {tag} tile1 parity mismatch'
                    assert (run['tile2_rows'], run['tile2_sha256']) == expected_t2, f'{name} {mode} {tag} tile2 parity mismatch'
                    if mode in ('bound-fast', 'bound-support'):
                        assert run['used_binding'] and not run['reverified'], f'{name} {mode} {tag} unexpected reverify: {run}'

                cold_runs.append(cold)
                warm_runs.append(warm)
                print(
                    f'  [{name} {mode:13s} #{k}] '
                    f'COLD: open={cold["first_open_ms"]:7.1f}ms tile1={cold["first_tile_ms"]:6.1f}ms '
                    f'total={cold["first_open_plus_tile_ms"]:7.1f}ms repeat_open={cold["repeat_open_ms"]:5.2f}ms '
                    f'rss={cold["peak_rss_mib"]:4.1f}MiB disk={cold["total_disk_read_mb"]:6.1f}MB | '
                    f'WARM: open={warm["first_open_ms"]:6.1f}ms tile1={warm["first_tile_ms"]:5.1f}ms '
                    f'disk={warm["total_disk_read_mb"]:4.1f}MB',
                    flush=True,
                )
            finally:
                if trial_db.exists():
                    trial_db.unlink()
                binding.invalidate_binding(local_store_dir, desc)

        results['modes'][mode] = {'cold': cold_runs, 'warm': warm_runs}

    # Extra diagnostic: cold Pass 2 without Pass 1 warming OS cache (models RAM-constrained host)
    p2_runs = []
    for k in range(1, 2 + 1):
        trial_db = work_dir / f'{name.lower()}_cold_pass2_{k}.sqlite'
        copy_unbuffered_windows(compact_src, trial_db)
        try:
            r = spawn_worker(repo, trial_db, 'cold-pass2-only', desc_dict, local_store_dir, tile1, tile2, drive)
            p2_runs.append(r)
            print(
                f'  [{name} cold-pass2    #{k}] pass2_cold={r["pass2_cold_ms"]:7.1f}ms '
                f'rss={r["peak_rss_mib"]:4.1f}MiB disk={r["total_disk_read_mb"]:6.1f}MB',
                flush=True,
            )
        finally:
            if trial_db.exists():
                trial_db.unlink()
    results['cold_pass2_only'] = p2_runs
    results['expected_parity'] = {
        'tile1_rows': expected_t1[0], 'tile1_sha256': expected_t1[1],
        'tile2_rows': expected_t2[0], 'tile2_sha256': expected_t2[1],
    }
    return results


def pick_tx_tiles(tx_orig: Path):
    with closing(sqlite3.connect(tx_orig.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
        total, = db.execute('SELECT COUNT(*) FROM poi').fetchone()
        lon1, lat1 = db.execute('SELECT lon,lat FROM poi ORDER BY id LIMIT 1 OFFSET ?', (total // 2,)).fetchone()
        lon2, lat2 = db.execute('SELECT lon,lat FROM poi ORDER BY id LIMIT 1 OFFSET ?', (total - 1,)).fetchone()
    return tile_bounds(*lonlat_to_tile(14, lon1, lat1)), tile_bounds(*lonlat_to_tile(12, lon2, lat2))


def collect_environment(work_dir: Path, local_store_dir: Path) -> dict:
    env = {
        'timestamp_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'platform': platform.platform(),
        'machine': platform.machine(),
        'python': platform.python_version(),
        'sqlite': sqlite3.sqlite_version,
        'zlib': zlib.ZLIB_VERSION,
        'work_dir': str(work_dir),
        'local_store_dir': str(local_store_dir),
    }
    if sys.platform == 'win32':
        ps = (
            "$v = Get-Volume -DriveLetter D | Select-Object DriveLetter,FileSystemLabel,FileSystem,DriveType,Size,SizeRemaining; "
            "$d = Get-PhysicalDisk | Select-Object DeviceId,FriendlyName,MediaType,BusType,Size; "
            "$cpu = (Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name); "
            "$ram = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory; "
            "@{volume=$v;disks=$d;cpu=$cpu;ram_bytes=$ram} | ConvertTo-Json -Depth 4"
        )
        env['hardware'] = json.loads(subprocess.check_output(['powershell', '-NoProfile', '-Command', ps], text=True))
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)

    w = sub.add_parser('worker')
    w.add_argument('--repo', required=True)
    w.add_argument('--db', required=True)
    w.add_argument('--mode', required=True)
    w.add_argument('--store', required=True)
    w.add_argument('--tile1', required=True)
    w.add_argument('--tile2', required=True)
    w.add_argument('--descriptor', default=None)
    w.add_argument('--track-phases', action='store_true')

    r = sub.add_parser('run')
    r.add_argument('--repo', required=True, help='Path to Lastbook PR #715 checkout (90d0603)')
    r.add_argument('--work-dir', required=True, help='Scratch directory on the target slow/removable drive')
    r.add_argument('--out', default='./evidence', help='Directory for JSON results')
    r.add_argument('--ri-original', default=None, help='Path to original RI national.sqlite')
    r.add_argument('--ri-compact', default=None, help='Path to ZR01 RI national.sqlite')
    r.add_argument('--tx-original', default=None, help='Path to original TX national.sqlite')
    r.add_argument('--tx-compact', default=None, help='Path to ZR01 TX national.sqlite')
    r.add_argument('--trials', type=int, default=3)
    r.add_argument('--regions', nargs='+', default=['RI', 'TX'])

    args = parser.parse_args()
    if args.cmd == 'worker':
        run_worker(args)
        return

    repo = Path(args.repo).resolve()
    work_dir = Path(args.work_dir).resolve()
    out_dir = Path(args.out).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Keep the app-local NV01 store on local SSD (matching %LOCALAPPDATA%\Lastbook),
    # completely separate from the removable library drive.
    local_root = Path(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir()) / 'Lastbook-673-probe-store'
    local_root.mkdir(parents=True, exist_ok=True)

    env = collect_environment(work_dir, local_root)
    (out_dir / 'environment.json').write_text(json.dumps(env, indent=2) + '\n', encoding='utf-8')

    all_results = {'environment': env, 'regions': {}}
    if 'RI' in args.regions:
        if not (args.ri_original and args.ri_compact):
            parser.error('--ri-original and --ri-compact are required when benchmarking RI')
        t1 = tile_bounds(*lonlat_to_tile(14, -71.413, 41.824))
        t2 = tile_bounds(*lonlat_to_tile(12, -71.8, 41.4))
        all_results['regions']['RI'] = benchmark_region(
            'RI', Path(args.ri_original), Path(args.ri_compact), t1, t2, repo, work_dir, local_root, args.trials
        )
    if 'TX' in args.regions:
        if not (args.tx_original and args.tx_compact):
            parser.error('--tx-original and --tx-compact are required when benchmarking TX')
        tx_orig = Path(args.tx_original)
        t1, t2 = pick_tx_tiles(tx_orig)
        all_results['regions']['TX'] = benchmark_region(
            'TX', tx_orig, Path(args.tx_compact), t1, t2, repo, work_dir, local_root, args.trials
        )

    (out_dir / 'bench_results.json').write_text(json.dumps(all_results, indent=2) + '\n', encoding='utf-8')
    print('\nSaved results to', out_dir / 'bench_results.json', flush=True)


if __name__ == '__main__':
    main()
