"""Fixed local retrieval checks. These are regression examples with known targets."""
import argparse
import sys
sys.dont_write_bytecode = True
from pathlib import Path
from reader import compact, lines, read, require, search

CASES = {
    "tile scheduling latency":"G189",
    "wasm decoder cpu":"G200",
    "sqlite terrain inventory":"G129",
    "zoom benchmark control":"G193",
    "map Germany installed ZIP":"G176",
    "Rhode Island Delaware shared base":"G159",
    "paused tab video":"N26",
    "backup active library":"S42",
    "model windows file lock":"S50",
    "slide read aloud":"Q24",
    "offline map staging":"R16",
    "webview migration":"N30",
    "offscreen overview":"P38",
    "coalescing geometry":"G201",
    "California terrain map":"G281",
    "SQLite scan rowid":"T73",
    "shelf catalog":"Q39",
    "addresses Texas base":"G244",
    "Alaska buildings":"G257",
    "California address policy":"A65",
}

# Longer exploratory phrases were tried with strict search first. They are
# regression cases, not an independent sample. A hit can have other good targets.
LOOSE = {
    "completed download crash resume": "S47",
    "lost local model after failed restart": "S50",
    "video resume position two tabs": "N26",
    "sqlite read amplification terrain": "G129",
    "address lookup p95 tail latency": "A54",
    "first paint slow storage vector tiles": "G189",
    "offline cache service worker missing script": "N28",
    "shared base installation space": "G194",
    "browser profile lost bookmarks after upgrade": "N30",
    "javascript wasm decoder performance": "G200"
}

def evaluate(root):
    summaries = {x["id"]:x for x in lines(root/"summaries.jsonl")}
    ranks = {}
    for q,key in CASES.items():
        if key not in summaries:
            continue
        hits = [h["id"] for h in search(q, root, limit=5)]
        ranks[q] = hits.index(key)+1 if key in hits else None
    if "G200" in summaries:
        require("battery" in summaries["G200"]["limits"].lower(), "Device limitation was lost")
        require("G200" in summaries["G186"]["links"]["followups"], "Decoder follow-up link was lost")
    if "G189" in summaries and "G193" in summaries:
        require("G193" in summaries["G189"]["links"]["compare"], "Control study link was lost")
        require("vector-tile-scheduling" in summaries["G189"]["topics"], "Missing cross-topic discovery")
    trials = {}
    for q,key in LOOSE.items():
        if key in summaries:
            trials[q] = {}
            for mode in ("strict","suggest"):
                candidates = [i["id"] for i in search(q, root, limit=3, suggest=mode=="suggest")]
                trials[q][mode] = candidates.index(key)+1 if key in candidates else None
    size = sorted(len(compact(c).encode()) for c in summaries.values())
    return dict(records=len(summaries),index_bytes=(root/"index.jsonl").stat().st_size,
                summaries_bytes=(root/"summaries.jsonl").stat().st_size,
                summary_median_bytes=size[len(size)//2],summary_p95_bytes=size[int(len(size)*.95)],
                first=sum(v==1 for v in ranks.values()),top3=sum(v is not None and v<=3 for v in ranks.values()),
                tests=len(ranks), ranks=ranks, longer_queries=trials,
                strict_top3=sum(v["strict"] is not None for v in trials.values()),
                suggested_top3=sum(v["suggest"] is not None for v in trials.values()))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot",type=Path)
    print(compact(evaluate(parser.parse_args().snapshot)))
