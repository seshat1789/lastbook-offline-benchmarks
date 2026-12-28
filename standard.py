"""Independent stdlib baseline. Needs only Python with SQLite RTree and zlib."""
from pathlib import Path
from contextlib import closing
import hashlib, json, math, sqlite3, struct, zlib
from itertools import islice

STD_ID = 0x5A523031  # ZR01, local test marker
C_ID = 0x55563231    # UV21
PAGE = 128
CHUNK = 16128
LEAF = struct.Struct('<4fIHHI')
PREFIX = struct.Struct('<HII')
MAX_PAGE = 16 << 20
BOX = ('SELECT f.id,f.layer,f.cls,f.name,f.minz,f.geom FROM feat_idx i JOIN feat f ON f.id=i.id '
       'WHERE i.maxx>=? AND i.minx<=? AND i.maxy>=? AND i.miny<=? AND i.minz<=? ORDER BY f.id')
PLACES = ("SELECT f.id,f.cls,f.name,i.minx,i.miny,i.minz FROM feat f JOIN feat_idx i ON f.id=i.id "
          "WHERE f.layer='place' AND i.minz<=10 ORDER BY f.id")


def require(ok, why='Invalid geometry data'):
    if not ok:
        raise ValueError(why)


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def readonly(path):
    db = sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro', uri=True)
    db.execute('PRAGMA query_only=ON')
    db.execute('PRAGMA cache_size=-2048')
    return db


def support(src, db):
    # Keep the query shapes used for POIs, metadata and low-zoom place ranking.
    db.executescript('''
        CREATE TABLE poi(id INTEGER PRIMARY KEY,cls TEXT,name TEXT,lon REAL,lat REAL);
        CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE rankplace(id INTEGER PRIMARY KEY,cls TEXT,name TEXT,minx REAL,miny REAL,minz REAL);
        CREATE INDEX poi_lonlat ON poi(lon,lat);
        CREATE INDEX poi_cls ON poi(cls);
        CREATE INDEX rankplace_name ON rankplace(name);
        CREATE VIEW feat AS SELECT id,'place' AS layer,cls,name FROM rankplace;
        CREATE VIEW feat_idx AS SELECT id,minx,miny,minz FROM rankplace;
    ''')
    for table, query, width in [('poi','SELECT id,cls,name,lon,lat FROM poi',5),
                                ('meta','SELECT key,value FROM meta',2), ('rankplace', PLACES,6)]:
        db.executemany('INSERT INTO '+table+' VALUES ('+','.join(['?']*width)+')', src.execute(query))


def shuffle(raw, step):
    return b''.join(raw[i::step] for i in range(step))


def restore(raw, step):
    length, rem = divmod(len(raw), step)
    require(not rem)
    data = bytearray(len(raw))
    for k in range(step):
        data[k::step] = raw[k*length:(k+1)*length]
    return data


def write_standard(src, db):
    db.executescript('''
        CREATE VIRTUAL TABLE boxes USING rtree(id,l,r,b,t,z,m);
        CREATE TABLE page(id INTEGER PRIMARY KEY,data BLOB NOT NULL);
        CREATE TABLE styles(id INTEGER PRIMARY KEY,layer TEXT,cls TEXT,z INTEGER);
    ''')
    styles = {}
    total = number = 0
    source_rows = src.execute('SELECT count(*) FROM feat').fetchone()[0]
    # One spatial ordering per minimum zoom. A wide view never has to inflate a
    # page of street-level details. SQLite can spill the sort to temporary disk.
    survey = src.execute('SELECT minz,count(*) FROM feat_idx GROUP BY minz ORDER BY minz').fetchall()
    for z, count in survey:
        require(0 <= z <= 30 and z == int(z))
        strip = math.ceil(math.sqrt(count/PAGE))*PAGE
        cursor = src.execute('SELECT id,minx,maxx,miny,maxy,maxz FROM feat_idx WHERE minz=? '
                             'ORDER BY minx+maxx,id', (z,))
        while stripe := list(islice(cursor, strip)):
            stripe.sort(key=lambda r: (r[3]+r[4],r[0]))
            for off in range(0,len(stripe),PAGE):
                group = stripe[off:off+PAGE]
                n = len(group)
                ids = [r[0] for r in group]
                query = 'SELECT id,layer,cls,name,minz,geom FROM feat WHERE id IN ('+','.join(['?']*n)+')'
                source = {r[0]:r for r in src.execute(query, ids)}
                require(len(source)==n)
                records, names, coords = bytearray(),bytearray(),bytearray()
                for ident,l,r,b,t,maxz in group:
                    _,layer,cls,name,zoom,geom = source[ident]
                    require(zoom==z and maxz==30 and len(geom)%4==0)
                    style = styles.setdefault((layer,cls,zoom),len(styles))
                    encoded = b'' if name is None else name.encode('utf8')
                    require(len(encoded)<65535)
                    records.extend(LEAF.pack(l,r,b,t,ident,style,65535 if name is None else len(encoded),len(geom)))
                    names.extend(encoded)
                    coords.extend(geom)
                packed = (PREFIX.pack(n,len(names),len(coords))+shuffle(records,LEAF.size)
                          +names+shuffle(coords,4))
                require(len(packed)<=MAX_PAGE)
                number += 1
                db.execute('INSERT INTO page VALUES (?,?)',(number,zlib.compress(packed,6)))
                db.execute('INSERT INTO boxes VALUES (?,?,?,?,?,?,?)',
                           (number,min(a[1] for a in group),max(a[2] for a in group),
                            min(a[3] for a in group),max(a[4] for a in group),z,30))
                total += n
        print('stdlib zoom',int(z),total,'features',flush=True)
    db.executemany('INSERT INTO styles VALUES (?,?,?,?)',((v,*k) for k,v in styles.items()))
    require(total==source_rows)
    return {'pages':number,'rows':total}


def write_native(db, streams):
    db.executescript('''
        CREATE TABLE geometry_page(id INTEGER PRIMARY KEY, payload BLOB NOT NULL);
        CREATE TABLE geometry_header(id INTEGER PRIMARY KEY,size INTEGER,checks BLOB);
    ''')
    proofs = []
    for layer in (0,1):
        checks = bytearray()
        path = streams/('layer'+str(layer))
        with path.open('rb') as f:
            i = 0
            while block := f.read(CHUNK):
                db.execute('INSERT INTO geometry_page VALUES (?,?)', ((layer<<20)+i,block))
                checks += hashlib.sha256(block).digest()
                i += 1
        db.execute('INSERT INTO geometry_header VALUES (?,?,?)',(layer,path.stat().st_size,checks))
        proofs.append([path.stat().st_size,hashlib.sha256(checks).hexdigest()])
    return {'proofs':proofs}


def build(source, target, streams=None):
    target = Path(target)
    target.touch(exist_ok=False)
    with closing(readonly(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.execute('PRAGMA cache_size=-65536')
        src.execute('PRAGMA temp_store=FILE')
        src.execute('BEGIN')
        require(src.execute('PRAGMA application_id').fetchone()[0]==0,'Expected original SQLite input')
        dst.execute('PRAGMA page_size='+('16384' if streams else '4096'))
        dst.execute('PRAGMA application_id='+str(C_ID if streams else STD_ID))
        support(src,dst)
        result = write_native(dst,streams) if streams else write_standard(src,dst)
        dst.commit()
        require(dst.execute('PRAGMA quick_check').fetchall()==[('ok',)])
    return dict(result,bytes=target.stat().st_size,sha256=digest(target))


def unpack(block, styles):
    d = zlib.decompressobj()
    raw = d.decompress(block,MAX_PAGE+1)
    require(d.eof and not d.unused_data and len(raw)<=MAX_PAGE)
    n,names,size = PREFIX.unpack_from(raw)
    start = PREFIX.size
    end = start+n*LEAF.size
    require(0<n<=PAGE and end+names+size==len(raw))
    table = restore(raw[start:end],LEAF.size)
    coords = bytes(restore(raw[end+names:],4))
    p = end
    offset = 0
    for l,r,b,t,ident,style,ln,length in LEAF.iter_unpack(table):
        layer,cls,z = styles[style]
        name = None
        if ln!=65535:
            name = raw[p:p+ln].decode('utf8')
            p += ln
        yield (l,r,b,t,z,30),(ident,layer,cls,name,z,coords[offset:offset+length])
        offset += length
    require(p==end+names and offset==size)


class Standard:
    def __init__(self,db):
        self.db = db
        self.styles = db.execute('SELECT layer,cls,z FROM styles ORDER BY id').fetchall()

    def rows(self,args):
        w,e,s,n,z = args
        hits = []
        pages = self.db.execute('SELECT page.data FROM boxes JOIN page ON boxes.id=page.id '
                                'WHERE r>=? AND l<=? AND t>=? AND b<=? AND z<=?',args)
        for block, in pages:
            for (l,r,b,t,m,_),row in unpack(block,self.styles):
                if l<=e and r>=w and b<=n and t>=s and m<=z:
                    hits.append(row)
        hits.sort(key=lambda r:r[0])
        return hits

    def all(self):
        for block, in self.db.execute('SELECT data FROM page ORDER BY id'):
            yield from unpack(block,self.styles)

    def close(self):
        self.db = None
