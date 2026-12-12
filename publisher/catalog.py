"""Lastbook-specific editorial choices. Never change the underlying observation."""
import re

# These are discovery aids. Matches in caveats are deliberately excluded.
RULES = {
    "us-map-packs": ("US map packages and regional layers",
        r"\b(?:US maps|California|Texas|Florida|Rhode Island|Delaware|New York|Alaska|Puerto Rico|US states)\b"),
    "terrain-tiles": ("Elevation tiles and terrain encoding",
        r"\b(?:terrain|elevation|heightmaps?|contour segments)\b"),
    "forecast-checks": ("Forecasts and measured errors",
        r"forecast|held[- ]out|extrapolat|underestimat|overestimat|sampling uncertainty"),
    "vector-tile-scheduling": ("Vector tiles and viewport latency",
        r"tile (?:batch|schedul|requests?)|first (?:tile|paint|visible)|viewport|zoom[- ]in|saved (?:Berlin|street)|75% coverage|one tile first"),
    "vector-map-compression": ("Lossless map compression",
        r"geometry|vector (?:maps?|tiles?)|OP18|PP14|LP12|German (?:pair|map)|compressed (?:page|stream|tile)"),
    "slow-storage": ("Random access and slow storage",
        r"\b(?:I/O|MiB/s|MB/s|read calls|geometry reads|prefetch|read amplification|4 KiB|64 KiB|metadata reads|seek cost|cache misses)\b"),
    "decoder-performance": ("Decoding, CPU and WebAssembly",
        r"\b(?:Wasm|WebAssembly|decoder|thread CPU|single.core|one logical CPU)\b"),
    "map-inventory": ("SQLite inventory and terrain",
        r"terrain|inventory|layer counts|contour|overview levels"),
    "address-search": ("Offline address search",
        r"\baddress(?:es)?\b|postcodes?|street directory|house numbers?|geocod"),
    "regional-packs": ("Regional map packs and shared data",
        r"Rhode Island|Delaware|New York|state pack|shared (?:base|map)|regional|US states"),
    "upgrades": ("Interrupted installation and recovery",
        r"installation|rollback|upgrad|interrup|replacement|repair|restart|installer|recovery|first launch"),
    "personal-data": ("Bookmarks, notes and playback history",
        r"personal data|bookmark|saved (?:page|list|item)|\bnotes?\b|video|playback|watch history|browser profile|chat history"),
    "offline-use": ("Offline startup and availability",
        r"offline|service worker|startup|unavailable|first launch|cold start|guide preview"),
    "map-display": ("Map rendering and place details", r"map rendering|pixel parity|map display|map canvas|building tiles|point of interest"),
    "document-search": ("Document search and retrieval",
        r"search and reference books|\b(?:OCR|PDF|transcript|semantic|citation|slide|document|ranking|embedding|query terms)\w*\b"),
    "verification": ("Build checks and regression tests",
        r"building and verification|test suite|contributor suite|checksum|baseline failure|test fixtures?|reproducib|regression tests?|build checks"),
}

# Only these manually interpreted outcomes have editorial labels. The register's
# decision field is a workflow state and is never used to infer a result.
# ID: (search title, scoped outcome, additional topics, alternative search terms)
PICKS = {
    "G220": ("Rhode Island and Delaware map and address totals with a shared base", "positive",
             "us-map-packs regional-packs", "RI DE map packs addresses shared layer"),
    "G244": ("Texas map and addresses including the full common base", "positive",
             "us-map-packs regional-packs", "Texas map pack installed transfer compressed"),
    "G250": ("Limiting Texas terrain dependencies increased the download", "mixed",
             "us-map-packs terrain-tiles", "parent dependency read budget file size"),
    "G257": ("A sparse building directory broke the Alaska size forecast", "mixed",
             "us-map-packs forecast-checks", "Alaska buildings sparse directory fallback"),
    "G266": ("Florida map size with the original terrain and no address pack", "positive",
             "us-map-packs regional-packs", "Florida map only original terrain compression"),
    "G281": ("California map size with two terrain layouts and a shared US base", "positive",
             "us-map-packs regional-packs terrain-tiles", "California map only download installed Florida reuse"),
    "G282": ("US layer savings projected after measuring California", None,
             "us-map-packs forecast-checks", "national estimates extrapolation layers"),
    "T73": ("California terrain in SQLite reduced nearby reads but fragmented scans", "mixed",
            "us-map-packs slow-storage terrain-tiles", "rowid PNG elevation SQLite sequential scan random access"),
    "T57": ("Elevation stayed blank after a temporary Texas tile failure", "reproduced",
            "terrain-tiles offline-use", "recover missing elevation retry terrain cache"),
    "T62": ("Scheduling the center terrain tile first on a short route", "positive",
            "terrain-tiles vector-tile-scheduling", "viewport latency terrain center coverage"),
    "T63": ("A terrain worker improved responsiveness while total time varied", "mixed",
            "terrain-tiles vector-tile-scheduling", "worker latency UI p95 queue"),
    "A65": ("California address search rules tested separately from compression", "mixed",
            "us-map-packs address-search", "avenue aliases street name query coverage"),
    "Q39": ("Reusing one catalog view per shelf request in a test library", "positive",
            "document-search", "shelf browsing library catalog call counts"),
    "V15": ("An unavailable transcript hid an alternative saved track", "reproduced",
            "document-search offline-use", "video transcript fallback offline"),
    "G129": ("SQLite terrain inventory reads on cold connections", "mixed",
             "map-inventory slow-storage", "sqlite inventory table scan terrain query startup reads"),
    "G159": ("Rhode Island and Delaware offline packs with a shared US base", "positive",
             "regional-packs vector-map-compression", "deduplication map dependencies"),
    "G176": ("Germany map and address compression with exact package sizes", "positive",
             "vector-map-compression address-search", "lossless geometry installed size ZIP transfer footprint"),
    "G186": ("Decoder cost on one CPU with JavaScript and WebAssembly", "mixed",
             "vector-map-compression decoder-performance", "Wasm OP18 PP14 decode time CPU"),
    "G189": ("Vector tile scheduling delayed usable coverage but helped zooming", "mixed",
             "vector-tile-scheduling slow-storage", "map tile batching latency first paint time to usable viewport slow storage"),
    "G193": ("An unchanged control also sped up in the zoom benchmark", "inconclusive",
             "vector-tile-scheduling", "zoom only benchmark noise control tile scheduling"),
    "G197": ("Lossless WebAssembly readback of German map geometry", "positive",
             "decoder-performance vector-map-compression", "Wasm exact decoding geometry integrity"),
    "G200": ("JavaScript versus WebAssembly map decoder CPU time on one core", "mixed",
             "decoder-performance vector-map-compression", "wasm javascript cpu decoder OP18 PP14 performance battery unmeasured"),
    "G201": ("Joining adjacent geometry reads without fetching gaps", "positive",
             "decoder-performance slow-storage", "random access read coalescing tree misses short reads"),
    "P38": ("Skipping offscreen features improved street rendering but slowed an overview", "mixed",
            "vector-tile-scheduling", "bounds culling projection render pan latency"),
    "S42": ("A reopened backup was still offered for deletion", "reproduced",
            "upgrades", "active library deletion backup guard"),
    "S50": ("A library switch after a failed restart deleted the staged local model", "reproduced",
            "upgrades", "windows file lock data loss deferred switch model"),
    "N26": ("Leaving a paused tab overwrote newer video progress", "reproduced",
            "personal-data", "stale two tabs resume playback history"),
    "N30": ("Browser history and saved items stayed in the retired library", "reproduced",
            "personal-data upgrades", "webview profile migration saved bookmarks backup data loss"),
    "N11": ("Confirming a deletion after another window changed the notes", "reproduced",
            "personal-data", "stale confirmation notes conflict"),
    "Q24": ("Preserving slide numbers from search to the reader", "reproduced",
            "document-search", "slide link read aloud search result page"),
    "R16": ("Offline Find after replacing a map and restarting", "reproduced",
            "upgrades offline-use", "map companion staging offline search 627"),
}

# Extra context for discovery. A comparison is not a correction or a dependency.
COMPARE = [("G281","G282"), ("G220","G159"), ("G244","G250"), ("T62","T63"),
           ("T73","T75"), ("G257","G268"), ("Q39","V14"), ("A64","A65"),
           ("G189", "G193"), ("G186", "G200"), ("G159", "G194"),
           ("S44", "N30"), ("G129", "G112"), ("G201", "G204"), ("G197", "G200")]

def describe(row):
    title, outcome, extra, keywords = PICKS.get(row["id"], (row["title"], None, "", ""))
    topics = set(extra.split())
    corpus = " ".join(row[k] for k in ("title", "area", "finding"))
    for slug, (_, pattern) in RULES.items():
        if re.search(pattern, corpus, flags=re.I):
            topics.add(slug)
    return dict(title=title, outcome=outcome, topics=sorted(topics), keywords=keywords)

def links(rows):
    incoming = {k: {} for k in rows}
    for key, row in rows.items():
        for rel, reverse in (("updates", "followups"), ("depends_on", "used_by"),
                             ("replaces", "replaced_by"), ("superseded_by", "supersedes")):
            for target in row.get(rel, []):
                if target not in incoming:
                    raise ValueError(f"{key} has missing {rel} reference {target}")
                incoming[target].setdefault(reverse, []).append(key)
    for left, right in COMPARE:
        if left in rows and right in rows:
            incoming[left].setdefault("compare", []).append(right)
            incoming[right].setdefault("compare", []).append(left)
    return incoming
