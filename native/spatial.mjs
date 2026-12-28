// Fixed 32-record spatial leaves. Pages hold four consecutive leaves.
import assert from 'node:assert/strict';
const LEAF_BYTES=22,NODE_BYTES=24;
const columnNames=['minx','maxx','miny','maxy'];
function groups(entries, capacity) {
    const groupsPerStrip = Math.ceil(Math.sqrt(entries.length / capacity));
    const stripLength = groupsPerStrip * capacity;
    const stripes = [...entries].sort((a, b) => a.minx + a.maxx - b.minx - b.maxx);
    const batches = [];
    for (let first = 0; first < stripes.length; first += stripLength) {
        const stripe = stripes.slice(first, first + stripLength)
            .sort((a, b) => a.miny + a.maxy - b.miny - b.maxy);
        for (let i = 0; i < stripe.length; i += capacity) batches.push(stripe.slice(i, i + capacity));
    }
    return batches;
}

function writeBounds(buffer, offset, box) {
    for (const [i, key] of columnNames.entries()) {
        buffer.writeFloatLE(box[key], offset + i * 4);
        assert.equal(buffer.readFloatLE(offset + i * 4), box[key]);
    }
    buffer.writeUInt8(box.minz, offset + 16);
    buffer.writeUInt8(box.maxz, offset + 17);
}

function nodeFor(children, start) {
    return {
        minx: Math.min(...children.map(box => box.minx)),
        maxx: Math.max(...children.map(box => box.maxx)),
        miny: Math.min(...children.map(box => box.miny)),
        maxy: Math.max(...children.map(box => box.maxy)),
        minz: Math.min(...children.map(box => box.minz)),
        maxz: Math.max(...children.map(box => box.maxz)),
        start,
        count: children.length,
    };
}

function fullPack(original, records, capacity) {
    const start=0,end=original.length;
    const bounds = new Float32Array(4 * records);
    const zooms = new Uint8Array(2 * records);
    const ids = new Uint32Array(records);
    const indices = new Uint32Array(records);
    const order = new Uint32Array(records);
    let read = 0;
    for (let p = start; p < end; p += 22) {

        for(let i=0;i<4;i++) bounds[4*read+i]=original.readFloatLE(p+4*i);
        zooms[2*read]=original[p+16];
        zooms[2*read+1]=original[p+17];
        ids[read]=original.readUInt32LE(p+18);
        indices[read]=p;
        order[read]=read;
        read++;
    }
    assert.equal(read, records);

    console.error(`Sorting ${records} spatial entries`);
    order.sort((a, b) => bounds[a * 4] + bounds[a * 4 + 1] - bounds[b * 4] - bounds[b * 4 + 1] || ids[a]-ids[b]);
    const stripLength = Math.ceil(Math.sqrt(records / capacity)) * capacity;
    for (let first = 0; first < records; first += stripLength) {
        order.subarray(first, first + stripLength)
            .sort((a, b) => bounds[a * 4 + 2] + bounds[a * 4 + 3] - bounds[b * 4 + 2] - bounds[b * 4 + 3] || ids[a]-ids[b]);
    }

    const leaf = Buffer.allocUnsafe(records * LEAF_BYTES);
    let parents = [];
    for (let first = 0; first < records; first += capacity) {
        const end = Math.min(first + capacity, records);
        const parent = { minx: Infinity, maxx: -Infinity, miny: Infinity, maxy: -Infinity,
            minz: 255, maxz: 0, start: first, count: end - first };
        for (let i = first; i < end; i++) {
            const j = order[i];
            const at = i * LEAF_BYTES;
            const x0 = bounds[4 * j], x1 = bounds[4 * j + 1];
            const y0 = bounds[4 * j + 2], y1 = bounds[4 * j + 3];
            const z0 = zooms[2 * j], z1 = zooms[2 * j + 1];
            leaf.writeFloatLE(x0, at);
            leaf.writeFloatLE(x1, at + 4);
            leaf.writeFloatLE(y0, at + 8);
            leaf.writeFloatLE(y1, at + 12);
            leaf.writeUInt8(z0, at + 16);
            leaf.writeUInt8(z1, at + 17);
            leaf.writeUInt32LE(ids[j], at + 18);
            assert.equal(leaf.compare(original,indices[j],indices[j]+22,at,at+22),0);
            parent.minx = Math.min(parent.minx, x0);
            parent.maxx = Math.max(parent.maxx, x1);
            parent.miny = Math.min(parent.miny, y0);
            parent.maxy = Math.max(parent.maxy, y1);
            parent.minz = Math.min(parent.minz, z0);
            parent.maxz = Math.max(parent.maxz, z1);
        }
        parents.push(parent);
    }
    const levels = [leaf];
    while (parents.length > 1 || levels.length === 1) {
        const level = Buffer.allocUnsafe(parents.length * NODE_BYTES);
        const ancestors = [];
        let next = 0;
        for (const batch of groups(parents, capacity)) {
            ancestors.push(nodeFor(batch, next));
            for (const node of batch) {
                const at = next++ * NODE_BYTES;
                writeBounds(level, at, node);
                level.writeUInt32LE(node.start, at + 18);
                level.writeUInt16LE(node.count, at + 22);
            }
        }
        levels.push(level);
        parents = ancestors;
    }
    return { records, levels, root: parents[0] };
}

export function makeIndex(original){
    const start=0,end=original.length,amount=end/22;
    const packed=fullPack(original,amount,32);
    const header = Buffer.alloc(8 + 4 * packed.levels.length);
    header.write('LBIX', 0);
    header.writeUInt16LE(1, 4);
    header.writeUInt16LE(packed.levels.length, 6);
    for (const [i, level] of packed.levels.entries()) header.writeUInt32LE(level.length, 8 + i * 4);
    const root = Buffer.alloc(NODE_BYTES);
    writeBounds(root, 0, packed.root);
    root.writeUInt32LE(packed.root.start, 18);
    root.writeUInt16LE(packed.root.count, 22);
    const parts = [header, root, ...packed.levels];
    return Buffer.concat(parts);
}
export function put(buf,p,v) {
  let a=((v<<1)^(v>>31))>>>0;
  while(a>127){buf[p++]=(a&127)|128;a>>>=7}
  buf[p++]=a;return p;
}
const code=u=>u>=0x80000000?0xffffffff-u:u+0x80000000;
const original=u=>u>=0x80000000?u-0x80000000:0xffffffff-u;
export function indexPack(b,m){
  const data=Buffer.alloc(32+30*m);
  let cursor=32+14*m;
  for(let base=0;base<m;base+=32){
    let x=0xffffffff,y=0xffffffff;
    const end=Math.min(m,base+32);
    for(let i=base;i<end;i++){
      x=Math.min(x,code(b.readUInt32LE(i*22)),code(b.readUInt32LE(i*22+4)));
      y=Math.min(y,code(b.readUInt32LE(i*22+8)),code(b.readUInt32LE(i*22+12)));
    }
    data.writeUInt32LE(x,base/4);data.writeUInt32LE(y,base/4+4);
    for(let i=base;i<end;i++){
      const pos=32+i*14,off=i*22;
      const a=code(b.readUInt32LE(off)),c=code(b.readUInt32LE(off+4)),
            d=code(b.readUInt32LE(off+8)),e=code(b.readUInt32LE(off+12));
      if(a-x<65535 && c-x<=65535 && d-y<=65535 && e-y<=65535){
        data.writeUInt16LE(a-x,pos);data.writeUInt16LE(c-x,pos+2);
        data.writeUInt16LE(d-y,pos+4);data.writeUInt16LE(e-y,pos+6);
      }else{
        data.writeUInt16LE(65535,pos);data.writeUInt16LE(cursor,pos+2);
        data.writeUInt32LE(a,cursor);data.writeUInt32LE(c,cursor+4);
        data.writeUInt32LE(d,cursor+8);data.writeUInt32LE(e,cursor+12);cursor+=16;
      }
      data.writeUInt16LE(b.readUInt16LE(off+16),pos+8);
      data.writeUInt32LE(b.readUInt32LE(off+18),pos+10);
    }
  }
  return data.subarray(0,cursor);
}
