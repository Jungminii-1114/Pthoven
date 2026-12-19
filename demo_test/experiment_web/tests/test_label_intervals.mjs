import test from 'node:test';
import assert from 'node:assert/strict';
import {LABEL_FINGERS,addInterval} from '../web/label-intervals.mjs';

test('all five fingers can be labelled',()=>{
  assert.deepEqual(Object.keys(LABEL_FINGERS),['thumb','index','middle','ring','pinky']);
  assert.throws(()=>addInterval(addInterval([],{finger:'index',label:'tap_attempt',from:1,to:2}),{finger:'index',label:'non_tap',from:2,to:3}),/검지/);
});
