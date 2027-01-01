'use client';
import {createElement as h} from 'react';
import {feedbackModel} from './model.mjs';
/** Pure render: works in SSR, React web and hydration without injected HTML. */
export function TaskFeedback(props) {
  const m=feedbackModel(props);
  return h('section', {className:'oq-feedback',lang:m.locale,'data-state':m.state},
    h('p',{className:'oq-feedback__status',role:'status','aria-live':'polite','aria-atomic':true},m.label),
    m.detail&&h('p',{className:'oq-feedback__detail'},m.detail),
    m.busy&&h('div',{className:'oq-feedback__progress'},h('progress',{className:'oq-feedback__meter','aria-label':m.locale==='zh-CN'?'任务进度':'Task progress',max:m.progress?.total||1,...(m.progress?{value:m.progress.completed}:{})}),m.progress&&h('p',null,m.progressText)),
    m.failure&&h('p',{className:'oq-feedback__failure',role:m.alert?'alert':'status'},m.failure),
    m.recovery&&h('p',null,m.recovery),m.preservation&&h('p',null,m.preservation),
    m.result&&h('div',{className:'oq-feedback__result',role:'region','aria-label':m.resultLabel},m.state==='completed'?m.result:`${m.resultLabel}\n\n${m.result}`),
    m.actions.length>0&&h('div',{className:'oq-feedback__actions'},...m.actions.map(a=>h('button',{key:a.id,type:'button',className:'oq-feedback__action',disabled:a.disabled,onClick:a.run},a.label))));
}
