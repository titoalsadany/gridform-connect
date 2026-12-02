// One place for interface language. English text is the key; German comes from DE.
// t('Fits') -> 'Fits' or its German text. t('{n} of {m} options fit', { n, m }) fills the braces.
import modules from './gf-de-modules.js';
import app from './gf-de-app.js';

export const DE = { ...app, ...modules };

let lang = 'en';
try { lang = localStorage.getItem('gridform-lang') === 'de' ? 'de' : 'en'; } catch { /* storage blocked */ }

export const getLang = () => lang;
export function setLang(next) {
  lang = next === 'de' ? 'de' : 'en';
  try { localStorage.setItem('gridform-lang', lang); } catch { /* storage blocked */ }
  document.documentElement.lang = lang;
  window.dispatchEvent(new CustomEvent('gridform-lang', { detail: lang }));
}
export function t(en, vars) {
  const text = lang === 'de' && DE[en] !== undefined ? DE[en] : en;
  return vars ? text.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m)) : text;
}
// Numbers: decimal comma in German, point in English.
export const num = (value, digits = 1) => Number(value).toLocaleString(lang === 'de' ? 'de-DE' : 'en-GB', { minimumFractionDigits: digits, maximumFractionDigits: digits });
