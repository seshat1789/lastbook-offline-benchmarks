# Rhode Island • three ways to read the same map

[Measured results](RESULTS.md) · [Reader design and platform costs](DESIGN.md) · [Maintainer request](https://github.com/Immortal-Protocols/lastbook/issues/673#issuecomment-8157027740)

This small source comparison starts from a real, original `national.sqlite` or makes synthetic rows on demand. It never needs a compact download, training file, private catalog, installed Lastbook app or network connection. No map data or binaries are included. Keep all output in new scratch directories outside any Lastbook library. Do not copy test databases into an app.

## Quick check

Run in this directory with 64-bit little-endian Python 3.11 or newer, SQLite with RTree and zlib. The first command needs no compiler, Node, pip or external modules.

```text
python -B replay.py quick --stdlib-only --out trial-python
```

For all three readers add Node 24 (built-in SQLite only) and a C11 compiler such as Zig, GCC or Clang on PATH. With Zig on Windows, use the following command. An absolute compiler path also works.

```text
python -B replay.py quick --cc zig --out trial-all
```

Each invocation requires a new output directory. Zig's first build may spend a few minutes creating a local cache. The test generates 4,098 synthetic features in two zoom bands and a separate control map, checks exact readback, tries damaged and unknown inputs, opens both maps again in a separate offline process and compares ordered query results. A successful run prints PASS. Synthetic data exercises branches. Use the full replay to estimate space and performance.

## Full Rhode Island replay

Supply the original file from the published Rhode Island map, usually under `derived/geo/national.sqlite` within the RI map. Supply Delaware's unchanged file for the real two-state control. Without `--delaware`, the harness uses a synthetic neighbor and says so. Use static trusted inputs with no live database writers. The original databases are opened read-only. Source file lengths and SHA-256 values for our run appear in [the receipt](evidence/full/run.json).

```text
python -B replay.py full --source "RI/national.sqlite" --delaware "DE/national.sqlite" --cc zig --out trial-ri
```

For Python alone replace `--cc zig` with `--stdlib-only`. Neither encoder needs the Delaware file to build Rhode Island. The native encoder trains on pages selected from the supplied Rhode Island database, with no inherited model, prebuilt common layer or earlier compact geometry. It creates temporary streams, imports them into a local SQLite test database and removes its temporary directory. The standard library encoder reads the source tables independently. Run the synthetic test before relying on the full comparison because destructive fixture tests run only on tiny generated copies.

Allow several GB of temporary space and several minutes for full readback. The encoder can use much more memory than the reader. Timings are for the reader, excluding build time. An interrupted run leaves a private scratch directory that the launcher will refuse to overwrite. Start a new run in a new directory. No activation, deletion of a working map or network fallback is involved.

## What to inspect

| Output | Check |
|---|---|
| `run.json` | Input and output lengths, SHA-256, page counts or stream proofs, compiler flags and versions where applicable |
| `standard-check.json`, `native-check.json` | All IDs, layer names, classes, labels including null, minimum zoom, geometry bytes, six RTree bounds, POIs, metadata and low-zoom place records |
| `checks.json` | Integrity and open timing, fresh offline process, both map orders, edge checks and rejected synthetic candidates |
| `timings.json` | Times, process CPU, peak memory, ordered row counts and digests for every box and run |

The 84 distinct queries cover Rhode Island, Wilmington and an overseas miss. Each process runs the route twice. Three rounds rotate reader order. `--rounds 1` is useful for an initial check. Add `--autocommit` to repeat the earlier per-statement timing approach. The default groups each tile query in its own short, read-only transaction. Both paths close the handles before exiting.

Use `python -B audit.py` to cross-check the included reports without the original maps or a compiler. This checks internal agreement only. Rebuilding the two candidates and comparing them with the original requires the full replay.

## Optional application parity

Run after a full replay with real Delaware. This separate test needs an existing compatible multi-map source tree. We used the retained #610 development snapshot `faa0204739f28f6f5fc2daeece9a43661dd44fed`. The comparison itself has no dependency on #610.

```text
python -B app_check.py --app "path/to/lastbook" --source "RI/national.sqlite" --delaware "DE/national.sqlite" --out trial-ri
```

The test temporarily supplies handles to the unmodified server in an isolated process and calls its uncached national tile path. It omits unrelated layers on all sides and compares the complete JSON bytes using the same upstream projection. It only accepts a fresh `app.json` destination. Run it only on a trusted source tree and your own private build output. Never load a third-party DLL or receipt.

## Source guide

- [Driver](replay.py), [fixture](fixture.py), [full verification](readers.py), [failure and mixed-map checks](safety.py), [timing](bench.py), [app adapter](app_check.py).
- [Python encoder and reader](standard.py) use spatial groups within each minimum zoom, a small RTree over groups, byte shuffling and zlib.
- [Native build](build_native.py), [direct encoder](native/encode.mjs), [UV21 reader](native_reader.py), [C index](native/uv.c) and [C geometry](native/geometry.h) use the earlier geometry codec with a fresh model. The DLL contains neither terrain nor accelerated drawing.
- [MIT notice](LICENSE). Only source and test reports belong in review materials.
