import test from 'node:test';
import assert from 'node:assert/strict';
import {RECORDING_PROTOCOL,recordingCue} from '../web/tap-recording-protocol.mjs';

test('recording gives the player preparation and a full return tail after ten seconds',()=>{
  assert.equal(RECORDING_PROTOCOL.prepare_ms,1000);
  assert.equal(RECORDING_PROTOCOL.play_ms,10000);
  assert.equal(RECORDING_PROTOCOL.return_ms,1000);
  assert.equal(RECORDING_PROTOCOL.total_ms,12000);
  assert.equal(recordingCue(999).phase,'prepare');
  assert.equal(recordingCue(1000).phase,'play');
  assert.equal(recordingCue(10999).phase,'play');
  assert.equal(recordingCue(11000).phase,'return');
  assert.equal(recordingCue(11999).phase,'return');
  assert.equal(recordingCue(12000).phase,'complete');
});

import {trialPlan,selectedCount} from '../web/tap-recording-protocol.mjs';
test('neighbor trial separates the scored and instructed fingers',()=>{
  for(const other of ['index','ring']){
    const plan=trialPlan('neighbor','middle',other,10);
    assert.equal(plan.instructed_finger,other);
    assert.equal(plan.selected_finger,'middle');
    assert.equal(plan.expected_selected_taps,0);
    assert.equal(plan.planned_actions,10);
  }
  assert.throws(()=>trialPlan('neighbor','middle','middle',10));
});
test('rest, air and small taps preserve distinct instructions',()=>{
  assert.equal(trialPlan('rest','middle',null,10).planned_actions,0);
  assert.equal(trialPlan('air_tap','middle',null,10).expected_selected_taps,0);
  assert.equal(trialPlan('small_tap','middle',null,10).expected_selected_taps,10);
});
test('only selected candidates inside the practice interval count',()=>{
  const predictions=[999,1000,10999,11000].map(t_ms=>({t_ms,finger:'middle'}));
  predictions.push({t_ms:5000,finger:'index'});
  assert.equal(selectedCount({predictions,selected_finger:'middle',practice_window_ms:{start:1000,end:11000}}),2);
});
