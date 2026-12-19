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
    this.worker.onmessage=({data})=>{const job=this.waiting.get(data.id);this.waiting.delete(data.id);clearTimeout(job?.timer);data.error?job?.reject(Error(data.error)):job?.resolve(data.blob);};
    this.worker.onerror=()=>this.close('JPEG 변환기를 실행하지 못했습니다.');
  }
  // Transfers the VideoFrame: the caller must not use it afterwards.
  async encode(frame){
    if(!this.worker)throw Error('JPEG 변환기가 종료됐습니다.');
    const id=this.next++;
    return new Promise((resolve,reject)=>{const timer=setTimeout(()=>this.close('JPEG 변환 응답 시간 초과'),15000);
      this.waiting.set(id,{resolve,reject,timer});
      try{this.worker.postMessage({id,frame},[frame]);}
      catch(error){clearTimeout(timer);this.waiting.delete(id);reject(error);}});
  }
  close(reason='JPEG 변환기가 종료됐습니다.'){this.worker?.terminate();this.worker=null;for(const job of this.waiting.values()){clearTimeout(job.timer);job.reject(Error(reason));}this.waiting.clear();}
}
// A timeout may mean that only the acknowledgement was lost. Verify the
// exact bytes before accepting a previously written, immutable frame ID.
async function upload(path,blob){
  try{await rgbAPI(path,blob);}
  catch(error){
    const saved=await fetch('/api/rgb/trials'+path,{cache:'no-store',signal:AbortSignal.timeout(3000)});
    if(!saved.ok)throw error;
    const [a,b]=await Promise.all([saved.arrayBuffer(),blob.arrayBuffer()]);
    const bytes=new Uint8Array(b);
    if(a.byteLength!==b.byteLength||!new Uint8Array(a).every((v,i)=>v===bytes[i]))throw error;
  }
}

export class RgbRecorder{
  constructor({trialId,startedMs,meta={},send=rgbAPI,maxPending=MAX_PENDING_IMAGES,
               concurrency=3,maxBytes=256*1024*1024,retryDelay=150}){
    Object.assign(this,{trialId,startedMs,meta,send,maxPending,concurrency,maxBytes,retryDelay});
    this.rows=[];this.pending=new Set();this.encoding=0;this.bytes=0;
    this.active=0;this.queue=[];this.failed=[];this.retries=0;
  }
  add(t,data,encode){
    const row={frame_id:this.rows.length,t_ms:t-this.startedMs,...data,image_status:'pending'};
    this.rows.push(row);
    // The raw limit applies only until compression, never to network requests.
    if(this.encoding>=this.maxPending){row.image_status='dropped_backpressure';return row;}
    this.encoding++;
    let encoding;
    try{encoding=encode();}catch(error){encoding=Promise.reject(error);}
    const job=Promise.resolve(encoding).finally(()=>this.encoding--).then(blob=>{
      if(!blob)throw Error('JPEG 변환 실패');
      const size=blob.size??0;
      if(size+this.bytes>this.maxBytes)throw Error('압축 이미지 저장 대기 용량 초과');
      this.bytes+=size;
      this.queue.push({row,blob,size});this.pump();
    }).catch(error=>{row.image_status='failed';row.image_error=error.message;})
      .finally(()=>this.pending.delete(job));
    this.pending.add(job);return row;
  }
  pump(){
    while(this.active<this.concurrency&&this.queue.length){
      const item=this.queue.shift();this.active++;
      const job=this.write(item).finally(()=>{this.active--;this.pending.delete(job);this.pump();});
      this.pending.add(job);
    }
  }
  async write(item){
    const {row,blob,size}=item;
    const path=`/${this.trialId}/frames/${row.frame_id}`;
    for(let attempt=0;attempt<3;attempt++){
      try{
        await (this.send===rgbAPI?upload:this.send)(path,blob);
        this.bytes-=size;row.image_status='saved';delete row.image_error;return;
      }catch(error){
        if(attempt===2){
          row.image_status='failed';row.image_error=error.message;
          this.failed.push(item);return;
        }
        this.retries++;
        if(this.retryDelay)await new Promise(r=>setTimeout(r,this.retryDelay*(attempt+1)));
      }
    }
  }
  async save(){
    // A manual retry resends only still-missing JPEGs before publishing trial.json.
    if(this.retryRequired){
      this.queue.push(...this.failed);this.failed=[];this.retryRequired=false;this.pump();
    }
    while(this.pending.size)await Promise.all(this.pending);
    if(this.failed.length){
      this.retryRequired=true;
      throw Error(`이미지 ${this.failed.length}장 전송 실패 · 좌표와 대기 이미지를 유지하고 있습니다.`);
    }
    return this.send(`/${this.trialId}/finish`,{...this.meta,started_ms:this.startedMs,
      duration_ms:this.rows.at(-1)?.t_ms??0,upload_retries:this.retries,frames:this.rows});
  }
}
