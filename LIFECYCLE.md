# Authenticated national descriptors and lifecycle (#673)

**Design and offline reference only.** Keep `server.NATIONAL_DESCRIPTOR = None`
and `enabled=False`. No release entry, reader activation, migration, catalog or
format change. [DESIGN.md](DESIGN.md) records the earlier `dda4fa9` probe. The
only compact verification policy here is **strict-full**.

[descriptor_lifecycle.py](descriptor_lifecycle.py) imports the unmodified #715
reader (`90d0603`). Its Setup `manifest.py` and `install.py` match the inspected
`main` (`2ec41fb`) byte for byte. The companion adds a gate around those APIs.
It makes no network requests and signs nothing.

## What authenticates a database?

The release producer must first check the spatial index against source features
and verify the support data. Checkpoint and close SQLite. Ship one self-contained
`derived/geo/national.sqlite` without WAL, SHM or journal. A digest identifies the
released bytes. It cannot establish that the producer built a correct map.

At publication, `mint` hashes the finalized ZIP and unpacks that same snapshot
through Setup. It measures the file, runs `SELECT count(*) FROM page` on trusted
build output and requires both reader passes to succeed. Add the descriptor to
the published row before `packaging/release_manifest.py` validates and writes
`manifest-v1.json` for bundling. Preserve existing metadata. Mint before optional
pack splitting. Setup must check each part and the assembled ZIP.

The single additive field `national_descriptor` is optional on `packs[]` and
`maps[]`. Absence preserves legacy entries. A present value is an object with
exactly these five required keys.

| Key | Required value |
| --- | --- |
| `format` | Exact string `"ZR01"` |
| `version` | Integer `1`, the descriptor schema version, independent of pack revision |
| `size` | Exact unpacked byte count, positive, divisible by 4096, at most `MAX_FILE` (1 GiB) |
| `sha256` | Exactly 64 lowercase hex characters, SHA-256 over **every byte** of that file |
| `pages` | Exact geometry row count, integer 1 through `MAX_PAGES` (131072), distinct from SQLite page count |

Reject nulls, bools masquerading as integers, floats, coercions, missing or extra
descriptor keys, duplicate JSON keys, duplicate IDs within a collection, conflicting
descriptors for one digest and inconsistent bindings to the same ZIP. Strip only
`format` when constructing #715's `Descriptor`. Keep the two hashes separate.
`files[0].sha256` authenticates the ZIP, including other files and packaging.

### Loading and merging

- **Bundle.** The app signature authenticates the bundled manifest. Today's
  `validate` drops the new field. Extend it before `load_bundled` returns.
  The companion wraps Setup's validator on raw input, enforces full `NAME`
  and `SHA` matches and retains the field. Keep model host checks, address
  indexes and bundled-only parts. Compact downloads require one nonempty ZIP.
  Bundled descriptors without files grant recognition only.
- **Transport.** Fetch only `https://downloads.lastbook.org/manifest-v1.json`.
  Require Setup TLS verification and same-origin redirects. Library URLs require
  this HTTPS host (`LIBRARY_HOSTS`), port 443 and no credentials. The caller
  must attest transport. A `source` string alone proves nothing. HTTPS trusts
  the publisher at fetch time. `published` cannot prevent replay. A future
  signature should bind issuer, scope, monotonic generation, pins and revocations.
- **Merge.** Extend audit E1 per `(collection, id)`. Files **or** a descriptor
  pin the row. A valid fetch can change only effective `available`. Ignore
  stripping and replacement attempts. Retain omitted rows. Only a new ID or an
  empty placeholder may acquire a fetched descriptor and ZIP. Pin accepted
  additions on later refreshes. Validate the entire fetch and resulting union.
  Any invalid entry or conflict discards all changes, including availability.
- **Offline.** Open from the bundle and protected app history without a fetch.
  `Registry` accepts authenticated snapshots and revocations at startup.
  History grants recognition only. Never treat a malformed bundle as an empty
  base for a fetch. Keep last good policy or disable compact access and offer
  repair. Legacy dispatch works without a manifest.

## From release to retirement

| State or event | Required transition |
| --- | --- |
| Offered | Resolve the exact ID in current policy. Require availability and check the digest against the deny-list. |
| Downloaded | Verify ZIP length and SHA-256 before extraction. Use the same verified snapshot throughout unpack. |
| Staged | Run Setup's library or map checks, then strict-full against the selected descriptor. Close handles before publication. Failure leaves the previous selection and files intact. |
| Published | Rename the complete staged directory into a fresh generation on the same volume. Atomically replace one app-private selector containing the generation and expected digest. Keep the previous directory. |
| Open | Resolve the selector against the trusted registry and reauthenticate the actual file. A successful install never exempts a later open. |
| Upgrade v1 to v2 | Use a new fetched ID or an authenticated new bundle for the same ID. Retain v1 for installed copies. Switch only after v2 passes. A different known revision at the selected path still fails. |
| Rollback | Explicitly select a retained generation. Recheck revocation and both passes before switching. Never auto-select another revision on a read failure. |
| Withdrawal | `available: false` stops new installs. Omission from a fetch retains E1 pins. Removal from a replacement bundle retires the offer. Previously authenticated copies still open where history is retained. |
| Revocation | A separate authenticated, cumulative list of database digests wins over all aliases, availability, history and rollback. Block installs and opens, including previously installed drives. Leave the bytes alone. |

`Installation` publishes the national layer. A map-only ZIP cannot replace a
content library. The private selector's `os.replace` commits the change.
Ignore unselected generations left by failure. Reverify on restart and require
repair for a missing or corrupt selector. No cross-volume power-loss guarantee.

Setup's `switch` moves the old library aside before renaming the new one.
`swap_map` moves individual files. Neither exchanges directories atomically.
Compose a full staging tree, preserve user content and verify after `copy_map`
or `replace_map_in`. Keep ordinary checks when using `unpack(verify=...)`,
which replaces the defaults. Reverify on delayed `apply_pending` before any
live change. Require a single publication point or exclusive startup with a
recovery journal. Test interruption at every rename before activation.

The model serializes reads and policy changes in one process. Production must
drain requests, retire thread-local handles and invalidate caches on switch
or revocation. Persist authenticated policy and revocations outside the library
with rollback protection. Fail closed on loss of required state. Offline apps
cannot enforce unseen revocations. Distribution and persistence remain open.

## Discovery and safe failure

1. Read the raw SQLite header before any cache lookup or SQLite open. With no
   managed compact expectation, application ID zero follows #715's original
   `open_national(path, None)` and legacy SQL, even with no registry. Its
   `sqlite_master` check rejects compact tables or views behind a cleared ID.
   Do not apply compact size limits to originals. A managed compact selection
   never takes the legacy branch. Reject short headers and unknown markers.
2. Marked ZR01 with the reader disabled fails before SQLite. When explicitly
   enabled, use the app's expected digest. For a portable copy moved from
   `D:\LastbookData` to `E:\LastbookData`, hash the bounded candidate as a
   lookup key, then use only an exact, non-revoked registry descriptor. This
   discovery scan is additional to both authentication passes. Ignore drive
   letters, `map-set.json`, neighboring receipts, file times and `meta` as
   authority. No sidecar can enroll a digest. A portable copy proves membership
   in known releases. It cannot prove which revision the user intended to carry.
3. An older app missing the revision must stop. Show "Unknown compact map or
   damaged copy. Update Lastbook or use an app that includes this map revision,
   then retry offline." For a revoked revision require a replacement. Never
   downgrade to a partial tile, rewrite the drive or delete the user's files.
4. On refusal or read failure close the handle and raise `NationalError`.
   #715's HTTP handler returns **503** with `Cache-Control: no-store`. Never
   publish a partial result. Gate all tile, support and metadata paths before
   cache access. Existing #715 can bypass the reader on a disabled cache hit
   and `map_contents` handles database errors locally. Those paths need explicit
   integration. Do not trust writable drive-side tile caches even with a digest
   in the filename. Bypass them or use a protected, revision-scoped cache.

## Exactly what strict-full proves

For each compact install, open and rollback, clear #715's process verification
cache under a companion lock and call its unchanged `open_national`. All compact
opens must use that gate. Stat identity, even within a process, cannot authorize
reuse on writable exFAT/FAT32.

1. Before SQLite parses the candidate, match length and SHA-256 over the entire
   file. This covers header, schema, styles, `boxes_node`, `boxes_rowid`,
   `boxes_parent`, `poi`, `meta`, `rankplace`, all `page` blobs, freelist,
   overflow, unused bytes and **every B-tree**, including `poi_lonlat`,
   `poi_cls` and `rankplace_name`.
2. Verify layout, schema, styles, box bounds/counts, `rtreecheck`, ordered page
   IDs, lengths and row count. Build per-ID SHA-256 values for the blobs. On
   every tile read check each selected blob before bounded inflation and decode.
   Publish only complete results.

A same-length edit with restored `mtime` can hide geometry through the R-tree
or change search/ranking through support rows or secondary indexes without
changing a selected blob. `bound-fast` misses that attack. Logical support-table
hashes also leave physical index bytes uncovered.

**Residual race.** The contract detects static changes before open. A concurrent
writer can change or substitute bytes between hashing, SQLite opens, structural
checks and later reads. `immutable=1` tells SQLite to assume immutability.
It provides no OS lock.
Identity checks and selected blob checks cannot prove completeness after open.
Writable media alone cannot meet #715's immutability assumption. Keep activation
blocked. A future protected copy would have to bind verification to the exact
snapshot used for every read and prevent writes or substitution for its lifetime.
A verified-block design would need an authenticated root binding revision, length,
block order and contents, verification before SQLite sees **any** block, and
proof against omission, replay, mixing, stale caches and concurrent replacement.

## Decisions for maintainers

1. May HTTPS introduce new compact pins, or must a signed, versioned envelope and durable revocation policy ship first?
2. Which authenticated revisions should apps retain for portable drives and offline rollback, and for how long?
3. How should Setup publish and protect the exact verified snapshot for the lifetime of a reader?

Run both offline suites as shown in [README.md](README.md). The fixtures are
synthetic. Tests exercise Windows handle release, forged timestamps, raw index
cells and HTTP refusal without a socket. They do not simulate device power loss
or establish continuous integrity on writable media.
