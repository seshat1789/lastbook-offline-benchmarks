# #715 Descriptor Lifecycle and Cold Removable-Storage Probe (#673)

Source-only, Python standard-library-only (`python -B -S`) research kit accompanying
[Immortal-Protocols/lastbook#673](https://github.com/Immortal-Protocols/lastbook/issues/673) and
PR [#715](https://github.com/Immortal-Protocols/lastbook/pull/715) (`90d0603`).

No binaries, no map data, no `#610` changes, and no modifications to `#715` or `main`.

## Files

- [LIFECYCLE.md](LIFECYCLE.md) - Proposed production descriptor, offline discovery, publication,
  rollback and revocation. The reader stays disabled. `descriptor_lifecycle.py` and
  `test_descriptor_lifecycle.py` exercise full-file verification against unmodified #715.
- [DESIGN.md](DESIGN.md) - Earlier `dda4fa9` probe. Two-domain descriptor-trust contract (`NV01` app-local verification store), failure/re-verification
  state machine, and explicit security/latency trade-offs (`strict-full`, `bound-fast`, `bound-support`).
- `RESULTS.md` — Measured cold vs. warmed OS-cache results on a physical USB external HDD (`WD Elements 2667`,
  `exFAT`) across Rhode Island and Texas, with PhysicalDisk read-byte counter proof.
- `binding.py` — Pure-stdlib prototype implementing `NV01` app-local binding and fail-closed invalidation
  wrapping `#715`'s unmodified `engine/compact_national.py`.
- `test_binding.py` — 12 fast offline fault-injection tests using `#715`'s generated synthetic fixture and
  unmodified `server.py`.
- `bench_cold.py` — Isolated fresh-process cold vs. warmed OS-cache benchmark harness (`FILE_FLAG_NO_BUFFERING |
  FILE_FLAG_WRITE_THROUGH` on Windows + PhysicalDisk counter verification).
- `evidence/` — Machine environment metadata and raw per-trial JSON measurements from the recorded run.

## Quick offline verification (zero map data, stdlib only)

Point `LASTBOOK_REPO` at a checkout of PR [#715](https://github.com/Immortal-Protocols/lastbook/pull/715) (`90d0603`):

```powershell
$env:LASTBOOK_REPO = 'C:\path\to\lastbook-pr-715'
$env:PYTHONIOENCODING = 'ascii:strict'
$env:PYTHONDONTWRITEBYTECODE = '1'
python -B -S test_descriptor_lifecycle.py -v
python -B -S test_binding.py -v
```

## Reproducing the cold vs. warmed slow-drive benchmark (Windows)

Requires local original and `ZR01` `national.sqlite` files and a removable/external target directory
(with `--work-dir` on the slow removable drive while the app-local `NV01` store stays on local `%LOCALAPPDATA%`):

```powershell
python -B -S -u bench_cold.py run --repo C:\path\to\lastbook-pr-715 --work-dir D:\scratch --out .\evidence --ri-original path\to\ri_orig.sqlite --ri-compact path\to\ri_zr01.sqlite --tx-original path\to\tx_orig.sqlite --tx-compact path\to\tx_zr01.sqlite --trials 3 --regions RI TX
```

On macOS or Linux, use a removable USB drive and unmount/remount (or `sudo purge` / `echo 3 > /proc/sys/vm/drop_caches`)
between cold runs to guarantee OS page cache eviction.
