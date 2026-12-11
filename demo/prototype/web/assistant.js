'use strict';
(() => {
  const dialog = $('workspace-assistant');
  const messages = $('assistant-messages');
  const prompt = $('assistant-prompt');
  const send = $('assistant-send');
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]));
  let actions = new Map();

  function runAction(action) {
    if (action.epoch !== workspaceEpoch || action.chain !== (state.review?.integrity?.chain_head || '')) {
      toast('这条回答属于上一份工作区，已阻止跨会话操作。');
      return;
    }
    dialog.close();
    if (action.action === 'locate_finding') window.lunhengGraph?.focus(action.finding_id, true);
    else if (action.action === 'show_recheck') {
      showTab('review');
      $('proof-details').open = true;
      $('proof-details').scrollIntoView({block: 'center'});
    } else if (action.action === 'show_overview') showTab('overview');
    else if (action.action === 'show_graph') showTab('graph');
    else {
      showTab('review');
      $('run-review').focus({preventScroll: true});
    }
  }

  function appendQuery(text) {
    const item = document.createElement('div');
    item.className = 'assistant-query';
    item.textContent = text;
    messages.append(item);
  }

  function appendAnswer(result, context) {
    const item = document.createElement('article');
    item.className = 'assistant-answer';
    const actionIds = [];
    const buttons = (result.actions || []).map(action => {
      const ident = 'assistant-action-' + actions.size;
      actions.set(ident, {...action, ...context});
      actionIds.push(ident);
      return `<button type="button" class="assistant-action" id="${ident}">${escapeHtml(action.label)} ↗</button>`;
    }).join('');
    item.innerHTML = `<span class="assistant-engine">本地确定性工具 · 模型调用 0</span><p>${escapeHtml(result.answer)}</p>${buttons ? `<div class="assistant-actions">${buttons}</div>` : ''}`;
    messages.append(item);
    actionIds.forEach(ident => $(ident).onclick = () => runAction(actions.get(ident)));
    messages.scrollTop = messages.scrollHeight;
  }

  async function ask(text) {
    const value = String(text || '').trim();
    if (!value || send.disabled) return;
    const context = {epoch: workspaceEpoch, chain: state.review?.integrity?.chain_head || ''};
    appendQuery(value);
    prompt.value = '';
    send.disabled = true;
    send.setAttribute('aria-busy', 'true');
    try {
      const result = state.review ? await api('/api/workspace-assistant', {session: authorSessionPayload(), prompt: value})
        : {answer: '当前稿件尚未完成审查。先运行本机证据预审，我才能定位真实工单。',
           actions: [{label: '开始证据预审', action: 'start_review'}]};
      if (context.epoch !== workspaceEpoch || context.chain !== (state.review?.integrity?.chain_head || '')) return;
      appendAnswer(result, context);
    } catch (error) {
      appendAnswer({answer: '查询未完成：' + error.message + '。当前工作区未被修改。', actions: []}, context);
    } finally {
      send.disabled = false;
      send.removeAttribute('aria-busy');
      prompt.focus();
    }
  }

  $('open-workspace-assistant').onclick = () => {
    if (document.querySelector('dialog[open]')) return;
    dialog.showModal();
    prompt.focus();
  };
  $('close-workspace-assistant').onclick = () => dialog.close();
  $('assistant-form').onsubmit = event => { event.preventDefault(); ask(prompt.value); };
  prompt.onkeydown = event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      ask(prompt.value);
    }
  };
  document.querySelectorAll('[data-assistant-prompt]').forEach(button => button.onclick = () => ask(button.dataset.assistantPrompt));
})();
