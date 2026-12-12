# Reading a Lastbook snapshot

This is a dated, independent research deposit. The project combined human direction with AI-assisted implementation, tests and synthesis. No affiliation, upstream acceptance or independent peer review is implied. Read each observation in its tested setting. Several experiments revisit the same change.

## Fast discovery

* Search index.jsonl locally for ID, title, confidence, evidence type, area, round and topic. Fields called keywords and topics are retrieval hints. A keyword can describe an unmeasured variable.
* Use summaries.jsonl for the reported finding, limits and links. The path in a row points to experiments/ID.json, a lossless reserialization of the original observation. The HTML file beside it is a reading view. Topic subsets are available under topics/ in both HTML and JSON Lines.
* Reader search matches every supplied token with some common aliases. Ranking favors the title and editorial terminology over caveats. Use short phrases like "tile scheduling" or "terrain sqlite". Use `python reader.py search completed download crash resume --suggest` to see partial matches. Suggestions must match at least two terms and half of the meaningful terms. Missing terms are explicitly reported. A match in a limitation can help rule out a study. A missing match does not establish an absence of evidence.
* Use manifest.json for the register fingerprint, counts, source revision and release delta. See rounds.json and individual source_snapshot fields where present. The main revision is a reference point. Tests involving pending branches can target other revisions. Check the cited study README for the precise pin.
* The original working decision is historical. A separate outcome label is editorial and optional. A null outcome means no manual interpretation has been assigned. A reproduced defect is distinct from a production-ready solution. Mixed results include effects that vary by measurement, region or implementation. An inconclusive comparison has an unresolved alternate explanation.

## Interpreting a result

Measured results cover an actual path or complete inputs within the recorded scope. A fixture uses generated or deliberately altered inputs. A sample covers selected requests or files. A model depends on assumptions. Confidence belongs to the stated observation. It does not extend automatically to other workloads.

A high-confidence integrity check cannot establish a latency benefit. Logical bytes, modeled media transfers, elapsed time, CPU time, perceived coverage and device power are different quantities. GB and MB are decimal. GiB and MiB are binary. Never sum overlapping optimizations. Inspect the tested baseline before comparing two studies. A phone or battery claim requires its own measurements.

The record includes updates, depends_on, replaces and superseded_by where available. Summary links give the reverse directions. An update can confirm, extend or qualify a result. Only explicit replacement relations indicate supersession. The compare list is an editorial suggestion. Earliest observations can lack an updates field. New links never change the underlying record.

## Verification levels

1. Run `python reader.py verify` in the extracted folder to check snapshot files, original register references, archive contents, IDs and relationships. Checksums cover the snapshot except the checksum list itself. Compare the outer ZIP hash with a separately retained release receipt for origin checking.
2. Run `python replay.py` or name a supported ID listed in manifest.json. The script redoes selected arithmetic from archived receipts, including some raw samples. For example, G281 sums California map ZIP and member lengths and checks that California and Florida reuse an identical base. G220 and G244 include addresses while G281 excludes them. T73 pairs the nearby reads with the ordered scan penalty. A65 checks query coverage and agreement between layouts. Q39 counts catalog calls on both branches. It does not run code from a ZIP, reconstruct a source dataset or measure a browser again.
3. Run `python reference.py` for a standalone adaptation of contiguous range reads. It compares grouped reads against direct slices on synthetic bytes. The cap bounds each group. Keep order, split on gaps and do not mix files. Use the original implementation to test cache interactions, platform costs and real throughput.
4. For an original experiment, run `python reader.py files ID` with the study ID and inspect its ZIP member paths. The cited README, REPLAY and source files record the original process where available. Full reproduction may require external source revisions, map packs, platforms or software. Cost, runtime and availability are unknown unless measured there. Raw external libraries and installed maps are excluded. Review scripts and use disposable fixtures.

The evidence catalog records original whole-archive hashes and every member's SHA-256. Names in added_here lacked separate hashes in the source register. Their bytes were checked against the registered archive digest before their individual hashes were calculated. Those added checks cannot independently attest to an earlier run.

## Extending the work

Retain the original record when writing a correction. Give the correction a new ID, explicitly cite the prior result, explain what changed and publish a new dated snapshot if useful. See publisher/README.md. A snapshot stands alone indefinitely without update promises.
