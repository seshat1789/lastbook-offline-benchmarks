# Descriptor-Trust & Slow-Drive Verification Contract for #715 (#673)

Source-only research note companion to PR [#715](https://github.com/Immortal-Protocols/lastbook/pull/715) (`90d0603`).
This note stays strictly separate from `#610`, catalog publication, library migration, and format activation.
In `#715`, `server.NATIONAL_DESCRIPTOR` remains `None` (compact reading disabled by default), and no binary
or map data ships here.

## 1. Two-Domain Trust Model (How Metadata Binds to an Installed File)

Lastbook already separates **app-owned local storage** (`app/main.py:app_folders()[1]`, e.g.,
`%LOCALAPPDATA%\Lastbook` on Windows with per-user SID ACLs via `engine/setup/install.py:private_folder()`,
`~/Library/Application Support/Lastbook` on macOS, `~/.local/share/Lastbook` on Linux) from the
**library directory** (`<LastbookData>`, which frequently lives on removable exFAT/FAT32 USB drives or SD cards).

A production compact-reader trust contract must keep those two domains strictly separate:

1. **Root of trust (app-authenticated descriptor — never read from the map folder):**
   - `Descriptor(version=1, size, sha256, pages)` comes exclusively from trusted application code —
     specifically a future entry in the app-signed bundled `setup/manifest-v1.json` (or a TLS-authenticated
     fetch from `downloads.lastbook.org` merged under `engine/setup/manifest.py:merge()`, where bundled pins
     cannot be overridden).
   - Files living beside `national.sqlite` on the removable drive (`map-set.json`, neighboring receipts,
     `PRAGMA application_id`, SQLite `meta` rows, or any forged `.nv1` sidecar placed in `derived/geo/`)
     are **untrusted input** and are never consulted for trust decisions.

2. **App-owned local verification store (`<app_local_data>/verified-national/<descriptor_sha256>.nv1`):**
   - Written atomically (`*.tmp` + `fsync` + `os.replace`) **only after** `#715`'s full two-pass
     authentication succeeds (either once during Setup install while the newly unpacked file is still hot,
     or on the first cold open after an install/move).
   - Rejects any configuration where `store_dir` equals or overlaps the untrusted map directory.
   - Binary format `NV01`:
     - Fixed prefix: `b'NV01'` + `uint32 header_len` + `uint32 page_hashes_len` (`== 32 * descriptor.pages`,
       capped at `4 MiB` for `MAX_PAGES = 131,072`).
     - UTF-8 canonical JSON header containing:
       - `descriptor`: exact `(version, size, sha256, pages)`
       - `identity`: `(canonical_path, st_dev, st_ino, st_size, st_mtime_ns, st_ctime_ns)` captured before
         and rechecked after full verification
       - `support_sha256`: SHA-256 over canonical length-prefixed dumps of `sqlite_master`, `styles`,
         R-tree shadow tables (`boxes_node`, `boxes_rowid`, `boxes_parent`), `poi`, `meta`, and `rankplace`
       - `styles`: verified style lookup table (`<= 4,096` entries)
     - `page_hashes`: raw concatenated per-page SHA-256 digests (`32 * pages` bytes — `2.35 MiB` for Texas,
       `1.05 MiB` for Rhode Island).
     - Trailer: 32-byte `SHA-256(prefix || header || page_hashes)` so truncated or corrupted local binding
       records are detected before any JSON parsing or trust use.

## 2. Three Verification Policies (Explicit Security / Latency Trade-Off)

All three policies wrap `#715`'s exact unmodified `engine/compact_national.py` reader (`isinstance(..., compact_national.Reader)`),
enforce every `#715` memory/zlib/page bound, and **verify every selected `page` blob's SHA-256 before
inflation on every tile request**:

| Policy | Cold Process Startup Work | What Is Verified Cryptographically Before First Tile | Residual Caveats |
| --- | --- | --- | --- |
| **`strict-full`** (`#715` as written) | Pass 1 whole-file SHA-256 + Pass 2 schema, styles, `boxes` R-tree check, and all `page` SHA-256s. Zero persistent cache. | Entire file byte-for-byte before SQLite parses it; every `page` blob re-checked per tile. | Blocks cold first open on slow USB HDD (~8–9 s TX on 32 GiB host; much higher if Pass 2 also misses OS cache on low-RAM hardware). Still cannot stop TOCTOU writes *after* startup on unprotected exFAT media. |
| **`bound-fast`** (app-local `NV01` + `stat` binding + per-page SHA-256) | Load & verify `NV01` from local SSD (~2–3 MB), check exact `stat` identity + SQLite header/schema, skip 2-pass whole-file scan. | `NV01` trailer + `Descriptor` match; exact SQLite header/schema; **every visited `page` blob** via per-page SHA-256 before zlib inflation. | **Explicit residual gap:** a writer with access to the removable drive who performs a *same-length, timestamp-forging overwrite* solely inside `boxes`, `poi`, or `rankplace` (leaving `page` blobs untouched and forging `st_mtime_ns`) is not caught on open until re-verification triggers. |
| **`bound-support`** (app-local `NV01` + live `support_sha256` + per-page SHA-256) | Same as `bound-fast`, **plus** live SHA-256 of `sqlite_master`, `styles`, `boxes_node`/`boxes_rowid`/`boxes_parent`, `poi`, `meta`, and `rankplace` on cold open (~5–15 MB vs. 676 MB of `page` blobs in TX). | Everything in `bound-fast` **plus** full cryptographic authentication of the entire spatial R-tree (`boxes_*`) and all support tables (`styles`, `poi`, `meta`, `rankplace`) on every cold open. | Secondary B-tree indexes (`poi_lonlat`, `poi_cls`, `rankplace_name`) are verified only by full whole-file SHA-256 (`strict-full` / install-time pass), not table scans. Still subject to post-open TOCTOU on writable exFAT media. |

## 3. Failure, Re-Verification & Refusal State Machine

Every transition is covered by automated offline fault-injection tests in `test_binding.py` (`python -B -S`):

| Observed Event | Detection Point | Action Taken | Next Open Behavior |
| --- | --- | --- | --- |
| `NATIONAL_DESCRIPTOR is None` on a `ZR01` file | `#715` `open_national()` | Fails closed (`NationalError` / HTTP 503 `no-store`); legacy original `national.sqlite` unaffected | Stays disabled until trusted caller supplies a `Descriptor` |
| Missing, truncated, or bit-flipped `NV01` in app-local store | `_load_binding()` trailer/framing check | Discards bad `NV01`, runs full `#715` 2-pass re-verification | If `national.sqlite` matches `Descriptor`, atomically writes repaired `NV01`; else refuses (`NationalError`) |
| Benign `mtime` touch or drive-letter / mount change (`D:` → `E:`) | `_load_binding()` `canonical_path` / `st_dev` / `stat` mismatch | Invalidates stale `NV01`, triggers full `#715` 2-pass re-verification | If bytes still match `Descriptor`, re-binds to new path/stat cleanly; else refuses |
| Upgraded/different trusted `Descriptor` | Different `<sha256>.nv1` key + header check | Ignores old binding, verifies against new `Descriptor` | Refuses if installed file does not match new `Descriptor`; no partial binding left |
| Truncated or wrong-size `national.sqlite` | Early `st_size != descriptor.size` check | Invalidates `NV01`, refuses immediately before SQLite open | Refuses (`NationalError` / HTTP 503 `no-store`); legacy libraries unaffected |
| Same-length header / schema tamper with forged `mtime` | `_schema()` check on open | Closes handle, invalidates `NV01`, falls back to full re-verify → hard refusal | Refuses (`NationalError`) |
| Same-length `page` bit-flip or swapped `page` blobs **with forged `mtime`** | Per-page SHA-256 inside `#715` `Reader._rows()` before zlib inflate | Closes handle, **unlinks `NV01` immediately**, returns `NationalError` → HTTP 503 `no-store` (tile cache untouched, no partial tile) | Forced into full `#715` re-verification → refuses before any tile query |
| Same-length `boxes` R-tree tamper **with forged `mtime`** | Caught on open by `bound-support` (`support_sha256`) and `strict-full` (whole-file SHA-256); explicitly escapes `bound-fast` open | `bound-support` & `strict-full` invalidate `NV01` and refuse; `test_binding.py` explicitly tests this exact boundary | Refuses on `bound-support` / `strict-full` |

## 4. Removable-Media & Filesystem Notes (exFAT / FAT32 / Cross-Platform)

- **Drive remounts:** On Windows, macOS, and Linux, unplugging and replugging a removable drive can change
  the drive letter (`D:` → `E:`) or `st_dev`, and FAT32 has 2-second timestamp granularity. Because
  `NV01` binds to `(canonical_path, st_dev, st_ino, st_size, st_mtime_ns, st_ctime_ns)`, any remount that
  changes mount path or device ID fails safe by triggering one full re-verification pass and re-binding
  atomically.
- **Install-time verification hook (future integration, not implemented here):** In `engine/setup/install.py`,
  Setup already validates the downloaded pack zip SHA-256 against `manifest-v1.json`. Extending the unpack
  stage to verify `national.sqlite` while it is still warm in RAM and write `<app_local_data>/verified-national/<sha256>.nv1`
  before the atomic library swap avoids *ever* paying the 2-pass penalty on the first map view after install.
- **Multi-GiB files:** `#715`'s current `MAX_FILE = 1 GiB` and `MAX_PAGES = 131,072` (4 MiB page-hash cap)
  fit Rhode Island (`423.8 MB`, `34,456` pages) and Texas (`743.8 MB`, `76,973` pages). Multi-GiB regions
  remain out of scope until file, page-count, and digest-memory caps are sized together.
