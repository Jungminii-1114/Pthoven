// Run separately with a local server, Playwright and Chrome. Synthetic hands only.
import {chromium} from 'playwright';
import {hand} from './tap-fixtures.mjs';
import assert from 'node:assert/strict';
const browser=await chromium.launch({channel:'chrome',args:['--use-fake-device-for-media-stream=fps=30','--use-fake-ui-for-media-stream']});
try{
const p=await browser.newPage({viewport:{width:1280,height:800}});p.on('pageerror',e=>console.log('ERROR',e.message));
p.setDefaultTimeout(4000);
const poses=[0,1,2].map(index=>hand({middle:index}).map(([x,y,z])=>({x:.5+.2*x,y:.5-.2*y,z:.2*z})));
await p.route('**/tasks-vision@*/+esm',r=>r.fulfill({contentType:'application/javascript',body:`export const FilesetResolver={forVisionTasks:()=>({})},HandLandmarker={createFromOptions:()=>({detectForVideo(){const coords=${JSON.stringify(poses)}[window.liftValue||0];return {handedness:[[{categoryName:'Right',score:1}]],landmarks:[coords.map(p=>({...p,x:p.x+(window.shift||0)}))],worldLandmarks:[coords]}}})}`}));
await p.goto('' + (process.env.TAP_URL||'http://127.0.0.1:8768/tap-lab.html') + '');const click=id=>p.click(id);
await click('[data-tab=play]');await click('#playStart');console.log(await p.textContent('#playStatus'));
await p.selectOption('#playInput','keys');await click('#playStart');await p.waitForTimeout(2200);

assert(await p.evaluate(()=>document.querySelector('#falling div').getBoundingClientRect().bottom <= document.querySelector('#ivory').getBoundingClientRect().top));
await click('#playPause');await p.keyboard.press('a');await click('#playPause');
await p.keyboard.type('gadgadgdsa',{delay:55});console.log(await p.innerText('#recap'));await click('#pickSong');await p.selectOption('#pace','beat');await click('#playStart');await p.waitForTimeout(2120);await p.keyboard.press('a');await p.waitForTimeout(350);assert.match(await p.textContent('#playScore'),/1 \/ 9/);await click('#playExit');await p.selectOption('#pace','wait');
await click('[data-tab=devices]');await click('#connect');await p.waitForFunction(()=>document.querySelector('#trackerState').textContent.includes('오른손 감지'));
await click('[data-tab=cal]');await p.selectOption('#finger','middle');
for(const id of ['rest','lift']){
 if(id==='lift')await p.evaluate(()=>window.liftValue=2);
 await click('#'+id);
 await p.waitForFunction(()=>!document.getElementById('rest').disabled,null,{timeout:12000});
 console.log(await p.textContent('#calibrationProgress'));
}
await p.evaluate(()=>window.liftValue=0);await click('[data-tab=play]');await p.selectOption('#playInput','camera');
await p.waitForTimeout(500);await click('#playStart');await p.waitForTimeout(2200);

for(const note of [0,2,4,0,2,4,2,1,0]){
 await p.evaluate(k=>window.shift=0.05+(2-k)*.13,note);await p.waitForTimeout(360);
 for(const k of [1,2,2,2,1,0]){await p.evaluate(v=>window.liftValue=v,k);await p.waitForTimeout(65)}
 await p.waitForTimeout(260)
}
console.log(await p.textContent('#playStatus'),await p.textContent('#playScore'),await p.textContent('#summaryStats'),await p.textContent('#playMsg'));
assert(await p.isVisible('#recap'));assert.match(await p.textContent('#summaryStats'),/최고 9 콤보/);
}finally{await browser.close()}
