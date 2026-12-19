/* Gray County Watch • Second Bid. All amounts are in USD. No network or storage. */
'use strict';
const Lease = (() => {
  const price = {spp:0.03645, miso:0.05234, pjm:0.06030, ks:0.1521, pa:0.2100};
  const first = {acres:160, extra:100, a:700, b:800, ra:0, rb:0, years:25, capacity:25, land:7690, span:25, mode:'quick'};
  const limits = {acres:[0.01,13850],extra:[0,100000],a:[0,100000],b:[0,100000],ra:[0,20],rb:[0,20],capacity:[1,100]};
  const options = {mode:['quick','two'],years:[25,50],land:[7690,13850],span:[25,50]};
  function valid(k,v){
    if (Object.hasOwn(options,k)) return options[k].includes(v);
    const range=limits[k];
    return range && Number.isFinite(v) && v>=range[0] && v<=range[1];
  }
  function unpack(hash) {
    let v={...first}, invalid=false;
    const p=new URLSearchParams(hash.replace(/^#/,''));
    for(const k of Object.keys(first)){
      if(!p.has(k))continue;
      const s=p.get(k);
      const n=k==='mode'?s:(/^\d{1,6}(\.\d{1,2})?$/.test(s)?Number(s):NaN);
      if (valid(k,n)) v[k]=n;
      else invalid=true;
    }
    if(v.acres>v.land) invalid=true;
    return {state:invalid?{...first}:v, invalid};
  }
  function pack(v){
    const p=new URLSearchParams();
    for(const k of Object.keys(first)){
      if((v.mode==='two' && k==='extra')||(v.mode==='quick'&&['a','b','ra','rb'].includes(k)))continue;
      if(v[k]!==first[k])p.set(k,v[k]);
    }
    return p.size?'#'+p.toString():'';
  }
  function analyze(v){
    for(const k of Object.keys(first)) if(!valid(k,v[k]))throw new RangeError(k);
    if(v.acres>v.land)throw new RangeError('acres');
    const two=v.mode==='two';
    const kwh=1200 * 8760 * 1000 * (v.capacity/100);
    const original=140e6/v.span;
    const base=original/kwh;
    const rows=[];
    let totalA=0,totalB=0,difference=0;
    for(let i=0; i<v.years; i++){
      const a=two?v.a*Math.pow(1+v.ra/100,i):0;
      const b=two?v.b*Math.pow(1+v.rb/100,i):v.extra;
      const d=b-a;
      difference+=d;
      totalA+=v.acres*a;
      totalB+=v.acres*b;
      rows.push({year:i+1,a,b,amount:v.acres*d,total:difference*v.acres});
    }
    const year1=rows[0].amount;
    const delta=(rows[0].b-rows[0].a)*v.land;
    return {rows,year1,total:rows.at(-1).total,totalA,totalB,kwh,delta,per:delta/kwh,
      project:difference*v.land,base,original,perAcre:original/v.land};
  }
  return {valid,analyze,pack,unpack,limits,price,first};
})();
if (typeof module !== 'undefined') module.exports=Lease;
