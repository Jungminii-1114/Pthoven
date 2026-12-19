// Visual collection cues only. Cue times are not ground-truth tap labels.
export const RECORDING_PROTOCOL=Object.freeze({name:'prepare-play-return-v1',prepare_ms:1000,play_ms:10000,return_ms:1000,total_ms:12000});
export function recordingCue(elapsedMs){
  const p=RECORDING_PROTOCOL;
  if(elapsedMs<p.prepare_ms)return {phase:'prepare',text:`준비 ${((p.prepare_ms-elapsedMs)/1000).toFixed(1)}초 · 손을 편하게 내려놓으세요.`};
  if(elapsedMs<p.prepare_ms+p.play_ms)return {phase:'play',text:`연주 ${((elapsedMs-p.prepare_ms)/1000).toFixed(1)} / 10초`};
  if(elapsedMs<p.total_ms)return {phase:'return',text:`마무리 ${((p.total_ms-elapsedMs)/1000).toFixed(1)}초 · 마지막 손가락을 내려놓고 유지하세요.`};
  return {phase:'complete',text:'기록 완료'};
}

// This is the operator's plan. Never treat the intended count as an observed label.
export function trialPlan(scenario,selected,neighbor,actions){
  const movesOther=scenario==='neighbor';
  if(movesOther&&(!neighbor||neighbor===selected))throw Error('판정 손가락과 다른 동작 손가락을 선택하세요.');
  const count=scenario==='rest'?0:actions;
  const positive=['single_tap','repeat','small_tap','lighting'].includes(scenario);
  const negative=['rest','neighbor','air_tap','slide','hand_move'].includes(scenario);
  return {scenario,selected_finger:selected,
    instructed_finger:['rest','hand_move'].includes(scenario)?null:movesOther?neighbor:selected,
    planned_actions:count,expected_selected_taps:negative?0:positive?count:null};
}
export function selectedCount(trial){
  const {start,end}=trial.practice_window_ms;
  return trial.predictions.filter(e=>e.finger===trial.selected_finger&&e.t_ms>=start&&e.t_ms<end).length;
}
