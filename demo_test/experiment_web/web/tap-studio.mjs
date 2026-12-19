import {playInput} from './tap-lab.mjs';
import {initPlay} from './play.mjs';
import {trialPlan,selectedCount} from './tap-recording-protocol.mjs';

const el = id => document.getElementById(id);
const game=initPlay(playInput,open=>showPanel(open));
const tabs = document.querySelectorAll('[data-tab]');
function selectTab(id) {
  game.visible(id==="play");
  for (const tab of tabs) {
    const active = tab.dataset.tab === id;
    tab.setAttribute('aria-pressed', String(active));
    el(tab.dataset.tab).hidden = !active;
  }
  if (id === 'test' || id === 'data') el(id+'Fields').append(el('trialFields'));
  el('scroll').scrollTop = 0;
}
for (const button of document.querySelectorAll('[data-tab],[data-next]')) {
  button.onclick = () => selectTab(button.dataset.tab || button.dataset.next);
}
const mode=new URLSearchParams(location.search).get('mode');
selectTab(mode==='skin'?'data':mode==='play'?'play':'devices');
function showPanel(open) {
  document.body.classList.toggle('open', open);
  el('panel').hidden = !open;
  el('toggle').setAttribute('aria-expanded', String(open));
  el('toggle').textContent = open ? '설정 닫기 ×' : '입력 설정 ☰';
}
showPanel(true);
el('toggle').onclick = () => showPanel(el('panel').hidden);
el('startCamera').onclick = () => {
  showPanel(true);
  selectTab('devices');
  el('connect').click();
};
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') {if(game.running())game.exit();else showPanel(false);}
});
el('dock').onclick = () => {
  const left = document.body.classList.toggle('left');
  el('dock').textContent = left ? '오른쪽으로 →' : '← 왼쪽으로';
};

const handle = el('resize');
const isLeft = () => document.body.classList.contains('left');
function resize(width) {
  const max = Math.min(620, Math.floor(innerWidth * 0.55));
  const value = Math.max(320, Math.min(width, max));
  document.body.style.setProperty('--panel', 'min(' + value + 'px, 55vw)');
  handle.setAttribute('aria-valuenow', value);
  handle.setAttribute('aria-valuemin', 320);
  handle.setAttribute('aria-valuemax', max);
}
handle.onpointerdown = e => handle.setPointerCapture(e.pointerId);
handle.onpointermove = e => {
  if (handle.hasPointerCapture(e.pointerId)) resize((isLeft() ? e.clientX : innerWidth - e.clientX) - 22);
};
handle.onkeydown = e => {
  if (!['ArrowLeft','ArrowRight'].includes(e.key)) return;
  e.preventDefault();
  resize(el('panel').offsetWidth + ((e.key === 'ArrowRight') === isLeft() ? 20 : -20));
};
window.matchMedia('(max-width:760px)').onchange = () => document.body.style.removeProperty('--panel');

const counts = new Map();
function label(id) { return el(id).selectedOptions[0].textContent; }
function displayPlan(){
  const scenario=el('scenario').value,finger=el('finger').value;
  el('movingField').hidden=scenario!=='neighbor';
  el('actionsField').hidden=!['neighbor','single_tap','small_tap','repeat','air_tap','lighting'].includes(scenario);
  const plan=trialPlan(scenario,finger,el('movingFinger').value,el('plannedActions').valueAsNumber);
  const motion=scenario==='rest'?'정지':scenario==='hand_move'?'손 전체':scenario==='neighbor'?label('movingFinger'):label('finger');
  const expected=Number.isFinite(plan.expected_selected_taps)?' · 기대 '+plan.expected_selected_taps+'회':'';
  el('testPlan').textContent='노란 원 = 판정 '+label('finger')+' · 동작 '+motion+expected;
}
function setNeighbors(){
  const fingers=['thumb','index','middle','ring','pinky'];
  const index=fingers.indexOf(el('finger').value);
  el('movingFinger').replaceChildren(...[...el('finger').options]
    .filter(o=>Math.abs(fingers.indexOf(o.value)-index)===1).map(o=>new Option(o.text,o.value)));
  if(el('finger').value==='index')el('movingFinger').value='middle';
  displayPlan();
}
el('scenario').onchange=()=>{
  el('plannedActions').value=el('scenario').value==='repeat'?20:10;
  displayPlan();
};
el('movingFinger').onchange=displayPlan;
el('plannedActions').oninput=displayPlan;
el('finger').addEventListener('change',setNeighbors);
setNeighbors();
function display() {
  el('chosen').textContent = label('handSide') + ' · ' + label('finger');
  el('hits').textContent = counts.get(el('finger').value) || 0;
}
el('zero').onclick = () => {
  counts.delete(el('finger').value);
  display();
};
document.addEventListener('tap-events', ({detail}) => {
  for (const e of detail) counts.set(e.finger, (counts.get(e.finger) || 0) + 1);
  display();
});
document.addEventListener('tap-complete', ({detail: trial}) => {
  const {start,end} = trial.practice_window_ms;
  const n = selectedCount(trial);
  const finger = [...el('finger').options].find(o => o.value === trial.selected_finger).text;
  const result = finger + ' · ' + (trial.duration_ms < end ? '부분 기록' : '연주 10초') + ' · 타건 후보 ' + n + '회';
  el('result').textContent = result;
  el('cue').textContent = result;
});
function observe(id, callback) {
  new MutationObserver(callback).observe(el(id), {childList:true,subtree:true,characterData:true});
}
observe('count', () => {
  if (el('count').textContent === '0') { counts.clear(); display(); }
});
el('finger').addEventListener('change',display);
el('handSide').addEventListener('change',display);
observe('calibrated', display);
display();
observe('status', () => {
  const msg = el('status').textContent;
  if (!msg.startsWith('연주 기록을 완료')) el('cue').textContent = msg;
});
observe('calibrationProgress', () => { el('cue').textContent = el('calibrationProgress').textContent; });
observe('trackerState', () => {
  if (!el('recordQuick').disabled && !el('rest').disabled) el('cue').textContent = el('trackerState').textContent;
});

// A hand landmark diagram for the idle camera view.
const chains = [
  [[128,194],[86,170],[67,147],[46,132],[30,111]],
  [[128,194],[92,101],[84,73],[81,51],[79,33]],
  [[92,101],[125,94],[125,61],[126,40],[127,21]],
  [[125,94],[156,100],[163,71],[167,51],[171,36]],
  [[156,100],[185,113],[198,94],[207,80],[216,69]],
  [[185,113],[128,194]]
];
const draw = (tag, attrs) => {
  const shape = document.createElementNS('http://www.w3.org/2000/svg',tag);
  for (const [key,value] of Object.entries(attrs)) shape.setAttribute(key,value);
  el('skeleton').append(shape);
};
for (const chain of chains) draw('polyline',{points:chain.join(' '),stroke:'#74dbbe'});
for (const [cx,cy] of chains.flat()) draw('circle',{cx,cy,r:3.2,fill:'#a6f6da',stroke:'none'});
draw('circle',{cx:79,cy:33,r:10,stroke:'#ffcf85'});
