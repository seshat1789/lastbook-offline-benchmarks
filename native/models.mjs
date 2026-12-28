import {entropy} from './entropy.mjs';
import {indexCodec} from './index.mjs';
import {geometryCodec} from './paths.mjs';
import {deflateRawSync,inflateRawSync} from 'node:zlib';
import assert from 'node:assert/strict';
export const magic='UX21',mode=key=>key==='base'?210001:210002;
export function codecs(styles,baseLayer,writing=false){
 const block=writing?0:32;
 const ib=entropy(172,false,block);
 const ix=indexCodec(ib,'zoom',baseLayer);
 const gx=geometryCodec(styles,'eqprtwnlLFCSMUG',undefined,block);
 return {ix,gx,
   freeze(){
     const index=ix.freeze(),geo=gx.freeze();
     assert.equal(index.length,172*512);assert.equal(geo.length,664*512);
     return deflateRawSync(Buffer.concat([index,geo]),{level:9});
   },
   init(payload){
     const n=(172+664)*512;
     const blob=inflateRawSync(payload,{maxOutputLength:n});
     assert.equal(blob.length,n);
     ix.init(blob.subarray(0,172*512));gx.init(blob.subarray(172*512));
   },
   check(){
     return {slots:ib.checkSlots()+gx.checkSlots(),index:ib.memory(),paths:gx.memory()};
   }
 };
}