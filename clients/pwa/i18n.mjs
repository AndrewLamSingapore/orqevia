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
const dialogs = {
  en: {
    accountHeading:'Your ORQEVIA connection',
    accountHelper:'This browser stores only task references and retry identifiers. Your session is managed securely by the server.',
    restoreOwner:'Restore owner access',
    signOut:'Sign out this device',
    voiceHeading:'Use browser dictation?',
    voiceText:'Your browser may send audio to its speech provider. ORQEVIA does not choose or control that provider. You can always type instead.',
    keepTyping:'Keep typing',
    startDictation:'Start dictation',
    resumeHeading:'Open an existing task',
    taskId:'Task ID',
    back:'Back',
    openTask:'Open task',
    explore:'Explore ORQEVIA',
    close:'Close',
    publicWebsite:'Public website',
  },
  zh: {
    accountHeading:'你的 ORQEVIA 连接',
    accountHelper:'此浏览器仅存储任务引用与重试标识。你的会话由服务器安全管理。',
    restoreOwner:'恢复所有者访问',
    signOut:'在此设备退出登录',
    voiceHeading:'使用浏览器听写？',
    voiceText:'你的浏览器可能将音频发送给其语音提供商。ORQEVIA 不选择也不控制该提供商。你始终可以选择手动输入。',
    keepTyping:'继续输入',
    startDictation:'开始听写',
    resumeHeading:'打开现有任务',
    taskId:'任务 ID',
    back:'返回',
    openTask:'打开任务',
    explore:'探索 ORQEVIA',
    close:'关闭',
    publicWebsite:'公开网站',
  },
};
// An explicit in-page choice remains usable even when preference storage is denied.
let selectedLang = null;
export function readLang() {
  if (selectedLang !== null) return selectedLang;
  try { return localStorage.getItem(LANG_KEY) === 'zh' ? 'zh' : 'en'; } catch { return 'en'; }
}
export function writeLang(lang) {
  selectedLang = lang === 'zh' ? 'zh' : 'en';
  try { localStorage.setItem(LANG_KEY, selectedLang); } catch { /* Current-page preference still applies. */ }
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
function setText(selector, text) {
  if (!text) return;
  const el = document.querySelector(selector);
  if (el) el.textContent = text;
}
function applyDialogs(dict) {
  setText('#account-dialog h2', dict.accountHeading);
  setText('#account-dialog .helper', dict.accountHelper);
  setText('#verify-owner-button', dict.restoreOwner);
  setText('#logout-button', dict.signOut);
  setText('#voice-dialog h2', dict.voiceHeading);
  setText('#voice-dialog p', dict.voiceText);
  setText('#voice-decline', dict.keepTyping);
  setText('#voice-accept', dict.startDictation);
  setText('#resume-dialog h2', dict.resumeHeading);
  setText('#resume-dialog label', dict.taskId);
  setText('#resume-close', dict.back);
  setText('#resume-form button.primary', dict.openTask);
  setText('#mobile-more-title', dict.explore);
  setText('#mobile-more-close', dict.close);
  setText('#mobile-more-dialog a[href="/"]', dict.publicWebsite);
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
  const chinese = lang === 'zh';
  setText('.command-banner h1', chinese ? '指挥中心' : 'Command Center');
  setText('.command-banner p', chinese ? '你的智能工作空间。' : 'Your intelligence. Ready for useful work.');
  setText('.command-start label', chinese ? '你想完成什么？' : 'What would you like to accomplish?');
  setText('#command-objective-form button', chinese ? '审阅任务' : 'Review mission');
  setText('#command-objective-help', chinese ? '提交执行前，请先审阅你的目标。' : 'Review your objective before submitting it for execution.');
  setText('.command-directory-heading', chinese ? '探索工作空间' : 'Explore your workspace');
  const objective = document.getElementById('command-objective');
  if (objective) objective.placeholder = chinese ? '描述你的任务…' : 'Describe a mission…';
  applyDialogs(dialogs[lang]);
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