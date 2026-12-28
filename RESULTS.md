# What the Rhode Island comparison showed

**A standard-library reader is a credible first option.** It saved 1,020,624,896 bytes of the original national layer without adding a decoder binary. That is 85.65% of the space saved by the native candidate. The native candidate saved an additional 170,995,712 bytes and had the fastest typical local reads.

These are two different layouts, not a pure comparison of languages. The Python layout sorts by minimum zoom before grouping nearby features. It can skip entire pages at wide zooms. The C layout packs more tightly, predicts geometry and often decodes a whole page to answer a narrow part of it. Neither result commits Lastbook to a format.

## Original and two independently built candidates

| Measure | Original SQLite | Python, SQLite and zlib | C geometry decoder |
|---|---:|---:|---:|
| National database bytes | 1,444,458,496 | 423,833,600 | 252,837,888 |
| Space saved | — | 70.66% | 82.50% |
| New decoder binary | — | None | 195,584 B Windows x64 |
| First route, all 84 queries | 3.97 s | 2.11 s | 5.34 s |
| Repeat route in the same process | 3.60 s | 2.48 s | 6.02 s |
| First route, process CPU | 2.38 s | 1.08 s | 3.11 s |
| Peak process working set | 56.2 MiB | 49.3 MiB | 63.4 MiB |
| Open plus first Providence query | 22.5 ms | 19.0 ms | 72.4 ms |
| Wide views, median / p95 | 380 / 1,229 ms | 144 / 369 ms | 654 / 1,864 ms |
| Detail views, median / p95 | 3.05 / 88.52 ms | 9.34 / 45.48 ms | 0.55 / 101.81 ms |

Sizes are file lengths for `national.sqlite` alone. They include the POI, metadata and place support tables. They exclude remaining map files, optional addresses, download packaging, temporary space and the app. No compact map ZIP was produced. The native encoder used a new model from the original database. Its database differs from the earlier 252,788,736-byte local pilot by 49,152 bytes. The earlier decoder DLL also contained other functions.

## How to read the timings

[Raw per-query records](evidence/full/timings.json) · [Earlier autocommit trial](evidence/full/autocommit.json) · [Source hashes and sizes](evidence/full/run.json)

Windows 11 x64, Python 3.13.13, SQLite 3.50.4, zlib 1.3.1, Node 24.22.1 and Zig's Clang 19.1.7. Each reader ran in three fresh processes in rotating order, with two passes per process. Each query got a short SQLite read transaction. Route totals and peak working set are medians across the three processes per reader. Peak includes Python, result rows and verification bookkeeping. CPU and latency cover row retrieval, excluding the subsequent result hash. First-pass per-tile percentiles pool seven populated wide boxes and 65 populated detail boxes per process. Twelve empty boxes count only in the route. The route deliberately includes expensive views and does not represent typical browsing frequency.

**The machine was busy.** First-route totals varied from 3.34 to 7.42 s for original, 1.21 to 3.47 s for Python and 4.37 to 10.26 s for C. Treat differences as directional. In a separate per-statement run the medians were 2.20, 1.65 and 7.06 s. The two schedules ran at different times. They cannot isolate the effect of transaction scope. Opening times exclude full-file verification. One separate scan plus open took 973, 241 and 198 ms respectively. Windows file caches remained available. There are no physical low-end, power or cold-device claims.

Neither reader used accelerated projection for the timing table. The previous native Windows 6.68 → 4.44 second result included faster drawing. It does not isolate geometry decoding. The Python reader's slower typical detail query and the C reader's high wide-view cost both need review.

## Correctness and recovery

- [Full readback](evidence/full/checks.json) compared every one of 4,409,630 feature IDs, labels, classes, zooms, geometry blobs and RTree bounds to the original. Both readers matched 3,471 POIs, 7,910 ranked places and one metadata row. The build and full checks ran in stages from the original database using the functions in this kit.
- Both passes of all 84 boxes matched ordered original rows, including misses. A fresh process with Python socket operations denied reopened the original Delaware database with each candidate. Both map orders passed ten checks per candidate plus 16 boundary probes. The real Delaware file was used here.
- [Projection parity](evidence/full/app.json) matched all 16 national tile responses byte for byte, alone and with Delaware, through the same unchanged multi-map server. This separate adapter test used the earlier per-statement read path. It checks JSON parity, not native window paint or Setup.
- [Quick checks](evidence/quick/checks.json) exercise missing, truncated, same-length damaged, unknown and mismatched candidates on disposable synthetic data, a wrong decoder digest, a bad page, cancellation and retry. The fresh process also reads the two maps offline. No user library was modified. These checks do not prove installer rollback on a real device.

An interrupted SQLite BEGIN initially left the test handle in a read transaction. The final quick run covers that point and an interrupted read followed by a denied rollback. Both candidates released the failed handle and reopened correctly. The final cleanup change was tested on the small fixture after the full timing run. All tests came from the author. Independent reproduction remains open.

**Recommendation for discussion.** Review the standard-library option first if avoiding a new binary is the priority. Keep the C candidate in the comparison where space is tighter or local detail dominates. Before choosing either one, reproduce on a second machine and decide how to validate new files without rehashing an entire library on startup. [Design note](DESIGN.md) · [Replay instructions](README.md)
