"""Exercise refusal and coexistence on disposable files. Never write an installation."""
from contextlib import closing,ExitStack
from pathlib import Path
import sqlite3,sys,json,shutil,subprocess
from standard import digest, require, C_ID
from readers import Map, open_case,verified
from bench import tile,box,fingerprint

RI = box(tile(-71.413,41.824,14))
DE = box(tile(-75.55,39.74,14))


def union(handles,args):
    seen = set()
    rows = []
    for handle in handles:
        for row in handle.rows(args):
            if row[1:] not in seen:
                seen.add(row[1:])
                rows.append(row)
    return rows


def exercise(source,delaware,root,info,kinds):
    with ExitStack() as stack:
        old = stack.enter_context(closing(Map(source)))
        de = stack.enter_context(closing(Map(delaware)))
        control = [fingerprint(old.rows(RI)),fingerprint(de.rows(DE))]
        require(all(c[0] for c in control),'Missing positive controls')
        tests = [RI,DE,box((6,19,23)),box((8,76,95)),box(tile(10,52,14))]
        checks = {}
        for mode in kinds[1:]:
            with closing(open_case(source,root,info,mode)) as candidate:
                for query in tests:
                    require(union([candidate,de],query)==union([old,de],query))
                    require(union([de,candidate],query)==union([de,old],query))
                # Includes edge contacts, a narrow outside box and the zoom cut.
                for l,r,b,t,z in old.db.execute('SELECT minx,maxx,miny,maxy,minz FROM feat_idx LIMIT 4'):
                    for q in [(l,l,b,b,z),(r,r,t,t,z),(r+1.e-7,r+2.e-7,t,t,z),(l,r,b,t,z-1)]:
                        require(old.rows(q)==candidate.rows(q),'Edge mismatch')
            checks[mode] = {'paired_order_checks':len(tests)*2,'edges':16}
        return {'controls':control,'mixed':checks}


def check_faults(source,delaware,root,info,kinds):
    """Only for the small disposable fixture. Never mutate even its working copy."""
    rejected = []
    def expect(name,fn):
        try:
            result = fn()
        except (ValueError,OSError,sqlite3.Error):
            rejected.append(name)
        else:
            if isinstance(result,Map):
                result.close()
            raise AssertionError('Accepted '+name)
    with closing(Map(source)) as old,closing(Map(delaware)) as de:
        saved = old.rows(RI),de.rows(DE)
        require(all(saved))
        for mode in kinds[1:]:
            target = root/(mode+'.db')
            good = target.read_bytes()
            # Simulated new candidate directory. The trusted record stays unchanged.
            for failure in ('missing','truncated','same-length','unknown','other-format'):
                case = root/(mode+'-'+failure)
                case.mkdir()
                p = case/target.name
                if failure!='missing':
                    data = bytearray(good)
                    if failure=='truncated':del data[-17:]
                    if failure=='same-length':data[len(data)//2] ^= 1
                    if failure in ('unknown','other-format'):
                        data[68:72] = (123456 if failure=='unknown' else (C_ID if mode=='standard' else 0)).to_bytes(4,'big')
                    p.write_bytes(data)
                expect(mode+'-'+failure,lambda:open_case(source,case,info,mode))
                if failure in ('unknown','other-format'):
                    # Check the dispatch boundary separately from the outer file hash.
                    expect(mode+'-'+failure+'-marker',lambda:Map(p,mode))
                require((old.rows(RI),de.rows(DE))==saved)
            if mode=='native':
                from build_native import LIB
                expect('wrong-decoder',lambda:Map(target,mode,info[mode],root/LIB,'0'*64))
                case = root/'bad-block.db'
                shutil.copyfile(target,case)
                with closing(sqlite3.connect(case)) as db:
                    block = bytearray(db.execute('SELECT payload FROM geometry_page WHERE id=0').fetchone()[0])
                    block[-1] ^= 1
                    db.execute('UPDATE geometry_page SET payload=? WHERE id=0',(block,))
                    db.commit()
                expect('block-before-decoding',lambda:Map(case,mode,info[mode],root/LIB,info['library']['sha256']))
            with closing(open_case(source,root,info,mode)) as retry:
                # Abort an in-flight read. No active transaction or cached failed
                # response should survive to the subsequent attempt.
                pending = [False]
                def interrupt_once():
                    if retry.db.in_transaction and not pending[0]:
                        pending[0] = True
                        return 1
                    return 0
                retry.db.set_progress_handler(interrupt_once,1)
                try:
                    expect(mode+'-interrupted',lambda:retry.rows(RI))
                finally:
                    retry.db.set_progress_handler(None,0)
                require(pending[0] and not retry.db.in_transaction,'Aborted read retained a lock')
                require(retry.rows(RI)==saved[0] and de.rows(DE)==saved[1])
                def deny_rollback(action,op,*_):
                    if action==sqlite3.SQLITE_TRANSACTION and op=='ROLLBACK':
                        return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK
                retry.db.set_authorizer(deny_rollback)
                pending[0] = False
                retry.db.set_progress_handler(interrupt_once,1)
                expect(mode+'-interrupted-cleanup',lambda:retry.rows(RI))
                require(pending[0] and retry.db is None,'Failed cleanup must retire the handle')
            with closing(open_case(source,root,info,mode)) as clean:
                require(clean.rows(RI)==saved[0] and de.rows(DE)==saved[1])
    return rejected


def restart(source,delaware,root,kinds):
    cmd = [sys.executable,'-B',str(Path(__file__).resolve()),str(source),str(delaware),str(root),*kinds]
    return json.loads(subprocess.check_output(cmd))


def offline(event,args):
    if event in ('socket.connect','socket.getaddrinfo','socket.bind','socket.sendto'):
        raise OSError('Offline replay')


if __name__=='__main__':
    sys.addaudithook(offline)
    src,other,d = map(Path,sys.argv[1:4])
    receipt = json.loads((d/'run.json').read_bytes())
    verified(src,receipt['original'])
    verified(other,receipt['delaware'])
    print(json.dumps(exercise(src,other,d,receipt,sys.argv[4:])))
