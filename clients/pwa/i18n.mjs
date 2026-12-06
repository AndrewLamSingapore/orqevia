const LANG_KEY = 'orqevia-lang';
const nav = {
  en: { home:'Command Center', intelligence:'Intelligence', agents:'Agents', missions:'Missions', knowledge:'Knowledge', workspace:'Workspace', assets:'Supply Depot', wallets:'Wallets & budgets', 'live-systems':'Live systems', evolution:'Evolution', console:'Console', settings:'Settings' },
  zh: { home:'指挥中心', intelligence:'智能', agents:'智能体', missions:'任务', knowledge:'知识', workspace:'工作区', assets:'补给站', wallets:'钱包与预算', 'live-systems':'实时系统', evolution:'演化', console:'控制台', settings:'设置' },
};
const mobile = {
  en: { home:'Home', missions:'Missions', knowledge:'Knowledge', agents:'Agents', more:'More' },
  zh: { home:'首页', missions:'任务', knowledge:'知识', agents:'智能体', more:'更多' },
};
const cards = {
  en: {
    intelligence:['Intelligence','Reason, plan and work with local and connected models.'],
    agents:['Agents','Explore capabilities, assignments and recorded activity.'],
    missions:['Missions','Start meaningful work. Follow progress and recover results.'],
    knowledge:['Knowledge','Ask your documents. Keep sources close to every answer.'],
    workspace:['Workspace','Projects, notebooks, files and useful working tools.'],
    assets:['Supply Depot','Discover installed tools, services and their requirements.'],
    wallets:['Wallets & budgets','Inspect financial capabilities and real spending boundaries.'],
    'live-systems':['Live systems','See hardware, models, services and current workloads.'],
    evolution:['Evolution','Inspect learning, experiments and demonstrated improvements.'],
    console:['Console','Use available operations and inspect their results.'],
    settings:['Settings','Manage your connection, access and system preferences.'],
    projects:['Projects & notebooks','Durable workflows and shared agent memory.'],
  },
  zh: {
    intelligence:['智能','使用本地与已连接模型进行推理、规划与工作。'],
    agents:['智能体','探索能力、任务分配与记录的活动。'],
    missions:['任务','开始有意义的工作。跟进进度并恢复结果。'],
    knowledge:['知识','向你的文档提问。让每个答案都贴近来源。'],
    workspace:['工作区','项目、笔记本、文件与实用工作工具。'],
    assets:['补给站','发现已安装的工具、服务及其要求。'],
    wallets:['钱包与预算','查看财务能力与真实支出边界。'],
    'live-systems':['实时系统','查看硬件、模型、服务与当前负载。'],
    evolution:['演化','查看学习、实验与已展示的改进。'],
    console:['控制台','使用可用操作并查看其结果。'],
    settings:['设置','管理你的连接、访问与系统偏好。'],
    projects:['项目与笔记本','持久工作流与共享智能体记忆。'],
  },
};
const skip = { en:'Skip to workspace', zh:'跳至工作区' };
const ui = {
  en: { offline:'Offline', connected:'Connected to ORQEVIA', notConnected:'Not connected', newObjective:'New objective', followUp:'Follow up on this task', sendObjective:'Send objective ↗', sendFollowUp:'Send follow-up ↗' },
  zh: { offline:'离线', connected:'已连接到 ORQEVIA', notConnected:'未连接', newObjective:'新目标', followUp:'跟进此任务', sendObjective:'发送目标 ↗', sendFollowUp:'发送跟进 ↗' },
};
export function readLang() {
  try { return localStorage.getItem(LANG_KEY) === 'zh' ? 'zh' : 'en'; } catch { return 'en'; }
}
export function writeLang(lang) {
  try { localStorage.setItem(LANG_KEY, lang); } catch {}
}
export function t(key) {
  return (ui[readLang()] || ui.en)[key] ?? key;
}
function applyNav(selector, dict) {
  for (const btn of document.querySelectorAll(selector)) {
    const view = btn.getAttribute('data-view');
    const label = dict[view];
    if (!label) continue;
    const span = btn.querySelector('span');
    if (span) span.textContent = label;
  }
}
function applyCards(dict) {
  for (const btn of document.querySelectorAll('.command-grid [data-view]')) {
    const pair = dict[btn.getAttribute('data-view')];
    if (!pair) continue;
    const h2 = btn.querySelector('h2'); if (h2) h2.textContent = pair[0];
    const p = btn.querySelector('p'); if (p) p.textContent = pair[1];
  }
  const projects = document.querySelector('.command-grid a.command-card');
  if (projects && dict.projects) {
    const h2 = projects.querySelector('h2'); if (h2) h2.textContent = dict.projects[0];
    const p = projects.querySelector('p'); if (p) p.textContent = dict.projects[1];
  }
}
function applyLang(lang) {
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  document.documentElement.dataset.lang = lang;
  for (const node of document.querySelectorAll('[data-i18n]')) {
    const text = node.getAttribute('data-i18n') === 'skip' ? skip[lang] : null;
    if (text != null) node.textContent = text;
  }
  applyNav('.desktop-navigation [data-view]', nav[lang]);
  applyNav('#mobile-more-dialog [data-view]', nav[lang]);
  applyNav('.mobile-navigation [data-view]', mobile[lang]);
  const more = document.getElementById('mobile-more-open');
  if (more) { const span = more.querySelector('span'); if (span) span.textContent = mobile[lang].more; }
  applyCards(cards[lang]);
}
function syncToggle() {
  const toggle = document.getElementById('lang-toggle');
  if (!toggle) return;
  const lang = readLang();
  const next = lang === 'zh' ? 'en' : 'zh';
  toggle.setAttribute('aria-pressed', String(lang === 'zh'));
  toggle.textContent = next === 'zh' ? '中文' : 'EN';
  toggle.setAttribute('aria-label', next === 'zh' ? 'Switch to Simplified Chinese' : 'Switch to English');
}
function init() {
  applyLang(readLang());
  syncToggle();
  const toggle = document.getElementById('lang-toggle');
  if (toggle) toggle.addEventListener('click', () => { const next = readLang() === 'zh' ? 'en' : 'zh'; writeLang(next); applyLang(next); syncToggle(); window.dispatchEvent(new CustomEvent('orqevia-lang-change', { detail: { lang: next } })); });
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();