"""UV21 benchmark only. Read locally generated data under a trusted build receipt."""
import ctypes as c
from collections import Counter, OrderedDict
import hashlib
import json
from pathlib import Path
import struct
import zlib

from standard import CHUNK, digest


class Reader:
    """One reader per Lastbook map handle. The map lock protects its caches."""
    def __init__(self, db, info, library, sha):
        load(library,sha)
        self.proofs = info["proofs"]
        self.layers = [Layer(db, 0, self.proofs)]
        self.db = db

    def rows(self, args):
        rows = self.layers[0].tile(*args)
        if args[4] > 8:
            if len(self.layers) == 1:
                self.layers.append(Layer(self.db, 1, self.proofs))
            rows.extend(self.layers[1].tile(*args))
        rows.sort(key=lambda row: row[0])
        return rows

    def close(self):
        for layer in self.layers:
            layer.close()
        self.layers.clear()
        self.db = None


def require(test, detail='Invalid compact page'):
    if not test:
        raise ValueError(detail)

P,I=c.c_void_p,c.c_int
def load(library, sha):
    global native,model,drop,index,geo,select
    require(digest(library)==sha,'Unrecognized local build')
    native=c.CDLL(str(Path(library).resolve()))
    def api(name,args,result=I):
        fn=getattr(native,name)
        fn.argtypes=args
        fn.restype=result
        return fn
    model=api('make_model',[P,I],P)
    drop=api('drop_model',[P],None)
    index=api('index_page',[P,P,I,I,I,I,P])
    geo=api('geo_page',[P,P,I,I,P,I,P,I,P,I])
    select=api('select_rows',[P,I,I,P,P])


def inflate(data,n,unit=1,flag=-15):
    require(0<n<=16777216 and not n%unit)
    d=zlib.decompressobj(flag)
    b=d.decompress(data,n+1)
    require(len(b)==n and d.eof and not d.unused_data)
    if unit==1:return b
    a=bytearray(n)
    size=n//unit
    for j in range(unit):
        a[j::unit]=b[j*size:(j+1)*size]
    return a

def read32(data,i):
    return struct.unpack_from('<I',data,i)[0]

class Pages:
    def __init__(self,count,limit):
        self.items=OrderedDict()
        self.limit=limit
        self.count=count
        self.used=self.peak=0
    def get(self,k):
        obj=self.items.get(k)
        if obj is not None:self.items.move_to_end(k)
        return obj
    def add(self,k,obj):
        if len(obj)>self.limit:return obj
        while self.used+len(obj)>self.limit or len(self.items)>=self.count:
            self.used-=len(self.items.popitem(last=False)[1])
        self.items[k]=obj
        self.used+=len(obj)
        self.peak=max(self.peak,self.used)
        return obj

NODE=struct.Struct('<ffffBxIH')
ROW=struct.Struct('<IHHI')
class Layer:
    def __init__(self,db,layer,proofs):
        self.db,self.layer=db,layer
        self.blocks=Pages(48,CHUNK*48)
        self.model=None
        self.stats=Counter()
        self.size,self.checks=db.execute(
            'SELECT size,checks FROM geometry_header WHERE id=?',(layer,)).fetchone()
        require((self.size,hashlib.sha256(self.checks).hexdigest())==tuple(proofs[layer]),
                'Unexpected national page index')
        self.dir=Pages(16,16*4096)
        self.tree=Pages(12,12*6144)
        self.ix=Pages(384,896*1024)
        self.gm=Pages(128,4*1024*1024)
        self.ib=c.create_string_buffer(32+30*128)
        self.gb=c.create_string_buffer(65536)
        try:self.open()
        except BaseException:
            self.close()
            raise
    def close(self):
        if self.model:drop(self.model)
        self.model=None
        self.db=None

    def read(self,off,n):
        require(0<=off and 0<n<=self.size-off)
        k,start=divmod(off,CHUNK)
        end=(off+n-1)//CHUNK
        parts=[]
        for i in range(k,end+1):
            block=self.blocks.get(i)
            if block is None:
                row=self.db.execute('SELECT payload FROM geometry_page WHERE id=?',
                                    ((self.layer << 20)+i,)).fetchone()
                require(row and isinstance(row[0],bytes) and len(row[0])<=CHUNK and
                        hashlib.sha256(row[0]).digest()==self.checks[32*i:32*i+32],
                        'Missing or damaged national geometry')
                block=self.blocks.add(i,row[0])
            parts.append(block)
        data=b''.join(parts)[start:start+n]
        require(len(data)==n)
        return data

    def open(self):
        magic,packed,size,body,payload,nd,nt,crc=struct.unpack('<4s7I',self.read(0,32))
        require(magic==b'UV21' and body+payload==self.size)
        boot=inflate(self.read(32,packed),size)
        require(zlib.crc32(boot)==crc)
        self.dirAt=32+packed
        pos=0
        def get(n):
            nonlocal pos
            pos+=n
            require(n>=0 and pos<=len(boot))
            return boot[pos-n:pos]
        magic,nhead,_,nstyles,self.count,nmodel,marker,length=struct.unpack('<4s7I',get(32))
        require(magic==b'UX21' and marker in (210001,210002) and nd==(self.count+511)//512)
        self.base=int(marker==210001)
        old=get(26*512)
        self.raw=inflate(get(nmodel),836*512)+old
        self.rows=struct.unpack_from('<Q',get(32),24)[0]
        require((self.rows+127)//128==self.count)
        head=get(nhead)
        self.styles=json.loads(get(nstyles))
        self.groups=bytes({'bldg':0,'road':1,'land':2}.get(a[0],3) for a in self.styles)
        self.first=read32(head,12)
        require(nt==(self.first+6143)//6144)
        self.upper=inflate_columns(get(length-self.first),24)
        self.dt=list(struct.iter_unpack('<II',get(8*(nd+1))))
        self.tt=struct.unpack('<%dI'%(nt+1),get(4*(nt+1)))
        self.body=body
        self.treeAt=self.dirAt+self.dt[-1][0]
        require(pos==len(boot) and self.treeAt+self.tt[-1]==body and self.dt[-1][1]==payload)
        nl=struct.unpack_from('<H',head,6)[0]
        self.root=(nl-1,*struct.unpack_from('<IH',head,26+4*nl))
        self.levels=[0]
        total=0
        for i in range(1,nl):
            self.levels.append(total)
            total+=read32(head,8+i*4)
        require(total==length)
    def branch(self,off,n):
        if off>=self.first:return self.upper[off-self.first:off-self.first+n]
        k,start=divmod(off,6144)
        part=self.tree.get(k)
        if part is None:
            a,b=self.tt[k:k+2]
            part=self.tree.add(k,inflate(self.read(self.treeAt+a,b-a),min(6144,self.first-k*6144),24))
        data=part[start:start+n]
        if len(data)<n:data+=self.branch(off+len(data),n-len(data))
        return data
    def entry(self,k):
        group,i=divmod(k,512)
        tab=self.dir.get(group)
        if tab is None:
            (a,off),(b,last)=self.dt[group:group+2]
            n=min(512,self.count-group*512)
            raw=inflate(self.read(self.dirAt+a,b-a),n*4,4)
            tab=bytearray(6*n+4)
            for j,(v,) in enumerate(struct.iter_unpack('<I',raw)):
                require(0<v&4095<v>>13)
                struct.pack_into('<IH',tab,6*j,self.body+off,v&8191)
                off+=v>>13
            require(off==last)
            struct.pack_into('<I',tab,6*n,self.body+off)
            self.dir.add(group,tab)
        return struct.unpack_from('<IHI',tab,i*6)
    def page(self,k):
        if not self.model:
            self.model=model(self.raw,len(self.raw))
            require(self.model,'bad frequencies')
            self.raw=None
        n=min(128,self.rows-128*k)
        off,v,end=self.entry(k)
        src=self.read(off,end-off)
        ix=index(self.model,src,v&4095,n,self.base,v>>12,self.ib)
        require(ix>0,('index',k,ix))
        self.stats['indexes']+=1
        return self.ib[:ix],src[v&4095:]
    def decode(self,k,ix,src):
        if src is None:
            a,v,b=self.entry(k)
            a+=v&4095
            src=self.read(a,b-a)
        require(hashlib.sha256(ix).digest()[:16]==src[:16],('binding',k))
        n=min(128,self.rows-128*k)
        blob=src[16:]
        while True:
            size=geo(self.model,ix,len(ix),n,blob,len(blob),self.groups,len(self.groups),self.gb,len(self.gb))
            if size!=-10000:break
            require(len(self.gb)<16777216)
            self.gb=c.create_string_buffer(2*len(self.gb))
        require(size>0,('geometry',k,size))
        self.stats['geometry']+=1
        return self.gb[:size]
    def ordered(self,keys):
        return sorted(keys)
    def tile(self,w,e,s,n,z):
        todo=[self.root]
        groups=set()
        while todo:
            level,start,count=todo.pop()
            if level==0:
                groups.update(range(start>>7,(start+count+127)>>7))
                continue
            branch=self.branch(self.levels[level]+24*start,24*count)
            require(len(branch)==24*count)
            for l,r,b,t,m,first,num in NODE.iter_unpack(branch):
                if m<=z and l<=e and r>=w and b<=n and t>=s:
                    todo.append((level-1,first,num))
        out=[]
        q=(c.c_double*5)(w,e,s,n,z)
        hits=(c.c_ubyte*128)()
        for k in self.ordered(groups):
            ix=self.ix.get(k)
            src=None
            if ix is None:
                ix,src=self.page(k)
                self.ix.add(k,ix)
            nh=select(ix,len(ix),min(128,self.rows-128*k),q,hits)
            require(nh>=0)
            if not nh:continue
            g=self.gm.get(k)
            if g is None:g=self.gm.add(k,self.decode(k,ix,src))
            for j in hits[:nh]:
                off=read32(g,4*j)
                rid,style,length,size=ROW.unpack_from(g,off)
                off+=12
                layer,kind,zoom=self.styles[style]
                name=None
                if length!=65535:
                    name=g[off:off+length].decode('utf8')
                    off+=length
                out.append((rid,layer,kind,name,zoom,g[off:off+size]))
        return out

def inflate_columns(data,unit):
    require(not len(data)%unit)
    a=bytearray(len(data))
    n=len(a)//unit
    for j in range(unit):a[j::unit]=data[j*n:(j+1)*n]
    return a
