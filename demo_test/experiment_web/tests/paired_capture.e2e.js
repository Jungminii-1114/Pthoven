// From project root with Playwright and Chrome: node demo_test/experiment_web/tests/paired_capture.e2e.js
// Temporary storage, synthetic landmarks and fake video. No physical contact claims.
import {hand} from './tap-fixtures.mjs';
import {chromium} from 'playwright';
import {spawn} from 'node:child_process';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const server=spawn(process.env.PYTHON || 'vision/.venv/bin/python',['-B','-c',`import sys,tempfile
from pathlib import Path
sys.path.insert(0,'demo_test/experiment_web')
from server import app
with tempfile.TemporaryDirectory() as root:
 app.RGB.root=Path(root)
 finish=app.RGB.finish
 def check(k,p):
  paths=sorted((Path(root)/k/'frames').glob('*.jpg'))
  assert paths and not any(a.read_bytes()==b.read_bytes() for a,b in zip(paths,paths[1:]))
  return finish(k,p)
 app.RGB.finish=check
 import signal
 signal.signal(signal.SIGTERM,lambda *_:sys.exit())
 app.main()`,'--port','18939'],{stdio:['ignore','ignore','inherit']});
let browser;
try{
browser=await chromium.launch({channel:'chrome',args:['--use-fake-device-for-media-stream=fps=30','--use-fake-ui-for-media-stream']});
const p=await browser.newPage();p.on('pageerror',e=>console.log(e.message));
const poses=[0,1,2].map(index=>hand({index}).map(([x,y,z])=>({x:.5+.2*x,y:.5-.2*y,z:.2*z})));
await p.route('**/tasks-vision@*/+esm',r=>r.fulfill({contentType:'application/javascript',body:`export const FilesetResolver={forVisionTasks:()=>({})},HandLandmarker={createFromOptions:()=>({detectForVideo(frame){const coords=${JSON.stringify(poses)}[window.liftValue||0];return {handedness:[[{categoryName:'Right',score:1}]],landmarks:[coords],worldLandmarks:[coords]}}})}`}));
for(let attempt=0;attempt<50;attempt++){
 if(server.exitCode!==null)throw Error('Temporary server exited');
 try{await p.goto('http://127.0.0.1:18939/tap-lab.html');break;}catch(e){if(attempt===49)throw e;await p.waitForTimeout(100);}
}
const click=id=>p.click(id,{timeout:4000});
await click('#startCamera');await p.waitForFunction(()=>document.getElementById('trackerState').textContent.includes('오른손 감지'),null,{timeout:6000});
await click('[data-tab=cal]');
for(const id of ['rest','lift']){
 if(id==='lift')await p.evaluate(()=>window.liftValue=2);
 await click('#'+id);
 await p.waitForFunction(()=>!document.getElementById('rest').disabled,null,{timeout:12000});
 console.log(await p.textContent('#calibrationProgress'));
}
await p.evaluate(()=>window.liftValue=0);await click('[data-tab=test]');
await p.route('**/api/rgb/trials/*/finish',r=>r.fulfill({status:503,json:{error:'temporary'}}),{times:1});
await p.route('**/api/rgb/trials/*/frames/7',r=>r.fulfill({status:503,json:{error:'temporary'}}),{times:1});
await p.route('**/api/rgb/trials/*/frames/0',async r=>{await p.waitForTimeout(1300);await r.continue()});
await click('#paired');
await p.waitForTimeout(1500);
for(let i=0;i<10;i++){
 for(const k of [1,2,2,2,1,0]){await p.evaluate(v=>window.liftValue=v,k);await p.waitForTimeout(65)}
 await p.waitForTimeout(410)
}
await p.waitForTimeout(3000);
await p.waitForSelector('#pairedRetry:visible',{timeout:6000});
assert.match(await p.textContent('#pairedState'),/저장 실패/);
await click('#pairedRetry');
await p.waitForFunction(()=>document.getElementById('pairedState').textContent.includes('저장 완료'),null,{timeout:5000});
console.log('retry ok');
const status=await p.textContent('#pairedState');console.log(status,await p.textContent('#result'),await p.textContent('#status'));
assert.match(status,/저장 완료/);
const download=p.waitForEvent('download',{timeout:3000});await click('#exportTrial');
const t=JSON.parse(readFileSync(await (await download).path())).trials[0];
const data=await (await p.request.get('http://127.0.0.1:18939/api/rgb/trials/'+t.trial_id)).json();
assert.equal(data.frame_clock,'video_callback');
assert.equal(data.upload_retries,1);
assert.equal(new Set(data.frames.map(row=>row.source_media_ms)).size,data.frames.length);
assert.equal(t.frames.length,data.frames.length);assert.equal(data.rule_result.predictions.length,10);
assert.equal(data.rule_result.dropped_transport_frames,0);assert.equal(data.rule_result.processing_errors.length,0);
assert.equal(data.truth,null);assert.equal(t.started_ms,data.started_ms);
for(const [i,row] of data.frames.entries()){
 assert.equal(row.frame_id,t.frames[i].frame_id);assert.equal(row.t_ms,t.frames[i].t_ms);
 assert.deepEqual(row.landmarks,t.frames[i].landmarks);assert(row.image_saved);
}
console.log('matched all frames');
}finally{await browser?.close();server.kill()}
