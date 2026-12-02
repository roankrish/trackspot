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
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.querySelector('#theme-toggle')?.setAttribute('aria-pressed', String(dark));
  }

  apply();
  system.addEventListener('change', apply);
  document.addEventListener('DOMContentLoaded', () => {
    apply();
    document.querySelector('#theme-toggle').addEventListener('click', () => {
      preference = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      try {
        localStorage.setItem('trackspot-theme', preference);
      } catch {
        // Retain the selection for the current page.
      }
      apply();
    });
  });
})();
