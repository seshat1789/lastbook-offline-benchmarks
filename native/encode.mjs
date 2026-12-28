// Publisher-side experiment. Read an original Lastbook database, train from it,
// and emit two temporary UV21 streams. No other input or network access.
import {DatabaseSync} from 'node:sqlite';
import {deflateRawSync,crc32} from 'node:zlib';
import {hash} from 'node:crypto';
import {writeFileSync} from 'node:fs';
import {join} from 'node:path';
import assert from 'node:assert/strict';
import {codecs} from './models.mjs';
import {makeIndex,indexPack,put} from './spatial.mjs';

const [path,dir]=process.argv.slice(2);
const db=new DatabaseSync(path,{readOnly:true});
db.exec('PRAGMA query_only=ON; PRAGMA cache_size=-98304; PRAGMA mmap_size=268435456');
function query(sql) {
    const st=db.prepare(sql);
    st.setReturnArrays(true);
    return st;
}
function u32(values,magic='') {
    const b=Buffer.alloc(magic.length+4*values.length);
    b.write(magic);
    values.forEach((v,i)=>b.writeUInt32LE(v,magic.length+4*i));
    return b;
}
function columns(data,n) {
    assert.equal(data.length%n,0);
    const b=Buffer.allocUnsafe(data.length);
    let at=0;
    for(let i=0;i<n;i++)for(let j=i;j<data.length;j+=n)b[at++]=data[j];
    return b;
}
const zip=b=>deflateRawSync(b,{level:6});
function build(layer) {
    const where=layer?'minz>8':'minz<=8';
    const rows=query('SELECT count(*) FROM feat WHERE '+where).get()[0];
    assert(rows>0 && rows<12000000);
    const raw=Buffer.alloc(rows*22);
    let off=0;
    for (const [id,l,r,b,t,z,m] of query('SELECT id,minx,maxx,miny,maxy,minz,maxz FROM feat_idx WHERE '+where).iterate()) {
        assert(id>0&&id<=4294967295&&m===30&&Number.isInteger(z)&&z>=0&&z<=m&&l<=r&&b<=t);
        for(const v of [l,r,b,t]){
            raw.writeFloatLE(v,off);
            assert.equal(raw.readFloatLE(off),v);
            off+=4;
        }
        raw[off++]=z;raw[off++]=m;raw.writeUInt32LE(id,off);off+=4;
    }
    assert.equal(off,raw.length);
    const index=makeIndex(raw);
    const first=32+4*index.readUInt16LE(6), head=index.subarray(0,first);
    const tail=index.subarray(first+raw.length), count=Math.ceil(rows/128);
    const styles=query('SELECT DISTINCT layer,cls,minz FROM feat WHERE '+where+' ORDER BY 1,2,3').all();
    const codes=new Map(styles.map((s,i)=>[JSON.stringify(s),i]));
    const fetch=new Map();
    function page(k) {
        const start=first+k*22*128,n=Math.min(128,rows-128*k);
        const leaf=index.subarray(start,start+22*n);
        const ids=Array.from({length:n},(_,i)=>leaf.readUInt32LE(i*22+18));
        if(!fetch.has(n))fetch.set(n,query('SELECT id,layer,cls,CAST(name AS BLOB),minz,geom FROM feat WHERE id IN ('+Array(n).fill('?').join(',')+')'));
        const features=new Map(fetch.get(n).all(...ids).map(r=>[r[0],r]));
        const ix=indexPack(leaf,n),table=Buffer.alloc(16+n*8),names=[],geos=[];
        hash('sha256',ix,'buffer').copy(table,0,0,16);
        for(let i=0;i<n;i++){
            const [id,kind,cls,name,z,geom]=features.get(ids[i]);
            assert(z===leaf[22*i+16] && geom.length>=4 && geom.length%4===0);
            const c=codes.get(JSON.stringify([kind,cls,z]));
            assert(c!==undefined && c<65536 && (name===null || name.length<65535));
            table.writeUInt16LE(c,16+2*i);
            table.writeUInt16LE(name===null?65535:name.length,16+2*n+2*i);
            if(name!==null)names.push(name);
            const g=Buffer.from(geom.buffer,geom.byteOffset,geom.byteLength);
            const packed=Buffer.allocUnsafe(5*(g.length/4));
            let p=0;
            const relative=g.readInt32LE(0)>0 && g.readInt32LE(4)>0;
            for(let j=0;j<g.length;j+=4){
                let value=g.readInt32LE(j);
                if(relative && (j===8 || j===12))value-=Math.round(leaf.readFloatLE(i*22+(j===8?0:8))*1e6);
                p=put(packed,p,value);
            }
            table.writeUInt32LE(p,16+4*n+4*i);
            geos.push(packed.subarray(0,p));
        }
        return {k,ix,n,gx:Buffer.concat([table,...names,...geos])};
    }
    const enc=codecs(styles,!layer,true);
    const samples=Math.min(count,layer?512:1024);
    for(let j=0;j<samples;j++){
        const p=page(Math.floor((j+.5)*count/samples));
        enc.ix.encode(p.ix,p.n);enc.gx.encode(p);
    }
    const model=enc.freeze(), dec=codecs(styles,!layer);
    dec.init(model);
    const chunks=[],dirs=[],dt=[],tt=[],nodes=[];
    let offsets=[],dataBytes=0,dirBytes=0;
    for(let k=0;k<count;k++){
        if(k%512===0)dt.push(dirBytes,dataBytes);
        const p=page(k);
        const a=enc.ix.encode(p.ix,p.n),b=enc.gx.encode(p);
        assert(a && a.length>0 && a.length<4096 && a.length+b.length<524288);
        assert(dec.ix.decode(a,p.n).equals(p.ix),'index '+k);
        assert(dec.gx.decode(p.n,p.ix,b,false).equals(p.gx),'geometry '+k);
        chunks.push(a,b);
        dataBytes+=a.length+b.length;
        offsets.push((a.length+b.length)*8192+a.length);
        if(k%512===511 || k===count-1){
            const tab=zip(columns(u32(offsets),4));
            dirs.push(tab);dirBytes+=tab.length;offsets=[];
        }
        if((k+1)%5000===0)console.log(layer,k+1,'of',count);
    }
    dt.push(dirBytes,dataBytes);
    const split=head.readUInt32LE(12);
    let treeBytes=0;
    for(let pos=0;pos<split;pos+=6144){
        tt.push(treeBytes);
        const node=zip(columns(tail.subarray(pos,Math.min(pos+6144,split)),24));
        nodes.push(node);treeBytes+=node.length;
    }
    tt.push(treeBytes);
    const stylesBuf=Buffer.from(JSON.stringify(styles));
    const ux=u32([head.length,0,stylesBuf.length,count,model.length,210001+layer,tail.length],'UX21');
    const unused=Buffer.alloc(26*512);
    for(let i=0;i<unused.length;i+=2)unused.writeUInt16LE(16,i);
    const header=Buffer.alloc(32);
    header.write('GX03');header.writeUInt32LE(128,4);header.writeUInt32LE(count,8);
    header.writeUInt32LE(stylesBuf.length,20);header.writeBigUInt64LE(BigInt(rows),24);
    const boot=Buffer.concat([ux,unused,model,header,head,stylesBuf,columns(tail.subarray(split),24),u32(dt),u32(tt)]);
    const packed=zip(boot);
    const prefix=u32([packed.length,boot.length,32+packed.length+dirBytes+treeBytes,dataBytes,dirs.length,nodes.length,crc32(boot)],'UV21');
    const out=Buffer.concat([prefix,packed,...dirs,...nodes,...chunks]);
    writeFileSync(join(dir,'layer'+layer),out,{flag:'wx'});
    console.log('layer',layer,rows,'features',out.length,'bytes');
}
try {build(0);build(1);} finally {db.close();}
