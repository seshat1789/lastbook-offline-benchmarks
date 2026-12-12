# Full evidence review · 12 December 2026

**Published round 25 edition.** All 681 observation records, 25 historical ZIPs and 3,924 evidence files are retained byte for byte. The full edition adds [source credits](evidence/NOTICES.md), the [Lastbook license](evidence/LASTBOOK-LICENSE.txt) and a [member index](evidence/inventory.jsonl). The notes below explain the review decision.

## What was checked

The input snapshot has SHA-256 `870d5bcc21c1679457def0e62cc312d908a86c4c4a8af2327cab2f899469aeb7`. The review covered filenames and 5,367 text entries across both layers, including nine expanded JSON logs, plus a visual check of eight PNGs. Counts include historical duplicates. Automated checks, structured field inspection, source tracing and targeted reading have different coverage. No claim is made that a human read every line or that the filters catch every identifier.

| Question | Evidence and decision |
| --- | --- |
| Personal material | The checks found no owner-name match, local home-profile path or email-like string. The pictures show test states. Screen captures and compressed logs stay intact. |
| Address examples | The first scan marked 78 evidence entries and 21 outer entries, including repeated register text. A57's two saved result objects match the two round 21 check files exactly. The example rows are created in `addresses/checks.py`. Round 15's Birch search comes from `prefixcheck/fixtures.py`. Other scripts include fixed search strings for real places and queries generated at execution time from external inputs. Some strings may correspond to real locations. No personal search history or bulk address table was identified. |
| Coordinates | Of 89 coordinate-pattern hits, 27 CSVs contain benchmark numbers. Other cases include pack bounds, screen positions, named map views, test routes and numeric comparisons. Structured-field inspection also found camera objects outside this text pattern. The round 12 launch results use generated Harbor records. No personal location trail was identified. |
| Embedded content | All 11 flagged program files use JavaScript module-loading expressions. No packaged binary was found in those matches. The only image members are the eight reviewed PNGs. |
| Redistribution warning | The round 19 delta README warns against distributing or installing a generated update. That directory contains documentation, programs and JSON receipts. The generated update is absent. Its warning remains intact. |
| Code and data | The upstream checkouts carry matching MIT notices, SHA-256 `c7dde9a2fcd2f0e9079b7948e1749192b299a465dbc2e320ad5f23a7b9e1e004`. All 272 patches stay with that notice and the source credits. Source data has separate terms. The report found no bundled full source datasets. |

## Boundaries

Keep the notices with the evidence. The 25 inner archives are historical artifacts with pinned hashes. Their notices travel alongside them in this collection. A bare inner archive can lose those notices when copied alone.

See [reuse terms](LICENSE.md) for the scope of each license. This is a technical review of the specified snapshot. Review any new material and its notices before publishing a later edition.
