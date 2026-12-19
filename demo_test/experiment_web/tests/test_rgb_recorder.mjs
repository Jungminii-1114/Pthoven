import test from 'node:test';
import assert from 'node:assert/strict';
import {RgbRecorder} from '../web/rgb-recorder.mjs';
import {addInterval} from '../web/label-intervals.mjs';

test('each image upload keeps the frame ID of its landmarks, even out of order',async()=>{
  const sent=[],gates=[];
  const recorder=new RgbRecorder({trialId:'t1',startedMs:100,meta:{setup_id:'c01'},send:async(path,body)=>{sent.push([path,body]);return body;}});
  for(const n of [0,1])recorder.add(110+n*16,{landmarks:`points-${n}`},()=>new Promise(r=>gates.push(()=>r(`image-${n}`))));
  gates[1]();gates[0]();
  const saved=await recorder.save();
  assert.deepEqual(sent.slice(0,2).sort(),[['/t1/frames/0','image-0'],['/t1/frames/1','image-1']]);
  assert.equal(sent[2][0],'/t1/finish');
  assert.deepEqual(saved.frames.map(r=>[r.frame_id,r.t_ms,r.landmarks,r.image_status]),[[0,10,'points-0','saved'],[1,26,'points-1','saved']]);
  assert.equal(saved.setup_id,'c01');
});

test('snapshot is encoded synchronously and failures stay visible on their own frame',async()=>{
  let encoded=0;
  const recorder=new RgbRecorder({trialId:'t1',startedMs:0,maxPending:2,send:async(path,body)=>{return body;}});
  for(let n=0;n<3;n++)recorder.add(n+1,{landmarks:null},()=>{encoded++;return Promise.resolve(n===1?null:'image');});
  assert.equal(encoded,2);
  const saved=await recorder.save();
  assert.deepEqual(saved.frames.map(r=>r.image_status),['saved','failed','dropped_backpressure']);
  assert.match(saved.frames[1].image_error,/JPEG/);
});

test('thumb and ring intervals are independent; the same finger cannot overlap',()=>{
  let list=addInterval([],{finger:'thumb',label:'tap_attempt',from:8,to:5});
  list=addInterval(list,{finger:'ring',label:'unknown',from:5,to:8});
  assert.deepEqual(list[0],{finger:'thumb',label:'tap_attempt',first_frame_id:5,last_frame_id:8});
  assert.throws(()=>addInterval(list,{finger:'ring',label:'non_tap',from:8,to:12}),/약지/);
  assert.equal(addInterval(list,{finger:'ring',label:'non_tap',from:9,to:12}).length,3);
});

test('360 frames survive a blocked network with at most 3 concurrent transfers',async()=>{
  let release,active=0,peak=0;
  const gate=new Promise(r=>release=r);
  const recorder=new RgbRecorder({trialId:'slow',startedMs:0,send:async(path,body)=>{
    if(path.endsWith('/finish'))return body;
    active++;peak=Math.max(peak,active);await gate;active--;
  }});
  for(let i=0;i<360;i++){
    recorder.add(i*1000/30,{source_frame:i},async()=>new Blob(['jpg']));
    await new Promise(resolve=>setImmediate(resolve));
  }
  assert.equal(recorder.queue.length,357);
  release();const result=await recorder.save();
  assert.equal(peak,3);assert.equal(recorder.bytes,0);
  assert.equal(result.frames.filter(x=>x.image_status==='saved').length,360);
});

test('failed upload blocks publication until retry and never resends successful IDs',async()=>{
  const calls=[];
  let offline=true;
  const recorder=new RgbRecorder({trialId:'retry',startedMs:0,retryDelay:0,send:async(path,body)=>{
    calls.push(path);if(path.endsWith('/0')&&offline)throw Error('disk');return body;
  }});
  for(let i=0;i<2;i++)recorder.add(i+1,{},async()=>new Blob(['jpg']));
  await assert.rejects(recorder.save(),/전송 실패/);
  assert(!calls.some(x=>x.endsWith('/finish')));
  offline=false;
  const result=await recorder.save();
  assert.equal(calls.filter(x=>x.endsWith('/1')).length,1);
  assert.equal(result.frames[0].image_status,'saved');
  assert.equal(recorder.bytes,0);
});
