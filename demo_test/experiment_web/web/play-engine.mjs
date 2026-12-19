// X is in the unmirrored video frame, never in the letterboxed viewport.
export function keyAt(x,mirror,width,pan){
  if(!Number.isFinite(x)||x<0||x>1)return -1;
  const u=((mirror?1-x:x)-(1-width)*pan)/width;
  return u<0||u>1?-1:Math.min(4,Math.floor(u*5));
}
export class Round{
  constructor(notes,mode,bpm,start){
    this.notes=notes;this.mode=mode;this.beat=60000/bpm;this.start=start;
    this.cursor=0;this.hits=0;this.wrong=0;this.missed=0;this.combo=0;this.best=0;
    this.perfect=0;this.tolerance=Math.min(260,this.beat*.4);
  }
  get done(){return this.cursor>=this.notes.length;}
  get next(){return this.notes[this.cursor]?.[0];}
  due(i){return this.start+this.notes[i][1]*this.beat;}
  expire(t){
    if(this.mode==='wait')return 0;
    const before=this.cursor;
    while(!this.done&&t>this.due(this.cursor)+this.tolerance){
      this.cursor++;this.missed++;this.combo=0;
    }
    return this.cursor-before;
  }
  press(k,t){
    if(this.done||k<0||k>4||t<this.start-(this.mode==='beat'?this.tolerance:0))return null;
    this.expire(t);
    if(this.done)return null;
    const delta=t-this.due(this.cursor);
    if(this.mode==='beat'&&delta < -this.tolerance)return 'early';
    if(k!==this.next){this.combo=0;this.wrong++;return 'wrong';}
    this.hits++;this.cursor++;this.best=Math.max(this.best,++this.combo);
    if(this.mode==='beat'&&Math.abs(delta)<=100){this.perfect++;return 'perfect';}
    return 'hit';
  }
}
