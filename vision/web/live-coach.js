// Shared by the song guide and the two-pad drill. Apply only after explicit choice.
globalThis.PthovenCoach = function (panel, tempo, now) {
  let pending;
  const clear = () => {
    pending = null;
    panel.hidden = true;
    panel.replaceChildren();
  };
  tempo.addEventListener('change', clear);
  function element(parent, tag, text) {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.append(node);
    return node;
  }
  // A dialog, not a new tab: a hidden game tab stops sending camera frames and ends the session.
  function openReport(url) {
    const dialog=document.createElement('dialog');
    dialog.setAttribute('aria-label','상세 분석 레포트');
    dialog.style.cssText='width:min(1160px,96vw);height:94vh;max-width:none;max-height:none;padding:0;border:0;border-radius:14px;overflow:hidden;background:#fff';
    const close=element(dialog,'button','닫고 연습으로 돌아가기');
    close.type='button';
    close.style.cssText='display:block;width:100%;height:48px;border:0;background:#211f48;color:#fff;font:600 16px sans-serif;cursor:pointer';
    close.onclick=()=>dialog.close();
    const frame=document.createElement('iframe');
    frame.title='상세 분석 레포트';
    frame.src=url;
    frame.style.cssText='display:block;width:100%;height:calc(100% - 48px);border:0';
    dialog.append(frame);
    dialog.addEventListener('close',()=>dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
  }
  function show(score) {
    clear();
    const data = score?.coach;
    if (!data) return;
    panel.hidden = false;
    const p = data.profile;
    element(panel, 'strong', '연습 코치 · ' + (!p || p.model_id === 'local-policy' ? '로컬 정책' : p.model_id)
      + (p?.fallback_from ? ' (Gemini 응답 없음)' : ''));
    const c = score.counts;
    element(panel, 'p', `${score.bpm} BPM · 일치 ${c.matched} · 오음 ${c.wrong} · 누락 ${c.missed} · 추가 ${c.extra} · 보류 ${c.unknown}`);
    if (data.comparison) {
      const comparison = data.comparison.intervention_comparison;
      const ratio = comparison?.metric_deltas.find(d => d.metric_name === 'matched_note_ratio');
      const pct = x => Math.round(100*x)+'%';
      element(panel, 'p', ratio && ratio.before_value != null && ratio.after_value != null
        ? `템포 변경 전후 · 공통 구간 일치율 ${pct(ratio.before_value)} → ${pct(ratio.after_value)}`
        : '비교 가능한 구간이 부족해 전후 평가를 보류했어요.');
    }
    if (data.message) element(panel, 'p', data.message);
    if (score.mean_signed_error_ms != null) {
      const mean=Math.round(score.mean_signed_error_ms);
      element(panel,'p', `평균 판정 시점 · 기준 박자보다 ${Math.abs(mean)} ms ${mean<0?'빠름':'늦음'} · 접촉 미확인`);
    }
    for (const error of data.errors) element(panel,'p',error);
    if (data.command) {
      const {ticket, policy, state, next_id, ttl} = data.command;
      const target = ticket.change_set[0].arguments.bpm;
      const button = element(panel, 'button', `다음 연습에 ${target} BPM 적용`);
      button.type='button';
      button.className='button primary';
      const expires = now()+Math.max(0,ttl-1000);
      button.onclick=()=>{
        button.disabled=true;
        if (+tempo.value !== state.actual_config.bpm) {
          button.textContent='직접 선택한 템포를 유지합니다';
          return;
        }
        const client = globalThis.PthovenPracticeCommand.createClient({
          state,policy,now,
          applyAtomic(next) {tempo.value=String(next.actual_config.bpm);},
          save(entries) {sessionStorage.setItem('pthoven-last-command',JSON.stringify(entries));}
        });
        const reply = client.apply_command_and_ack(ticket,{
          clock_id:state.clock_id,expires_at_ms:expires,boundary:'next_segment',effective_attempt_ref:next_id
        });
        if (reply.outcome==='applied' && +tempo.value===target) {
          pending={ack:reply.data,expires};
          button.textContent=`${target} BPM 선택 완료 · 같은 연습을 다시 시작하세요`;
        } else button.textContent='적용 보류 · 템포를 직접 선택하세요';
      };
    }
    if (data.detail_url) {
      const open=element(panel,'button','상세 분석 레포트 보기');
      open.type='button';
      open.className='button';
      open.onclick=()=>openReport(data.detail_url);
    }
    if (data.report) {
      const details=element(panel,'details','');
      element(details,'summary','판정 근거 보기');
      for (const section of data.report.rendered_sections) {
        element(details,'strong',section.title);
        for (const line of section.lines) element(details,'p',line);
      }
      const save=element(details,'button','보고서 JSON 저장');
      save.type='button';
      save.onclick=()=>{
        const url=URL.createObjectURL(new Blob([JSON.stringify(score,null,2)],{type:'application/json'}));
        const a=document.createElement('a');
        a.href=url; a.download='pthoven-'+score.attempt_id+'.json'; a.click();
        setTimeout(()=>URL.revokeObjectURL(url),10000);
      };
    }
  }
  function take() {
    const ack=pending && pending.expires>now() && pending.ack.applied_values.bpm===+tempo.value ? pending.ack : null;
    clear();
    return ack;
  }
  return {show, clear, take};
};
