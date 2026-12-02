'use strict';

(() => {
  const system = matchMedia('(prefers-color-scheme: dark)');
  let preference;
  try {
    preference = localStorage.getItem('trackspot-theme');
  } catch {
    // Theme switching also works when storage is unavailable.
  }

  function apply() {
    const dark = preference === 'dark' || (preference !== 'light' && system.matches);
    const theme = dark ? 'dark' : 'light';
    document.documentElement.dataset.theme = theme;
    document.querySelector('#theme-toggle')?.setAttribute('aria-pressed', String(dark));
    document.querySelectorAll('[data-theme-choice]').forEach(button =>
      button.setAttribute('aria-pressed', String(button.dataset.themeChoice === theme)));
  }

  apply();
  system.addEventListener('change', apply);
  document.addEventListener('DOMContentLoaded', apply);
  document.addEventListener('click', event => {
    const button = event.target.closest('#theme-toggle, [data-theme-choice]');
    if (!button) return;
    preference = button.dataset.themeChoice ||
      (document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
    try {
      localStorage.setItem('trackspot-theme', preference);
    } catch {
      // Retain the selection for the current page.
    }
    apply();
  });
})();
