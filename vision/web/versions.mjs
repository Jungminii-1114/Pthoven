// The two octave views share a camera session. Palm Motion has its own tracker.
export function versions(nav, current, onLayout) {
  const options=[
    ['양손','/motion-lab.html?mode=multi'],
    ['가로','/v2.html'],
    ['세로','/v3.html']
  ];
  const mark=number=>{
    [...nav.children].forEach((link,i)=>{
      if(i+1===number) link.setAttribute('aria-current','page');
      else link.removeAttribute('aria-current');
    });
  };
  options.forEach(([label,url],i)=>{
    const link=document.createElement('a');
    link.textContent='Ver '+(i+1)+' · '+label;
    link.href=url;
    link.onclick=event=>{
      if(event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if(link.getAttribute('aria-current')) return event.preventDefault();
      if(i>0 && onLayout){
        event.preventDefault();
        if(!onLayout(i+1)) return;
        history.replaceState(null,'',url);
        mark(i+1);
      }
    };
    nav.append(link);
  });
  mark(current);
  nav.hidden=false;
}
