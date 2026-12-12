# Lastbook offline benchmarks · evidence and credits

This independent, human-directed, AI-assisted study covers 681 observations through round 25. Lastbook and the data providers have not endorsed this work. Published by seshat1789. [Reuse terms](../LICENSE.md) cover original research under CC BY 4.0 and original code under MIT. Existing source terms remain in effect.

## Taking one study with you

1. Read the finding, decision, limits and follow-ups in the study record. Use `python reader.py files A57` in the collection root to locate the exact evidence.
2. Keep this file and [LASTBOOK-LICENSE.txt](LASTBOOK-LICENSE.txt) with any round ZIP or material extracted from it. Keep the original credits in the files. Where a patch contains upstream context, carry the copyright and permission notice with that context. Keep the [original code notice](../LICENSES/MIT.txt) with contributions by seshat1789.
3. [inventory.jsonl](inventory.jsonl) maps every member to its archive, SHA-256, byte length, broad file type, directly citing IDs and whether the individual hash was recorded originally. Empty ID lists mean no direct citation. Supporting code and earlier registers may still matter. The original [hash catalog](hashes.json) pins entire archives.
4. Historical code may expect specific sources, fixtures, devices and dependencies. Read the associated instructions before running it. Experimental pack formats and migrations are unsuitable for installation. The complete observation archive is evidence of prior runs. Only the documented checks run standalone.

## Application and source context

Copyright (c) 2026 Lastbook contributors. The full [MIT notice](LASTBOOK-LICENSE.txt) applies to upstream Lastbook material. See the [project](https://github.com/Immortal-Protocols/lastbook), [study baseline](https://github.com/Immortal-Protocols/lastbook/tree/fd72652e15613b083bf63d1e96d0c347435d93e8), [additional revision](https://github.com/Immortal-Protocols/lastbook/tree/e245f2a975299e3ef148b315101c286a9f52174c) and [component notices](https://github.com/Immortal-Protocols/lastbook/blob/fd72652e15613b083bf63d1e96d0c347435d93e8/THIRD_PARTY_NOTICES.md). Individual experiments identify the revisions they tested. The 272 patch files include proposals, test changes and experimental variants. They do not form one patch series.

The eight PNGs are screen captures of tests involving a message composer, a selection menu, example slides and a note conflict. They record the displayed interfaces. No standalone fonts or bundled application runtime are supplied. See the [font project’s FAQ](https://openfontlicense.org/ofl-faq/) for design use.

## Source data used in experiments

The preserved material includes programs, scripted test inputs, place names, query examples, map bounds, camera coordinates, source metadata, performance traces, result files and digests. Source libraries, address databases, installable maps, books, recordings and model weights must be obtained separately. Check the sources and permissions for the particular input edition before reuse. These credits cover the underlying inputs. They do not assign a common license to the collection.

* © OpenStreetMap contributors. See [OpenStreetMap copyright and attribution](https://www.openstreetmap.org/copyright) and [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). The German marker in round 19 records the source extract and its date.
* German elevation experiments used [DGM200](https://gdz.bkg.bund.de/index.php/default/digitales-gelandemodell-gitterweite-200-m-dgm200.html). © GeoBasis-DE / BKG (2026) · [dl-de/by-2-0](https://www.govdata.de/dl-de/by-2-0) · Daten verändert. The experiments transformed terrain values into different tile and storage layouts.
* US address experiments used Overture Maps data. Round 6 documents release `2026-10-21.0`. Lastbook’s builder identifies county sources via OpenAddresses for California. Check the [Overture address documentation](https://docs.overturemaps.org/guides/addresses/) and the source-specific terms for the release actually used. Do not infer the terms of a whole layer from one provider.
* The Lastbook source notes identify USGS, NOAA and USACE among US data providers. Consult the corresponding pack and its layer descriptions for precise attribution. No right to republish those packs is inferred.

Use [the review](../REVIEW.md) for the scope of the inspection and [the methods](../METHODOLOGY.md) for replication limits.
