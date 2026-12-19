import test from 'node:test';
import assert from 'node:assert/strict';
import {songs} from '../web/play-songs.mjs';
import {keyAt,Round} from '../web/play-engine.mjs';
test('normalized camera keys respect mirror and horizontal offsets',()=>{
  assert.equal(keyAt(.32,false,.5,.5),0);
  assert.equal(keyAt(.32,true,.5,.5),4);
  assert.equal(keyAt(.1,false,.5,.5),-1);
  assert.equal(keyAt(undefined,false,.5,.5),-1);
});
test('practice advances only on correct keys after countdown',()=>{
  const r=new Round(songs[0].notes,'wait',60,100);
  assert.equal(r.press(0,50),null);
  assert.equal(r.press(3,200),'wrong');
  for(const [key,i] of songs[0].notes)r.press(key,300+i*1000);
  assert.equal(r.hits,9);assert.equal(r.wrong,1);assert(r.done);
});
test('rhythm mode skips expired notes, ignores early input, counts a note once',()=>{
  const r=new Round(songs[0].notes,'beat',60,2000);
  assert.equal(r.press(0,1999),'perfect');assert.equal(r.press(0,2010),'early');
  assert.equal(r.press(4,4000),'perfect');assert.equal(r.missed,1);
  r.expire(15000);assert(r.done);assert.equal(r.hits+r.missed,9);
});
test('all shipped arrangements can be completed in time',()=>{
  for(const song of songs){
    const r=new Round(song.notes,'beat',90,1000);
    song.notes.forEach(([k],i)=>{assert(k>=0&&k<5);assert.equal(r.press(k,r.due(i)),'perfect');});
    assert(r.done);assert.equal(r.missed,0);
  }
});
