/* Published evidence is read-only. Selections, custom records and letters live in memory. */
(() => {
  'use strict';
  document.documentElement.classList.add('ready');
  const $ = id => document.getElementById(id);
  const all = selector => [...document.querySelectorAll(selector)];
  const {issues, projects, topics, records, offices, log, claims} = JSON.parse($('data').textContent);
  const indexed = new Map(issues.map(i=>[i.id,i]));
  const menu = new Map(records.map(r=>[r.id,r]));
  const project = id => projects.find(p=>p.id===id);
  const counties = new Map(all('[data-pids]').map(n=>[n.dataset.filter,{
    label:n.dataset.label, ids:n.dataset.pids.split(',')
  }]));
  const included = (key,p) => !key || key===p || counties.get(key)?.ids.includes(p);
  const office = id => offices.find(o=>o.id===id);
  const group = () => KoraLetters.group([...selected.values()], offices);
  const selected = new Map();
  const today = new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Chicago'}).format(new Date());
  let pid = '', related = null, count = 0, timer, review = '';
  const reviewButtons = all('#review-filters button');
  const reviewStates = new Set(reviewButtons.map(b=>b.dataset.review));
  const match = (str, query) => query.toLowerCase().trim().split(/\s+/).every(w=>str.toLowerCase().includes(w));

  function el(tag, value='', cls='') {
    const n=document.createElement(tag);
    n.textContent=value;
    if(cls) n.className=cls;
    return n;
  }
  function a(href, title, cls='') {
    const n=el('a',title,cls);
    n.href=href;
    if(href.startsWith('https:')){ n.target='_blank'; n.rel='noopener noreferrer'; }
    return n;
  }
  function button(title, fn, cls='') {
    const n=el('button',title,cls);
    n.type='button';
    n.onclick=fn;
    return n;
  }
  function field(text, input) {
    const n=el('label',text);
    n.append(input);
    return n;
  }
  function control(type, value='', max=0) {
    const t=el(type==='textarea'?'textarea':'input');
    if(type!=='textarea') t.type=type;
    t.value=value;
    if(max) t.maxLength=max;
    if(type==='date') t.max=today;
    t.autocomplete='off';
    return t;
  }
  function toast(text) {
    clearTimeout(timer);
    $('toast').hidden=false;
    $('toast').textContent=text;
    timer=setTimeout(()=>$('toast').hidden=true,3400);
  }
  async function copy(value, msg='Copied') {
    try { await navigator.clipboard.writeText(value); toast(msg); }
    catch { window.prompt('Copy the text below', value); }
  }
  function save(name, text) {
    const url=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));
    const download=a(url,'Download');
    download.download=name;
    document.body.append(download);
    download.click();
    download.remove();
    setTimeout(()=>URL.revokeObjectURL(url),5000);
  }
  function share(hash) {
    const u=new URL(location.href);
    u.search='';
    u.hash=hash;
    return copy(u.href,'Link copied');
  }
  function reset(p='') {
    $('search').value=$('topic').value=$('step').value='';
    pid=p;
    related=null;
    review='';
  }
  function analysisKey() {
    return (related?'related/'+related.id:project(pid)?'project/'+pid:pid||'analysis')+
      (review?'/'+review:'');
  }
  function reviewCounts(matches) {
    const assessed=matches.filter(i=>i.review);
    $('review-filters').hidden=!assessed.length&&!review;
    for(const button of reviewButtons){
      const value=button.dataset.review;
      const count=value?assessed.filter(i=>i.review===value).length:matches.length;
      button.setAttribute('aria-pressed',String(review===value));
      button.querySelector('b').textContent=count;
      button.disabled=!!value && count===0 && review!==value;
    }
    const unknown=matches.length-assessed.length;
    $('review-coverage').textContent=unknown?'All includes '+unknown+' without a review status.':'';
  }
  for(const b of reviewButtons) b.onclick=()=>{
    review=b.dataset.review;
    history.replaceState(null,'','#'+analysisKey());
    filter(true);
  };
  const articleText = new Map(issues.map(i=>[i.id,[$(i.id).textContent,topics[i.id.split('-')[1]],
    ...records.filter(r=>r.items.includes(i.id)).map(r=>r.text)].join(' ')]));
  function filter(first=false) {
    const matches=issues.filter(i=>{
      const [p,t]=i.id.split('-');
      return included(pid,p) && (!related||related.items.includes(i.id)) &&
        (!$('topic').value||$('topic').value===t) &&
        (!$('step').value||(i.review!=='resolved' && $('step').value===i.stage)) &&
        match(articleText.get(i.id),$('search').value);
    });
    reviewCounts(matches);
    const list=review?matches.filter(i=>i.review===review):matches;
    const visible=new Set(list);
    for(const i of issues) $(i.id).hidden=!visible.has(i);
    if(first) list.forEach((i,k)=>$(i.id).open=k===0);
    $('empty').hidden=!!list.length;
    const total=issues.filter(i=>included(pid,i.id.split('-')[0])&&(!related||related.items.includes(i.id))).length;
    $('number').textContent=list.length+' of '+total+' findings';
    $('project-picker').value=project(pid)?pid:'';
    for(const n of all('[data-filter]')) n.setAttribute('aria-current',String(!related && n.dataset.filter===pid));
    for(const n of all('.issue')) {
      n.querySelector('.tools a').href='#compare/'+n.dataset.topic+(counties.has(pid)?'/'+pid:'');
    }
    const f=$('focus');
    f.hidden=!pid&&!related;
    f.replaceChildren();
    if(related) f.append(el('strong',related.title),el('p','Topics related to this log entry. The wording below is for a new, independent request.'),a('#log/'+related.id,'Back to entry'));
    else if(counties.has(pid)) {
      const county=counties.get(pid);
      const names=el('p'), links=el('div','','tools');
      county.ids.forEach((id,i)=>{
        if(i) names.append(' · ');
        names.append(a('#project/'+id,project(id).name));
      });
      links.append(a('#log/'+pid,'Request history'),a('#builder/'+pid,'Browse records'),
        button('Copy county link',()=>share(analysisKey()),'link'));
      f.append(el('strong',county.label+' · '+county.ids.length+' projects'),names,links);
      const countyRecords=records.filter(r=>r.items.some(id=>included(pid,id.split('-')[0])));
      const first=countyRecords.filter(r=>r.firstFor===pid&&!r.defer);
      if(countyRecords.some(r=>r.defer)){
        const timing=el('div','','tools');
        for(const later of [false,true]){
          const subset=countyRecords.filter(r=>!!r.defer===later);
          const count=KoraLetters.group(subset,offices).reduce((n,o)=>n+o.records.length,0);
          timing.append(a('#builder/'+pid+'/'+(later?'later':'current'),
            (later?'Revisit later · ':'Request now · ')+count+' record '+(count===1?'description':'descriptions')));
        }
        f.append(timing,el('small','A question can need several records. Shared descriptions count once per office. Timing depends on when the record is likely to exist.'));
      }
      if(first.length) {
        const offices=new Set(first.map(r=>r.custodian)).size;
        const intro=el('p');
        intro.append(a('#selection/'+first.map(r=>r.id).join(','),'Start with '+first.length+' selections'),
          ' · '+offices+' offices. Review each selection before sending.');
        f.append(intro);
      }
    } else if(pid) {
      const p=project(pid);
      f.append(el('strong',p.name+' · '+p.kind+' · '+p.county),el('p',p.summary));
      if(p.benefit) f.append(a('../budget/projects/#'+p.benefit,'View financial claims'),' · ');
      if(pid==='P') f.append(a('../budget/projects/#pixley-ii','Phase II claims'),' · ');
      f.append(button('Copy project link',()=>share(analysisKey()),'link'));
    }
    expandLabel();
  }
  function expandLabel(){
    const visible=all('.issue:not([hidden])');
    $('expand').disabled=!visible.length;
    $('expand').textContent=visible.every(n=>n.open)?'Collapse all':'Expand all';
  }
  function compare(code,county) {
    const root=$('matrix');
    const missing=[];
    root.replaceChildren();
    // An unknown code is reported, never filed under another topic.
    if(!Object.hasOwn(topics, code)) {
      $('compare-topic').value='';
      $('compare-group').value=county;
      $('unlisted').textContent=code?'No topic has the code '+code+'. Choose a topic above.':'Choose a topic above.';
      return;
    }
    const t=code;
    $('compare-topic').value=t;
    $('compare-group').value=county;
    for(const p of projects) {
      if(!included(county,p.id)) continue;
      const i=indexed.get(p.id+'-'+t);
      if(!i){missing.push(p.name);continue;}
      const box=el('div','','card');
      box.append(el('h3',p.name),el('small',p.county+' · '+p.kind));
      if(i.review) box.append($(i.id).querySelector('.badge').cloneNode(true));
      box.append(el('h4','What the records show'),el('p',i.found));
      if(i.need) box.append(el('h4',$(i.id).querySelectorAll('.finding>h4')[1].textContent),el('p',i.need));
      box.append(a('#'+i.id,i.review==='resolved'?'See sources →':'Sources and request options →'));
      root.append(box);
    }
    $('unlisted').textContent=missing.length?'No high-priority finding on this topic was published for '+missing.join(', ')+'.':'';
  }
  function filterLog(){
    const k=$('log-project').value;
    for(const n of all('.event')) n.hidden=![...n.dataset.projects].some(id=>included(k,id));
    for(const col of all('.log-columns>div')) {
      col.querySelector('.none')?.remove();
      if(!col.querySelector('.event:not([hidden])')) col.append(el('p','No entry verified for this project.','none'));
    }
  }
  function view(page) {
    for(const sec of all('.view')) sec.hidden=sec.id!==page;
    for(const n of all('[data-view]')) n.setAttribute('aria-current',String(n.dataset.view===page));
  }
  function countyNav(county) {
    const suffix=county?'/'+county:'';
    document.querySelector('a[data-view=analysis]').href='#'+(county||'analysis');
    document.querySelector('a[data-view=compare]').href=county?'#compare/C13'+suffix:'#compare';
    document.querySelector('a[data-view=log]').href='#log'+suffix;
    document.querySelector('a[data-view=builder]').href=$('open-builder').href='#builder'+suffix;
    $('activity').textContent=county?'Request activity · all counties':'Request activity';
    $('compare-811').href='#compare/U02'+suffix;
    $('open-builder').textContent=builderLabel();
  }
  function route() {
    const [path,arg='',scope='']=location.hash.slice(1).split('/');
    const event=log.find(l=>l.id===arg);
    const groupKey=path==='compare'?scope:['log','builder'].includes(path)?arg:path;
    const county=counties.has(groupKey)?groupKey:'';
    countyNav(county);
    let target=null;
    if(indexed.has(path)){
      view('analysis'); reset(path.split('-')[0]);filter();
      for(const n of all('.issue')) n.open=n.id===path;
      target=$(path);
    } else if(path==='log') {
      view('log');$('log-project').value=county;filterLog();
      if(event) target=$('event-'+event.id);
    } else if(path==='compare'){view('compare');compare(arg,county);}
    else if(path==='builder'||path==='selection'){
      if(path==='selection') {
        // Only public IDs are accepted. Never import recipients, text or identity from a URL.
        let added=0;
        for(const id of new Set(arg.split(','))) if(menu.has(id)&&!selected.has(id)){
          selected.set(id,{...menu.get(id)}); added++;
        }
        if(added){invalidate();toast(added+' public record selections added. Review each before use.');}
        history.replaceState(null,'','#builder');
      }
      const timing=path==='builder'?(scope||arg):'';
      const targetTiming=['current','later'].includes(timing)?timing:'';
      if(county||counties.has($('menu-project').value)||targetTiming!==$('menu-timing').value) {
        $('menu-project').value=county;
        $('menu-timing').value=targetTiming;
        $('menu-search').value='';
        catalog();
      }
      view('builder');basket();renderSelection();
      $('catalog').open=!selected.size;
    } else if(path==='worksheet') view('worksheet');
    else {
      view('analysis');reset(project(arg)&&path==='project'?arg:county);
      if(path==='related'&&event) related=event;
      const status=path==='project'||path==='related'?scope:arg;
      if(reviewStates.has(status)) review=status;
      filter(true);
    }
    if(target) {
      target.scrollIntoView({block:'start'});
      const focus=target.querySelector('summary')||target;
      if(!focus.matches('summary')) focus.tabIndex=-1;
      focus.focus({preventScroll:true});
    } else if(path) $('content').scrollIntoView({block:'start'});
  }
  window.addEventListener('hashchange',route);
  $('search').oninput=()=>filter(true);
  $('step').onchange=$('topic').onchange=()=>filter(true);
  $('project-picker').onchange=()=>location.hash=$('project-picker').value?'project/'+$('project-picker').value:'analysis';
  $('compare-topic').onchange=$('compare-group').onchange=()=>{
    const county=$('compare-group').value;
    location.hash='compare/'+$('compare-topic').value+(county?'/'+county:'');
  };
  $('log-project').onchange=()=>{
    const k=$('log-project').value;
    const county=counties.has(k)?k:'';
    history.replaceState(null,'',county?'#log/'+county:'#log');
    countyNav(county);filterLog();
  };
  $('expand').onclick=()=>{
    const expand=$('expand').textContent==='Expand all';
    for(const n of all('.issue:not([hidden])')) n.open=expand;
    expandLabel();
  };
  for(const n of all('.issue')) n.ontoggle=expandLabel;
  $('clear').onclick=()=>{history.replaceState(null,'','#analysis');countyNav('');reset();filter(true);};
  document.addEventListener('click',event=>{
    const link=event.target.closest('a[href^="#"]');
    if(link && link.hash===location.hash){event.preventDefault();route();}
    const b=event.target.closest('[data-share]');
    if(b) share(b.dataset.share);
    if(event.target.closest('[data-print]')) window.print();
  });

  function invalidate() {
    $('letters').hidden=true;
    $('errors').textContent='';
  }
  function remove(id) {
    selected.delete(id);
    const active = new Set(group().map(g=>signature(g.office)));
    for(const key of edits.keys()) if(!active.has(key)) edits.delete(key);
    $('letters').replaceChildren();
    invalidate();basket();
    if(!$('builder').hidden) renderSelection();
  }
  function builderLabel() {
    if(selected.size) return 'Review selections →';
    return $('open-builder').hash==='#builder'?'Browse all records':'Browse county projects';
  }
  function basket() {
    for(const n of all('[data-record]')) n.checked=selected.has(n.dataset.record);
    const size=selected.size, groups=group();
    $('total').textContent=size;
    $('open-builder').textContent=builderLabel();
    $('pick-count').textContent=size ? size+' selection'+(size>1?'s':'')+' · '+groups.length+' office'+(groups.length>1?'s':'') :
      'Choose a record in any finding. Each office gets its own draft.';
    $('picked').replaceChildren();
    for(const r of selected.values()) {
      const item=el('div',r.title);
      const x=button('×',()=>remove(r.id),'remove');
      x.setAttribute('aria-label','Remove '+r.title);
      item.append(x);
      $('picked').append(item);
    }
  }
  document.addEventListener('change', event=>{
    const n=event.target;
    if(!n.dataset.record) return;
    const id=n.dataset.record;
    if(!n.checked) return remove(id);
    selected.set(id,{...menu.get(id)});
    invalidate();basket();
    if(!$('builder').hidden) renderSelection();
  });
  function addRecord(r) {
    const normalized=x=>x.trim().replace(/\s+/g,' ').toLowerCase();
    const dupe=[...selected.values()].some(x=>normalized(x.project)===normalized(r.project)&&x.custodian===r.custodian&&normalized(x.officeName||'')===normalized(r.officeName||'')&&
      x.from===r.from&&normalized(x.text)===normalized(r.text));
    if(dupe) {toast('That record is already in the request.');return false;}
    const id='local-'+(++count);
    selected.set(id,{...r,id});
    invalidate();basket();renderSelection();toast('Added to your request');
    return true;
  }
  // A sent request that names the record option, or a live claim on it.
  const CLAIM='https://github.com/xxdccole/gray-county-watch/issues/new?template=kora-claim.yml&title=';
  // Only a log entry that names the record option counts; shared finding IDs do not show the same records were asked for.
  const requested=r=>log.find(l=>l.status!=='Draft'&&(l.records||[]).includes(r.id));
  const claimed=r=>(claims||[]).find(c=>c.status==='claimed'&&c.records.includes(r.id)&&c.expires>=today);
  function catalog(){
    const when=$('menu-timing').value;
    const open=$('menu-open').checked;
    const results=records.filter(r=>(!when||when===(r.defer?'later':'current'))&&
      (!open||(!requested(r)&&!claimed(r)))&&
      r.items.some(id=>included($('menu-project').value,id.split('-')[0]))&&
      match([r.project,r.title,office(r.custodian).name,r.text,r.items.join(' ')].join(' '),$('menu-search').value));
    const distinct=KoraLetters.group(results,offices).reduce((n,o)=>n+o.records.length,0);
    $('catalog-label').textContent='Browse '+results.length+' record option'+(results.length===1?'':'s')+
      (distinct<results.length?' · '+distinct+' after combining duplicates':'');
    $('choices').replaceChildren();
    for(const r of results) {
      const block=el('div','','choice');
      const check=control('checkbox');
      check.dataset.record=r.id;
      check.checked=selected.has(r.id);
      const label=el('label');
      const text=el('span',r.title);
      text.append(el('small',r.project+' · '+office(r.custodian).name));
      if(r.defer)text.append(el('small','Wait for milestone','wait'));
      const prior=requested(r),hold=claimed(r);
      if(prior)text.append(el('small','Already requested · '+prior.status+' · '+prior.date,'wait'));
      else if(hold)text.append(el('small','Claimed by '+hold.label+' until '+hold.expires,'wait'));
      label.append(check,text);
      const detail=el('details');
      detail.append(el('summary','Wording and evidence'),el('p',r.text));
      if(r.note)detail.append(el('p',r.note,'note'));
      for(const id of r.items)detail.append(a('#'+id,id+' · '+indexed.get(id).title),el('br'));
      if(prior)detail.append(a('#log/'+prior.id,'See the earlier request'));
      else if(!hold)detail.append(a(CLAIM+encodeURIComponent('KORA claim: '+r.id+' · '+r.title),'Claim this request so others don\u2019t repeat it'));
      block.append(label,detail);
      $('choices').append(block);
    }
    if(!results.length)$('choices').append(el('p','No records match these filters.'));
  }
  $('menu-project').onchange=$('menu-timing').onchange=()=>{
    const k=$('menu-project').value;
    const county=counties.has(k)?k:'';
    const timing=$('menu-timing').value;
    history.replaceState(null,'','#builder'+(county?'/'+county:'')+(timing?'/'+timing:''));
    countyNav(county);catalog();
  };
  $('menu-search').oninput=$('menu-open').onchange=catalog;
  function renderSelection() {
    const root=$('selection');
    root.replaceChildren(el('h3','Selected records ('+selected.size+')'));
    if(!selected.size){root.append(el('p','Select a record above or add your own below.'));return;}
    const ids=[...selected.keys()].filter(id=>menu.has(id));
    if(ids.length)root.append(button('Copy public selection link',()=>share('selection/'+ids.join(',')),'link'),
      el('small','Shares only the original public record options. Custom entries, edits, dates and contact details are excluded.'));
    for(const r of selected.values()){
      const card=el('div','','selected-record');
      const head=el('div','','heading');
      head.append(el('strong',r.title),button('Remove',()=>remove(r.id),'link'));
      card.append(head,el('small',r.project+' · '+(office(r.custodian)?.name||r.officeName)));
      if(r.defer)card.append(el('small','Wait for milestone','wait'));
      if(r.note)card.append(el('p',r.note,'note'));
      const from=control('date',r.from),scope=control('textarea',r.text,5000);
      scope.rows=4;
      from.oninput=()=>{r.from=from.value;invalidate();};
      scope.oninput=()=>{r.text=scope.value;invalidate();};
      card.append(field('From',from),field('Records requested',scope));
      const history=log.filter(l=>l.items.some(i=>r.items?.includes(i))&&l.status!=='Draft');
      if(history.length)card.append(a('#log/'+history[0].id,'Check prior request for related records','history'));
      root.append(card);
    }
    root.append(button('Clear selections',()=>{
      if(!window.confirm('Remove all your selections and custom records?'))return;
      selected.clear();edits.clear();$('letters').replaceChildren();invalidate();basket();renderSelection();$('catalog').open=true;
    }));
  }
  function customFields() {
    const custodian=el('select');
    for(const o of [...offices,{id:'other',name:'Another public office'}]) custodian.add(new Option(o.name,o.id));
    const other=control('text','',150), project=control('text','',150), title=control('text','',140),
      text=control('textarea','',5000), from=control('date',today);
    text.rows=4;
    const officeName=field('Office name',other);
    const error=el('p','','note');
    error.setAttribute('role','alert');
    custodian.onchange=()=>officeName.hidden=custodian.value!=='other';
    custodian.onchange();
    $('custom-fields').append(field('Office',custodian),officeName,field('Project',project),field('Record title',title),
      field('From',from),field('Existing records to request',text),button('Add to request',()=>{
        if(![project,title,text,from,...(officeName.hidden?[]:[other])].every(n=>n.value.trim()&&n.validity.valid)){
          error.textContent='Complete the fields and choose a date no later than today.';return;
        }
        if(addRecord({custodian:custodian.value,officeName:officeName.hidden?'':other.value.trim(),
          project:project.value.trim(),title:title.value.trim(),text:text.value.trim(),from:from.value})){
          text.value=title.value=error.textContent='';$('custom').open=false;
        }
      }),error);
  }

  const through=$('through');
  through.value=through.max=today;
  for(const id of ['through','sender','address','email','fee']) $(id).oninput=invalidate;
  const edits=new Map();
  const signature=o=>JSON.stringify([o.id,o.name]);
  function prepare(){
    const root=$('letters');
    invalidate();
    let drafts;
    try{
      if(!selected.size)throw Error('Select a record or add a custom record first.');
      if(!through.value||through.value>today)throw Error('Set an end date no later than today.');
      if(!$('email').validity.valid)throw Error('Check the reply email address.');
      const opts={through:through.value,name:$('sender').value,address:$('address').value,email:$('email').value,fee:$('fee').value};
      drafts=group().map(g=>({o:g.office,...KoraLetters.draft(g,opts)}));
    }catch(err){$('errors').textContent=err.message;return;}
    const old=drafts.filter(d=>edits.has(signature(d.o))&&edits.get(signature(d.o)).base!==d.body);
    if(old.length&&!confirm('The selection or settings changed. Rebuild the affected letters and discard their manual edits?')) {
      $('errors').textContent='Existing edits kept. Restore the prior settings or copy your previous letter before rebuilding.';
      if(root.childElementCount) {
        const warning=el('p','Previous draft below. It does not reflect your latest changes. Copy any edits before preparing the updated letter.','note');
        root.prepend(warning);
        root.hidden=false;
      }
      return;
    }
    for(const d of old)edits.delete(signature(d.o));
    root.hidden=false;
    const head=el('div','','heading');
    head.append(el('h2',drafts.length+' draft'+(drafts.length===1?'':'s')+' ready to review'));
    root.replaceChildren(head,el('p','Check recipient, scope and contact details before sending. Copy, download or open a draft yourself. No request has been filed by this page.'));
    const letters=[];
    for(const {o,subject,body} of drafts) {
      const box=el('article','','card letter');
      const details=[o.email,o.address,o.phone].filter(Boolean);
      const recipient=el('p',details.join(' · ')||'Verify the custodian and submission address before sending.');
      box.append(el('h3',o.name),recipient);
      if(o.url) box.append(a(o.url,o.id==='dwr'?'Open state request form ↗':'Verify office details ↗'));
      if(o.form) box.append(' · ',a(o.form,'Review request form ↗'));
      else if(['barber','treasurer','deeds'].includes(o.id))box.append(' · ',a('https://barber.ks.gov/uploads/5/6/1/9/56198487/kora_request_form.pdf','Review county form and certification ↗'));
      const key=signature(o), previous=edits.get(key);
      const letter=control('textarea',previous?.value??body);
      letter.rows=15;letter.spellcheck=true;
      const actions=el('div','','tools');
      const full=()=>[o.name,...details,'',subject,'',letter.value].join('\n');
      letters.push(full);
      actions.append(button('Copy letter',()=>copy(letter.value,'Letter copied'),'primary'),
        button('Download text',()=>save('KORA-'+o.id+'-'+(drafts.findIndex(d=>d.o===o)+1)+'.txt',full())),
        button('Print',()=>{
          box.classList.add('print-one');
          document.body.classList.add('letter-only');
          window.print();
          document.body.classList.remove('letter-only');box.classList.remove('print-one');
        }));
      const print=el('div',letter.value,'print-text');
      const note=el('small');
      // The address is fixed in the published directory. Compute the draft only on a deliberate click.
      if(o.email){
        const mail=()=> 'mailto:'+o.email+'?subject='+encodeURIComponent(subject)+'&body='+encodeURIComponent(letter.value);
        const launch=button('Open email draft',()=>{if(mail().length<=1850)location.href=mail();});
        actions.append(launch);
        const update=()=>{
          launch.disabled=mail().length>1850||!letter.value.trim();
          note.textContent=mail().length>1850?'This letter may be too long for an email link. Copy or download it and send it to '+o.email+'.':'';
        };
        letter.addEventListener('input',update); update();
      }else if(o.id==='dwr'||o.id==='kcc') note.textContent='Copy the letter into the state request form. Complete any required fields there.';
      letter.oninput=()=>{
        print.textContent=letter.value;
        if(letter.value!==body)edits.set(key,{base:body,value:letter.value});
        else edits.delete(key);
      };
      box.append(el('p',subject,'subject'),field('Editable letter',letter),print,actions,note);
      root.append(box);
    }
    if(letters.length>1)head.append(button('Download all letters',()=>save('KORA-letters.txt',letters.map(f=>f()).join('\n\n─────────────────────────────\n\n'))));
    root.focus({preventScroll:true});root.scrollIntoView({block:'start'});
  }
  $('make').onclick=prepare;
  $('wipe').onclick=()=>{
    if(!window.confirm('Erase all draft letters, personal details, selections and custom records? Your separate review worksheet will stay open.'))return;
    selected.clear();edits.clear();$('letters').replaceChildren();
    for(const id of ['sender','email','address','fee','menu-search','menu-project','menu-timing'])$(id).value='';
    history.replaceState(null,'','#builder');countyNav('');
    $('custom-fields').replaceChildren();customFields();
    through.value=today;invalidate();basket();renderSelection();catalog();
    $('catalog').open=true;toast('Letter data cleared');
  };
  customFields();catalog();basket();route();
  window.mountWorksheet($('worksheet'),{issues,projects,offices,addRecord});
})();
