"""Recalculate selected claims offline from immutable receipts. No archived code runs."""
import sys
sys.dont_write_bytecode = True
import argparse
import csv
import json
from statistics import median
import zipfile
from reader import ROOT, compact, read, require, sha

def inventory(text, m):
    actual = json.loads(text)["real"]
    result = {}
    for region in ("germany", "ri", "delaware"):
        before, after = [actual[region][k] for k in ("stock", "terrain")]
        require(before["sha256"] == after["sha256"], "Inventory responses differed")
        pair = [before["bytes"], after["bytes"]]
        require(pair == [m["actual"][region][k]["bytes"] for k in ("stock","terrain")], region)
        require(after["warm_extra_queries"] == after["warm_extra_reads"] == 0, "Warm lookup changed")
        result[region] = pair
    return {"logical_bytes_before_after": result}

def packages(text, m):
    archives = json.loads(text)
    require(set(archives) == set(m["archives"]), "Different packages")
    for k, item in archives.items():
        require({f:item[f] for f in ("bytes","sha256")} == m["archives"][k], k)
    current = {"zip_bytes":sum(i["bytes"] for i in archives.values()),
               "extracted_bytes":sum(j["bytes"] for i in archives.values() for j in i["members"].values())}
    require(current == m["current"], "Size totals differ")
    return current

def opening(text, m):
    data = json.loads(text)
    rows = data["rows"]
    lookup = {(r["trial"],r["rep"],r["mode"]):r["frames"] for r in rows}
    require(len(lookup) == len(rows) == m["sessions"], "Missing or duplicate sessions")
    require(len({r["verified"] for r in rows}) == 1, "Different settled results")
    keys = [(t, rep) for t, rep, mode in lookup if mode == "individual"]
    require(len(keys) == 24 and len(rows) == 3*len(keys), "Incomplete controls")
    def value(key, arm, frame, column):
        return lookup[(*key,arm)][frame][data["columns"].index(column)]
    results = {}
    for arm in ("immediate", "queued"):
        for frame, route, metric in ((0,"saved","usable"), (2,"zoom","complete")):
            wins = sum(value(k, arm, frame, metric) < value(k, "individual", frame, metric) for k in keys)
            require(wins == m["pairs"][arm][route][metric], f"{arm} {route}")
            results[arm+"_"+route+"_faster"] = wins
    results["pairs"] = len(keys)
    results["opening_ms_both_limits"] = {}
    for arm in ("individual","immediate","queued"):
        center = median(value(k,arm,0,"usable") for k in keys if k[0]=="both")
        require(abs(center - m["combined"][arm]["opening"]["usable"][1]) < 0.01, arm)
        results["opening_ms_both_limits"][arm] = round(center, 2)
    return results

def control(text, m):
    items = json.loads(text)["timed"]
    require(len(items) == 16 and len({r["digest"] for r in items}) == 1, "Timing set")
    by_key = {(r["trial"],r["rep"],r["arm"]):r["frames"] for r in items}
    out = {}
    for mode in ("local","both"):
        for route in ("saved","zoom"):
            delta = [by_key[mode,i,"mixed"][route]["complete"] - by_key[mode,i,"individual"][route]["complete"]
                     for i in range(4)]
            source = m["timing"][mode][route]["complete"]
            require(abs(median(delta)-source["delta"][1]) < .01 and sum(d<0 for d in delta)==source["faster"],
                    "Control did not match")
            out[mode+"_"+route+"_paired_delta_ms"] = round(median(delta), 2)
    return out

def decoder(text,m):
    passes = list(csv.DictReader(text.splitlines()))
    result = {}
    for name in ("PP14-io","OP18-js","OP18-compact","OP18-unswept","OP18-wasm"):
        source = m["readers"][name]
        rows = [r for r in passes if r["schedule"]=="viewport" and r["name"]==name]
        require(len(rows) == source["loops"], "Pass count " + name)
        for k in ("threadMs", "p95Ms"):
            observed = median(float(r[k]) for r in rows)
            require(abs(observed-source[k]) < .001, name+" "+k)
        result[name] = median(float(r["threadMs"]) for r in rows)
    return {"thread_ms_median":result}

def pairing(text, m):
    rows = [r for r in csv.DictReader(text.splitlines()) if r["candidate"].endswith("-pair")
            and r["candidate"][:4]==r["control"][:4] and r["field"] in ("calls","bytes")]
    require(len(rows)==12 and all(int(r["more"])==0 for r in rows), "Per-view regression")
    for r in rows:
        a,b,field = r["control"],r["candidate"],r["field"]
        src = m["viewport"]
        if r["schedule"] == "viewport" and a in src and b in src:
            require(src[b][field]-src[a][field] == int(r["delta"]), "Pairing receipt changed")
    n = sum(int(r["fewer"]) for r in rows if r["field"]=="calls")
    require(n == 425, "Call comparison total changed")
    return {"views_with_fewer_calls":n, "views_with_more_calls_or_bytes":0}

def sum_packages(files):
    parts = list(files.values())
    require(len({i["sha256"] for i in parts}) == len(parts), "Duplicate shared file")
    return {"archives":len(parts),"members":sum(len(i["members"]) for i in parts),
            "zip":sum(i["bytes"] for i in parts),
            "installed":sum(j["bytes"] for i in parts for j in i["members"].values())}

def states(text, m):
    items = json.loads(text)
    result = {}
    for label, recorded in m["selections"].items():
        names = ["base"]
        for code in label.lower().split("+"):
            names += [code, code+"Address"]
        stats = sum_packages({x:items[x] for x in names})
        require(stats == dict(archives=recorded["archives"],members=recorded["entries"],
                              zip=recorded["download"],installed=recorded["installed"]), label)
        result[label] = stats
    return result

def texas(text, m):
    items = json.loads(text)
    stats = sum_packages({x:items[x] for x in ("base","tx","txAddress")})
    require(all(v==m["totals"][k] for k,v in stats.items()), "Texas totals")
    return stats

def california(texts, m):
    def totals(parts, key):
        stats = sum_packages(parts)
        require([stats["installed"],stats["zip"]]==m["combinations"][key]["first"],key)
        return stats
    compact_map, stock, florida = [json.loads(t)["archives"] for t in texts]
    overlap = set(compact_map).intersection(florida)
    require(len(overlap)==1 and all(compact_map[k]==florida[k] for k in overlap), "Common pack changed")
    return {"CA_terrain":totals(compact_map,"bounded"), "CA_stock_terrain":totals(stock,"stock"),
            "CA_FL_shared":totals(compact_map | florida,"FL_CA_bounded")}

def terrain_reads(texts, m):
    before=json.loads(texts[0])["tracks"]["nearby"]["profiles"]["original"]
    data=json.loads(texts[1])
    after=data["lookups"]["nearby"]["original"]
    require(data == m["reads"] and before==m["original"],"Recorded terrain reads")
    for field in ("cache_setting","logical","key_order_sha256"):
        require(before[field]==after[field], "Mismatched inputs "+field)
    values=[v["reads"]["vfs_bytes"] for v in (before,after)]
    scans=[data["scans"][k]["ordered"]["reads"]["runs"] for k in ("source","rowid")]
    return {"lookups":before["logical"]["sql_gets"],"sqlite_bytes":values,
            "reduction_pct":round(100*(1-values[1]/values[0]),2),"ordered_scan_runs":scans}

def shelves(texts,m):
    totals={}
    for branch, content in zip(("main","staging"),texts):
        pair = [json.loads(content)[k] for k in ("original","proposed")]
        require(all(p["ordered_json_sha256"]==m[branch]["ordered"] for p in pair),branch+" ordering")
        require(set(pair[0]["results"])==set(pair[1]["results"]), "Different shelf requests")
        counts={key:[sum(f["work"].get(key,0) for f in p["results"].values()) for p in pair]
                for key in m[branch]["totals"]}
        require(counts==m[branch]["totals"],branch+" counts")
        totals[branch] = counts
    return totals

def addresses(text,m):
    out={}
    data=json.loads(text)
    for branch,pin in (("main","fd72652"),("staging","e245f2a")):
        out[branch]={}
        for policy,entry in data[pin].items():
            require(entry["flat_ordered_sha256"]==entry["compact_ordered_sha256"],"Ordered result difference")
            groups=entry["groups"].values()
            record=m["coverage"][branch][policy]["direct"]
            for field in ("attempts","nonempty","hits","layout_mismatches","layout_first_changed"):
                require(sum(g[field] for g in groups)==record[field],policy+" "+field)
            out[branch][policy]=record["nonempty"]
    return {"nonempty_queries":out}

# Human-readable name, member suffix, arithmetic. The registry links each input
# to a named archive and hash. Add new checks without changing old observations.
CHECKS = {
    "G129":("Cold SQLite reads and response hashes","terrainquery/evidence.json",inventory),
    "G176":("German installed and download totals","directory/archives.json",packages),
    "G189":("Paired viewport timings","slowview/samples.json",opening),
    "G193":("Zoom timings and unchanged control","slowview/mixed/samples.json",control),
    "G200":("Decoder CPU and latency medians","parity/passes.csv",decoder),
    "G201":("Paired read comparisons","parity/comparisons.csv",pairing),
    "G220":("Rhode Island and Delaware package totals","integrated/selection.json",states),
    "G244":("Texas map and addresses including base","package/selection.json",texas),
    "Q39":("Shelf catalog counts on two branches",("documents/checks-main.json","documents/checks-staging.json"),shelves),
    "G281":("California terrain alternatives and Florida reuse",
            ("catalog/bounded.json","catalog/stock.json","catalog/r24-physical.json"),california),
    "T73":("California SQLite reads and scan tradeoff",("access/source.json","access/full-reads.json"),terrain_reads),
    "A65":("Address coverage by policy on both branches","address/find.json",addresses),
}

def replay(key, root=ROOT):
    name, suffix, fn = CHECKS[key]
    row = read(root/"experiments"/(key+".json"))
    hashes = read(root/"evidence"/"hashes.json")
    def receipt(path):
        refs = [f for f in row["files"] if f["member"].endswith("/"+path)]
        require(len(refs) == 1, f"{key} input missing or ambiguous: {path}")
        z, member = refs[0]["archive"], refs[0]["member"]
        with zipfile.ZipFile(root/"evidence"/z) as a:
            raw = a.read(member)
        require(sha(raw)==hashes[z]["members"][member], "Receipt has changed")
        return raw.decode("utf-8-sig")
    content = receipt(suffix) if isinstance(suffix,str) else [receipt(path) for path in suffix]
    return fn(content,row["metrics"])

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    known = read(ROOT/"manifest.json")["receipt_checks"]
    parser.add_argument("id", nargs="?", choices=[*known,"all"], default="all")
    args = parser.parse_args()
    for key in (known if args.id=="all" else [args.id]):
        print(key, compact(replay(key)))
