"""Fresh-process national row comparisons. Integrity scans are timed separately."""
import hashlib, json, math, os, platform, statistics, struct, subprocess, sys, time
from pathlib import Path
from contextlib import closing
from readers import open_case
from standard import require

HERE = Path(__file__).resolve().parent


def tile(lon,lat,z):
    n = 1<<z
    return (z,int((lon+180)/360*n),int((1-math.asinh(math.tan(math.radians(lat)))/math.pi)*n*.5))


def box(triple):
    z,x,y = triple
    n = 1<<z
    phi = lambda i: math.degrees(math.atan(math.sinh(math.pi*(1-2*i/n))))
    pad = 360/n*.04
    return (360*x/n-180-pad,360*(x+1)/n-180+pad,phi(y+1)-pad,phi(y)+pad,z)


def route():
    keys = [tile(-71.413,41.824,14), (6,19,23), (7,38,47), (6,18,24), (7,37,48), (8,76,95)]
    for lon,lat in [(-71.413,41.824),(-71.827,41.377),(-71.31,41.49),(-71.58,41.18),
                    (-71.42,42.01),(-75.55,39.74),(-72.3,41.14),(10,52)]:
        for z in [8,9,10,11,12,13,14,15,16]:
            _,x,y = tile(lon,lat,z)
            keys.extend((z,col,y) for col in ([x,x+1,x-1] if z==14 else [x]))
    return list(dict.fromkeys(keys))


def fingerprint(rows):
    # Each row has an unambiguous length prefix for its labels and its geometry.
    h = hashlib.sha256()
    for i,layer,cls,name,z,g in rows:
        meta = json.dumps([i,layer,cls,name,z],separators=(',',':'),ensure_ascii=False).encode()
        h.update(struct.pack('<II',len(meta),len(g)))
        h.update(meta)
        h.update(g)
    return [len(rows),h.hexdigest()]


def peak():
    if sys.platform=='win32':
        import ctypes as c
        class Memory(c.Structure):
            _fields_ = [('size',c.c_uint32),('faults',c.c_uint32),('peak',c.c_size_t),
                        ('other',c.c_size_t*7)]
        info = Memory()
        info.size = c.sizeof(info)
        ok = c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1),c.byref(info),info.size)
        require(ok,'Cannot read process memory')
        return info.peak
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if sys.platform=='darwin' else 1024)


def child(source,root,kind,autocommit):
    info = json.loads((root/'run.json').read_bytes())
    # The parent validates each immutable test input once, before the timed trials.
    start = time.perf_counter()
    with closing(open_case(source,root,info,kind,check=False)) as handle:
        opened = time.perf_counter()
        keys = route()
        output = {'open_ms':round(1000*(opened-start),4),'passes':[]}
        for rep in range(2):
            data = {}
            for key in keys:
                args = box(key)
                t0 = time.perf_counter()
                cpu = time.process_time()
                rows = handle.rows(args,autocommit=autocommit)
                wall = time.perf_counter()-t0
                used = time.process_time()-cpu
                if not data and not rep:
                    output['open_and_first_ms'] = round(1000*(time.perf_counter()-start),4)
                data['/'.join(map(str,key))] = dict(ms=round(wall*1000,4),cpu=round(used*1000,4),
                                                    rows=fingerprint(rows))
                del rows
            output['passes'].append(data)
        output['peak_bytes'] = peak()
    print(json.dumps(output))


def summary(runs, kind):
    items = [r[kind] for r in runs]
    median = lambda xs:round(statistics.median(xs),3)
    result = {k:median([r[k] for r in items]) for k in ('open_ms','open_and_first_ms','peak_bytes')}
    result['max_peak_bytes'] = max(r['peak_bytes'] for r in items)
    for rep,label in enumerate(['first','repeat']):
        selected = [r['passes'][rep] for r in items]
        result[label] = {'route_ms':median([sum(row['ms'] for row in trial.values()) for trial in selected]),
                         'cpu_ms':median([sum(row['cpu'] for row in trial.values()) for trial in selected])}
        for band,fn in [('wide',lambda z:z<=8),('detail',lambda z:z>8)]:
            names = [name for name,r in selected[0].items() if fn(int(name.split('/')[0])) and r['rows'][0]]
            values = sorted(row[k]['ms'] for row in selected for k in names)
            if values:
                result[label][band] = {'tiles':len(names),'median_ms':median(values),
                                     'p95_ms':values[math.ceil(.95*len(values))-1],'max_ms':values[-1],
                                     'sum_ms':median([sum(r[k]['ms'] for k in names) for r in selected])}
    return result


def compare(source,root,kinds,rounds,autocommit=False):
    runs = []
    baseline = None
    for i in range(rounds):
        group = {}
        for kind in kinds[i%len(kinds):]+kinds[:i%len(kinds)]:
            cmd = [sys.executable,'-B',str(HERE/'bench.py'),str(source),str(root),kind]
            if autocommit:
                cmd.append('--autocommit')
            output = json.loads(subprocess.check_output(cmd))
            for samples in output['passes']:
                hashes = {k:v['rows'] for k,v in samples.items()}
                if baseline is None:
                    baseline = hashes
                require(hashes==baseline,('Unexpected rows',kind,[k for k in hashes if hashes[k]!=baseline.get(k)]))
            group[kind] = output
            print('round',i+1,kind,round(sum(t['ms'] for t in output['passes'][0].values())),'ms',flush=True)
        runs.append(group)
    return {'rounds':rounds,'boxes':len(baseline),'empty':sum(n==0 for n,_ in baseline.values()),
            'autocommit':autocommit,
            'platform':platform.platform(),'python':platform.python_version(),
            'summary':{kind:summary(runs,kind) for kind in kinds},'runs':runs}


if __name__=='__main__':
    child(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],'--autocommit' in sys.argv)
