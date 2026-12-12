"""Offline reader for a local research snapshot. Python 3.10+ and standard library."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
VALID_ID = re.compile(r"[A-Z]+[0-9]+")
RELATIONS = ("replaces", "updates", "superseded_by", "depends_on")

def require(test, message):
    if not test:
        raise ValueError(message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def compact(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def read(path):
    return json.loads(path.read_bytes())

def lines(path):
    for line in path.read_bytes().split(b"\n"):
        if line:
            yield json.loads(line)

def plain(name):
    p = PurePosixPath(name)
    return bool(name) and name == p.name and name not in {".", ".."} and not any(c in name for c in "/\\:\r\n")

def check_rows(seq):
    result = {}
    for row in seq:
        key = row["id"]
        require(VALID_ID.fullmatch(key) and key not in result, f"Bad or repeated ID {key}")
        for field in ("title", "area", "round", "finding", "limits", "decision", "evidence", "confidence"):
            require(isinstance(row[field], str) and row[field].strip(), f"{key} missing {field}")
        require(row["files"], f"No evidence references in {key}")
        result[key] = row
    for key, row in result.items():
        for rel in RELATIONS:
            refs = row.get(rel, [])
            require(isinstance(refs, list) and all(t in result for t in refs), f"{key} unresolved {rel}")
    return result

def audit_zip(path, expected, original):
    """Check all bytes, including ZIP members absent from older registers."""
    require(plain(path.name) and not path.is_symlink(), f"Unexpected evidence path {path.name}")
    require(sha(path.read_bytes()) == expected, f"ZIP mismatch {path.name}")
    actual = {}
    with zipfile.ZipFile(path) as archive:
        for entry in archive.infolist():
            name = entry.filename
            require(name not in actual and not entry.is_dir(), f"Repeated or directory member in {path.name}")
            require(not (PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts or
                         any(c in name for c in "\\:\r\n")), f"Bad member name in {path.name}")
            actual[name] = sha(archive.read(entry))
    require(all(actual.get(k) == v for k, v in original.items()), f"Member mismatch {path.name}")
    return actual

def verify(root=ROOT):
    required = {}
    for line in (root / "checksums.sha256").read_text(encoding="utf-8").splitlines():
        checksum, name = line.split("  ", 1)
        require(name not in required, "Repeated checksum path")
        required[name] = checksum
    actual_files = {p.relative_to(root).as_posix() for top in root.iterdir() if top.name != ".git"
                    for p in (top.rglob("*") if top.is_dir() and not top.is_symlink() else [top])
                    if p.is_file() and "__pycache__" not in p.parts}
    require(actual_files == set(required) | {"checksums.sha256"}, "Missing or unlisted files in snapshot")
    for name, digest in required.items():
        path = root / name
        require(not path.is_symlink() and sha(path.read_bytes()) == digest, f"File mismatch {name}")
    meta = read(root / "manifest.json")
    catalog = read(root / "evidence" / "hashes.json")
    count = 0
    for name, entry in catalog.items():
        require(plain(name), "Invalid evidence name")
        found = audit_zip(root / "evidence" / name, entry["sha256"], entry["members"])
        require(found == entry["members"], "Unexpected evidence members")
        count += len(found)
    idx = list(lines(root / "index.jsonl"))
    require(all(VALID_ID.fullmatch(i["id"]) for i in idx), "Invalid ID in index")
    rows = check_rows(read(root / "experiments" / (i["id"] + ".json")) for i in idx)
    summaries = list(lines(root / "summaries.jsonl"))
    require(list(rows) == [s["id"] for s in summaries], "Summary order changed")
    for card, summary in zip(idx, summaries):
        k = card["id"]
        row = rows[k]
        require(card["path"] == f"experiments/{k}.json", f"Broken index for {k}")
        require(all(card[a] == row[a] for a in ("area", "confidence", "evidence", "round")), f"Index drift {k}")
        require(all(summary[a] == row[a] for a in ("finding", "limits")), f"Result drift {k}")
        require(all(summary[a] == v for a, v in card.items()), f"Summary mismatch {k}")
        for group in summary["links"].values():
            require(all(other in rows for other in group), f"Broken link from {k}")
        for item in row["files"]:
            entry = catalog[item["archive"]]
            require(item["member"] in entry["members"] and item["member"] not in entry["added_here"],
                    f"Missing original evidence for {k}")
    require(len(rows) == meta["findings"] and count == meta["all_members"], "Counts disagree")
    require(sha(compact(list(rows.values())).encode()) == meta["observations_sha256"], "Historical rows changed")
    return {"records": len(rows), "archives": len(catalog), "members": count, "files": len(required)}

def tokens(s):
    return set(re.findall(r"[a-z0-9]+", s.casefold()))

def search(query, root=ROOT, limit=6, suggest=False):
    """Match all terms by default. Label optional partial matches with missing terms."""
    aliases = {"wasm": "webassembly", "js": "javascript", "tiles": "tile", "maps": "map",
               "reads": "read", "decoding": "decoder", "decoders": "decoder", "cpus": "cpu",
               "databases": "database", "benchmarks": "benchmark", "upgrades": "upgrade",
               "tabs": "tab", "files": "file", "queries": "query", "downloads": "download"}
    def terms(value):
        return {aliases.get(t, t) for t in tokens(value)}
    want = terms(query)
    if suggest:
        want -= set("the on to for is and or with a this after of in at how my do".split())
    if not want:
        return []
    hits = []
    for s in lines(root / "summaries.jsonl"):
        fields = [s["id"], s["title"] + " " + s["original_title"], s["keywords"],
                  s["finding"], " ".join(s["topics"]) + " " + s["area"], s["limits"]]
        groups = [terms(f) for f in fields]
        missing = want - set().union(*groups)
        if missing and (not suggest or len(want)-len(missing) < max(2, (len(want)+1)//2)):
            continue
        score = sum(w * len(want & t) for w, t in zip((50, 9, 8, 4, 2, 1), groups))
        if suggest:
            s = dict(s, missing_terms=sorted(missing))
        hits.append((len(missing), -score, s))
    hits.sort(key=lambda hit: hit[:2])
    return [h[2] for h in hits[:limit]]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="action", required=True)
    cmd.add_parser("verify")
    find = cmd.add_parser("search")
    find.add_argument("terms", nargs="+")
    find.add_argument("--limit", type=int, default=5)
    find.add_argument("--json", action="store_true")
    find.add_argument("--suggest", action="store_true", help="Allow and label partial term matches")
    for name in ("show", "files"):
        cmd.add_parser(name).add_argument("id", type=str.upper)
    args = parser.parse_args()
    if args.action == "verify":
        print(compact(verify()))
    elif args.action == "search":
        hits = search(" ".join(args.terms), limit=max(args.limit, 0), suggest=args.suggest)
        for s in hits:
            if args.json:
                print(compact(s))
            else:
                if s.get("missing_terms"):
                    print("Partial match. Missing " + ", ".join(s["missing_terms"]))
                print(f"{s['id']}  {s['title']}\n  {s['finding']}\n  Scope  {s['limits']}\n")
        if not hits and not args.json:
            print("No matching records. Try fewer words or --suggest.")
    else:
        card = next((s for s in lines(ROOT / "summaries.jsonl") if s["id"] == args.id), None)
        require(card is not None, "Unknown study")
        row = read(ROOT / "experiments" / (card["id"] + ".json"))
        if args.action == "show":
            print(json.dumps({"discovery":card, "observation":row}, indent=2, ensure_ascii=False))
        else:
            hashes = read(ROOT / "evidence" / "hashes.json")
            for ref in row["files"]:
                z, m = ref["archive"], ref["member"]
                print(hashes[z]["members"][m], " evidence/" + z, m, sep="\t")

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
