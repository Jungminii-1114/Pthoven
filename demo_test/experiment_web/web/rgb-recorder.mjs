// Pairs one RGB snapshot with the landmarks computed from that same snapshot.
export const MAX_PENDING_IMAGES=30;
export async function rgbAPI(path,body){
  const init=body===undefined?{}:body instanceof Blob?{method:'POST',headers:{'Content-Type':'image/jpeg'},body}:
    {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};
  const response=await fetch(`/api/rgb/trials${path}`,{...init,signal:AbortSignal.timeout(10000)});
  const data=await response.json();if(!response.ok)throw Error(data.error||`HTTP ${response.status}`);return data;
}
export class JpegEncoder{
  constructor(){
    this.waiting=new Map();this.next=0;this.worker=new Worker(new URL('./jpeg-worker.mjs',import.meta.url),{type:'module'});
    this.worker.onmessage=({data})=>{const job=this.waiting.get(data.id);this.waiting.delete(data.id);data.error?job?.reject(Error(data.error)):job?.resolve(data.blob);};
    this.worker.onerror=()=>this.close('JPEG 변환기를 실행하지 못했습니다.');
  }
  // Transfers the VideoFrame: the caller must not use it afterwards.
  async encode(frame){
    if(!this.worker)throw Error('JPEG 변환기가 종료됐습니다.');
    const id=this.next++;
    return new Promise((resolve,reject)=>{this.waiting.set(id,{resolve,reject});this.worker.postMessage({id,frame},[frame]);});
  }
  close(reason='JPEG 변환기가 종료됐습니다.'){this.worker?.terminate();this.worker=null;for(const job of this.waiting.values())job.reject(Error(reason));this.waiting.clear();}
}
export class RgbRecorder{
  constructor({trialId,startedMs,meta={},send=rgbAPI,maxPending=MAX_PENDING_IMAGES}){
    Object.assign(this,{trialId,startedMs,meta,send,maxPending});this.rows=[];this.pending=new Set();
  }
  // encode() is called before add() returns, so the caller can release its snapshot.
  add(t,data,encode){
    const row={frame_id:this.rows.length,t_ms:t-this.startedMs,...data,image_status:'pending'};
    this.rows.push(row);
    if(this.pending.size>=this.maxPending){row.image_status='dropped_backpressure';return row;}
    const job=encode().then(blob=>{if(!blob)throw Error('JPEG 변환 실패');return this.send(`/${this.trialId}/frames/${row.frame_id}`,blob);})
      .then(()=>{row.image_status='saved';},error=>{row.image_status='failed';row.image_error=error.message;})
      .finally(()=>this.pending.delete(job));
    this.pending.add(job);return row;
  }
  async save(){
    while(this.pending.size)await Promise.all(this.pending);
    return this.send(`/${this.trialId}/finish`,{...this.meta,started_ms:this.startedMs,duration_ms:this.rows.at(-1)?.t_ms??0,frames:this.rows});
  }
}
