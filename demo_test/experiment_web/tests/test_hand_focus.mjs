import test from 'node:test';
import assert from 'node:assert/strict';
import {HandFocus,palmPoint,previewPoint} from '../web/camera-session.mjs';

const a={x:.2,y:.4}, b={x:.8,y:.7};
function mock(caps={focusMode:['continuous','manual'],focusDistance:{min:1,max:10,step:.5}}){
  const calls=[], messages=[];
  let state={pointsOfInterest:[]}, constraints={width:{ideal:1920},advanced:[{zoom:1}]};
  const track={
    getCapabilities:()=>caps,getSettings:()=>state,getConstraints:()=>constraints,
    async applyConstraints(c){ calls.push(c);constraints=c;state={...state,...c.advanced.at(-1)}; }
  };
  const focus=new HandFocus(track,s=>messages.push(s));
  return {focus,track,calls,messages};
}
test('Ver1 raw and Ver2 flipped landmarks target the same palm, not fingertips',()=>{
  const points=Array.from({length:21},()=>({...a}));
  points[8]=b;
  const orig=palmPoint(points);
  for (const mx of [false,true]) for (const my of [false,true]){
    const q=palmPoint(points.map(({x,y})=>[mx?1-x:x,my?1-y:y]),{mx,my});
    assert.ok(Math.hypot(q.x-orig.x,q.y-orig.y)<1e-6);
  }
  assert.deepEqual(orig,a);
  assert.equal(palmPoint([]),null);
});
test('letterboxing and preview flips are undone for touch focus',()=>{
  const video={videoWidth:200,videoHeight:100,getBoundingClientRect:()=>({left:0,top:10,width:200,height:200})};
  assert.deepEqual(previewPoint(video,{clientX:40,clientY:100},{mx:true,my:true}),{x:.8,y:.6});
  assert.equal(previewPoint(video,{clientX:50,clientY:20},{}),null);
});
test('stable hands, not jitter or lost tracking, drive metering',async()=>{
  const {focus,calls}=mock();
  focus.observe(a,0);focus.observe(a,100);
  assert.equal(calls.length,0);
  await focus.observe(a,200);
  assert.deepEqual(calls[0].advanced,[{zoom:1},{focusMode:'continuous',pointsOfInterest:[a]}]);
  assert.equal(calls[0].width.ideal,1920);
  focus.observe(b,300);focus.observe(b,600);
  assert.equal(calls.length,1);
  await focus.observe(b,1500);
  focus.observe(b,3000);focus.observe(null,4000);
  assert.equal(calls.length,2);
  assert.equal(calls[1].advanced.length,2);
  focus.observe(b,4100);await focus.observe(b,4400);
  assert.equal(calls.length,3);
});
test('manual distance remains fixed until auto is requested',async()=>{
  const {focus,calls}=mock();
  await focus.apply({focusMode:'manual',focusDistance:5});
  focus.observe(b,0);await focus.observe(b,250);
  assert.equal(calls.length,1);
  await focus.apply({focusMode:'continuous'});
  focus.observe(a,500);await focus.observe(a,800);
  assert.equal(calls.length,3);
});
test('unsupported, ignored and rejected requests never claim focus',async()=>{
  const status=[];
  const noSupport=new HandFocus({},s=>status.push(s));
  assert.equal(noSupport.point,false);
  assert.match(status[0],/기기 기본/);
  const {track,focus,messages}=mock();
  track.applyConstraints=async()=>{};
  await focus.aim(a);
  assert.match(messages.at(-1),/미확인/);
  track.applyConstraints=async()=>{throw Error('unsupported')};
  await focus.aim(b);
  assert.equal(focus.point,false);
  assert.match(messages.at(-1),/거부/);
});
test('clockwise portrait overlay maps palm and touch back to the camera',()=>{
  const video={videoWidth:200,videoHeight:100,getBoundingClientRect:()=>({left:0,top:0,width:100,height:200})};
  for(const mx of [false,true]) for(const my of [false,true]){
    const view={rotate:true,mx,my};
    const x=mx?.4:.6, y=my?.8:.2;
    const p=palmPoint(Array(21).fill([x,y]),view);
    const q=previewPoint(video,{clientX:x*100,clientY:y*200},view);
    for(const pt of [p,q]) assert.ok(Math.hypot(pt.x-.2,pt.y-.4)<1e-6);
  }
});
