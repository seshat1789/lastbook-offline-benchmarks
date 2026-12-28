// Trusted lossless geometry page trial. Reuse the paired index, styles and original digest.
import assert from 'node:assert/strict';
import {columns,unpack,bounds,zz,unzz} from './reader.mjs';
import {entropy} from './entropy.mjs';
const bucket=x=>x<24?0:x<96?1:x<384?2:3;
const ch=x=>x>=65&&x<=90?x-64:x>=97&&x<=122?x-96:x===32?27:x>=48&&x<=57?28:x>=128?29:30;
function extrema(x,end){
 let sum=0,min=0,max=0,lo=0,hi=0;
 for(let i=1;i<end;i++){
   sum+=x[i];
   if(sum<min){min=sum;lo=i}
   if(sum>max){max=sum;hi=i}
 }
 return {sum,min,max,lo,hi};
}
function omit(x,b){
 let at=1,size=-1;
 for(let i=1+Math.min(b.lo,b.hi);i<=Math.max(b.lo,b.hi);i++){
   const v=Math.abs(x[i]);
   if(v>size){size=v;at=i}
 }
 return 2*(at-1)+Number(b.lo>b.hi);
}
function restore(x,n,key,span){
 // The missing jump separates the low and high extrema. Use the prefix and
 // suffix independently, then translate the suffix by one exact missing jump.
 const cut=1+(key>>>1),negative=key&1;
 let sum=0,a=0,b=negative?0x7fffffff:-0x7fffffff;
 for(let i=1;i<n;i++){
   if(i!==cut)sum+=x[i];
   if(i<cut)a=negative?Math.max(a,sum):Math.min(a,sum);
   else b=negative?Math.min(b,sum):Math.max(b,sum);
 }
 x[cut]=a-b+(negative?-span:span);
}
// The control uses the same section and rANS model size as ZG09.
const endings=[""," Street"," Road"," Avenue"," Drive"," Lane"," Boulevard"," Court"," Place"," Way"," Circle"," Parkway"," Trail"," Highway"," Terrace"," Plaza"," Square"," Alley"," Path"," Loop"," Expressway"," Turnpike"," Freeway"," Crossing"," Extension"," Bypass"," Run"," Row"," Point"," Pike"," Route"," Crescent"," Ridge"," Commons"," Green"," Hill"," Heights"," Grove"," Landing"," Bridge"," Walk"," East"," West"," North"," South"," Northeast"," Northwest"," Southeast"," Southwest"," NE"," NW"," SE"," SW"," Park"," State Park"," National Park"," County Park"," Center"," Community Center"," Shopping Center"," Medical Center"," Station"," School"," Elementary School"," Middle School"," High School"," University"," College"," Library"," Church"," Baptist Church"," Methodist Church"," Catholic Church"," Cemetery"," Fire Department"," Fire Station"," Hospital"," Office"," Post Office"," Airport"," Municipal Airport"," County"," Township"," City"," Village"," Beach"," Harbor"," Lake"," Pond"," River"," Creek"," Branch"," Brook"," Runoff"," Bay"," Island"," Mountain"," Valley"," Canyon"," Reservoir"," Channel"," Canal"," Falls"," Springs"," Ditch"," Fork"," Hollow"," Dam"," Meadow"," Meadows"," Woods"," Forest"," National Forest"," Preserve"," Park Road"," Hill Road"," Lake Road"," Creek Road"," Mill Road"," Main Street"," Railroad"," Railway"," Trailhead"," Building"," House"," Farm"," Club"," Golf Course"," Apartments"," Gardens"," Homes"," Inn"," Hotel"," Company"," Storage"," District"," Hall"," Memorial"," Field"," Stadium"," Museum"," Restaurant"," Market"," Store"," Bank"," School District"," Shopping Plaza"," Fitness"," Center Drive"," Station Road"].map(s=>Buffer.from(s));
let trie;
function terminal(name){
 if(!trie){
  trie=new Map();
  for(let i=1;i<endings.length;i++){
   let node=trie;
   const s=endings[i];
   for(let j=s.length-1;j>=0;j--){
    if(!node.has(s[j]))node.set(s[j],new Map());
    node=node.get(s[j]);
   }
   node.id=i;
  }
 }
 let node=trie,best=0;
 for(let j=name.length-1;j>=0;j--){
  node=node.get(name[j]);
  if(!node)break;
  if(node.id)best=node.id;
 }
 return best;
}
export function geometryCodec(styles,flags='0',monitor,block=0){
 const onward=flags.includes('a'),suffix=flags.includes('n'),sizeClass=flags.includes('v');
 const pair=flags.includes('m'),literal=flags.includes('w')?2:flags.includes('h')?3:flags.includes('b'),adapt=flags.includes('l');
 const features=new Set(flags);
 const bind=features.has('I'),partSize=features.has('L'),firstSize=features.has('F');
 const adaptive=features.has('A'),turnModel=features.has('T'),hasCurve=features.has('C');
 const building=features.has('B'),binWidth=features.has('W'),priors=features.has('R');
 let total=208;
 const reserve=(yes,n)=>yes?(total+=n)-n:0;
 const lengthsAt=reserve(partSize,4*8),edgeAt=reserve(firstSize,2*4*5);
 const angAt=reserve(adaptive,2*4*6),turnAt=reserve(turnModel,2*4*6);
 const buildAt=reserve(building,2*4*6);
 const precise=features.has('M'),maxima=features.has('U'),nearStyle=features.has('S');
 const minAt=reserve(precise,5*8),maxAt=reserve(maxima,5*8*3),styleAt=reserve(nearStyle,32);
 const motion=features.has('G'),motionAt=reserve(motion,2*12*8);
 const bank=entropy(total,literal,block);if(monitor)monitor(bank);
 const edge=flags.includes('e'),quadRoot=flags.includes('q'),project=flags.includes('p');
 const chain=flags.includes('r'),palette=flags.includes('s'),smooth=flags.includes('t');
 const {start,finish,put,sym,take,next,reset,end}=bank;
 const group=styles.map(a=>a[0]==='bldg'?0:a[0]==='road'?1:a[0]==='land'?2:3);
 const reuse=true,shapes=new Map();let older=new Int32Array(4096);
 let history=0,Xprev=new Int32Array(4096),Yprev=new Int32Array(4096);
 const recent=new Int32Array(8192);
 const styleIDs=new Int32Array(128),styleData=new Int32Array(128);
 function styleCode(write,ix,r,v){
   const c=styleOf(ix,r);if(!nearStyle)return code(write,c,v);
   const id=ix.readUInt32LE(42+r*14),i=(id>>>3)&127,prior=styleData[i];
   const known=styleIDs[i]===(id>>>3)+1;
   let style;
   if(known){
     const x=code(write,styleAt+c-1,v===prior?0:v+1);style=x?x-1:prior;
   }else style=code(write,c,v);
   styleIDs[i]=(id>>>3)+1;styleData[i]=style;return style;
 }
 function xPhase(box,upper){return (upper?box.fw:box.fx)+8*(box.x<8000000?0:box.x<12000000?1:2)}
 function yPhase(box,upper){return (upper?box.fh:box.fy)+8*(box.y<51000000?3:4)}
 function styleOf(ix,r){
   const z=ix[40+r*14];
   if(!bind)return 1+Math.min(31,z);
   const id=ix.readUInt32LE(42+r*14);
   const cls=id>=25506000&&id<64990000?0:id>=9224000&&id<25506000?1:id<7268000?2:3;
   return 1+8*cls+Math.max(0,Math.min(7,15-z));
 }
 function partOf(box,f){
    if(!partSize)return 70+f;
    const power=31-Math.clz32(Math.max(1,box.w,box.h));
    return lengthsAt+8*f+Math.max(0,Math.min(7,power-4));
 }
 function turnClass(x,y,a,b){
   const cr=Math.abs(x*b-y*a),dot=a*x+b*y;
   return cr*2<dot?1:cr<dot?2:cr*4<Math.abs(dot)*20?3:
       Math.abs(x)+Math.abs(y)<Math.abs(a)+Math.abs(b)?4:5;
 }
 function buildingClass(x,y,a,b,box){
   const ratio=430-Math.round(17*(box.y/1e6-49));
   const e=Math.abs(ratio*x*a+1000*y*b);
   const d=Math.max(1,Math.abs(660*(x*b-y*a)));
   return e*128<d?1:e*32<d?2:e*8<d?3:e*2<d?4:5;
 }
 function rankWidth(w){return w<48?0:w<128?1:w<300?2:w<900?3:4}
 function prepare(n){
   history=1;if(nearStyle)styleIDs.fill(0);
   if(palette)shapes.clear();
   if(chain&&n>older.length)older=new Int32Array(n);
   if(reuse){recent.fill(0);if(n>Xprev.length){Xprev=new Int32Array(n);Yprev=new Int32Array(n)}}
 }
 function slot(x,y){return (Math.imul(x,261531)^Math.imul(y,65521))&8191}
 function repeated(write,x,y,count,quad,f){
   const runs=[],least=priors&&!quad&&f===0?1:chain&&!quad?2:3;
   if(write)for(let i=1;i<=count-least;i++){
     let len=0,location=0;
     for(let step=-1;step<=1;step+=2){
       let k=recent[slot(step*x[i],step*y[i])];
       for(let iter=0;k&&iter<(chain?6:1);iter++){
         let q=0,r=k;
         while(i+q<count&&r>0&&r<history&&step*Xprev[r]===x[i+q]&&step*Yprev[r]===y[i+q]){q++;r+=step}
         if(q>len){len=q;location=2*(history-k)+Number(step<0)}
         if(i+q>=count||!chain)break;
         k=older[k];
       }
     }
     if(len>=least){runs.push(i,len,location);i+=len-1}
   }
   const n=code(write,count<=8?174:175,runs.length/3);
   let start=1;
   for(let j=0;j<n;j++){
    const begin=start+code(write,176,runs[3*j]-start),size=least+code(write,177,runs[3*j+1]-least);
    const loc=code(write,178,runs[3*j+2]);
    if(!write){
      runs.push(begin,size,loc);
      const step=loc&1?-1:1;
      for(let q=0,r=history-(loc>>>1);q<size;q++,r+=step){
        x[begin+q]=step*Xprev[r];y[begin+q]=step*Yprev[r];
      }
    }
    start=begin+size;
   }
   return runs;
 }
 // Paired components of the two first edges of a five-vertex building ring.
 // If their directions are perpendicular, scaled X products equal Y products.
 // The branch and all integer corrections are stored, even for irregular rings.
 function rectangle(write,box,x,y,ox,oy){
   const ax=Math.abs(x[1]),bx=Math.abs(x[2]),ay=Math.abs(y[1]),by=Math.abs(y[2]);
   const w=box.w-ox-signed(write,maxima?maxAt+xPhase(box,true):188,box.w-ox-ax-bx);
   const h=box.h-oy-signed(write,maxima?maxAt+yPhase(box,true):189,box.h-oy-ay-by);
   const q=430-Math.round(17*(box.y/1e6-49));
   const horizontal=w*w*q>h*h*1000;
   const U=horizontal?w:h,V=horizontal?h:w;
   const u=horizontal?ax:ay,v=horizontal?ay:ax;
   const signs=code(write,183,16*Number(2*u>U)+8*Number(x[1]<0)+4*Number(y[1]<0)+2*Number(x[2]<0)+Number(y[2]<0));
   // Code the coordinate on the shorter axis. Solve for the other axis to
   // avoid ambiguous roots near zero discriminant whenever possible.
   const value=code(write,179+bucket(V),v);
   const d=Math.max(0,U*U-4*value*(V-value)*(horizontal?1000/q:q/1000));
   const root=Math.round((U-Math.sqrt(d))/2);
   const m=root+signed(write,184+bucket(U),Math.min(u,U-u)-root);
   const primary=signs&16?U-m:m;
   if(!write){
      const a=horizontal?primary:value,b=horizontal?value:primary;
      x[1]=signs&8?-a:a;y[1]=signs&4?-b:b;
      x[2]=signs&2?a-w:w-a;y[2]=signs&1?b-h:h-b;
   }
 }
 // The final unclosed edge often parallels the first. Project the remaining
 // displacement onto the first edge, then encode both components exactly.
 function finalEdge(write,box,x,y,count){
   const a=x[1],b=y[1],q=430-Math.round(17*(box.y/1e6-49));
   let dx=0,dy=0;
   for(let j=1;j<count-1;j++){dx-=x[j];dy-=y[j]}
   const normal=q*a*a+1000*b*b;
   const factor=normal?(q*dx*a+1000*dy*b)/normal:0;
   const px=Math.round(a*factor),py=Math.round(b*factor);
   const j=count-1,c=190+(count>10?2:0);
   x[j]=px+signed(write,c,x[j]-px);y[j]=py+signed(write,c+1,y[j]-py);
 }
 // Similar building rings need not begin on the same vertex. Search prior
 // shapes in this section only. The decoder directly addresses the winning
 // record in the displacement history.
 function ring(write,x,y,box,count){
   const key=count+'|'+Math.round(box.w/16)+'|'+Math.round(box.h/16);
   let from=0,alignment=0,best=Infinity;
   if(write){
     const prior=shapes.get(key)||[];
     for(const base of prior){
       for(let sign=1;sign>=-1;sign-=2)for(let start=0;start<count;start++){
         let score=0,idx=start,good=true;
         for(let j=1;j<count;j++){
           const a=Math.abs(x[j]-sign*Xprev[base+idx]),b=Math.abs(y[j]-sign*Yprev[base+idx]);
           if(a>2||b>2||(score+=a+b)>=best){good=false;break}
           idx+=sign;if(idx<0)idx=count-1;else if(idx===count)idx=0;
         }
         if(good&&score<best&&score<=count+1){best=score;from=history-base;alignment=2*start+Number(sign<0)}
       }
     }
     if(prior.length===12)prior.shift();prior.push(history);shapes.set(key,prior);
   }
   const loc=code(write,202,from);
   if(!loc)return false;
   const rot=code(write,203,alignment),sign=rot&1?-1:1,base=history-loc;
   let idx=rot>>>1;
   for(let j=1;j<count;j++){
     const px=sign*Xprev[base+idx],py=sign*Yprev[base+idx];
     x[j]=px+signed(write,204+Number(count>4),x[j]-px);
     y[j]=py+signed(write,206+Number(count>4),y[j]-py);
     idx+=sign;if(idx<0)idx=count-1;else if(idx===count)idx=0;
   }
   return true;
 }
 function code(write,c,v){if(write){put(c,v);return v}return take(c)}
 function signed(write,c,v){if(write){put(c,zz(v));return v}return unzz(take(c))}
 function path(write,f,box,part,x,y,n,closed,X,Y){
   const count=n-closed;
   if(!n)return;
   const ox=signed(write,precise&&f!==4?minAt+xPhase(box,false):76+2*f,write?x[0]+X.min-(part?box.x:0):0);
   const oy=signed(write,precise&&f!==4?minAt+yPhase(box,false):77+2*f,write?y[0]+Y.min-(part?box.y:0):0);
   const quad=closed&&n===5,short=(count===2||quad)&&f!==4;
   const gap=f!==4&&count>2&&!quad&&f!==0&&count<=24;
   let ix=-1,iy=-1,wx=0,wy=0,keyX=0,keyY=0;
   if(gap){
     const u=count<=5?0:count<=10?1:count<=20?2:3;
     keyX=code(write,94+u,write?omit(x,X):0);
     keyY=code(write,98+u,write?omit(y,Y):0);
     wx=box.w-(edge?ox:0);wx-=signed(write,maxima?maxAt+40+xPhase(box,true):86,write?wx-X.max+X.min:0);
     wy=box.h-(edge?oy:0);wy-=signed(write,maxima?maxAt+40+yPhase(box,true):87,write?wy-Y.max+Y.min:0);
     ix=1+(keyX>>>1);iy=1+(keyY>>>1);
   }
   const matched=palette&&f===0&&closed&&count>=4&&count<=16&&ring(write,x,y,box,count);
   const runs=!matched&&count>=4?repeated(write,x,y,count,quad,f):null;
   const coupled=!matched&&quadRoot&&quad&&f===0&&!runs.length;
   if(coupled)rectangle(write,box,x,y,ox,oy);
   let at=0;
   for(let i=matched?count:coupled?3:1;i<count;i++){
     if(runs&&runs[at]===i){i+=runs[at+1]-1;at+=3;continue}
     if(short&&i===(quad?2:1)){
       const w=box.w-(edge?ox:0)-(quad?Math.abs(x[1]):0),h=box.h-(edge?oy:0)-(quad?Math.abs(y[1]):0);
       const u=code(write,quad?88:maxima?maxAt+80+xPhase(box,true):90,write?2*zz(w-Math.abs(x[i]))+Number(x[i]<0):0);
       const v=code(write,quad?89:maxima?maxAt+80+yPhase(box,true):91,write?2*zz(h-Math.abs(y[i]))+Number(y[i]<0):0);
       if(!write){
         x[i]=(w-unzz(u>>>1))*(u&1?-1:1);
         y[i]=(h-unzz(v>>>1))*(v&1?-1:1);
       }
       continue;
     }
     if(quad&&i===3){
       x[i]=signed(write,104,x[i]+x[1])-x[1];
       y[i]=signed(write,105,y[i]+y[1])-y[1];continue;
     }
     if(project&&f===0&&closed&&count>=6&&!(count&1)&&i===count-1){
       finalEdge(write,box,x,y,count);continue;
     }
     if(i===ix||i===iy){
       if(i!==ix)x[i]=signed(write,106,x[i]);
       if(i!==iy)y[i]=signed(write,107,y[i]);
       continue;
     }
     if(i===1||i-1===ix||i-1===iy){
       if(firstSize&&f!==4){
         const u=edgeAt+5*f;
         x[i]=signed(write,u+rankWidth(box.w),x[i]);
         y[i]=signed(write,u+20+rankWidth(box.h),y[i]);continue;
       }
       const start=sizeClass&&i===1&&f!==4;
       x[i]=signed(write,start?208+4*Number(f!==0)+bucket(box.w):108+f,x[i]);
       y[i]=signed(write,start?216+4*Number(f!==0)+bucket(box.h):113+4*f+bucket(Math.abs(x[i])),y[i]);continue;
     }
     // Right-angle turns for buildings and local tangent continuation for other paths.
     // The integer scale approximates cos(latitude)^2 in thousandths.
     let a=x[i-1],b=y[i-1];
     if(f===0){
       const tmp=a;
       a=-b*1000;
       b=tmp*(430-Math.round(17*(box.y/1e6-49)));
     }
     const swap=Math.abs(b)>Math.abs(a),u=swap?y:x,v=swap?x:y;
     const r=swap?b:a,t=swap?a:b;
     const glide=smooth&&f!==0&&i>=3&&i-2!==ix&&i-2!==iy&&
       4*Math.abs(a*y[i-2]-b*x[i-2])<a*x[i-2]+b*y[i-2];
     if(pair&&glide&&Math.abs(a-x[i-2])+Math.abs(b-y[i-2])<=6){
        const dx=zz(x[i]-a),dy=zz(y[i]-b);
        const packed=code(write,69,dx<11&&dy<11?1+dx*11+dy:0);
        if(packed){x[i]=a+unzz(Math.floor((packed-1)/11));y[i]=b+unzz((packed-1)%11);continue}
     }
     const previous=Math.abs(x[i-1])+Math.abs(y[i-1]);
     const delta=glide?r:0,direction=onward&&r<0?-1:1;
     let prevBucket=bucket(previous);
     let cu=(glide?194:133+4*f)+prevBucket,cv=0,addition=0;
     if(motion){
        let key=0;
        if(i>=3&&i-2!==ix&&i-2!==iy){
          const x0=x[i-2],y0=y[i-2],x1=x[i-1],y1=y[i-1];
          const unit=Math.max(1,Math.abs(x0)+Math.abs(y0));
          const scale=Math.max(1,previous);
          const turn=Math.abs(x0*y1-y0*x1)/(unit*scale);
          const dot=x0*x1+y0*y1,contrast=unit>scale*3||scale>unit*3;
          key=contrast?5:dot<0?4:turn<.02?1:turn<.11?2:3;
        }
        if(glide)key+=6;
        cu=motionAt+key*8+Math.max(0,Math.min(7,31-Math.clz32(Math.max(previous,1))-3));
        cv=motionAt+96+key*8;
     }else if(adaptive&&glide){
        const err=Math.abs(x[i-1]-x[i-2])+Math.abs(y[i-1]-y[i-2]);
        const ratio=err*16;
        const key=ratio<previous?0:ratio<previous*3?1:ratio<previous*7?2:ratio<previous*12?3:ratio<previous*24?4:5;
        cu=angAt+key*4+prevBucket;cv=angAt+24+key*4;
     }else if(turnModel&&f!==0&&!glide){
        const key=i<3||i-2===ix||i-2===iy?0:turnClass(x[i-1],y[i-1],x[i-2],y[i-2]);
        cu=turnAt+key*4+prevBucket;cv=turnAt+24+key*4;
     }else if(building&&f===0){
        const key=i===2?0:buildingClass(x[i-1],y[i-1],x[i-2],y[i-2],box);
        cu=buildAt+key*4+prevBucket;cv=buildAt+24+key*4;
     }
     u[i]=delta+direction*signed(write,cu,direction*(u[i]-delta));
     if(hasCurve&&glide&&r&&u[i-2]){
       const shift=t-u[i-1]*v[i-2]/u[i-2];
       if(Math.abs(r-u[i-2])<0.25*Math.abs(r))addition=0.75*shift*u[i]/r;
     }
     const pred=r===0?0:Math.round(t*u[i]/r+addition);
     const scale=motion?Math.max(0,Math.min(7,31-Math.clz32(Math.max(1,Math.abs(u[i]-delta)))-2)):adapt&&glide?bucket(4*Math.abs(u[i]-r)):bucket(Math.abs(u[i]));
     v[i]=signed(write,(cv||(glide?198:153+4*f))+scale,v[i]-pred)+pred;
   }
   if(!write){
     if(gap){restore(x,count,keyX,wx);restore(y,count,keyY,wy)}
     X=extrema(x,count);Y=extrema(y,count);
     if(closed){x[n-1]=-X.sum;y[n-1]=-Y.sum}
     x[0]=ox-X.min+(part?box.x:0);y[0]=oy-Y.min+(part?box.y:0);
   }
   if(reuse)for(let i=1;i<(chain||palette?n:count);i++){
     if(write){
       const loc=slot(x[i],y[i]);
       if(chain)older[history]=recent[loc];
       recent[loc]=history;
     }
     Xprev[history]=x[i];Yprev[history++]=y[i];
   }
 }
 function encode({n,ix,gx,order}){
   prepare(gx.length);
   start(5*gx.length+4096);
   put(0,gx.length);
   const list=columns(n,gx),names=new Map();
   for(let i=0;i<n;i++){
     const {style,name,data}=list[i],r=order?order[i]:i,box=bounds(ix,r),f=group[style],zoom=ix[40+r*14];
     styleCode(true,ix,r,style);
     if(name===null)put(33+f,0);
     else{
       const tag=name.toString('latin1'),prev=names.get(tag);
       if(prev!==undefined)put(33+f,i-prev);
       else{
        put(33+f,128+name.length);let q=0;
        const tail=suffix?terminal(name):0;
        if(suffix)sym(37,tail);
        for(let l=0;l<name.length-endings[tail].length;l++){const v=name[l];sym(38+q,v);q=ch(v)}
       }
       names.set(tag,i);
     }
     const parts=unpack(data),multi=parts.length!==1;
     if(multi){put(partOf(box,f),0);put(75,parts.length)}
     for(let j=0;j<parts.length;j++){
       const {n:m,x,y}=parts[j],X=extrema(x,m),Y=extrema(y,m);
       const closed=m>1&&!X.sum&&!Y.sum;
       put(multi?74:partOf(box,f),1+2*m+Number(closed));
       path(true,multi?4:f,box,j,x,y,m,closed,X,Y);
     }
   }
   const packed=finish();
   if(packed)return Buffer.concat([gx.subarray(0,16),packed]);
 }
 let scratchX=new Int32Array(4096),scratchY=new Int32Array(4096);
 function decode(n,ix,bytes,direct=false,order){
   const bare=direct&&order!==undefined;
   reset(bare?bytes:bytes.subarray(16));
   const dst=Buffer.alloc(take(0));if(!bare)bytes.copy(dst,0,0,16);
   prepare(dst.length);
   let pos=16+8*n;
   const out=direct?new Int32Array(dst.length-16-8*n):Buffer.allocUnsafe(dst.length),names=[];
   const styles=direct?new Uint16Array(n):null,offsets=direct?new Uint32Array(n+1):null;
   let at=0;
   function write(v){
    if(direct){out[at++]=v;return}
    let u=zz(v);
    while(u>=128){out[at++]=128|(u&127);u>>>=7}
    out[at++]=u;
   }
   for(let i=0;i<n;i++){
     const r=order?order[i]:i,style=styleCode(false,ix,r,0),f=group[style],box=bounds(ix,r);
     dst.writeUInt16LE(style,16+i*2);
     const tag=take(33+f),begin=pos;
     if(tag>=128){
       let q=0;
       const tail=suffix?next(37):0;
       for(let j=0;j<tag-128-endings[tail].length;j++){const v=next(38+q);dst[pos++]=v;q=ch(v)}
       if(tail){endings[tail].copy(dst,pos);pos+=endings[tail].length}
     }else if(tag){const prev=names[i-tag];prev.copy(dst,pos);pos+=prev.length}
     dst.writeUInt16LE(tag?pos-begin:65535,16+2*n+2*i);
     names.push(dst.subarray(begin,pos));
     const start=at,t=take(partOf(box,f)),parts=t?1:take(75);
     write(parts);
     for(let j=0;j<parts;j++){
       const kind=(t||take(74))-1,m=kind>>>1,closed=kind&1;
       if(m>scratchX.length){scratchX=new Int32Array(m);scratchY=new Int32Array(m)}
       path(false,t?f:4,box,j,scratchX,scratchY,m,closed);
       write(m);for(let l=0;l<m;l++){write(scratchX[l]);write(scratchY[l])}
     }
     if(direct){styles[i]=style;offsets[i]=start}
     dst.writeUInt32LE(at-start,16+4*n+4*i);
   }
   end();
   if(direct){
    assert(at<=out.length);offsets[n]=at;
    for(let i=0;i<n;i++)names[i]=dst.readUInt16LE(16+2*n+2*i)===65535?null:names[i].toString('utf8');
    return {vec:out,offsets,styles,names,memo:new Array(n),memoBytes:0,size:out.byteLength+offsets.byteLength+styles.byteLength};
   }
   assert.equal(pos+at,dst.length);out.copy(dst,pos,0,at);return dst;
 }
 function decodeSection(n,ix,bytes,order){return decode(n,ix,bytes,true,order)}
 return {memory:bank.memory,checkSlots:bank.checkSlots,encode,decode,decodeSection,freeze:bank.freeze,init:bank.init};
}
