/** Presentation only: no execution, storage, transport or automatic retries. */
export const VERSION = '1.0.1';
const states = {
  idle: ['Ready', '就绪'], queued: ['Queued', '排队中'], running: ['Running', '进行中'],
  needs_input: ['Needs your input', '需要您补充信息'], completed: ['Completed', '已完成'],
  partial: ['Completed with failures', '已结束，部分失败'], failed: ['Failed', '失败'],
  cancelled: ['Cancelled', '已取消'], offline: ['Offline', '离线'], unknown: ['Status unavailable', '状态不可用'],
};
const aliases = {pending:'queued', waiting:'queued', recovering:'running', interrupted:'needs_input', cancellation_requested:'needs_input', reconciliation_required:'needs_input', 'waiting for resource':'queued', working:'running', in_progress:'running', waiting_for_input:'needs_input', blocked:'needs_input', completed_with_failures:'partial', succeeded:'completed', error:'failed'};
const text = (value, limit = 40000) => typeof value === 'string' ? value.slice(0, limit) : '';
export function feedbackModel(input = {}) {
  if (!input || typeof input !== 'object') input = {};
  const raw = typeof input.state === 'string' ? input.state.toLowerCase() : 'unknown';
  const state = Object.hasOwn(states, raw) ? raw : (Object.hasOwn(aliases, raw) ? aliases[raw] : 'unknown');
  const zh = input.locale === 'zh-CN';
  const terminal = ['completed', 'partial', 'failed', 'cancelled'].includes(state);
  const busy = state === 'queued' || state === 'running';
  const p = input.progress;
  // A count is useful only with a real, internally consistent measurement.
  const measured = p && Number.isSafeInteger(p.completed) && Number.isSafeInteger(p.total)
    && p.total > 0 && p.completed >= 0 && p.completed <= p.total;
  const progress = busy && measured ? {completed:p.completed, total:p.total, percent:100 * (p.completed / p.total)} : null;
  const labels = zh ? ['结果', '中间结果（尚未完成）', '已记录的部分输出', '上次记录的输出'] : ['Result', 'Intermediate output — not complete', 'Recorded partial output', 'Last recorded output'];
  const result = text(input.result);
  const resultLabel = state === 'completed' ? labels[0] : terminal ? labels[2] : state === 'offline' || state === 'unknown' ? labels[3] : labels[1];
  const actions = [], seen = new Set();
  if (Array.isArray(input.actions)) for (const a of input.actions) {
    if (!a || typeof a.id !== 'string' || !a.id.trim() || seen.has(a.id) || typeof a.run !== 'function') continue;
    const label = text(a.label,100).trim();
    if (!label) continue;
    actions.push({id:a.id,label,run:a.run,disabled:a.disabled === true});
    seen.add(a.id);
    if (actions.length === 4) break;
  }
  return {state, terminal, busy, label:text(input.label,200).trim() || states[state][zh?1:0], detail:text(input.detail,2000),
    progress, progressText:progress ? (zh ? `已完成 ${progress.completed} / ${progress.total}` : `${progress.completed} of ${progress.total} complete`) : '',
    result, resultLabel, failure:text(input.failure,2000), recovery:text(input.recovery,2000),
    // Preservation is an explicit caller observation, never inferred from failure.
    preservation:input.preserved === true ? (zh?'进度已保存。':'Progress saved.') : '',
    alert:state === 'failed' || state === 'partial', locale:zh?'zh-CN':'en', actions};
}
