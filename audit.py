"""Internal agreement check for the reference reports. No decoder or private inputs."""
from pathlib import Path
import json
from bench import summary
from standard import require

ROOT = Path(__file__).resolve().parent/'evidence'
MODES = ('original','standard','native')


def read(folder,name):
    return json.loads((ROOT/folder/(name+'.json')).read_bytes())


def check(folder,expected):
    data = read(folder,'run')
    tests = read(folder,'checks')
    require(data['standard']['rows']==expected)
    for mode in MODES[1:]:
        record = read(folder,mode+'-check')
        require(record['features']==expected and record==tests['complete'][mode])
        require(record==tests['complete']['standard'])
        require(tests['offline_reopen']['mixed'][mode]==dict(edges=16,paired_order_checks=10))
        if folder=='quick':
            for reason in ('missing','truncated','same-length','unknown','other-format','interrupted','interrupted-cleanup'):
                require(mode+'-'+reason in tests['rejected'])
    if folder=='quick':
        require(len(set(tests['rejected']))==20)
    else:
        require(len(read('full','app')['cases'])==16)
        require([data[m]['bytes'] for m in MODES]==[1444458496,423833600,252837888])
    baseline = None
    for name in (['timings','autocommit'] if folder=='full' else ['timings']):
        stats = read(folder,name)
        require(len(stats['runs'])==stats['rounds']==3)
        for mode in MODES:
            for run in stats['runs']:
                passes = run[mode]['passes']
                require(len(passes)==2)
                for trial in passes:
                    rows = {k:v['rows'] for k,v in trial.items()}
                    if baseline is None:
                        baseline = rows
                    require(len(rows)==stats['boxes']==84 and rows==baseline)
                    require(sum(n==0 for n,_ in rows.values())==stats['empty'])
            require(summary(stats['runs'],mode)==stats['summary'][mode])
    print(folder,expected,'features, both candidates, all saved row digests and timing summaries agree')


if __name__=='__main__':
    check('quick',4098)
    check('full',4409630)
