// Static rANS with 13-bit normalized frequencies, plus up to 28 raw low bits.
// Designed for a single trusted map and a single synchronous encoder/decoder at a time.
import assert from 'node:assert/strict';
const L=1<<23,B=13,F=1<<B,NC=208;
export const modelBytes=NC*512;
export function entropy(NC=208,literal=false,block=0){
 const modelBytes=NC*512;
 const model=new Uint32Array(NC*256);
 let hist,lut,indirect;
 if(!block)lut=new Uint8Array(NC*F);
 else assert(block>=2&&block<=256&&!(block&(block-1)));
 const shift=Math.log2(block||1);
 function memory(){
    return {contexts:NC,block,base:model.byteLength,fit:hist?.byteLength||0,
      lut:lut.byteLength,head:indirect?.byteLength||0,
      retained:model.byteLength+lut.byteLength+(indirect?.byteLength||0)};
 }
 let ops=new Uint32Array(4096),sz=0,train=true,stream,state,cursor;
 function start(cap){
   if(ops.length<cap)ops=new Uint32Array(cap);
   sz=0;
 }
 function init(bytes){
   assert.equal(bytes.length,modelBytes);
   // Every aligned block entirely within one symbol points to that symbol's
   // shared uniform row. Allocate only the nonuniform rows by counting which
   // blocks have an internal cumulative-frequency boundary.
   let mixed=256,row;
   if(block){
     for(let c=0;c<NC;c++){
        let last=-1,t=0;
        for(let i=0;i<256;i++){
           if((t&(block-1))&&(t>>>shift)!==last){last=t>>>shift;mixed++}
           t+=bytes.readUInt16LE(c*512+i*2);
        }
        assert.equal(t,F);
     }
     indirect=mixed<=65536?new Uint16Array((NC*F)>>>shift):new Uint32Array((NC*F)>>>shift);
     lut=new Uint8Array(mixed*block);
     for(let i=0;i<256;i++)lut.fill(i,i*block,(i+1)*block);
     row=new Uint8Array(F);
   }
   let used=256;
   for(let c=0;c<NC;c++){
     let t=0;
     for(let i=0;i<256;i++){
       const slot=256*c+i,f=bytes.readUInt16LE(2*slot);
       assert(f>0);model[slot]=f*F+t;
       if(block)row.fill(i,t,t+f);
       else lut.fill(i,F*c+t,F*c+t+f);
       t+=f;
     }
     assert.equal(t,F);
     if(block)for(let start=0;start<F;start+=block){
        let ref=row[start];
        if(row[start+block-1]!==ref){
           ref=used++;lut.set(row.subarray(start,start+block),ref*block);
        }
        indirect[(F*c+start)>>>shift]=ref;
     }
   }
   assert.equal(used,mixed);
   train=false;
 }
 function checkSlots(){
    let tested=0;
    for(let c=0;c<NC;c++)for(let v=0;v<256;v++){
       const m=model[256*c+v],start=m&(F-1),count=m>>>B;
       for(let t=start;t<start+count;t++){
          const actual=lut[block?(indirect[(c*F+t)>>>shift]<<shift)+(t&(block-1)):c*F+t];
          if(actual!==v)throw Error('lookup discrepancy');
          tested++;
       }
    }
    assert.equal(tested,NC*F);return tested;
 }
 function freeze(){
   const bytes=Buffer.alloc(modelBytes);assert(hist);
   for(let c=0;c<NC;c++){
     const a=hist.subarray(256*c,256*c+256);let sum=0,last=0;
     const n=a.reduce((s,v)=>s+v,0)||1;
     for(let i=0;i<256;i++){
       sum+=a[i];
       const stop=i===255?F:i+1+Math.round((F-256)*sum/n);
       bytes.writeUInt16LE(stop-last,512*c+2*i);last=stop;
     }
   }
   init(bytes);return bytes;
 }
 function sym(c,v){
   if(train){if(!hist)hist=new Uint32Array(NC*256);hist[256*c+v]++;return}
   ops[sz++]=model[256*c+v];
 }
 function bits(n,v){
   if(train)return;
   while(n>B){ops[sz++]=F+(v&(F-1));v>>>=B;n-=B}
   if(n)ops[sz++]=(F+v)<<(B-n);
 }
 function put(c,v){
   if(literal===2){
     if(v<192){sym(c,v);return}
     const n=31-Math.clz32(v);
     if(n<20){sym(c,192+4*(n-7)+(v>>>(n-2))-4);bits(n-2,v&((1<<(n-2))-1));return}
     sym(c,244+n-20);bits(n,v-2**n);return;
   }
   if(literal===3){
     if(v<224){sym(c,v);return}
     const n=31-Math.clz32(v);
     sym(c,224+n);bits(n,v-2**n);return;
   }
   if(literal){
     if(v<128){sym(c,v);return}
     const n=28-Math.clz32(v);
     if(n<16){sym(c,128+8*(n-4)+(v>>>n)-8);bits(n,v&((1<<n)-1));return}
     sym(c,224+n-16);bits(n+3,v-(2**(n+3)));return;
   }
   if(v<32){sym(c,v);return}
   const n=28-Math.clz32(v);
   sym(c,32+8*(n-2)+(v>>>n)-8);
   bits(n,v&((1<<n)-1));
 }
 function finish(){
   if(train)return;
   if(checkSteps)checkSteps(sz);
   assert(sz<=ops.length);
   const b=Buffer.allocUnsafe(2*sz+4);
   let pos=b.length,x=L;
   while(sz){
    const t=ops[--sz],freq=t>>>B;
    if(!freq)throw Error('missing symbol');
    while(x>=262144*freq){b[--pos]=x;x>>>=8}
    x=(Math.floor(x/freq)<<B)+(x%freq)+(t&(F-1));
   }
   b.writeUInt32LE(x,pos-4);
   return b.subarray(pos-4);
 }
 function reset(b){stream=b;cursor=4;state=b.readUInt32LE(0)}
 function refill(){
   if(state<L){
    if(state<32768){state=(state<<16)|(stream[cursor]<<8)|stream[cursor+1];cursor+=2}
    else state=(state<<8)|stream[cursor++];
   }
 }
 function next(c){
   const t=state&(F-1),v=lut[block?(indirect[(c*F+t)>>>shift]<<shift)+(t&(block-1)):c*F+t],m=model[256*c+v];
   state=Math.imul(m>>>B,state>>>B)+t-(m&(F-1));refill();
   return v;
 }
 function raw(n){
   let a=0,i=0;
   while(n>B){a|=(state&(F-1))<<i;state>>>=B;refill();i+=B;n-=B}
   const r=B-n;
   a|=((state&(F-1))>>>r)<<i;
   state=((state>>>B)<<r)|(state&((1<<r)-1));refill();
   return a>>>0;
 }
 function take(c){
   const v=next(c);
   if(literal===2){
     if(v<192)return v;
     if(v>=244){const n=v-244+20;return ((1<<n)|raw(n))>>>0}
     const n=5+((v-192)>>2);
     return (((4+(v&3))<<n)|raw(n))>>>0;
   }
   if(literal===3){
     if(v<224)return v;
     return ((1<<(v-224))|raw(v-224))>>>0;
   }
   if(literal){
     if(v<128)return v;
     if(v>=224){const n=v-224+19;return ((1<<n)|raw(n))>>>0}
     const n=4+((v-128)>>3);
     return (((8+(v&7))<<n)|raw(n))>>>0;
   }
   if(v<32)return v;
   const shift=2+((v-32)>>3);
   return (((8+(v&7))<<shift)|raw(shift))>>>0;
 }
 function end(){if(state!==L||cursor!==stream.length)throw Error('invalid page finish')}
 let checkSteps;
 return {memory,checkSlots,start,init,freeze,sym,bits,put,finish,reset,next,raw,take,end,
   countSteps(callback){checkSteps=callback}};
}
