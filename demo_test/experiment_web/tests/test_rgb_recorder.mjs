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
  const recorder=new RgbRecorder({trialId:'t1',startedMs:0,maxPending:2,send:async(path,body)=>{if(path.endsWith('/0'))throw Error('disk');return body;}});
  for(let n=0;n<3;n++)recorder.add(n+1,{landmarks:null},()=>{encoded++;return Promise.resolve(n===1?null:'image');});
  assert.equal(encoded,2);
  const saved=await recorder.save();
  assert.deepEqual(saved.frames.map(r=>r.image_status),['failed','failed','dropped_backpressure']);
  assert.equal(saved.frames[0].image_error,'disk');
});

test('thumb and ring intervals are independent; the same finger cannot overlap',()=>{
  let list=addInterval([],{finger:'thumb',label:'tap_attempt',from:8,to:5});
  list=addInterval(list,{finger:'ring',label:'unknown',from:5,to:8});
  assert.deepEqual(list[0],{finger:'thumb',label:'tap_attempt',first_frame_id:5,last_frame_id:8});
  assert.throws(()=>addInterval(list,{finger:'ring',label:'non_tap',from:8,to:12}),/약지/);
  assert.equal(addInterval(list,{finger:'ring',label:'non_tap',from:9,to:12}).length,3);
});
