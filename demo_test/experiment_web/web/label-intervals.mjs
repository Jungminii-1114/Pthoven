export const LABEL_FINGERS=Object.freeze({thumb:'엄지',index:'검지',middle:'중지',ring:'약지',pinky:'소지'});
export const LABELS=Object.freeze({tap_attempt:'타건 시도',non_tap:'비타건',unknown:'판정 불가'});
// Fingers are independent: only intervals of the same finger may not overlap.
export function addInterval(intervals,{finger,label,from,to}){
  const first_frame_id=Math.min(from,to),last_frame_id=Math.max(from,to);
  if(intervals.some(i=>i.finger===finger&&i.first_frame_id<=last_frame_id&&first_frame_id<=i.last_frame_id))
    throw Error(`${LABEL_FINGERS[finger]} 라벨 구간이 겹칩니다. 기존 구간을 먼저 지우세요.`);
  return [...intervals,{finger,label,first_frame_id,last_frame_id}].sort((a,b)=>a.first_frame_id-b.first_frame_id);
}
