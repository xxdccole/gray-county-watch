// Run with node tests/second-bid.cjs from the repository root.
const assert = require('node:assert/strict');
const {analyze,first,unpack,pack}=require('../second-bid/model.js');
const equal=(a,b)=>assert(Math.abs(a-b)<1e-4,a+' != '+b);
for(const n of [0,100,250,500,1000,1200.15]) for(const years of [25,50])for(const land of [7690,13850]) for(const capacity of [15,25,30])for(const span of [25,50]){
 const v={...first,extra:n,years,land,capacity,span},r=analyze(v);
 equal(r.total,160*n*years);equal(r.project,land*n*years);equal(r.per,n*land/(1200*8760*1000*capacity/100));equal(r.base,140e6/span/r.kwh);
 assert.deepEqual(unpack(pack(v)).state,v);
}
for(const ra of [0,1,2.25,3.9,5,10])for(const rb of [0,0.5,2.5,3,4])for(const years of [25,50]){
 const v={...first,mode:'two',ra,rb,years},r=analyze(v),sum=(rate,r)=>r===0?rate*years:rate*(Math.pow(1+r/100,years)-1)/(r/100);
 equal(r.total,(sum(800,rb)-sum(700,ra))*160);equal(r.totalA,sum(700,ra)*160);
 assert.deepEqual(unpack(pack(v)).state,v);
}
for(const s of ['#acres=0','#land=1','#span=12','#mode=hacked','#extra=NaN','#capacity=-5','#extra=000000x'])assert(unpack(s).invalid);
console.log('204 scenarios, 7 rejected fragments OK');
