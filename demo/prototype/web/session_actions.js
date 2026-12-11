'use strict';

const sessionUpdates = typeof BroadcastChannel === 'function' ? new BroadcastChannel('lunheng-saved-sessions') : null;
sessionUpdates?.addEventListener('message', event => {
  if (event.data === 'changed' && !$('history-tab').hidden) loadSessions();
});

async function saveWorkspaceSession() {
  const result = await api('/api/sessions', authorSessionPayload());
  sessionUpdates?.postMessage('changed');
  return result;
}

(() => {
  const dialog = $('session-remove-dialog');
  const confirm = $('session-remove-confirm'), cancel = $('session-remove-cancel'), backup = $('session-remove-backup');
  let selected = null, removing = false;

  async function downloadAudit(id) {
    const file = await fetchLocalFile('/api/sessions/' + encodeURIComponent(id) + '/audit');
    downloadFile(file, file.name);
  }

  window.exportSavedAudit = async id => {
    try {
      await downloadAudit(id);
      status('session-status', '审计包已导出。');
    } catch (error) {
      status('session-status', '导出失败：' + error.message, true);
    }
  };

  window.requestSessionRemoval = (record, opener) => {
    if (dialog.open) return;
    selected = {record, opener};
    const savedAt = localTimeMarkup(record.saved_at);
    $('session-remove-record').innerHTML = esc(record.title || '未命名稿件') + ' · v' + esc(record.version)
      + (savedAt ? '<br>保存于 ' + savedAt : '');
    status('session-remove-status', '');
    confirm.disabled = cancel.disabled = backup.disabled = false;
    dialog.showModal();
    cancel.focus({preventScroll:true});
  };

  backup.onclick = async () => {
    const current = selected;
    if (!current) return;
    const hadFocus = document.activeElement === backup;
    backup.disabled = confirm.disabled = true;
    try {
      await downloadAudit(current.record.id);
      if (selected === current) status('session-remove-status', '已发起下载，请确认已保存审计包。');
    } catch (error) {
      if (selected === current) status('session-remove-status', '导出失败：' + error.message, true);
    } finally {
      if (selected === current) {
        backup.disabled = confirm.disabled = false;
        if (hadFocus && document.activeElement === document.body) backup.focus({preventScroll:true});
      }
    }
  };

  confirm.onclick = async () => {
    if (!selected || removing) return;
    const {record} = selected;
    const hadFocus = document.activeElement === confirm;
    removing = true;
    confirm.disabled = cancel.disabled = backup.disabled = true;
    try {
      let message = '已移除《' + (record.title || '未命名稿件') + '》的这条保存记录。';
      try { await api('/api/sessions/' + encodeURIComponent(record.id), undefined, 'DELETE'); }
      catch (error) {
        if (error.status !== 404) throw error;
        message = '这条记录已被移除。';
      }
      const url = new URL(location.href);
      if (url.searchParams.get('session') === record.id) {
        url.searchParams.delete('session');
        history.replaceState(null, '', url);
      }
      status('session-status', message);
      // The delete has succeeded even if the subsequent list request goes offline.
      savedList.items = savedList.items.filter(item => item.id !== record.id);
      renderSavedList();
      sessionUpdates?.postMessage('changed');
      dialog.close();
      toast(message);
      loadSessions();
    } catch (error) {
      status('session-remove-status', '移除失败：' + error.message, true);
      confirm.disabled = cancel.disabled = backup.disabled = false;
      if (hadFocus && document.activeElement === document.body) confirm.focus({preventScroll:true});
    } finally { removing = false; }
  };

  cancel.onclick = () => dialog.close();
  dialog.addEventListener('cancel', event => { if (removing) event.preventDefault(); });
  dialog.addEventListener('close', () => {
    if (dialog.open) return;
    const opener = selected?.opener?.isConnected ? selected.opener
      : selected && $('session-list').querySelector('[data-session-more="' + CSS.escape(selected.record.id) + '"]');
    selected = null;
    if (opener?.isConnected) opener.focus({preventScroll:true});
    else {
      const search = $('session-search');
      (search.getClientRects().length ? search : $('refresh-sessions')).focus({preventScroll:true});
    }
  });
})();
