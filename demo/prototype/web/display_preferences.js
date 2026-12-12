/* Apply display preferences before stylesheets paint, including direct links to manuscripts. */
(() => {
  'use strict';
  const key = 'lunheng.display.v1';
  const media = window.matchMedia('(prefers-color-scheme: dark)');
  const root = document.documentElement;
  const choices = {theme: ['system', 'light', 'dark'], reading: ['normal', 'large']};
  let preferences;
  let controls;
  let status;

  function storedPreferences() {
    try { return JSON.parse(window.localStorage.getItem(key)) || {}; }
    catch { return {}; }
  }

  function apply(values) {
    preferences = {};
    for (const [name, allowed] of Object.entries(choices)) {
      preferences[name] = allowed.includes(values?.[name]) ? values[name] : allowed[0];
    }
    root.dataset.theme = preferences.theme === 'system'
      ? (media.matches ? 'dark' : 'light') : preferences.theme;
    root.dataset.reading = preferences.reading;
    if (controls) {
      for (const input of controls.querySelectorAll('input[type="radio"]')) {
        input.checked = preferences[input.name] === input.value;
      }
    }
  }

  apply(storedPreferences());
  media.addEventListener('change', () => apply(preferences));
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) apply(storedPreferences());
  });
  document.addEventListener('DOMContentLoaded', () => {
    controls = document.getElementById('display-preferences');
    status = document.getElementById('display-preferences-status');
    apply(preferences);
    controls.addEventListener('change', event => {
      const input = event.target;
      if (!choices[input.name]?.includes(input.value)) return;
      apply({...preferences, [input.name]: input.value});
      try {
        window.localStorage.setItem(key, JSON.stringify(preferences));
        status.textContent = '显示设置已保存到此浏览器。';
      } catch {
        status.textContent = '当前窗口已应用。浏览器存储不可用，关闭后将恢复默认设置。';
      }
    });
  });
})();
