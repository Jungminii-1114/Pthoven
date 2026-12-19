import test from 'node:test';
import assert from 'node:assert/strict';
import {CameraSession,isIPhone,cameraError,discoverPhone,describeInventory} from '../web/camera-session.mjs';
const delay=ms=>new Promise(r=>setTimeout(r,ms));
function fakeStream(label='MacBook Camera',id='mac'){
  const listeners={};
  const track={label,readyState:'live',stopped:0,getSettings:()=>({deviceId:id}),stop(){this.stopped++;this.readyState='ended';},addEventListener:(type,cb)=>listeners[type]=cb};
  return {getTracks:()=>[track],getVideoTracks:()=>[track],track,listeners};
}
test('default camera requests video only at soft ideal resolution',async()=>{
  const stream=fakeStream();let constraints;
  const session=new CameraSession({getUserMedia:async c=>(constraints=c,stream)});
  assert.equal(await session.connect(),stream);assert.equal(session.phase,'streaming');
  assert.equal(constraints.audio,false);assert.equal(constraints.video.width.ideal,1920);assert.equal(constraints.video.deviceId,undefined);
  session.stop();assert.equal(stream.track.stopped,1);
});
test('explicit iPhone selection uses exact device and stops previous camera',async()=>{
  const mac=fakeStream(),phone=fakeStream('iPhone Camera','phone');let n=0,requested;
  const session=new CameraSession({getUserMedia:async c=>{requested=c;return n++?phone:mac;}});
  await session.connect();await session.connect('phone');
  assert.equal(requested.video.deviceId.exact,'phone');assert.equal(mac.track.stopped,1);assert.equal(session.stream,phone);session.stop();
});
test('selected device failure is reported, never silently replaced with MacBook',async()=>{
  let count=0;const session=new CameraSession({getUserMedia:async()=>{count++;throw Object.assign(Error(),{name:'OverconstrainedError'});}});
  await assert.rejects(session.connect('missing'),{name:'OverconstrainedError'});assert.equal(count,1);assert.equal(session.phase,'error');
});
test('stop during pending permission disposes late stream without reopening',async()=>{
  let resolve;const stream=fakeStream();const session=new CameraSession({getUserMedia:()=>new Promise(r=>resolve=r)});
  const pending=session.connect();session.stop();resolve(stream);assert.equal(await pending,null);assert.equal(session.stream,null);assert.equal(stream.track.stopped,1);
});
test('timeout rejects and releases stream that arrives later',async()=>{
  let resolve;const stream=fakeStream();const session=new CameraSession({getUserMedia:()=>new Promise(r=>resolve=r)},()=>{},10);
  await assert.rejects(session.connect(),{name:'TimeoutError'});resolve(stream);await delay(0);
  assert.equal(stream.track.stopped,1);assert.equal(session.stream,null);assert.equal(session.phase,'error');
});
test('device refresh failure does not close working stream',async()=>{
  const stream=fakeStream();const session=new CameraSession({getUserMedia:async()=>stream,enumerateDevices:async()=>{throw Error('enumeration failed');}});
  await session.connect();await assert.rejects(session.refresh());assert.equal(stream.track.stopped,0);assert.equal(session.stream,stream);session.stop();
});
test('track ended transitions to a recoverable disconnection state',async()=>{
  const stream=fakeStream();const session=new CameraSession({getUserMedia:async()=>stream});await session.connect();
  stream.listeners.ended();assert.equal(session.phase,'ended');assert.equal(session.stream,null);assert.ok(session.lastError.message.includes('다시 연결'));
});
test('labels and actionable permission errors are exposed',()=>{
  assert.equal(isIPhone({label:'정민의 iPhone 카메라'}),true);assert.equal(isIPhone({label:'FaceTime HD Camera'}),false);
  assert.match(cameraError({name:'NotAllowedError'}),/권한/);assert.match(cameraError({name:'NotReadableError'}),/다른 앱/);
});

const phone={label:'정민의 iPhone13 Pro 카메라',deviceId:'phone'};
const desk={label:'정민의 iPhone13 Pro 데스크뷰 카메라',deviceId:'desk'};
const opts={active:()=>true,permission:async()=>'granted',progress:()=>{},delay:async()=>{}};
test('prefer the regular phone over both Desk View variants, even after delayed discovery',async()=>{
  let reads=0;
  assert.equal(isIPhone({label:'iPhone Desk View Camera'}),false);
  assert.match(describeInventory([desk])[0],/데스크뷰/);
  const result=await discoverPhone({...opts,refresh:async()=>++reads<4?[desk]:[desk,phone]});
  assert.equal(reads,4);assert.equal(result,phone);
});
test('hidden camera labels get one permission probe, never default selection',async()=>{
  let probes=0;
  const result=await discoverPhone({...opts,refresh:async()=>probes?[phone]:[{label:'',deviceId:''}],probe:async()=>probes++});
  assert.equal(result,phone);assert.equal(probes,1);
});
test('blocked permission is distinct from a missing device',async()=>{
  await assert.rejects(discoverPhone({...opts,refresh:async()=>[],permission:async()=>'denied',probe:async()=>assert.fail()}),{name:'NotAllowedError'});
  assert.equal(await discoverPhone({...opts,refresh:async()=>[desk]}),null);
});
test('cancel ignores delayed results and multiple phones require manual choice',async()=>{
  let active=true;
  assert.equal(await discoverPhone({...opts,active:()=>active,refresh:async()=>{active=false;return [phone];}}),null);
  await assert.rejects(discoverPhone({...opts,refresh:async()=>[phone,{...phone,deviceId:'second'}]}),{name:'MultiplePhones'});
});
test('failed or mismatched replacement retains the existing live video',async()=>{
  const mac=fakeStream(),wrong=fakeStream('unexpected','other');
  let calls=0;
  const session=new CameraSession({getUserMedia:async()=>{
    if(++calls===1)return mac;
    if(calls===2)throw Object.assign(Error(),{name:'NotReadableError'});
    return wrong;
  }});
  await session.connect();
  await assert.rejects(session.connect('phone'),{name:'NotReadableError'});
  await assert.rejects(session.connect('phone'),{name:'DeviceMismatch'});
  assert.equal(wrong.track.stopped,1);assert.equal(session.stream,mac);
  assert.equal(mac.track.stopped,0);session.stop();
});
test('a stale enumeration cannot replace newer devices',async()=>{
  let resolve;
  const media={enumerateDevices:()=>new Promise(r=>resolve=r)};
  const session=new CameraSession(media),first=session.refresh();
  media.enumerateDevices=async()=>[{...phone,kind:'videoinput'}];
  await session.refresh();resolve([]);await first;
  assert.equal(session.devices[0].deviceId,'phone');
});
