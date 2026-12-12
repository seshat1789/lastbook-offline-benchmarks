"""Static HTML views and Markdown entry point. All links stay inside the snapshot."""
from html import escape as esc
from pathlib import Path
from catalog import RULES
from reader import compact

def link(path, name, cls=""):
    return f'<a class="{cls}" href="{esc(path)}">{esc(name)}</a>'

def generate(root, book, cards, rows, info, emit):
    emit("style.css",(Path(__file__).parent/"style.css").read_text(encoding="utf-8"))
    emit(".nojekyll",b"")
    n = len(rows)
    rounds = info["rounds"]
    number = {k:i for i,k in enumerate(rounds,1)}
    last = len(rounds)
    checks = info["receipt_checks"]
    previous = info["previous"]
    byround = {k:[i for i,f in rows.items() if f["round"]==k] for k in rounds}
    topics = {t:[k for k,s in cards.items() if t in s["topics"]] for t in RULES}
    topics = {k:v for k,v in topics.items() if v}
    def page(path,title,description,body):
        pre = "../" if "/" in path else ""
        nav = "".join(link(pre+href, text) for href,text in
                      [("all.html","All findings"),("changes.html","Changes"),("data.html","Data & checks")])
        emit(path, f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} | Lastbook research</title>
<meta name="description" content="{esc(description)}">
<link rel="stylesheet" href="{pre}style.css"></head>
<body><a class="skip" href="#main">Skip to content</a>
<header><a href="{pre}index.html" class="brand"><svg aria-hidden="true" viewBox="0 0 34 32" width="31" height="30"><path fill="currentColor" d="M1 4h6v24H1zm9 7h6v17h-6zm9-9h6v26h-6zm9 14h5v12h-5z"/></svg>Lastbook research</a><nav>{nav}</nav></header>
<main id="main">{body}</main>
<footer><span>Independent study of Lastbook. Local review copy, {esc(info["as_of"])}.</span>
{link(pre+"METHODOLOGY.md","Methods and limits")} {link(pre+"REVIEW.md","Sharing review")}</footer></body></html>''')

    def entries(keys,pre="",detail=False):
        items=[]
        for k in keys:
            s = cards[k]
            intro = f'<p>{esc(s["finding"])}</p>' if detail else ""
            label = f'Round {number[s["round"]]}'
            if s["outcome"]:
                label = s["outcome"].capitalize()
            items.append(f'<li><span class="code">{k}</span><div>{link(pre+"experiments/"+k+".html",s["title"])}{intro}</div><span class="note">{esc(label)}</span></li>')
        return '<ul class="entries">'+"".join(items)+"</ul>" if items else "<p>No records in this selection.</p>"

    def note(s):
        return f'<p class="note">{esc(s)}</p>'

    total = max(map(len,byround.values()))
    additions = set(previous["added"]) if previous else set()
    bars = []
    for r, keys in byround.items():
        rn = number[r]
        label = f"Round {rn}, {len(keys)} findings. {book['rounds'][r]['name']}"
        marker = ' class="added"' if additions.intersection(keys) else ""
        bars.append(f'<a{marker} href="rounds/{r}.html" title="{esc(label)}" aria-label="{esc(label)}"><span>{len(keys)}</span><i style="height:{max(3,round(88*len(keys)/total))}px"></i><b>{rn}</b></a>')
    delta = link("changes.html", f"{len(additions)} new findings", "delta") if additions else ""
    graph = f'<figure><figcaption>{n} findings by round</figcaption><div class="chart" style="--cols:{min(last,26)};--narrow:{(last+1)//2 if last>19 else last}">{"".join(bars)}</div>{delta}</figure>'
    topiclinks = "".join(f'<li>{link("topics/"+t+".html",RULES[t][0])}<span>{len(keys)}</span></li>' for t,keys in topics.items())
    chosen = [k for k in ("G281","T73","A65","G257","Q39","G220","G200","G189","G176","G129","S50","N26","Q24","N11","G159") if k in rows][:6]
    if additions and not additions.intersection(chosen):
        chosen = [k for k in reversed(rows) if k in additions][:3] + chosen[:3]
    if not chosen:
        chosen=list(rows)[-5:]
    lead = ("Research on offline maps, document search and data recovery. Each finding includes its evidence, "
            "the limits of the test and links to related work.")
    section = f'''<div class="front"><div><h1>Lastbook experiments</h1>
<p class="intro">{esc(lead)}</p>
<p class="fast">{link("index.jsonl","Compact index")} {link("summaries.jsonl","Results with limits")} {link("manifest.json","Manifest")}</p></div>
{graph}</div><div class="columns"><section><h2>Selected findings</h2>{entries(chosen)}
<p>{link("all.html","Browse all "+str(n)+" records")}</p></section>
<aside><h2>Explore by topic</h2><ul class="topics">{topiclinks}</ul>
{note("A study can appear under several topics.")}</aside></div>'''
    page("index.html","Lastbook experiments",lead,section)
    for t, ids in topics.items():
        title = RULES[t][0]
        hits = sorted(ids, key=lambda k:(bool(cards[k]["outcome"]), number[rows[k]["round"]]),reverse=True)
        page("topics/"+t+".html",title,title+" in Lastbook. Evidence and limits.",
             f'<h1>{esc(title)}</h1><p class="intro">{len(ids)} studies across rounds. Topic matches include related methods and controls.</p>'+
             link(t+".jsonl","Results and limits as JSON Lines")+entries(hits,"../"))
        emit("topics/"+t+".jsonl","\n".join(compact(cards[k]) for k in hits))
    for k, ids in byround.items():
        name = book["rounds"][k]["name"]
        title = "Round "+str(number[k])
        page("rounds/"+k+".html",title+" / "+name,name,
             f'<h1>{title}</h1><p class="intro">{esc(name)}</p>'+entries(ids,"../"))
    areas = sorted({s["area"] for s in cards.values()})
    menu = "".join(link("#a"+str(x), a) for x,a in enumerate(areas))
    groups = "".join(f'<h2 id="a{x}">{esc(a)}</h2>'+entries([k for k in cards if cards[k]["area"]==a])
                     for x,a in enumerate(areas))
    page("all.html","All findings","Original areas with study IDs and lookup titles.",
         f'<h1>All {n} findings</h1><p class="intro">Find an ID or use the original research areas.</p><div class="fast">{menu}</div>'+groups)
    for k, row in rows.items():
        s = cards[k]
        rr = row["round"]
        nav = link("../rounds/"+rr+".html","Round "+str(number[rr]))+" / "+esc(row["area"])
        result = f'''<div class="note">{nav}</div><h1><span class="code">{k}</span> {esc(s["title"])}</h1>
<p class="intro">{esc(row["finding"])}</p>
<section class="limit"><h2>Limits</h2><p>{esc(row["limits"])}</p></section>'''
        meta = f'{esc(row["evidence"].capitalize())} evidence, {esc(row["confidence"])} confidence.'
        if s["outcome"]:
            meta += " Editorial reading of this test only — "+esc(s["outcome"])+"."
        result += f'<p>{meta} {link(k+".json","Original record and metrics")}</p>'
        if row.get("next_test"):
            result += "<h2>Next test proposed at the time</h2><p>"+esc(row["next_test"])+"</p>"
        if s["topics"]:
            result += '<div class="fast">'+"".join(link("../topics/"+slug+".html",RULES[slug][0]) for slug in s["topics"])+"</div>"
        related = {**{a:row.get(a,[]) for a in ("updates","replaces","depends_on","superseded_by")},**s["links"]}
        labels = {"followups":"Later studies referring to this result", "updates":"Earlier studies revisited",
                  "compare":"Compare with", "used_by":"Used by", "replaced_by":"Replaced by",
                  "depends_on":"Depends on","replaces":"Replaces","superseded_by":"Superseded by","supersedes":"Supersedes"}
        for field in ("replaced_by","superseded_by","followups","compare","updates","depends_on","used_by","replaces","supersedes"):
            ids = related.get(field)
            if ids:
                result += "<h2>"+labels[field]+"</h2><p class='fast'>"+"".join(
                    link(other+".html",other+" · "+cards[other]["title"]) for other in dict.fromkeys(ids))+"</p>"
        result += "<h2>Evidence</h2>"
        if k in checks:
            result += f'<p>Recalculate from recorded measurements with <code>python replay.py {k}</code> in the snapshot folder.</p>'
        else:
            result += note("Integrity checks only in the snapshot reader. See the archived study for original test instructions and any additional inputs.")
        if k=="G201":
            result += "<p>"+link("../reference.py","Try the adjacent-read example")+" with synthetic data.</p>"
        byarchive={}
        for ref in row["files"]:
            byarchive.setdefault(ref["archive"],[]).append(ref["member"])
        for name, members in byarchive.items():
            result += "<p>"+link("../evidence/"+name,name)+"</p><details><summary>"+str(len(members))+" referenced files</summary><ul>"+"".join("<li>"+esc(p)+"</li>" for p in members)+"</ul></details>"
        result += "<p>"+link("../evidence/hashes.json","Archive and member digests")+" · "+link("../rounds.json","Source and round notes")+"</p>"
        page(f"experiments/{k}.html",k+" / "+s["title"],row["finding"],'<article>'+result+'</article>')

    changes = "<h1>Changes in this snapshot</h1>"
    if previous:
        changes += f'<p class="intro">{previous["retained"]} prior observations preserved. {len(previous["added"])} added across {len(previous["additional_archives"])} new evidence archives.</p>'
        changes += "<h2>Added</h2>"+entries(previous["added"])
        changes += "<h2>Earlier records to revisit</h2>"+note("These records have a new reference. Its effect on earlier conclusions needs interpretation.")+entries(previous["revisit"])
    else:
        changes += "<p>Initial release without an earlier snapshot for comparison.</p>"
    page("changes.html","Changes","Additions and new links to earlier studies.",changes)

    downloads = [("index.jsonl","Short index"),("summaries.jsonl","Results, limits and links"),
                 ("schema.json","Record schema"),("manifest.json","Snapshot provenance"),("rounds.json","Source notes"),
                 ("methodology.json","Register definitions"),("METHODOLOGY.md","How to read the evidence"),
                 ("checksums.sha256","Snapshot file digests"),("evidence/hashes.json","ZIP member digests"),
                 ("reader.py","Search and verification script"),("replay.py","Measurement checks"),("reference.py","Standalone read example")]
    data = f'<h1>Data and checks</h1><p class="intro">Download individual records or use the offline reader in an extracted snapshot. All scripts here use the Python standard library.</p>'
    data += '<ul class="topics">'+"".join(f'<li>{link(p,label)}<span>{(root/p).stat().st_size:,} B</span></li>' if (root/p).exists() else f'<li>{link(p,label)}</li>' for p,label in downloads)+"</ul>"
    data += "<h2>Recalculate selected results</h2><p>Run <code>python replay.py</code> from the snapshot root. This checks recorded measurements. It does not repeat the underlying applications or hardware tests.</p>"+entries(list(checks))
    page("data.html","Data and checks","Offline readers, evidence and archived measurement checks.",'<article>'+data+'</article>')
    Q=chr(96)
    readme = f"""# Lastbook experiments

{n} observations from {last} rounds on offline vector maps, SQLite, search, setup, playback and data recovery. Independent local snapshot dated {info['as_of']}. No active support or updates are assumed.

Open [the offline site](index.html), [browse changes](changes.html) or read the [methods](METHODOLOGY.md). Read [sharing review](REVIEW.md) before any publication.

## Start with a question

""" + "\n".join(f'* [{cards[k]["title"]}](experiments/{k}.html) ({k})' for k in chosen) + f"""

## Search or verify offline

Use Python 3.10 or later from this directory. No installation or network connection is required.

{Q*3}text
python reader.py search tile scheduling --limit 3
python reader.py search completed download crash resume --suggest
python reader.py show {chosen[0]}
python reader.py files {chosen[0]}
python reader.py verify
python replay.py
python reference.py
{Q*3}

[Short index](index.jsonl) and [summaries with limits](summaries.jsonl) contain one JSON object per line. Use the record path in either file to fetch the original observation. The [manifest](manifest.json) records the source fingerprint and [schema](schema.json) describes the observations.

See the [publisher guide](publisher/README.md) to create another snapshot from a later, cumulative register.
"""
    emit("README.md",readme)
