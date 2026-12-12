"""Exercise two existing cumulative registers without changing either one."""
import argparse
from html.parser import HTMLParser
from pathlib import Path
import sys
import tempfile
sys.dont_write_bytecode = True
from build import build,bundle,comparison,HERE
from reader import check_rows,compact,require,read,sha,verify
from evaluate import evaluate
from reference import demo

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []
        self.ids = set()
    def handle_starttag(self,tag,attrs):
        values=dict(attrs)
        if "id" in values:
            require(values["id"] not in self.ids,"Duplicate anchor")
            self.ids.add(values["id"])
        for name in ("href","src"):
            if name in values:
                self.refs.append(values[name])

def check_links(root):
    count=0
    for p in root.rglob("*.html"):
        data=Links()
        data.feed(p.read_text(encoding="utf-8"))
        data.close()
        for ref in data.refs:
            if ref.startswith("#"):
                require(ref[1:] in data.ids, "Missing anchor "+ref)
            else:
                require(":" not in ref and not ref.startswith("/"), "External link "+ref)
                # Generated links have at most one parent step and no URL parameters.
                target = p.parent/ref
                require(ref.count("../") <= int(p.parent!=root) and target.is_file(), f"{p.name} bad link {ref}")
            count += 1
    return count

def refuses(fn, text):
    try:
        fn()
    except ValueError as exc:
        require(text in str(exc), f"Unexpected rejection {exc}")
    else:
        raise ValueError(f"Failed to reject {text}")

def test(older,newer,archives):
    with tempfile.TemporaryDirectory(prefix="trial-",dir=HERE) as name:
        tmp=Path(name)
        first, later, repeat = [tmp/k for k in ("old","new","repeat")]
        one=build(older,archives,first)
        unchanged=sha((first/"checksums.sha256").read_bytes())
        two=build(newer,archives,later,first)
        delta=read(later/"manifest.json")["previous"]
        require(one["records"]+len(delta["added"])==two["records"],"Upgrade count")
        verify(first)
        require(sha((first/"checksums.sha256").read_bytes())==unchanged,"Changed prior release")
        links=check_links(later)
        for i in read(older)["findings"]:
            path=Path("experiments")/(i["id"]+".json")
            require((first/path).read_bytes()==(later/path).read_bytes(),"Changed original "+i["id"])
        build(newer,archives,repeat,older)
        a,b=bundle(later,tmp/"one.zip"),bundle(repeat,tmp/"two.zip")
        require(a==b,"ZIP bytes differed between parent forms")
        source=read(newer)
        rows=check_rows(source["findings"])
        table=read(later/"evidence"/"hashes.json")
        require(comparison(later,rows,source,table)["added"]==[], "Repeated import added records")
        oldrow=next(iter(rows.values()))
        refuses(lambda:check_rows([*rows.values(),oldrow]),"repeated ID")
        refuses(lambda:check_rows([dict(oldrow,updates=["BAD99999"])]),"unresolved")
        changed=dict(rows)
        changed[oldrow["id"]]=dict(oldrow,title="Intentionally altered")
        refuses(lambda:comparison(older,changed,source,table),"rewritten")
        broken=dict(table)
        archive=next(iter(read(older)["member_sha256"]))
        broken[archive]=dict(table[archive],sha256="0"*64)
        refuses(lambda:comparison(older,rows,source,broken),"Historical archive")
        with (repeat/"evidence"/archive).open("ab") as f:
            f.write(b"synthetic test modification")
        refuses(lambda:verify(repeat),"mismatch")
        return {"old":one,"new":two,"new_studies":len(delta["added"]),"html_links":links,
                "same_zip":a,"rejections":5,"synthetic":demo(),"retrieval":evaluate(later)}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("older","newer","archives"):
        p.add_argument(key,type=Path)
    args=p.parse_args()
    print(compact(test(args.older,args.newer,args.archives)))
