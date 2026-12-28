# Rhode Island reader decision for #673

Can a person with a nearly full computer keep using every working map offline while gaining space from a smaller national geometry file? [The maintainers asked for a comparison before choosing a format](https://github.com/Immortal-Protocols/lastbook/issues/673#issuecomment-8157027740). [Reproduce the measurements](README.md) with the original SQLite file. Neither candidate is an offered map edition.

## Proposed reader boundary

One open handle owns one read-only database, its reader and any caches. Given the same padded bounds and zoom, it must return the same ordered `(id, layer, cls, name, minz, geom)` rows. The caller still merges complete feature content across maps and performs projection. The original points, metadata and low-zoom place queries stay available. Close releases the reader under the same lock as its database before a map can be replaced.

For a future draft, review the interface and failure tests separately from [#610](https://github.com/Immortal-Protocols/lastbook/pull/610). Recheck the then-current handle lifetime rules before touching that branch. Keep a single legacy path. Choose at most one new representation for this layer following review. A new state or improved encoder should not require another format if the same reader can decode it.

## What happens when something goes wrong

| Situation | Required behavior for a future app |
|---|---|
| An existing library has no compact descriptor | Keep the current SQLite path and all existing visibility rules. |
| A trial declares a supported representation | Check the descriptor against a trusted inventory, schema, file identity, length and integrity before use. The SQLite application ID is a cross-check. It cannot grant trust by itself. |
| Unsupported version, conflicting markers or unavailable decoder | Refuse that candidate alone. Explain which layer failed. Keep the prior selection and the rest of the library available offline. |
| Missing page, failed read or damaged data after opening | Discard partial answers and release the failed handle. Retry the last verified copy if available. Otherwise report the missing layer and continue with other maps. Never present an incomplete tile as complete. |
| A user returns to an older app | Preserve the old catalog and files. Any future offers must be opt-in and separate so an old app cannot select an unreadable replacement. Reclaim old data only after verification and explicit consent. |

The harness uses its own trusted local build receipt, full-file hashes before a run and a private read-only session. The C path also checks the directory and individual blocks. It demonstrates refusal, retry, and coexistence with a fresh process. It does not implement a production trust root, atomic installer, in-app error UI or live recovery after media failure. Never load a third-party library or take a build receipt from the folder of an untrusted download. The experimental C reader assumes verified bytes.

## Dependencies and review cost

| | Python standard library | Native C |
|---|---|---|
| Build inputs | Python with SQLite RTree and zlib | Same input database, Node 24 built-ins for encoding and a C11 compiler for the decoder |
| Reader | SQLite, Python byte operations and zlib | SQLite, Python ctypes and a small shared library. Node is absent during reads. |
| Mac and Linux | Lower effort. Confirm bundled SQLite modules and run the same tests on each OS. | Medium effort. Build each supported architecture, check symbols and loading, include macOS signing and repeat numerical tests with different compilers. |
| iPad | Medium effort. Swift must still read the page layout and decompress zlib streams. | Higher effort. Compile or port the C code, bridge memory and errors into Swift, verify arithmetic on ARM and test the device. |

These are engineering estimates. No Mac, Linux or iPad runs are claimed. Both readers target little-endian 64-bit machines. The native build uses precise floating-point behavior and signed wrapping. Test on hardware with limited resources before making either the default.

The code follows the [Lastbook MIT notice](LICENSE). The comparison uses local research source and standard toolchains, with no npm or pip dependencies and no redistributed map data, runtime or compiled library. Retain the project notice and review the exact compiler runtime, SQLite, zlib, Python and underlying map-data notices for any future distribution. A packaging decision stays with the maintainers.

## Review sequence

1. Compare both options with the original using the same boxes, positive and negative controls, exact row readback, mixed-map restart and identical tile projection. Separate open, verification, first reads, repeats and working set.
2. Agree on the failure behavior, host platforms and dependency budget. If neither candidate qualifies, keep current maps unchanged.
3. Only after agreement, propose a small reader-only draft with the chosen code, generated fixture and tests. Leave Setup, offers, publishing, terrain, addresses and cross-state sharing out of this change.
