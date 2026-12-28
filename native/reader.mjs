// Exact GX03 helpers from the TG07 research reader.
import assert from 'node:assert/strict';
export function columns(n,b){
 let pos=16+8*n;
 const rows=[];
 for(let i=0;i<n;i++){
   const style=b.readUInt16LE(16+2*i),name=b.readUInt16LE(16+2*n+2*i);
   const length=b.readUInt32LE(16+4*n+4*i);
   rows.push({style,name:name===65535?null:b.subarray(pos,pos+name),length});
   if(name!==65535)pos+=name;
 }
 for(const row of rows){row.data=b.subarray(pos,pos+row.length);pos+=row.length}
 assert.equal(pos,b.length);
 return rows;
}
const buf=Buffer.alloc(4);
function mic(v){buf.writeUInt32LE(v>=2147483648?v-2147483648:4294967295-v);return buf.readFloatLE()*1e6}
export function bounds(b,i){
 const base=(i>>5)*8,ax=b.readUInt32LE(base),ay=b.readUInt32LE(base+4);
 const p=32+14*i,ov=b.readUInt16LE(p)===65535?b.readUInt16LE(p+2):0;
 const x=mic(ov?b.readUInt32LE(ov):ax+b.readUInt16LE(p));
 const y=mic(ov?b.readUInt32LE(ov+8):ay+b.readUInt16LE(p+4));
 const hi=mic(ov?b.readUInt32LE(ov+4):ax+b.readUInt16LE(p+2));
 const top=mic(ov?b.readUInt32LE(ov+12):ay+b.readUInt16LE(p+6));
 const a=Math.round(x),b0=Math.round(y),u=Math.round(hi),v=Math.round(top);
 const phase=(z,k)=>Math.min(7,Math.max(0,Math.floor((z-k+.5)*8)));
 return {x:a,y:b0,w:u-a,h:v-b0,fx:phase(x,a),fy:phase(y,b0),fw:phase(u,hi),fh:phase(v,top)};
}
export const zz=v=>((v<<1)^(v>>31))>>>0;
export const unzz=v=>(v>>>1)^-(v&1);
export function unpack(data){
 let q=0;
 function get(){
  let b,x=0,s=0;
  do{b=data[q++];x|=(b&127)<<s;s+=7}while(b>=128);
  return unzz(x);
 }
 let count=get(),parts=[];
 for(let k=0;k<count;k++){
   let n=get(),x=new Int32Array(n),y=new Int32Array(n);
   for(let i=0;i<n;i++){x[i]=get();y[i]=get()}
   parts.push({x,y,n});
 }
 assert.equal(q,data.length);
 return parts;
}
