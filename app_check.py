"""Optional read-only adapter for the #610 multi-map source. No installed data is required.
Use only your own output directory and locally compiled library.
"""
from pathlib import Path
import argparse, os, sys, json, hashlib, time
from contextlib import ExitStack, closing
from bench import tile
from readers import Map, open_case,verified
from standard import require,digest
from safety import offline
from replay import save


class Adapter:
    def __init__(self,handle):
        self.handle = handle

    def execute(self,sql,params):
        require('FROM feat_idx' in sql and 'ORDER BY f.id' in sql and len(params)==5)
        if self.handle.mode=='original':
            return self.handle.db.execute(sql,params)
        return self.handle.rows(params)


def run(app,source,other,root):
    sys.addaudithook(offline)
    os.environ.update(LASTBOOK_DATA=str(root),LASTBOOK_LOCAL_AI='0',SURVIVAL_DISABLE_INDEX_WATCH='1',
                      TMP=str(root),TEMP=str(root),APPDATA=str(root),LOCALAPPDATA=str(root))
    sys.path[:0] = [str(app/'app'),str(app)]
    import server
    require(Path(server.__file__).resolve()==app/'server.py')
    require(Path(server.map_sets.__file__).resolve()==app/'engine/map_sets.py')
    info = json.loads((root/'run.json').read_bytes())
    verified(other,info['delaware'])
    keys = [(6,19,23),(7,38,47),(8,76,95),tile(-71.413,41.824,9),tile(-71.413,41.824,14),
            tile(-75.55,39.74,14),tile(-71.8,41.4,12),tile(10,52,14)]
    out = {'server':digest(app/'server.py'),'map_sets':digest(app/'engine/map_sets.py'),'cases':{}}
    with ExitStack() as stack:
        de = Adapter(stack.enter_context(closing(Map(other))))
        handles = {k:Adapter(stack.enter_context(closing(open_case(source,root,info,k))))
                   for k in ('original','standard','native') if k in info}
        for label in ('alone','mixed'):
            for z,x,y in keys:
                key = f'{label}/{z}/{x}/{y}'
                record = {}
                reference = None
                for mode,handle in handles.items():
                    # Only national geometry is under test. Other map layers and tile caches
                    # are omitted equally. Use the same upstream Python projector throughout.
                    maps = [handle] if label=='alone' else [de,handle]
                    server._map_dbs = lambda name:maps if name=='national.sqlite' else []
                    t = time.perf_counter()
                    body = server._map_tile.__wrapped__(z,x,y,'test')
                    ms = round(1000*(time.perf_counter()-t),3)
                    if reference is None:
                        reference = body
                    require(reference==body,('Different JSON',mode,key))
                    record[mode] = ms
                out['cases'][key] = dict(bytes=len(reference),sha256=hashlib.sha256(reference).hexdigest(),ms=record)
        require(out['cases']['mixed/%d/%d/%d'%keys[5]]['bytes']>19,'Delaware missing')
        require(out['cases']['alone/%d/%d/%d'%keys[4]]['bytes']>19,'Providence missing')
    save(root/'app.json',out)
    print('PASS',len(out['cases']),'matched national tile bodies with common projection')


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('app','source','delaware','out'):
        p.add_argument('--'+key,type=Path,required=True)
    opt = p.parse_args()
    run(opt.app.resolve(),opt.source.resolve(),opt.delaware.resolve(),opt.out.resolve())
