'use strict';
(() => {
  const DATABASE = 'lunheng-workspace';
  const STORE = 'drafts';
  const KEY = 'current';
  const banner = $('draft-recovery-banner');
  let customized = false;
  let pending = null;
  let timer = 0;
  let database = null;

  function openDatabase() {
    if (database) return database;
    database = new Promise((resolve, reject) => {
      const request = indexedDB.open(DATABASE, 1);
      request.onupgradeneeded = () => request.result.createObjectStore(STORE);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    return database;
  }

  async function operation(mode, action) {
    const db = await openDatabase();
    return new Promise((resolve, reject) => {
      const transaction = db.transaction(STORE, mode);
      const request = action(transaction.objectStore(STORE));
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  function validDraft(value) {
    if (!value || value.schema !== 1 || !value.input || typeof value.input !== 'object') return false;
    if (!value.input.manuscript || !value.input.experiment) return false;
    try { return JSON.stringify(value).length <= 4 * 1024 * 1024; }
    catch { return false; }
  }

  function filters() {
    return {
      status: state.filter || 'all', query: $('finding-search').value,
      severity: $('finding-severity').value, role: $('finding-role').value,
      location: $('finding-location').value, sort: $('finding-sort').value,
    };
  }

  function snapshot() {
    return {
      schema: 1, saved_at: new Date().toISOString(), input: state.input,
      response: $('response').value, route: location.hash.slice(1) || 'review',
      filters: filters(),
      jobs: {semantic: state.job || null, panel: state.panelJob || null, counter: state.counterJob || null},
      counter_source: state.counterSource || null,
    };
  }

  async function save() {
    if (!customized || !state.input) return;
    const value = snapshot();
    if (!validDraft(value)) {
      toast('草稿过大，未自动保存；请使用“保存会话”或导出审计包。');
      return;
    }
    try { await operation('readwrite', store => store.put(value, KEY)); }
    catch { /* A blocked or full IndexedDB must never interrupt the current review. */ }
  }

  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(save, 300);
  }

  function restoreFilters(value = {}) {
    if (['all','confirmed','unverified','resolved'].includes(value.status)) setFilter(value.status);
    $('finding-search').value = typeof value.query === 'string' ? value.query : '';
    for (const [id, key] of [['finding-severity','severity'],['finding-role','role'],['finding-location','location'],['finding-sort','sort']]) {
      const option = value[key];
      if ([...$(id).options].some(item => item.value === option)) $(id).value = option;
    }
  }

  async function restore() {
    if (!pending) return;
    const epoch = nextWorkspaceEpoch();
    const value = pending;
    pending = null;
    try {
      commitInput(value.input);
      if (epoch !== workspaceEpoch) return;
      $('response').value = typeof value.response === 'string' ? value.response : '';
      restoreFilters(value.filters);
      state.job = value.jobs?.semantic || null;
      state.panelJob = value.jobs?.panel || null;
      state.counterJob = value.jobs?.counter || null;
      state.counterSource = value.counter_source || null;
      customized = true;
      banner.hidden = true;
      showTab(window.lunhengRoutes.includes(value.route) ? value.route : 'review', {history: false});
      renderFindings();
      if (state.job) {
        state.semanticBusy = true;
        $('resume-poll').hidden = true;
        pollJob(state.generation, state.job);
      }
      if (state.panelJob) {
        state.panelBusy = true;
        $('panel-resume-poll').hidden = true;
        pollPanelJob(state.generation, state.panelJob);
      }
      if (state.counterJob && state.counterSource) {
        busy(true);
        pollCounter(state.generation, state.counterJob, state.counterSource);
      }
      updateControls();
      toast('草稿已恢复。请核对材料并重新审查；原始附件可能需要重新关联。');
    } catch (error) {
      toast('草稿无法恢复：' + error.message + '。当前工作未被自动覆盖。');
    }
  }

  async function discard() {
    pending = null;
    banner.hidden = true;
    customized = false;
    try { await operation('readwrite', store => store.delete(KEY)); }
    catch { /* The visible current workspace is already unaffected. */ }
  }

  $('restore-draft').onclick = restore;
  $('discard-draft').onclick = discard;
  document.addEventListener('input', event => {
    if (event.target.matches('#response, #input-json, #finding-search, #reported-accuracy, #source-sites')) {
      customized = true;
      schedule();
    }
  });
  document.addEventListener('change', event => {
    if (event.target.matches('#finding-severity, #finding-role, #finding-location, #finding-sort, #claim-scope, #import-document, #import-csv, #revision-files')) {
      customized = true;
      schedule();
    }
  });
  document.addEventListener('click', event => {
    if (event.target.closest('#apply-input, #confirm-experiment, #load-revision, #run-semantic, #run-panel, #run-counter')) {
      customized = true;
      setTimeout(schedule, 0);
    }
  });
  window.addEventListener('lunheng:state', schedule);
  window.addEventListener('hashchange', schedule);
  window.addEventListener('pagehide', () => { if (customized) save(); });

  (async () => {
    try {
      const value = await operation('readonly', store => store.get(KEY));
      if (!validDraft(value)) {
        if (value !== undefined) await operation('readwrite', store => store.delete(KEY));
        return;
      }
      pending = value;
      banner.hidden = false;
    } catch { banner.hidden = true; }
  })();
})();
