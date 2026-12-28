"""Local comparison only. Creates a fresh output directory and never registers maps."""
import argparse, json, os, shutil, sqlite3, sys, tempfile, time, zlib
from pathlib import Path
from contextlib import closing
from standard import build,digest,require,readonly
from readers import open_case,compare_all,verified
from fixture import fixture
import bench, safety


def receipt(path):
    return {'bytes':path.stat().st_size,'sha256':digest(path)}


def save(path,data):
    with path.open('x',encoding='utf8') as f:
        json.dump(data,f,indent=2,sort_keys=True)
        f.write('\n')


def layers(source,root,info,kinds):
    for kind in kinds:
        t = time.perf_counter()
        with closing(open_case(source,root,info,kind)) as reader:
            elapsed = time.perf_counter()-t
            if kind=='original':
                continue
            with closing(readonly(source)) as src:
                result = compare_all(src,reader)
            print(kind,result,flush=True)
            save(root/(kind+'-check.json'),result)
            info[kind]['verified_open_seconds'] = elapsed


def make(source,de,root,compiler,stdlib):
    info = {'original':receipt(source),'delaware':receipt(de),'sqlite':sqlite3.sqlite_version,
            'zlib':zlib.ZLIB_RUNTIME_VERSION}
    if not stdlib:
        import build_native
        info['library'] = build_native.compile_reader(root,compiler)
    t = time.perf_counter()
    info['standard'] = build(source,root/'standard.db')
    info['standard']['build_seconds'] = round(time.perf_counter()-t,3)
    if not stdlib:
        t = time.perf_counter()
        info['native'] = build_native.encode(source,root)
        info['native']['build_seconds'] = round(time.perf_counter()-t,3)
    save(root/'run.json',info)
    return info


def report(source,de,root,kinds,rounds,quick,*,autocommit=False):
    info = json.loads((root/'run.json').read_bytes())
    # Only use a trusted private work directory produced by this run.
    timings = {}
    for kind in kinds:
        t = time.perf_counter()
        with closing(open_case(source,root,info,kind)):
            timings[kind] = round(1000*(time.perf_counter()-t),2)
    if quick:
        rejected = safety.check_faults(source,de,root,info,kinds)
    else:
        rejected = []
    parity = safety.restart(source,de,root,kinds)
    check = {'synthetic_ri':quick,'verified_open_ms':timings,'rejected':rejected,
             'offline_reopen':parity,'complete':{}}
    for kind in kinds[1:]:
        check['complete'][kind] = json.loads((root/(kind+'-check.json')).read_bytes())
    save(root/'checks.json',check)
    stats = bench.compare(source,root,kinds,rounds,autocommit=autocommit)
    save(root/'timings.json',stats)
    verified(source,info['original'])
    verified(de,info['delaware'])
    for k in kinds[1:]:
        verified(root/(k+'.db'),info[k])
    print('PASS',stats['boxes'],'ordered queries twice per process,',rounds,'rounds')
    for k in kinds:
        print(k,info[k]['bytes'],'bytes',stats['summary'][k])
    print('Results in',root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['quick','full'])
    parser.add_argument('--source',type=Path,help='Original Rhode Island national.sqlite')
    parser.add_argument('--delaware',type=Path,help='Optional original Delaware national.sqlite')
    parser.add_argument('--out',type=Path,required=True,help='New private scratch directory')
    parser.add_argument('--stdlib-only',action='store_true',help='No Node or compiler needed')
    parser.add_argument('--cc',help='Compiler executable path, e.g. zig, clang or gcc')
    parser.add_argument('--rounds',type=int,default=3)
    parser.add_argument('--autocommit',action='store_true',help='Time the earlier per-statement SQLite read behavior')
    args = parser.parse_args()
    require(sys.byteorder=='little' and sys.maxsize>2**32 and __debug__,'Use 64-bit little-endian Python, assertions enabled')
    quick = args.mode=='quick'
    require(1<=args.rounds<=30,'Choose 1 to 30 rounds')
    require(quick==(args.source is None),'Specify --source only in full mode')
    require(not quick or not args.delaware,'Quick mode uses generated data only')
    if not quick:
        require(args.source.is_file(),'Original national.sqlite not found')
    if args.delaware:
        require(args.delaware.is_file() and not args.delaware.samefile(args.source),'Use a distinct Delaware input')
    if not args.stdlib_only:
        require(shutil.which('node'),'Install Node 24 for the C encoder or run --stdlib-only')
    compiler = str(Path(args.cc).resolve()) if args.cc and Path(args.cc).is_file() else args.cc
    root = args.out.resolve()
    root.mkdir(parents=True,exist_ok=False)
    os.environ.update(TEMP=str(root),TMP=str(root),TMPDIR=str(root))
    tempfile.tempdir = str(root)
    sys.addaudithook(safety.offline)
    source = root/'original.db' if quick else args.source.resolve()
    de = args.delaware.resolve() if args.delaware else root/'other.db'
    if quick:
        fixture(source)
    if not args.delaware:
        fixture(de,True)
        print('Using synthetic Delaware control')
    kinds = ['original','standard'] if args.stdlib_only else ['original','standard','native']
    info = make(source,de,root,compiler,args.stdlib_only)
    layers(source,root,info,kinds)
    report(source,de,root,kinds,args.rounds,quick,autocommit=args.autocommit)


if __name__=='__main__':
    main()
