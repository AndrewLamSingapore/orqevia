import {feedbackModel} from './model.mjs';
/** Reuses its nodes on update so polling never replaces a focused action. */
export function mountFeedback(root, existing = {}) {
  const doc = root.ownerDocument || globalThis.document;
  const make = (tag, cls) => {const n=doc.createElement(tag);n.className=cls;return n;};
  root.classList.add('oq-feedback');
  const status=make('p','oq-feedback__status'), detail=make('p','oq-feedback__detail');
  status.setAttribute('role','status');status.setAttribute('aria-live','polite');status.setAttribute('aria-atomic','true');
  const track=existing.progress || make('div','oq-feedback__progress');
  const progress=make('progress','oq-feedback__meter'), count=make('p','oq-feedback__count');
  progress.setAttribute('aria-label','Task progress');track.removeAttribute('aria-hidden');track.replaceChildren(progress,count);
  const failure=make('p','oq-feedback__failure');failure.setAttribute('role','alert');failure.setAttribute('aria-atomic','true');
  const recovery=make('p','oq-feedback__recovery'), preservation=make('p','oq-feedback__preservation');
  const result=existing.result || make('div','oq-feedback__result');
  const actions=make('div','oq-feedback__actions'), buttons=new Map();
  // Reuse supplied PWA nodes and IDs; build once, then update in place.
  root.replaceChildren(status,detail,track,failure,recovery,preservation,result,actions);
  let disposed=false;
  function show(node, value) {if(node.textContent!==value)node.textContent=value;node.hidden=!value;node.classList.toggle('hidden',!value);}
  function update(input) {
    if(disposed)return;
    const m=feedbackModel(input);root.dataset.state=m.state;root.lang=m.locale;
    show(status,m.label);show(detail,m.detail);show(failure,m.failure);
    failure.setAttribute('role',m.alert?'alert':'status');show(recovery,m.recovery);show(preservation,m.preservation);
    track.hidden=!m.busy;track.classList.toggle('hidden',!m.busy);
    progress.setAttribute('aria-label',m.locale==='zh-CN'?'任务进度':'Task progress');
    if(m.progress){progress.max=m.progress.total;progress.value=m.progress.completed;}else{progress.removeAttribute('value');progress.max=1;}
    show(count,m.progressText);
    const rendered=m.result ? (m.state==='completed'?m.result:`${m.resultLabel}\n\n${m.result}`) : '';
    show(result,rendered);result.classList.add('oq-feedback__result');result.setAttribute('role','region');result.setAttribute('aria-label',m.resultLabel);
    for(const [id,b] of buttons)if(!m.actions.some(a=>a.id===id)){b.remove();buttons.delete(id);}
    for(const a of m.actions){let b=buttons.get(a.id);if(!b){b=make('button','oq-feedback__action');b.type='button';buttons.set(a.id,b);actions.append(b);}b.textContent=a.label;b.disabled=a.disabled;b.onclick=a.run;}
    actions.hidden=!m.actions.length;
    return m;
  }
  return {update,dispose(){disposed=true;for(const b of buttons.values())b.onclick=null;buttons.clear();root.replaceChildren();if(existing.progress)track.replaceChildren();if(existing.result)show(result,'');}};
}
