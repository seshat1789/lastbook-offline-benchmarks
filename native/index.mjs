// Trusted German IX03 pages. Lossless identifier gaps, local row permutations and ordered binary32 centers.
import assert from 'node:assert/strict';
const zz=x=>((x<<1)^(x>>31))>>>0,unzz=x=>(x>>>1)^-(x&1);
const scale=x=>31-Math.clz32(x|1);
const family=id=>id>=25506000&&id<64990000?0:id>=9224000&&id<25506000?1:id<7268000?2:3;
const diff=v=>v<2?0:v<16?1:v<512?2:v<65536?3:4;

export function indexCodec(bank,trial='joint',baseLayer=false){
 const {put,sym,take,next,start,reset,end,finish,bits,raw}=bank;
 const ids=new Uint32Array(128),mx=new Uint32Array(128),my=new Uint32Array(128);
 const width=new Uint32Array(128),height=new Uint32Array(128),z=new Uint8Array(128);
 const order=new Uint8Array(128),free=new Uint8Array(128);
 const mode=trial==='zoom';
 const code=(write,c,v)=>{if(write){put(c,v);return v}return take(c)};
 const small=(write,c,v)=>{if(write){sym(c,v);return v}return next(c)};
 const bit=(write,n,v)=>{if(write){bits(n,v);return v}return raw(n)};
 function visit(write,n){
   // Use all 32 ordered float bits for signed US origins.
   // Preserve the original tree and derive each IX03 anchor from local minima.
   let lo=0xffffffff,hi=0;
   if(write)for(let i=0;i<n;i++){lo=Math.min(lo,mx[i]);hi=Math.max(hi,mx[i]);free[i]=i}
   else for(let i=0;i<n;i++)free[i]=i;
   lo=bit(write,32,lo);
   const spread=1+code(write,0,hi-lo);
   my[0]=bit(write,32,my[0]);
   for(let j=1;j<n;j+=32){
     const stop=Math.min(n,j+32);let avg=0;
     if(write)for(let i=j;i<stop;i++)avg+=Math.min(4096,Math.abs(my[i]-my[i-1]));
     const level=small(write,1,scale(Math.ceil(avg/(stop-j))));
     for(let i=j;i<stop;i++){
       my[i]=my[i-1]+unzz(code(write,2+level,zz(my[i]-my[i-1])));
     }
   }
   let prev=0,last=0,previousID=0,group=0,c=4;
   const shift=Math.max(0,scale(spread)-5),extent=Math.min(5,Math.max(0,scale(spread)-10));
   for(let j=0;j<n;j++){
     const target=order[j];
     const gap=1+code(write,j?16+5*group+c:36,ids[target]-previousID-1);
     const id=previousID+gap;
     group=mode?(id<156000?0:id<8000000?1:id<20000000?2:3):family(id);c=diff(gap);
     const m=n-j;let rank=0;
     if(write)while(free[rank]!==target)rank++;
     // Factor the permutation into insertion ranks in the remaining slots.
     if(m>1){
       if(trial==='simple')rank=bit(write,32-Math.clz32(m-1),rank);
       else{
          const bias=m>>1,delta=rank-prev;
          let wrap=delta>=bias?delta-m:delta<-bias?delta+m:delta;
          if(m%2&&delta===bias)wrap=delta;
          const val=small(write,37+7*c+scale(m-1),zz(wrap));
          rank=prev+unzz(val);
          if(rank<0)rank+=m;
          if(rank>=m)rank-=m;
       }
     }
     const i=free[rank],dy=Math.abs(i-last);prev=rank;
     free.copyWithin(rank,rank+1,m);
     ids[i]=id;
     const zoom=small(write,72+group,z[i]);z[i]=zoom;
     const layer=group===0?0:group===1?1:group===2?2:3;
     const context=layer*6+Math.max(0,Math.min(5,(mode&&baseLayer?8:15)-zoom));
     const w=code(write,76+context,width[i]);width[i]=w;
     const span=Math.max(0,Math.min(8,scale(w)-3));
     height[i]=code(write,100+layer*9+span,height[i]);
     // Use the nearby ID's x center as a cyclic origin. No coordinate is rounded.
     const p=j&&trial!=='simple'?mx[last]-lo:0;
     let value=mx[i]-lo-p;
     if(value<0)value+=spread;
     const bucket=trial==='simple'?0:Math.min(2,c)+(dy<13?0:3);
     const upper=small(write,136+6*extent+bucket,value>>>shift);
     const x=upper*(2**shift)+bit(write,shift,value&((1<<shift)-1))+p;
     mx[i]=lo+(x<spread?x:x-spread);
     last=i;previousID=id;
   }
 }
 function encode(b,n){
   for(let i=0;i<n;i++){
     order[i]=i;
     const a=(i>>5)*8,ax=b.readUInt32LE(a),ay=b.readUInt32LE(a+4),p=i*14+32;
     const ov=b.readUInt16LE(p)===65535?b.readUInt16LE(p+2):0;
     const x=ov?b.readUInt32LE(ov):ax+b.readUInt16LE(p),y=ov?b.readUInt32LE(ov+8):ay+b.readUInt16LE(p+4);
     const w=(ov?b.readUInt32LE(ov+4):ax+b.readUInt16LE(p+2))-x;
     const h=(ov?b.readUInt32LE(ov+12):ay+b.readUInt16LE(p+6))-y;
     width[i]=w;height[i]=h;mx[i]=x+(w>>>1);my[i]=y+(h>>>1);
     z[i]=b[p+8];ids[i]=b.readUInt32LE(p+10);
   }
   order.subarray(0,n).sort((a,b)=>ids[a]-ids[b]);
   if(!ids[order[0]])return;
   for(let j=1;j<n;j++)if(ids[order[j-1]]===ids[order[j]])return;
   start(8192);visit(true,n);return finish();
 }
 function decode(bytes,n){
   reset(bytes);visit(false,n);end();
   const out=Buffer.alloc(32+30*n);
   let pos=32+14*n;
   for(let j=0;j<n;j+=32){
     let ax=0xffffffff,ay=0xffffffff,stop=Math.min(n,j+32);
     for(let i=j;i<stop;i++){
       mx[i]-=width[i]>>>1;my[i]-=height[i]>>>1;
       ax=Math.min(ax,mx[i]);ay=Math.min(ay,my[i]);
     }
     out.writeUInt32LE(ax,j>>2);out.writeUInt32LE(ay,(j>>2)+4);
     for(let i=j;i<stop;i++){
       const p=32+14*i,x=mx[i],y=my[i],w=width[i],h=height[i];
       if(x-ax>=65535||x+w-ax>65535||y+h-ay>65535){
         out.writeUInt16LE(65535,p);out.writeUInt16LE(pos,p+2);
         out.writeUInt32LE(x,pos);out.writeUInt32LE(x+w,pos+4);out.writeUInt32LE(y,pos+8);out.writeUInt32LE(y+h,pos+12);
         pos+=16;
       }else{
         out.writeUInt16LE(x-ax,p);out.writeUInt16LE(x+w-ax,p+2);
         out.writeUInt16LE(y-ay,p+4);out.writeUInt16LE(y+h-ay,p+6);
       }
       out[p+8]=z[i];out[p+9]=30;out.writeUInt32LE(ids[i],p+10);
     }
   }
   return out.subarray(0,pos);
 }
 return {encode,decode,freeze:bank.freeze,init:bank.init};
}

