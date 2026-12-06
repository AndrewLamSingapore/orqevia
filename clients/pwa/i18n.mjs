const LANG_KEY = 'orqevia-lang';
const strings = {
  en: { skip: 'Skip to workspace' },
  zh: { skip: '跳至工作区' },
};
function readLang() {
  try { return localStorage.getItem(LANG_KEY) === 'zh' ? 'zh' : 'en'; } catch { return 'en'; }
}
function writeLang(lang) {
  try { localStorage.setItem(LANG_KEY, lang); } catch {}
}
function applyLang(lang) {
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  document.documentElement.dataset.lang = lang;
  for (const node of document.querySelectorAll('[data-i18n]')) {
    const text = (strings[lang] || {})[node.getAttribute('data-i18n')];
    if (text != null) node.textContent = text;
  }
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
  if (toggle) toggle.addEventListener('click', () => { const next = readLang() === 'zh' ? 'en' : 'zh'; writeLang(next); applyLang(next); syncToggle(); });
}
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();