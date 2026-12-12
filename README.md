# Lastbook offline benchmarks

[Browse the findings](https://seshat1789.github.io/lastbook-offline-benchmarks/) · [Download the offline ZIP](https://github.com/seshat1789/lastbook-offline-benchmarks/releases/download/r25/lastbook-offline-benchmarks-r25.zip) · [Verify the download](https://github.com/seshat1789/lastbook-offline-benchmarks/releases/download/r25/lastbook-offline-benchmarks-r25.zip.sha256)

681 findings from 25 rounds of independent research on Lastbook. Topics include offline vector maps, tile compression, cold reads, SQLite storage, address search, installation and data recovery. Positive, negative, mixed and inconclusive results are preserved with their limits.

By **seshat1789** · 12 December 2026 · Independent, human-directed, AI-assisted work. No affiliation with Lastbook or ongoing support is implied.

## Start with a question

* [California map size with two terrain layouts and a shared US base](https://seshat1789.github.io/lastbook-offline-benchmarks/experiments/G281.html) (G281)
* [California terrain in SQLite reduced nearby reads but fragmented scans](https://seshat1789.github.io/lastbook-offline-benchmarks/experiments/T73.html) (T73)
* [California address search rules tested separately from compression](https://seshat1789.github.io/lastbook-offline-benchmarks/experiments/A65.html) (A65)
* [A sparse building directory broke the Alaska size forecast](https://seshat1789.github.io/lastbook-offline-benchmarks/experiments/G257.html) (G257)
* [Reusing one catalog view per shelf request in a test library](https://seshat1789.github.io/lastbook-offline-benchmarks/experiments/Q39.html) (Q39)
* [Rhode Island and Delaware map and address totals with a shared base](https://seshat1789.github.io/lastbook-offline-benchmarks/experiments/G220.html) (G220)

## Search or verify offline

Extract the release ZIP and open index.html for offline browsing. Use Python 3.10 or later from the extracted directory. No installation or network connection is required.

```text
python reader.py search tile scheduling --limit 3
python reader.py search completed download crash resume --suggest
python reader.py show G281
python reader.py files G281
python reader.py verify
python replay.py
python reference.py
```

[Short index](index.jsonl) and [summaries with limits](summaries.jsonl) contain one JSON object per line. Use the record path in either file to fetch the original observation. The [manifest](manifest.json) records the source fingerprint and [schema](schema.json) describes the observations.

See the [publisher guide](publisher/README.md) to create another snapshot from a later, cumulative register.

## Evidence and reuse

[Evidence inventory](evidence/inventory.jsonl) maps all 3,924 files in 25 original archives to their hashes and directly citing study IDs. Twelve calculations can be checked offline from recorded results. The [methods](METHODOLOGY.md) explain which experiments need external inputs. See the [review](REVIEW.md) for the publication checks.

[CC BY 4.0](LICENSES/CC-BY-4.0.txt) covers original research and data. [MIT](LICENSES/MIT.txt) covers original software. See the [scope of these licenses](LICENSE.md) and keep the [source credits](evidence/NOTICES.md) and [Lastbook license](evidence/LASTBOOK-LICENSE.txt) with extracted material.
