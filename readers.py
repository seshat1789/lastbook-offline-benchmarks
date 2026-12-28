"""Read-only comparison boundary. The build receipt and binaries are local and trusted."""
from contextlib import closing
from pathlib import Path
import struct
from standard import STD_ID,C_ID,BOX,PLACES,Standard,require,readonly,digest

MARKERS = {'original':0,'standard':STD_ID,'native':C_ID}


class Map:
    def __init__(self, path, mode='original', info=None, library=None, library_hash=None):
        require(mode in MARKERS,'Unknown national format')
        self.reader = None
        self.mode = mode
        self.db = readonly(path)
        try:
            require(self.db.execute('PRAGMA application_id').fetchone()[0]==MARKERS[mode],
                    'Unsupported or mismatched national format')
            if mode=='original':
                self.db.execute(BOX,(0,0,0,0,-1)).fetchall()
            elif mode=='standard':
                self.reader = Standard(self.db)
            else:
                from native_reader import Reader
                self.reader = Reader(self.db,info,library,library_hash)
        except BaseException:
            self.close()
            raise

    def rows(self,args,*,autocommit=False):
        require(self.db is not None,'Closed map')
        # A tile can read many pages. Hold one consistent snapshot just for this
        # call, including any page hashes. Never hold the read lock between tiles.
        if autocommit:
            return self.reader.rows(args) if self.reader else self.db.execute(BOX,args).fetchall()
        require(not self.db.in_transaction,'Reader already has a transaction')
        try:
            self.db.execute('BEGIN')
            return self.reader.rows(args) if self.reader else self.db.execute(BOX,args).fetchall()
        finally:
            if self.db.in_transaction:
                try:
                    self.db.rollback()
                except BaseException:
                    # A second interruption can abort cleanup. Drop the handle
                    # instead of returning a stale read transaction to the caller.
                    self.close()
                    raise

    def close(self):
        if self.reader:
            self.reader.close()
            self.reader = None
        if self.db:
            self.db.close()
            self.db = None

    def features(self):
        if self.mode=='standard':
            yield from self.reader.all()
            return
        require(self.mode=='native')
        from native_reader import Layer,ROW,read32
        for num in (0,1):
            with closing(Layer(self.db,num,self.reader.proofs)) as layer:
                for k in range(layer.count):
                    ix,src = layer.page(k)
                    decoded = layer.decode(k,ix,src)
                    for i in range(min(128,layer.rows-k*128)):
                        p = 32+14*i
                        a,b,c,d,z,m,ident = struct.unpack_from('<4HBBI',ix,p)
                        if a==65535:
                            codes = struct.unpack_from('<4I',ix,b)
                        else:
                            x,y = struct.unpack_from('<II',ix,(i>>5)*8)
                            codes = (x+a,x+b,y+c,y+d)
                        floats = struct.unpack('<4f',struct.pack('<4I',*(v^0x80000000 if v>=0x80000000
                                                                      else 0xffffffff-v for v in codes)))
                        off = read32(decoded,4*i)
                        rid,style,length,size = ROW.unpack_from(decoded,off)
                        off += 12
                        layername,kind,zoom = layer.styles[style]
                        require(ident==rid and z==zoom)
                        name = None
                        if length!=65535:
                            name = decoded[off:off+length].decode('utf8')
                            off += length
                        yield (*floats,z,m),(rid,layername,kind,name,zoom,decoded[off:off+size])


def verified(path,expected):
    require(path.is_file() and path.stat().st_size==expected['bytes'] and
            digest(path)==expected['sha256'],'Missing or damaged national geometry')


def open_case(source,root,info,mode,check=True):
    path = source if mode=='original' else root/(mode+'.db')
    if check:
        verified(path,info[mode])
    if mode=='native':
        from build_native import LIB
        return Map(path,mode,info[mode],root/LIB,info['library']['sha256'])
    return Map(path,mode)


def compare_all(src, candidate):
    """Match every decoded field and RTree coordinate to its source id, once each."""
    from itertools import islice
    count,lo,hi = src.execute('SELECT count(*),min(id),max(id) FROM feat').fetchone()
    require(lo>0 and hi<=0xffffffff and count==src.execute('SELECT count(*) FROM feat_idx').fetchone()[0])
    # Query the original RTree directly in batches. A bitset catches repeated IDs.
    src.execute('PRAGMA cache_size=-65536')
    seen = bytearray((hi>>3)+1) if hi<200000000 else None
    marks = set() if seen is None else None
    rows = candidate.features()
    done = 0
    while group := list(islice(rows,512)):
        ids = [r[0] for _,r in group]
        slots = ','.join('?'*len(group))
        originals = {r[0]:r for r in src.execute('SELECT id,layer,cls,name,minz,geom FROM feat WHERE id IN ('+slots+')',ids)}
        bounds = {r[0]:r[1:] for r in src.execute('SELECT id,minx,maxx,miny,maxy,minz,maxz FROM feat_idx WHERE id IN ('+slots+')',ids)}
        require(len(group)==len(originals)==len(bounds),'Duplicate or unknown ID')
        for extent,row in group:
            key = row[0]
            if seen is None:
                require(key not in marks)
                marks.add(key)
            else:
                byte,mask = key>>3,1<<(key&7)
                require(not seen[byte]&mask,'Duplicate ID')
                seen[byte] |= mask
            require(row==originals[key] and extent==bounds[key],('Feature or bounds differ',key))
        done += len(group)
        if done%1048576==0:
            print(candidate.mode,done,'rows checked',flush=True)
    require(done==count,'Lost rows')
    checks = {'features':count}
    for name,q,q0 in [('poi','SELECT * FROM poi ORDER BY id',None),('meta','SELECT * FROM meta ORDER BY key',None),
                      ('places','SELECT id,cls,name,minx,miny,minz FROM rankplace ORDER BY id',PLACES)]:
        actual = candidate.db.execute(q).fetchall()
        require(src.execute(q0 or q).fetchall()==actual,'Mismatched '+name)
        checks[name] = len(actual)
    return checks
