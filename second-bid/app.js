'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const one = s => document.querySelector(s);
  const all = s => [...document.querySelectorAll(s)];
  const write = (id,t) => {$(id).textContent=t};
  const calculator=!!$('lease');
  const pretty=(n,min=0,max=min)=>n.toLocaleString('en-US',{minimumFractionDigits:min,maximumFractionDigits:max});
  const dollars=(n,dec=0)=> (n<0&&Math.abs(n)>=0.5/10**dec?'−':'')+'$'+pretty(Math.abs(n),dec);
  const cash=n=>dollars(n, Math.abs(n-Math.round(n))<0.0049?0:2);
  let state, invalid=false, unit='kwh', prev;
  const canonical=one('link[rel=canonical]').href;
  const url=()=> canonical+(calculator && $('include').checked && !invalid?Lease.pack(state):'');
  function updateURL(){ $('url').value=url();write('copied',''); }
  $('share').onclick=()=>{
    $('include').checked=false;
    $('shareChoice').hidden=!calculator||invalid;
    write('shareDesc',calculator?'The standard link opens the public example. If you include your figures, anyone with the link can read them.':'Share the project documents, sources and calculations.');
    updateURL();$('native').hidden=typeof navigator.share!=='function';$('shareBox').showModal();
  };
  $('include').onchange=updateURL;
  $('dismiss').onclick=()=>$('shareBox').close();
  $('copy').onclick=async()=>{
    try{ await navigator.clipboard.writeText(url());write('copied','Link copied.'); }
    catch{ $('url').focus();$('url').select();let copied=false;try{copied=document.execCommand('copy')}catch{}
      write('copied',copied?'Link copied.':'Select and copy the link above.'); }
  };
  $('native').onclick=async()=>{
    try{await navigator.share({url:url(),title:document.title});}catch(e){if(e.name!=='AbortError') write('copied','Copy the link to share it.');}
  };
  all('.print').forEach(b=>b.onclick=()=>window.print());
  if(!calculator) return;
  const closeZero=x=>Math.abs(x)<1e-7?0:x;
  function graph(m){
    const ys=[0,...m.rows.map(r=>closeZero(r.total))],lo=Math.min(0,...ys),hi=Math.max(0,...ys);
    const y=v=>hi===lo?93:93-((v-lo)/(hi-lo))*78;
    const path=ys.map((v,i)=>[5+490*i/state.years,y(v)]);const points=path.map(p=>p.join(',')).join(' ');
    
    $('plot').innerHTML='<svg viewBox="0 0 500 104" preserveAspectRatio="none" aria-hidden="true">'+
      '<defs><linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#f5ce7d" stop-opacity=".35"/><stop offset="100%" stop-color="#f5ce7d" stop-opacity=".02"/></linearGradient></defs>'+
      [15,54,93].map(h=>'<path d="M5 '+h+'H495" stroke="#a0beaa" stroke-opacity=".26" stroke-dasharray="3 5"/>').join('')+
      '<path d="M5 '+y(0)+'H495" stroke="#abc4b3" stroke-width="1"/>'+
      '<polygon points="5,'+y(0)+' '+points+' 495,'+y(0)+'" fill="url(#shade)"/>'+
      '<polyline fill="none" points="'+points+'" stroke="#f6cc73" stroke-width="3.5" stroke-linejoin="round"/>'+
      '<circle cx="495" cy="'+path.at(-1)[1]+'" r="4.7" fill="#ffdc8f"/></svg>'+
      '<div><span>Year 0</span><span>Cumulative difference</span><span>Year '+state.years+'</span></div>';
  }
  function bars(m){
    const prices=[['Estimated rent',m.base,'#d8830d'],['SPP North',Lease.price.spp,'#288359'],['MISO Indiana',Lease.price.miso,'#127cb3'],['PJM Western',Lease.price.pjm,'#127cb3'],['Kansas homes',Lease.price.ks,'#714287'],['Pennsylvania homes',Lease.price.pa,'#aa4336']];
    const max=Math.max(...prices.map(p=>p[1]));
    $('bench').innerHTML=prices.map(([name,p,c],i)=>{
      const u=unit==='kwh'?dollars(p,i===0?6:i<4?5:4):dollars(p*1000,2);
      const x=p/m.base,number=i===0?'1':pretty(x,x<1?2:0);
      return '<div class="line"><span>'+name+'</span><div class="rail"><div style="width:'+(100*p/max)+'%;background:'+c+'"></div></div><b>'+u+'</b><small>'+number+'×</small></div>';
    }).join('');
  }
  function refresh(){
    const two=state.mode==='two', long=state.years===50;
    all('[data-key]').forEach(b=>b.setAttribute('aria-pressed',String(state[b.dataset.key]===b.dataset.value||state[b.dataset.key]===Number(b.dataset.value))));
    $('extra').closest('label').hidden=two;
    $('quick').classList.toggle('full',two);
    $('two').hidden=!two;$('presets').hidden=two;
    $('land').value=state.land;$('span').value=state.span;
    write('termHint',long?'Assumes a 25-year renewal with the same rent terms and any annual increases continuing.':'The 50-year option assumes a renewal on the same terms.');
    const keys=['acres',...(two?['a','b','ra','rb']:['extra']),'capacity'];
    for(const key of Object.keys(Lease.limits)) $(key).removeAttribute('aria-invalid');
    let err='';
    for(const k of keys){
      const input=$(k),s=input.value.trim(),n=/^(?:\d+|\d{1,3}(?:,\d{3})+)(\.\d{0,2})?$/.test(s)?Number(s.replaceAll(',','')):NaN;
      const [min,max]=Lease.limits[k],cap=k==='acres'?state.land:max;
      if(!Lease.valid(k,n)||n>cap){
        input.setAttribute('aria-invalid','true');
        const name=input.closest('label').firstChild.textContent;
        err=err||name+' must be between '+pretty(min,0,2)+' and '+pretty(cap)+' with up to two decimals.';
      }else state[k]=n;
    }
    invalid=!!err;
    $('error').hidden=!invalid;write('error',err);
    $('export').disabled=invalid;
    document.body.classList.toggle('invalid',invalid);
    all('[data-preset]').forEach(b=>b.setAttribute('aria-pressed',!invalid&&state.extra===Number(b.dataset.preset)));
    $('goResult').hidden=invalid||!two;
    if(invalid){write('total','—');write('formula',err);write('rentHead','Check your inputs');return;}
    const m=prev=Lease.analyze(state);
    const {acres,extra,years,capacity,land,span}=state;
    const total=closeZero(m.total);
    write('rentHead',(two?'Bid B minus Bid A':'Extra rent')+' over '+years+' years');
    write('total',cash(total));
    $('total').classList.toggle('compact',$('total').textContent.length>11);
    write('formula',two?(total===0?'The offers pay the same total.':(total>0?'Bid B':'Bid A')+' pays more over the full term.') :pretty(acres,0,2)+' acres × '+cash(extra)+' per acre × '+years+' years');
    write('l1',two?'Bid A total':'Extra each year');write('t1',cash(two?m.totalA:m.year1));
    write('l2',two?'Bid B total':long?'First 25 years':'With 25-year renewal');write('t2',cash(two?m.totalB:m.year1*(long?25:50)));
    graph(m);
    const switchAt=two && m.rows.find(r=>closeZero(r.total)*closeZero(m.year1)<0);
    const intro=switchAt?'Bid '+(switchAt.total>0?'B':'A')+' pulls ahead in cumulative rent in year '+switchAt.year+'. ':'';
    write('gross',two?intro+'In year one, B minus A is '+cash(m.year1)+'. Totals are before taxes and inflation.':'Gross rent before taxes and inflation. The extra payment stays flat.');
    const area=pretty(land)+' '+(land===7690?'fenced':'participating solar')+' acres';
    write('explain','Across all '+area+', the first-year change in rent'+(two?' (Bid B minus Bid A)':'')+' is '+cash(m.delta)+'. We spread it over '+pretty(m.kwh)+' kWh of estimated annual generation.');
    write('pt',two?'Project rent difference':'Extra project rent');
    write('proj',cash(m.project));write('projectNote','Over '+years+' years, all '+pretty(land)+' acres');
    write('per',dollars(m.per,6));write('perNote','Year one · '+dollars(m.per*1000,3)+' per MWh');
    write('sharePct',pretty(m.per/Lease.price.spp*100,Math.abs(m.per)>0&&Math.abs(m.per/Lease.price.spp)<0.001?3:2)+'%');
    // KiloCost, Kansas residential averages, Oct 2025–Sep 2026. Use the reported bill
    // because the published usage and retail price are rounded independently.
    const startingBill=138.29, costForUsage=m.per*909;
    const revisedBill=startingBill+costForUsage;
    const direction=costForUsage<0?'less':'more';
    const monthlyChange=dollars(Math.abs(costForUsage),2)+' '+direction+' a month';
    const newBill=dollars(revisedBill,2);
    const unchanged=newBill===dollars(startingBill,2);
    write('billAfter',revisedBill<0?'—':newBill);
    write('home',revisedBill<0?'Outside the example’s range':unchanged?'No change to the nearest cent':monthlyChange+' if fully passed on');
    const higher=costForUsage>0;
    write('billQuestion',higher?'How much more would the developer pay in land rent to generate that same 909 kWh?':'How would that change your monthly electric bill?');
    write('billAssumption',higher?'Say your electric bill is $138.29 a month. Suppose all your electricity came from Thresher and your utility passed every penny of the higher land rent on to you.':'Say your electric bill is $138.29 a month. Suppose all your electricity came from Thresher and your utility passed the full difference in land rent on to you.');
    const cents=Math.round(Math.abs(costForUsage)*100);
    const amount=cents<100?cents+(cents===1?' cent':' cents'):dollars(Math.abs(costForUsage),2);
    const billIntro=two?'Comparing Bid B with Bid A in the first year, ':'If the developer paid landowners another '+cash(extra)+' an acre each year, ';
    let result=billIntro+'your monthly bill would go from '+dollars(startingBill,2)+' to '+newBill+'. That’s '+amount+' '+direction+' a month for you and '+cash(Math.abs(m.delta))+' '+direction+(two?' in the first year':' a year')+' for landowners as a whole.';
    if(unchanged) result='Your bill would stay at '+newBill+' to the nearest cent.';
    if(revisedBill<0) result='The savings would exceed the entire starting bill, so this example cannot give a realistic monthly total.';
    write('billExample',result);
    write('settingText',pretty(land)+' acres · '+capacity+'% capacity factor');
    write('modeled','At '+capacity+'% capacity factor, annual generation is '+pretty(m.kwh)+' kWh. Spreading $140 million over '+span+' years gives '+cash(m.original)+' a year, equivalent to '+dollars(m.perAcre,2)+' per acre or '+dollars(m.base,6)+' per kWh.');
    bars(m);
  }
  function fill(s){
    state={...s};autofill=s.mode==='quick';
    for(const k of Object.keys(Lease.limits))$(k).value=state[k];
    refresh();
  }
  let autofill=true;
  all('[data-key]').forEach(b=>b.onclick=()=>{
    const k=b.dataset.key;
    if(k==='mode'&&b.dataset.value==='two'&&state.mode==='quick'&&autofill&&state.extra<=99300){
      $('b').value=(700+state.extra).toFixed(2).replace(/\.00$/,'');
    }
    state[k]=k==='mode'?b.dataset.value:Number(b.dataset.value);refresh();
  });
  all('[data-preset]').forEach(b=>b.onclick=()=>{$('extra').value=b.dataset.preset;refresh()});
  all('[data-unit]').forEach(b=>b.onclick=()=>{unit=b.dataset.unit;all('[data-unit]').forEach(v=>v.setAttribute('aria-pressed',v===b));if(!invalid)bars(prev);});
  for(const k of Object.keys(Lease.limits))$(k).oninput=()=>{if(['a','b','ra','rb'].includes(k))autofill=false;refresh();};
  ['land','span'].forEach(k=>$(k).onchange=()=>{state[k]=Number($(k).value);refresh()});
  $('assumptions').ontoggle=()=>{if(!$('assumptions').open && $('capacity').hasAttribute('aria-invalid')) $('assumptions').open=true;};
  let originalOpen;
  window.addEventListener('beforeprint',()=>{originalOpen=$('assumptions').open;$('assumptions').open=true;});
  window.addEventListener('afterprint',()=>{$('assumptions').open=originalOpen;});
  $('reset').onclick=()=>{fill(Lease.first);$('notice').hidden=true;one('[data-unit="kwh"]').click();$('assumptions').open=false;try{history.replaceState(null,'',location.href.split('#')[0])}catch{}};
  $('export').onclick=()=>{
    if(invalid)return;
    const two=state.mode==='two';
    const lines=[['Year','Paid acres',...(two?['Bid A per acre','Bid B per acre']:[]),'Annual difference USD','Cumulative difference USD','Project acres','Annual project difference USD','Generation kWh','Difference USD per kWh']];
    for(const r of prev.rows){
      const cost=(r.b-r.a)*state.land;
      lines.push([r.year,state.acres,...(two?[r.a.toFixed(4),r.b.toFixed(4)]:[]),r.amount.toFixed(2),r.total.toFixed(2),state.land,cost.toFixed(2),prev.kwh.toFixed(2),(cost/prev.kwh).toFixed(9)]);
    }
    const blob=new Blob([lines.map(line=>line.join(',')).join('\r\n')+'\r\n'],{type:'text/csv;charset=utf-8'});
    const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='gcw-second-bid-'+state.years+'-years.csv';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
  };
  function load(){
    const s=Lease.unpack(location.hash);
    fill(s.state);$('notice').hidden=!s.invalid;
    write('notice',s.invalid?'The shared inputs were outside the calculator’s range. We restored the public example.':'');
  }
  load();window.addEventListener('hashchange',()=>{if(location.hash.includes('='))load()});
})();
