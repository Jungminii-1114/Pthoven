import test from 'node:test';
import assert from 'node:assert/strict';
import {VideoClock} from '../web/video-clock.mjs';
test('repeat display callbacks do not reach inference or storage twice',()=>{
  const frames=[];
  const v={readyState:4,videoWidth:1920,requestVideoFrameCallback(fn){this.cb=fn;return 1;}};
  const clock=new VideoClock(v,30,(_,s)=>frames.push(s));clock.start();
  for(let i=0;i<720;i++){
    clock.poll(i*1000/60);
    v.cb(0,{presentedFrames:i+1,mediaTime:(1+Math.floor(i/2))/30});
  }
  clock.stop();v.cb(0,{presentedFrames:721,mediaTime:20});
  assert.equal(frames.length,360);
  assert.equal(clock.duplicates,360);
});
test('older browser fallback limits continuous playback time to camera cadence',()=>{
  const v={readyState:4,videoWidth:1280};let n=0;
  const clock=new VideoClock(v,30,()=>n++);
  for(let i=0;i<720;i++){v.currentTime=(i+.2)/60;clock.poll(i*1000/60);}
  assert.equal(n,360);
});
test('presented frame gaps and repeated capture timestamps are distinguished',()=>{
  const frames=[];
  const c=new VideoClock({readyState:4,videoWidth:1280,requestVideoFrameCallback(){}},30,(_,s)=>frames.push(s));
  c.accept(1,1,10,10);c.accept(2,3,20,20);c.accept(3,4,30,20);
  assert.equal(frames.length,2);assert.equal(frames[1].presentation_gap,1);
});
