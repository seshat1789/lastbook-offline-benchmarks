# Lastbook snapshot publisher

Builds a versioned offline research deposit from the existing cumulative Lastbook register and its evidence ZIPs. Uses only Python 3.10+ and local inputs. No Git, model calls, network, server, scheduler or account is required. This creates a review copy and never publishes it.

## Read the result

Open index.html in the generated snapshot or extract its ZIP to a fresh folder. In that folder run `python reader.py verify`, then `python reader.py search wasm decoder cpu --limit 2` and `python replay.py`. Use `python reference.py` to run a standalone synthetic example. For details see METHODOLOGY.md and REVIEW.md. Keep the package private until the review is complete.

## Build one release

From this source directory, with the original outputs folder alongside it:

```text
python build.py ../outputs/Lastbook-register.json snapshot-1
```

The snapshot-1 directory and snapshot-1.zip must both be absent. Originals are opened read-only. Add `--archives PATH` if the ZIPs live somewhere else. Use a short path on Windows and leave room for both outputs. A full input register is required, including earlier observations and hashes. The generator does not edit the live register.

## Add a later batch

After the cumulative register and evidence have been checkpointed, choose a new output name. For example, with snapshot-r25 available:

```text
python build.py ../outputs/Lastbook-register.json snapshot-next --previous snapshot-r25
python snapshot-next/reader.py verify
python evaluate.py snapshot-next
```

A previous register JSON can also be used instead of the earlier snapshot directory. The old row sequence and every original archive digest must match. A duplicate, missing ID, changed observation, missing evidence link or changed archive stops the build. New observations can update, qualify or replace an earlier finding by ID. The archive comparison does not imply the external research inputs can be regenerated.

Review changes.html for additions and earlier work to revisit. The generator recomputes small indexes and pages, verifies evidence and builds a standalone ZIP. It never reruns country builds or queries a model. Rebuilding the same inputs with the same publisher, parent, Python and zlib produces the same file bytes. Execution time scales with archive size. Old releases never have to be rewritten.

## Extend the publisher

* catalog.py holds topic expressions, a small number of manual search titles, scoped outcomes and comparison links. A new finding needs none of these. Its area and round pages still expose it.
* reader.py and replay.py are portable. Add a check to CHECKS only when its input is pinned by the observation. Scope it to the result it recalculates.
* pages.py and style.css generate static pages from the same observation data as the JSON indexes. Links are relative. There is no runtime JavaScript.
* test.py accepts a previous register, a later register and an archive folder. It builds disposable snapshots, checks immutability and deterministic output, verifies local links and exercises rejection of corrupt inputs. Run `python test.py --help` for usage.
* evaluate.py runs fixed search and scope checks. These are local regression examples. They do not measure independent agent or web-search performance.
* The publisher/ directory inside every snapshot is a standalone copy of these sources. To build using that copy, pass absolute input and destination paths or adjust the relative paths above.

For public distribution, review every input and the resulting package separately. There is no publish command.
