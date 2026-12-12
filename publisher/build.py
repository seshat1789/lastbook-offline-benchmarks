"""Build a new, offline Lastbook snapshot into a fresh directory. No network access."""
import sys
sys.dont_write_bytecode = True
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile
import zipfile

from reader import (audit_zip, check_rows, compact, lines, plain, read, require,
                    sha, verify, VALID_ID)
from replay import CHECKS, replay
import catalog
import pages

HERE = Path(__file__).resolve().parent

def emit(root, path, value):
    out = root / path
    out.parent.mkdir(parents=True, exist_ok=True)
    data = value if isinstance(value, bytes) else (value.rstrip() + "\n").encode("utf-8")
    with out.open("xb") as h:
        h.write(data)

def write_json(root, path, value):
    emit(root, path, json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))

def comparison(prior, rows, book, evidence):
    """Compare exact observation values, independently of JSON layout."""
    if prior is None:
        return None
    if prior.is_dir():
        verify(prior)
        old = check_rows(read(prior / line["path"]) for line in lines(prior / "index.jsonl"))
        prev = read(prior / "manifest.json")
        source_hash = prev["register_sha256"]
        refs = {z:d["sha256"] for z,d in read(prior/"evidence"/"hashes.json").items()}
        project = prev["project"]
    else:
        raw = prior.read_bytes()
        source_hash = sha(raw)
        prev = json.loads(raw)
        project = prev["project"]
        old = check_rows(prev["findings"])
        refs = {z:prev["artifacts"][z]["sha256"] for z in prev["member_sha256"]}
    require(project == book["project"], "Unexpected previous project")
    require(list(rows)[:len(old)] == list(old), "Old finding order changed or IDs removed")
    for k in old:
        require(compact(rows[k]) == compact(old[k]), f"{k} was rewritten. Add a linked follow-up instead.")
    for name,digest in refs.items():
        require(name in evidence and evidence[name]["sha256"]==digest, f"Historical archive changed {name}")
    new = [k for k in rows if k not in old]
    touched = {target for k in new for field in ("updates","replaces","depends_on")
               for target in rows[k].get(field, []) if target in old}
    return dict(previous_register_sha256=source_hash, retained=len(old), added=new,
                additional_archives=sorted(set(evidence)-set(refs)), revisit=sorted(touched))

def schema():
    ident = {"type":"string","pattern":"^[A-Z]+[0-9]+$"}
    fields = {k:{"type":"string"} for k in
              ("area","round","title","finding","confidence","evidence","limits","next_test","decision","needs")}
    fields.update({k:{"type":"array","items":ident} for k in
                   ("replaces","updates","depends_on","superseded_by")})
    fields.update(id=ident,metrics={"type":["object","array"]},
                  files={"type":"array","minItems":1,"items":{"type":"object","required":["archive","member"],
                         "properties":{"archive":{"type":"string"},"member":{"type":"string"}}}})
    return {"$schema":"https://json-schema.org/draft/2020-12/schema","title":"Lastbook observation v1",
            "type":"object","required":sorted(set(fields)-{"updates"}),"properties":fields,
            "additionalProperties":True}

def build(register, archives, root, prior=None):
    raw = register.read_bytes()
    book = json.loads(raw)
    require(book["schema_version"]==1 and book["project"]=="Lastbook", "Unsupported register")
    rows = check_rows(book["findings"])
    rounds = list(book["rounds"])
    require(all(VALID_ID.fullmatch(r+"1") for r in rounds), "Unexpected round code")
    require(all(f["round"] in rounds for f in rows.values()), "Unknown round")
    evidence = {}
    for name, hashes in book["member_sha256"].items():
        require(plain(name) and name.endswith(".zip"), "Unexpected archive name")
        origin = archives/name
        expected = book["artifacts"][name]["sha256"]
        emit(root, "evidence/"+name, origin.read_bytes())
        members = audit_zip(root/"evidence"/name, expected, hashes)
        evidence[name] = dict(sha256=expected, members=members, added_here=sorted(set(members)-set(hashes)))
    previous = comparison(prior,rows,book,evidence)
    write_json(root, "evidence/hashes.json", evidence)
    back = catalog.links(rows)
    idx, cards = [], {}
    for key, row in rows.items():
        path = f"experiments/{key}.json"
        write_json(root,path,row)
        for ref in row["files"]:
            require(ref["member"] in book["member_sha256"][ref["archive"]], f"{key} lacks a source hash")
        short = {k:row[k] for k in ("id","area","round","evidence","confidence")}
        item = dict(short, path=path, **catalog.describe(row))
        idx.append(item)
        cards[key] = dict(item, original_title=row["title"], finding=row["finding"],
                          references={field:row[field] for field in ("updates","replaces","depends_on","superseded_by") if row.get(field)},
                          limits=row["limits"], links=back[key], decision=row["decision"],
                          receipt_check=key in CHECKS)
    emit(root,"index.jsonl","\n".join(map(compact,idx)))
    emit(root,"summaries.jsonl","\n".join(map(compact,cards.values())))
    write_json(root,"schema.json",schema())
    write_json(root,"rounds.json",book["rounds"])
    write_json(root,"methodology.json",book["guide"])
    manifest = dict(format_version=1, project=book["project"],as_of=book["as_of"],
                    status="local review copy", source=book["source"], register_sha256=sha(raw),
                    observations_sha256=sha(compact(list(rows.values())).encode()),
                    rounds=rounds,findings=len(rows),archives=len(evidence),
                    all_members=sum(len(d["members"]) for d in evidence.values()),
                    members_in_register=sum(len(m) for m in book["member_sha256"].values()),
                    evidence_types=dict(Counter(r["evidence"] for r in rows.values())),
                    receipt_checks={k:v[0] for k,v in CHECKS.items() if k in rows},
                    previous=previous)
    write_json(root,"manifest.json",manifest)
    for name in ("reader.py","replay.py","reference.py","METHODOLOGY.md","REVIEW.md"):
        emit(root,name,(HERE/name).read_text(encoding="utf-8"))
    for name in ("build.py","pages.py","catalog.py","reader.py","replay.py","reference.py",
                 "METHODOLOGY.md","REVIEW.md","style.css","README.md","test.py","evaluate.py"):
        emit(root,"publisher/"+name,(HERE/name).read_text(encoding="utf-8"))
    for key in manifest["receipt_checks"]:
        replay(key,root)
    pages.generate(root, book, cards, rows, manifest, lambda path,data:emit(root,path,data))
    paths = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
    emit(root, "checksums.sha256", "\n".join(sha((root/p).read_bytes())+"  "+p for p in paths))
    return verify(root)

def bundle(root, target):
    """Sort paths and fix ZIP metadata. A later release cannot replace an existing file."""
    with zipfile.ZipFile(target,"x") as archive:
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            name = path.relative_to(root).as_posix()
            header = zipfile.ZipInfo(name, (1980,1,1,0,0,0))
            header.create_system = 3
            header.external_attr = 0o100644 << 16
            method = zipfile.ZIP_STORED if path.suffix==".zip" else zipfile.ZIP_DEFLATED
            archive.writestr(header, path.read_bytes(), compress_type=method, compresslevel=6)
    with zipfile.ZipFile(target) as z:
        require(len(z.namelist()) == len(set(z.namelist())), "Duplicate in bundle")
        require(set(z.namelist())=={f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file()},
                "Missing entry in bundle")
        for p in z.namelist():
            require(z.read(p)==(root/p).read_bytes(), "Bundle mismatch " + p)
    return sha(target.read_bytes())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("register",type=Path)
    parser.add_argument("output",type=Path, help="Name of a new directory")
    parser.add_argument("--archives",type=Path,help="Evidence directory, defaults to register folder")
    parser.add_argument("--previous",type=Path,help="Earlier generated directory or original register JSON")
    args = parser.parse_args()
    out = args.output.absolute()
    outzip = out.with_name(out.name+".zip")
    require(not out.exists() and not outzip.exists(), "Use a fresh destination for each release")
    require(out.parent.is_dir(), "Output parent must exist")
    with tempfile.TemporaryDirectory(prefix="stage-", dir=out.parent) as tmp:
        root = Path(tmp)/"snapshot"
        summary = build(args.register,args.archives or args.register.parent,root,args.previous)
        digest = bundle(root,Path(tmp)/"snapshot.zip")
        require(not out.exists() and not outzip.exists(), "Destination occupied")
        root.rename(out)
        (Path(tmp)/"snapshot.zip").rename(outzip)
    print(compact(dict(summary,zip_sha256=digest)))
if __name__=="__main__":
    main()
