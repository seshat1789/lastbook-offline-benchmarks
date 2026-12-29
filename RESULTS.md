# Measured Results — #715 Cold vs. Warmed Slow Removable Storage (#673)

Recorded on **29 December 2026** against unmodified PR [#715](https://github.com/Immortal-Protocols/lastbook/pull/715)
(`90d0603`, `engine/compact_national.py`, default-disabled `server.NATIONAL_DESCRIPTOR = None`) using Python
standard library only (`python -B -S`, `PYTHONIOENCODING=ascii:strict`).

## Environment & Cold-Run Proof

- **Host:** Windows 11 (x64), Intel Core Ultra 7 258V, 32 GiB RAM, Python 3.13.13, SQLite 3.50.4, zlib 1.3.1.
- **Slow removable storage (`D:`):** `WD Elements 2667` 5.59 TB external USB spinning HDD (`MediaType=HDD`,
  `BusType=USB`, `exFAT`, ~115 MB/s sequential read).
- **App-owned local verification store (`C:`):** `%LOCALAPPDATA%\Lastbook-673-probe-store` on internal NVMe SSD
  (`NTFS`), storing only the `NV01` binding records (`1.05 MiB` RI, `2.35 MiB` TX), strictly separate from `D:`.
- **How cold vs. warmed runs are separated and proven:**
  - Before every **COLD** trial, a fresh sector-aligned copy of the database is written onto `D:` with Win32
    `CreateFileW(..., FILE_FLAG_NO_BUFFERING | FILE_FLAG_WRITE_THROUGH)` so **zero bytes enter Windows's OS file cache**.
    For bound modes, `NV01` is bound to that fresh copy's `stat()` metadata only (zero file bytes read).
  - Each trial runs in a fresh isolated `python -B -S` subprocess. Immediately afterward, a second fresh
    `python -B -S` subprocess opens the exact same file for the **WARM** (warmed OS file cache) trial.
  - Windows `Win32_PerfRawData_PerfDisk_PhysicalDisk` `DiskReadBytesPersec` counters for `D:` are sampled
    strictly **outside** every timed worker process. Every cold run shows real physical USB HDD traffic
    (`1.5–743.9 MB`); every warmed run shows **`0.0 MB`** physical disk reads.
  - Timings report **3-trial medians** (min–max open range in parentheses) for isolated server-side open and
    row retrieval (`rows(bounds)` / SQLite `BOX`), excluding process startup, HTTP, and map rendering.

## Rhode Island (`1,444.46 MB` Original vs. `423.83 MB` ZR01, −70.66%, `34,456` pages)

Parity verified on every run: Tile 1 (Providence z14) = `857` ordered rows (`bb035baa4333`), Tile 2 (z12) = `492` ordered rows (`82472e1c1bc0`).

| Mode | State | First open ms (range) | First tile ms | Open + tile 1 ms | Repeat open ms | Tile 2 ms | Peak RSS MiB | PhysicalDisk `D:` read MB | Breakdown / notes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `legacy` (original) | **COLD** | 14.3 (8.2–23.0) | **5,299.9** | **5,314.3** | 1.14 | 1,528.2 | 27.4 | 4.5 | Scattered HDD seeks across 1.44 GB B-tree |
| `legacy` (original) | WARM | 4.7 (4.6–7.9) | 5.3 | 9.9 | 0.95 | 2.7 | 27.2 | 0.0 | All pages in OS RAM cache |
| `strict-full` (`#715`) | **COLD** | 4,215.5 (4,074–4,329) | 9.0 | **4,224.4** | 0.45 | 8.3 | 31.4 | **423.9** | Pass 1 `3,644 ms` + Pass 2 `478 ms` (Pass 1 warmed OS cache for Pass 2) |
| `strict-full` (`#715`) | WARM | 855.9 (785–961) | 12.0 | 869.7 | 0.45 | 10.3 | 31.1 | 0.0 | Pass 1 `307 ms` + Pass 2 `549 ms` |
| **`bound-fast` (`NV01`)** | **COLD** | **28.1** (26.5–29.8) | **164.2** | **190.7** | 3.55 | 66.1 | **28.8** | **2.1** | `NV01` load `10.6 ms`; per-page SHA-256 on every tile |
| **`bound-fast` (`NV01`)** | WARM | 10.2 (9.3–12.0) | 12.8 | 24.0 | 3.10 | 11.2 | 28.8 | 0.0 | `NV01` load `1.8 ms` |
| `bound-support` (`NV01`+support) | **COLD** | 3,930.5 (3,926–3,946) | 161.2 | 4,092.3 | 52.85 | 81.6 | 30.1 | 6.1 | Live `support_sha256` `3,903 ms` (scattered HDD seeks across 7 tables) |
| `bound-support` (`NV01`+support) | WARM | 80.9 (68.3–83.4) | 13.9 | 94.9 | 74.93 | 11.3 | 29.8 | 0.0 | Live `support_sha256` `71.6 ms` |

- **RAM-constrained Pass 2 diagnostic (`cold-pass2-only`, 2 cold trials without Pass 1 warming RAM):** `11,890.7 ms` and `11,714.1 ms` (**11.80 s**), `426.3–426.5 MB` physical disk read.

## Texas (`2,728.19 MB` Original vs. `743.82 MB` ZR01, −72.74%, `76,973` pages, `9.85M` features)

Parity verified on every run: Tile 1 (mid-POI z14) = `280` ordered rows (`8376e310b3f2`), Tile 2 (last-POI z12) = `9` ordered rows (`5fead2db0eed`).

| Mode | State | First open ms (range) | First tile ms | Open + tile 1 ms | Repeat open ms | Tile 2 ms | Peak RSS MiB | PhysicalDisk `D:` read MB | Breakdown / notes |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `legacy` (original) | **COLD** | 22.2 (20.9–45.6) | **3,249.6** | **3,270.4** | 1.02 | 319.5 | 26.3 | 1.9 | Scattered HDD seeks across 2.73 GB B-tree |
| `legacy` (original) | WARM | 5.2 (4.8–5.3) | 3.0 | 8.3 | 0.98 | 0.7 | 26.5 | 0.0 | All pages in OS RAM cache |
| `strict-full` (`#715`) | **COLD** | 7,320.7 (7,289–7,411) | 5.3 | **7,325.7** | 0.45 | 2.3 | 32.9 | **743.9** | Pass 1 `6,442 ms` + Pass 2 `878 ms` (Pass 1 warmed OS cache for Pass 2) |
| `strict-full` (`#715`) | WARM | 1,410.4 (1,238–1,476) | 6.5 | 1,419.7 | 0.44 | 2.7 | 33.1 | 0.0 | Pass 1 `500 ms` + Pass 2 `910 ms` |
| **`bound-fast` (`NV01`)** | **COLD** | **34.8** (27.4–37.7) | **371.0** | **398.4** | 4.10 | 187.2 | **32.2** | **1.5** | `NV01` load `11.0 ms`; per-page SHA-256 on every tile |
| **`bound-fast` (`NV01`)** | WARM | 7.7 (7.6–11.3) | 6.5 | 14.1 | 3.99 | 2.5 | 32.2 | 0.0 | `NV01` load `2.3 ms` |
| `bound-support` (`NV01`+support) | **COLD** | 7,802.4 (7,789–7,875) | 144.9 | 7,946.4 | 214.28 | 89.0 | 32.4 | 15.0 | Live `support_sha256` `7,768 ms` (scattered HDD seeks exceed sequential SHA-256!) |
| `bound-support` (`NV01`+support) | WARM | 234.8 (204.9–252.7) | 6.2 | 241.0 | 216.94 | 2.6 | 32.7 | 0.0 | Live `support_sha256` `225.9 ms` |

- **RAM-constrained Pass 2 diagnostic (`cold-pass2-only`, 2 cold trials without Pass 1 warming RAM):** `23,009.9 ms` and `22,945.7 ms` (**22.98 s**), `743.5–743.6 MB` physical disk read. *(Its `57.1 MiB` peak RSS reflects `list(db.execute('SELECT * FROM boxes'))` in the diagnostic script; `#715`'s streaming Pass 2 stays at `32.9 MiB`.)*

## Key Takeaways

1. **Cold `strict-full` on a 32 GiB host vs. a low-RAM host:** On this 32 GiB desktop, `#715`'s sequential Pass 1 (`3.64 s` RI / `6.44 s` TX at ~115 MB/s) pulls the entire database into Windows's OS cache, so Pass 2 completes from RAM (`0.48 s` / `0.88 s`), totaling **`4.22 s` (RI) / `7.33 s` (TX)**. On a RAM-constrained machine (e.g., 4–8 GiB) where Pass 1's 744 MB evicts before Pass 2 finishes, cold SQLite Pass 2 alone takes **`11.80 s` (RI) / `22.98 s` (TX)** — up to **~29 s** combined for Texas.
2. **Install-verified `bound-fast` (`NV01` on local SSD + per-page SHA-256) beats even cold legacy SQLite:**
   - **RI cold `open + tile1`:** **`190.7 ms`** vs. `5,314 ms` legacy (**28× faster**) and `4,224 ms` `strict-full` (**22× faster**), reading `2.1 MB` instead of `423.9 MB`.
   - **TX cold `open + tile1`:** **`398.4 ms`** vs. `3,270 ms` legacy (**8.2× faster**) and `7,326 ms` `strict-full` (**18.4× faster**), reading `1.5 MB` instead of `743.9 MB`.
   - Compact spatial paging turns hundreds of scattered random HDD seeks across a 1.44–2.73 GB B-tree into a handful of seeks across a 4.5 MB R-tree + a few compressed pages.
3. **Why `bound-support` is not a cold-HDD win (honest negative result):** Even though Texas's non-blob tables (`boxes_node`, `boxes_rowid`, `boxes_parent`, `poi`, `rankplace`, `styles`, `meta`) total only `15.0 MB` of disk reads, scanning 7 non-contiguous B-trees cold on a spinning HDD takes **`7.77 s`** in platter seeks — *slower* than sequentially hashing the entire 744 MB file (`6.44 s`). On warmed cache or SSDs, `bound-support` drops to `235 ms` (6× faster than warmed `strict-full`).
4. **Memory overhead is minimal:** Across both RI and TX, peak working set stays **`28.8–32.9 MiB`** (within `1.4–6.6 MiB` of legacy SQLite's `26.3–27.4 MiB`), matching `#715`'s bounded 2 MiB SQLite cache + <= 4 MiB page-hash design.
5. **Recommended production verification contract:** Perform full `#715` two-pass verification **once at install time** (or whenever `stat`/path/`Descriptor` changes or a per-page SHA-256 check fails) and store the integrity-checked `NV01` binding in ACL-protected app-local storage (`app_folders()[1]`). Steady-state opens then use **`bound-fast`** with mandatory per-page SHA-256 verification on every tile read, automatic binding invalidation + full re-verification on any mismatch, and HTTP 503 `no-store` refusal on tampering.

## Offline Fault-Injection Suite (`test_binding.py`)

```powershell
$env:LASTBOOK_REPO = 'C:\path\to\lastbook-pr-715'
$env:PYTHONIOENCODING = 'ascii:strict'
python -B -S test_binding.py -v
```

- **12/12 passed** (`7.57 s`, `python -B -S`, site-packages disabled, zero external dependencies).
- Covers: default-disabled `#715` invariant, untrusted map-folder isolation, install-bind -> fast-open parity, benign `mtime` touch & drive/path move -> automatic full re-verify & re-bind, corrupt/truncated `NV01` -> automatic re-verify & repair, `Descriptor` upgrade, truncated file refusal, same-length forged-`mtime` `page` bit-flip & swapped pages -> per-page SHA-256 refusal through unmodified `server.map_tile()` + immediate `NV01` invalidation + clean tile cache + next-open full refusal, forged-`mtime` header tamper, explicit `bound-fast` vs. `bound-support`/`strict-full` boundary on forged-`mtime` `boxes` R-tree tampering, and legacy original coexistence.
