// Language switch in the header: EN | DE. The choice is stored by gf-i18n and announced as the window event
// 'gridform-lang'; the app and each module re-render their own text on that event.
import { getLang, setLang } from './gf-i18n.js';

// Each language names itself, so the control reads the same in both languages.
const LANGS = [['en', 'EN', 'English'], ['de', 'DE', 'Deutsch']];

function render() {
  const el = document.getElementById('langsw'); if (!el) return;
  const on = getLang();
  el.innerHTML = `<div class="seg" role="group" aria-label="Language / Sprache">${LANGS.map(([code, short, name]) =>
    `<button type="button" data-lang="${code}" lang="${code}" title="${name}" aria-pressed="${on === code}">${short}</button>`).join('')}</div>`;
}

export function init() {
  document.documentElement.lang = getLang();
  render();
  document.getElementById('langsw')?.addEventListener('click', (e) => {
    const b = e.target.closest('[data-lang]');
    if (!b || b.dataset.lang === getLang()) return;
    setLang(b.dataset.lang);
    document.querySelector(`#langsw [data-lang="${b.dataset.lang}"]`)?.focus();
  });
  window.addEventListener('gridform-lang', render);
}
