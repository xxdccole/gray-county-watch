import test from 'node:test';
import assert from 'node:assert/strict';
import worker from './intake.mjs';
import { runPilotSmoke, fixtureText, validSmokeConfig } from './pilot-smoke.mjs';
import { planSmoke, configFor, verifyPrivacy, verifyReceipt } from './smoke-pilot-local.mjs';
import { locateWindowsNpx } from './deploy-pilot-local.mjs';
import { createHash } from 'node:crypto';
import { join } from 'node:path';
const id='a'.repeat(32);
const epoch=Date.UTC(2026,11,16,4,30);
const event={scheduledTime:epoch};
const bucket=()=>{const items=new Map();return {items,head:async k=>items.has(k)?{}:null,put:async(k,v)=>{items.set(k,v);},get:async k=>items.has(k)?{text:async()=>items.get(k)}:null};};
const env=(b= bucket())=>({PUBLIC_SOURCE_ARCHIVE:b,PILOT_SMOKE_ID:id,PILOT_SMOKE_EPOCH:String(epoch)});
test('default scheduled intake is dormant; no network or R2 calls',async()=>{
  await worker.scheduled(event,{});
});
test('smoke verifies roundtrip and is idempotent after receipt',async()=>{
  const e=env();const r=await runPilotSmoke(event,e,{now:()=>epoch});
  assert.equal(r.r2RoundTrip,true);assert.equal(r.kdotNetworkAttempted,false);assert.equal(r.healthcheck,'not_configured');
  assert.equal(e.PUBLIC_SOURCE_ARCHIVE.items.size,2);assert.deepEqual(await runPilotSmoke(event,e,{now:()=>epoch}),{reused:true});
});
test('wrong time, expired event, malformed id, or partial config fail with no writes',async()=>{
  for(const [e,c,now] of [[env(),{scheduledTime:epoch+60000},epoch],[env(),event,epoch+600001],[{...env(),PILOT_SMOKE_ID:'bad'},event,epoch],[{...env(),PILOT_SMOKE_EPOCH:undefined},event,epoch]]){
    assert.equal(validSmokeConfig(e,c,now),false);
    await assert.rejects(runPilotSmoke(c,e,{now:()=>now}),/not_authorized/);assert.equal(e.PUBLIC_SOURCE_ARCHIVE.items.size,0);
  }
});
test('monitor signals only dedicated configured endpoint',async()=>{
  const e=env();e.PUBLIC_SOURCE_HEALTHCHECK_URL='https://hc-ping.com/test-id';
  let n=0;const r=await runPilotSmoke(event,e,{now:()=>epoch,healthcheck:async(url,ok)=>{assert.equal(url,e.PUBLIC_SOURCE_HEALTHCHECK_URL);assert.equal(ok,true);n++;}});
  assert.equal(n,1);assert.equal(r.healthcheck,'success');
});
test('healthcheck failure recorded separately and fails invocation',async()=>{
  const e=env();e.PUBLIC_SOURCE_HEALTHCHECK_URL='test';
  await assert.rejects(runPilotSmoke(event,e,{now:()=>epoch,healthcheck:async()=>{throw Error('failure');}}),/healthcheck_failed/);
  assert.equal(JSON.parse(e.PUBLIC_SOURCE_ARCHIVE.items.get('pilot-smoke/'+id+'/receipt.json')).healthcheck,'failed');
});
test('R2 wrong read fails without success receipt',async()=>{
  const e=env();e.PUBLIC_SOURCE_ARCHIVE.get=async()=>({text:async()=> 'bad'});
  await assert.rejects(runPilotSmoke(event,e,{now:()=>epoch}),/roundtrip_failed/);
  assert.equal(e.PUBLIC_SOURCE_ARCHIVE.items.has('pilot-smoke/'+id+'/receipt.json'),false);
});
test('one-time UTC plan and explicit cleanup config stay private',()=>{
  const p=planSmoke(epoch-22*60000,id);assert.equal(p.epoch,epoch);assert.equal(p.cron,'30 4 16 12 *');
  for(const cfg of [configFor(p),configFor(p,true)]){assert.match(cfg,/workers_dev = false/);assert.match(cfg,/preview_urls = false/);assert.doesNotMatch(cfg,/KDOT_ACCESS_APPROVED|routes\s*=/);}
  assert.match(configFor(p,true),/crons = \[\]/);assert.doesNotMatch(configFor(p,true),/PILOT_SMOKE_ID/);
});
test('privacy gate fails closed on unfamiliar or public outputs',()=>{
  verifyPrivacy('Public access is disabled','No custom domains found');
  assert.throws(()=>verifyPrivacy('Public access is enabled','No custom domains found'));
  assert.throws(()=>verifyPrivacy('disabled','example.com'));
});
test('CLI evidence checks exact fixture/hash and timestamp',()=>{
  const fixture=fixtureText(id,epoch);const p={id,epoch};
  const r={type:'synthetic-pilot-smoke',id,scheduledTime:epoch,completedAt:new Date(epoch).toISOString(),fixtureSha256:createHash('sha256').update(fixture).digest('hex'),r2RoundTrip:true,kdotNetworkAttempted:false,healthcheck:'not_configured'};
  assert.equal(verifyReceipt(p,r,fixture),'not_configured');
  assert.throws(()=>verifyReceipt(p,r,'wrong'),/mismatch/);assert.throws(()=>verifyReceipt(p,{...r,kdotNetworkAttempted:true},fixture),/invalid/);
});
test('installed npm CLI resolver uses direct Node invocation path, without shell fallback',()=>{
  const candidate=join('/node','node_modules','npm','bin','npx-cli.js');
  assert.equal(locateWindowsNpx({execPath:'/node/node.exe',exists:p=>p===candidate}),candidate);
  assert.throws(()=>locateWindowsNpx({execPath:'/node/node.exe',exists:()=>false}),/Cannot locate/);
});
