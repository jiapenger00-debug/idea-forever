/* idea forever 前端：只用原生 JS，不依赖任何 CDN，离线可用。 */

(() => {
  const api = () => window.pywebview && window.pywebview.api;
  const $ = (id) => document.getElementById(id);

  const state = {
    ideas: [],
    selectedId: null,
    selected: null,
    recording: false,
    pollTimer: null,
    aiTimer: null,
    testTimer: null,
    polishTimer: null,
    providers: {},
  };

  // ---------- 小工具 ----------

  function escapeHtml(text) {
    return String(text).replace(/[&<>"']/g, (ch) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    }[ch]));
  }

  function inline(text) {
    let out = escapeHtml(text);
    out = out.replace(/`([^`]+)`/g, '<code>$1</code>');
    out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    out = out.replace(/(^|[^*])\*([^*]+)\*/g, '$1<em>$2</em>');
    return out;
  }

  function renderMarkdown(markdown) {
    if (!markdown || !markdown.trim()) return '<p class="muted">（空）</p>';
    const lines = String(markdown).replace(/\r\n/g, '\n').split('\n');
    const html = [];
    let paragraph = [];
    let inCode = false;
    let codeLines = [];

    const flush = () => {
      if (paragraph.length) {
        html.push(`<p>${inline(paragraph.join('\n')).replace(/\n/g, '<br>')}</p>`);
        paragraph = [];
      }
    };

    for (const raw of lines) {
      const line = raw.trim();

      if (line.startsWith('```')) {
        if (inCode) {
          html.push(`<pre><code>${escapeHtml(codeLines.join('\n'))}</code></pre>`);
          codeLines = [];
          inCode = false;
        } else {
          flush();
          inCode = true;
        }
        continue;
      }
      if (inCode) {
        codeLines.push(raw);
        continue;
      }
      if (!line) {
        flush();
        continue;
      }

      const heading = line.match(/^(#{1,6})\s+(.*)$/);
      if (heading) {
        flush();
        const level = Math.min(heading[1].length + 2, 6);
        html.push(`<h${level}>${inline(heading[2])}</h${level}>`);
        continue;
      }
      if (/^[-*+]\s+/.test(line)) {
        flush();
        html.push(`<div class="li">• ${inline(line.replace(/^[-*+]\s+/, ''))}</div>`);
        continue;
      }
      const numbered = line.match(/^(\d+)\.\s+(.*)$/);
      if (numbered) {
        flush();
        html.push(`<div class="li">${numbered[1]}. ${inline(numbered[2])}</div>`);
        continue;
      }
      if (line.startsWith('>')) {
        flush();
        html.push(`<blockquote>${inline(line.replace(/^>\s*/, ''))}</blockquote>`);
        continue;
      }
      if (/^(-{3,}|\*{3,}|_{3,})$/.test(line)) {
        flush();
        html.push('<hr>');
        continue;
      }
      paragraph.push(line);
    }

    if (inCode) html.push(`<pre><code>${escapeHtml(codeLines.join('\n'))}</code></pre>`);
    flush();
    return html.join('');
  }

  function parseTags(text) {
    return String(text || '')
      .split(/[,，\s]+/)
      .map((tag) => tag.trim().replace(/^#/, ''))
      .filter(Boolean)
      .slice(0, 8);
  }

  function showError(element, message) {
    element.textContent = message || '';
    element.hidden = !message;
  }

  function formatTime(value) {
    if (!value) return '';
    return String(value).replace('T', ' ').slice(0, 16);
  }

  // ---------- 列表 ----------

  async function refreshList() {
    const ideas = await api().list_ideas($('search').value, $('status-filter').value);
    state.ideas = ideas || [];
    renderList();
  }

  function renderList() {
    const list = $('idea-list');
    if (!state.ideas.length) {
      list.innerHTML = '<li class="muted pad">还没有灵感</li>';
      return;
    }
    list.innerHTML = state.ideas.map((idea) => {
      const progress = idea.progress && idea.progress.total
        ? `<span>${idea.progress.done}/${idea.progress.total}</span>`
        : '';
      return `<li data-id="${idea.id}" class="${idea.id === state.selectedId ? 'active' : ''}">
        <div class="title">${idea.pinned ? '📌 ' : ''}${escapeHtml(idea.title || '未命名灵感')}</div>
        <div class="meta">
          <span>${escapeHtml(idea.status_label || '')}</span>
          ${progress}
          <span>${escapeHtml(formatTime(idea.created_at))}</span>
        </div>
      </li>`;
    }).join('');
  }

  async function selectIdea(id) {
    const idea = await api().get_idea(id);
    if (!idea) return;
    state.selectedId = id;
    state.selected = idea;
    renderList();
    renderDetail();
  }

  // ---------- 详情 ----------

  function renderDetail() {
    const idea = state.selected;
    $('empty').hidden = !!idea;
    $('detail').hidden = !idea;
    if (!idea) return;

    $('detail-title').textContent = idea.title || '未命名灵感';
    $('detail-time').textContent = `创建于 ${formatTime(idea.created_at)}`
      + (idea.ai_updated_at ? ` · AI 生成于 ${formatTime(idea.ai_updated_at)}` : '');
    $('detail-content').value = idea.content || '';
    $('detail-tags').value = (idea.tags || []).join(', ');
    $('detail-status').value = idea.status || 'inbox';
    $('btn-pin').textContent = idea.pinned ? '取消置顶' : '置顶';
    $('detail-message').textContent = '';

    const polished = (idea.polished || '').trim();
    $('polish-box').hidden = !polished;
    $('polish-text').innerHTML = polished ? renderMarkdown(polished) : '';
    $('polish-status').textContent = '';
    $('btn-polish').disabled = false;

    const hasEnriched = Boolean((idea.enriched || '').trim());
    $('enriched').innerHTML = hasEnriched
      ? renderMarkdown(idea.enriched)
      : '<p class="muted">还没有充实内容。点下面的按钮，让 AI 把这条灵感讲清楚。</p>';
    $('btn-enrich').textContent = hasEnriched ? '重新生成' : '让 AI 充实';
    showError($('ai-error'), '');
    $('ai-status').textContent = '';

    renderChecklist(idea);
  }

  function renderChecklist(idea) {
    const items = idea.checklist || [];
    $('checklist').innerHTML = items.map((item) => `
      <label class="step ${item.done ? 'done' : ''}">
        <input type="checkbox" data-line="${item.line_index}" ${item.done ? 'checked' : ''}>
        <span>${escapeHtml(item.text)}</span>
      </label>`).join('');

    const progress = idea.progress || { done: 0, total: 0 };
    $('plan-progress').textContent = progress.total ? `${progress.done}/${progress.total}` : '';

    const rest = (idea.plan_rest || '').trim();
    $('plan-rest').innerHTML = rest
      ? renderMarkdown(rest)
      : (items.length ? '' : '<p class="muted">生成充实内容时会一并给出落地方案。</p>');
  }

  function applyIdea(idea) {
    if (!idea) return;
    state.selected = idea;
    state.selectedId = idea.id;
    renderDetail();
  }

  // ---------- 录音 ----------

  function setRecordingUi(recording) {
    state.recording = recording;
    const button = $('btn-record');
    button.textContent = recording ? '停止并保存' : '开始说话';
    button.classList.toggle('recording', recording);
    $('rec-status').textContent = recording ? '正在听…… 说完再按一次热键或点按钮' : '';
  }

  async function startRecording() {
    const result = await api().start_recording();
    if (!result.ok) {
      showError($('rec-error'), result.error);
      return;
    }
    showError($('rec-error'), '');
    setRecordingUi(true);
    startPolling();
  }

  async function stopRecording() {
    setRecordingUi(false);
    stopPolling();
    const result = await api().stop_recording();
    if (!result.ok) {
      showError($('rec-error'), result.error);
      return;
    }
    $('live-text').value = '';
    await refreshList();
    applyIdea(result.idea);
    renderList();
  }

  function startPolling() {
    stopPolling();
    state.pollTimer = setInterval(async () => {
      const snapshot = await api().get_state();
      if (snapshot.text) $('live-text').value = snapshot.text;
    }, 250);
  }

  function stopPolling() {
    if (state.pollTimer) {
      clearInterval(state.pollTimer);
      state.pollTimer = null;
    }
  }

  // 每秒对一次全局状态：模型是否就绪、热键是否可用、录音是否被热键触发或结束。
  async function refreshStatus() {
    const snapshot = await api().get_state();

    if (snapshot.recording && !state.recording) {
      setRecordingUi(true);
      startPolling();
      return;
    }
    if (!snapshot.recording && state.recording) {
      // 热键在别处按了停止：条目已经存好，这里只刷新界面。
      setRecordingUi(false);
      stopPolling();
      $('live-text').value = '';
      await refreshList();
      if (state.ideas.length) await selectIdea(state.ideas[0].id);
      return;
    }
    if (state.recording) return;

    let text = '未就绪';
    if (snapshot.asr_state === 'loading') text = '语音模型加载中（首次要下载约 500MB）…';
    else if (snapshot.asr_state === 'error') text = snapshot.asr_error || '语音模型出错';
    else if (snapshot.asr_state === 'ready') {
      text = snapshot.hotkey_ok
        ? `就绪 · 按 ${snapshot.hotkey} 开始 / 停止`
        : `就绪 · 热键 ${snapshot.hotkey} 被别的软件占用，请点按钮`;
    }
    if (snapshot.asr_note) text += `（${snapshot.asr_note}）`;
    $('rec-status').textContent = text;
    $('btn-retry-asr').hidden = snapshot.asr_state !== 'error';
  }

  // ---------- 设置 ----------

  async function openSettings() {
    const settings = await api().get_settings();
    state.providers = settings.providers || {};
    $('set-provider').innerHTML = Object.entries(state.providers)
      .map(([key, item]) => `<option value="${key}">${escapeHtml(item.label)}</option>`)
      .join('');
    $('set-provider').value = settings.provider;
    $('set-base-url').value = settings.base_url || '';
    $('set-model').value = settings.model || '';
    $('set-api-key').value = '';
    $('set-whisper').value = settings.whisper_model || 'small';
    $('set-asr-engine').value = settings.asr_engine || 'auto';
    $('set-dashscope-key').value = '';
    $('set-key-hint').textContent = settings.has_api_key
      ? `已保存的 Key：${settings.api_key_hint}（留空表示不改动）`
      : '还没有保存 Key';
    $('set-message').textContent = '';
    $('settings').hidden = false;
  }

  // ---------- 事件 ----------

  function bindEvents() {
    $('btn-record').addEventListener('click', () => {
      if (state.recording) stopRecording();
      else startRecording();
    });

    $('btn-save').addEventListener('click', async () => {
      const content = $('live-text').value.trim();
      if (!content) {
        showError($('rec-error'), '先说点什么，或者打几个字');
        return;
      }
      const result = await api().create_idea(content, parseTags($('tags').value));
      if (!result.ok) {
        showError($('rec-error'), result.error);
        return;
      }
      showError($('rec-error'), '');
      $('live-text').value = '';
      $('tags').value = '';
      await refreshList();
      applyIdea(result.idea);
      renderList();
    });

    $('search').addEventListener('input', refreshList);
    $('status-filter').addEventListener('change', refreshList);

    $('idea-list').addEventListener('click', (event) => {
      const item = event.target.closest('li[data-id]');
      if (item) selectIdea(Number(item.dataset.id));
    });

    $('btn-update').addEventListener('click', async () => {
      if (!state.selectedId) return;
      const result = await api().update_idea(
        state.selectedId,
        $('detail-content').value,
        parseTags($('detail-tags').value)
      );
      if (!result.ok) {
        $('detail-message').textContent = result.error;
        return;
      }
      applyIdea(result.idea);
      await refreshList();
      $('detail-message').textContent = '已保存。';
    });

    $('detail-status').addEventListener('change', async () => {
      if (!state.selectedId) return;
      const result = await api().set_status(state.selectedId, $('detail-status').value);
      if (result.ok) {
        applyIdea(result.idea);
        await refreshList();
      }
    });

    $('btn-pin').addEventListener('click', async () => {
      if (!state.selectedId || !state.selected) return;
      const result = await api().set_pinned(state.selectedId, !state.selected.pinned);
      if (result.ok) {
        applyIdea(result.idea);
        await refreshList();
      }
    });

    $('btn-export').addEventListener('click', async () => {
      if (!state.selectedId) return;
      const result = await api().export_idea(state.selectedId);
      $('detail-message').textContent = result.ok ? `已导出到 ${result.path}` : result.error;
    });

    $('btn-delete').addEventListener('click', async () => {
      if (!state.selectedId) return;
      if (!window.confirm('删除这条灵感？删除后无法恢复。')) return;
      const result = await api().delete_idea(state.selectedId);
      if (!result.ok) {
        $('detail-message').textContent = result.error;
        return;
      }
      state.selectedId = null;
      state.selected = null;
      renderDetail();
      await refreshList();
    });

    $('checklist').addEventListener('change', async (event) => {
      const box = event.target.closest('input[data-line]');
      if (!box || !state.selectedId) return;
      const result = await api().toggle_step(
        state.selectedId,
        Number(box.dataset.line),
        box.checked
      );
      if (result.ok) {
        applyIdea(result.idea);
        await refreshList();
      }
    });

    $('btn-enrich').addEventListener('click', async () => {
      if (!state.selectedId) return;
      const result = await api().enrich_idea(state.selectedId, $('instruction').value);
      if (!result.ok) {
        showError($('ai-error'), result.error);
        return;
      }
      showError($('ai-error'), '');
      $('ai-status').textContent = '生成中…';
      $('btn-enrich').disabled = true;
      if (state.aiTimer) clearInterval(state.aiTimer);
      state.aiTimer = setInterval(async () => {
        const status = await api().get_ai_status(state.selectedId);
        if (status.state === 'running') return;
        clearInterval(state.aiTimer);
        state.aiTimer = null;
        $('btn-enrich').disabled = false;
        $('ai-status').textContent = '';
        if (status.state === 'error') {
          showError($('ai-error'), status.message);
          return;
        }
        await selectIdea(state.selectedId);
        await refreshList();
      }, 500);
    });

    $('btn-retry-asr').addEventListener('click', async () => {
      $('btn-retry-asr').hidden = true;
      await api().reload_model();
    });

    $('btn-polish').addEventListener('click', async () => {
      if (!state.selectedId) return;
      const result = await api().polish_idea(state.selectedId);
      if (!result.ok) {
        $('polish-status').textContent = result.error || '';
        return;
      }
      $('polish-status').textContent = '润色中…';
      $('btn-polish').disabled = true;
      if (state.polishTimer) clearInterval(state.polishTimer);
      state.polishTimer = setInterval(async () => {
        const st = await api().get_polish_status(state.selectedId);
        if (st.state === 'running') return;
        clearInterval(state.polishTimer);
        state.polishTimer = null;
        $('btn-polish').disabled = false;
        $('polish-status').textContent = st.state === 'error' ? (st.message || '润色失败') : '';
        if (st.state === 'done') await selectIdea(state.selectedId);
      }, 500);
    });

    $('btn-apply-polish').addEventListener('click', async () => {
      if (!state.selectedId) return;
      const result = await api().apply_polished(state.selectedId);
      if (result.ok) {
        applyIdea(result.idea);
        await refreshList();
      }
    });

    $('btn-discard-polish').addEventListener('click', async () => {
      if (!state.selectedId) return;
      const result = await api().discard_polished(state.selectedId);
      if (result.ok) {
        applyIdea(result.idea);
        await refreshList();
      }
    });

    $('btn-settings').addEventListener('click', openSettings);
    $('btn-close-settings').addEventListener('click', () => { $('settings').hidden = true; });

    $('set-provider').addEventListener('change', () => {
      const preset = state.providers[$('set-provider').value];
      if (preset) {
        $('set-base-url').value = preset.base_url || '';
        $('set-model').value = preset.model || '';
      }
    });

    $('btn-save-settings').addEventListener('click', async () => {
      const result = await api().save_settings(
        $('set-provider').value,
        $('set-base-url').value,
        $('set-model').value,
        $('set-api-key').value,
        $('set-whisper').value,
        $('set-asr-engine').value,
        $('set-dashscope-key').value
      );
      $('set-message').textContent = result.message || '';
      if (result.ok) $('set-api-key').value = '';
    });

    $('btn-clear-key').addEventListener('click', async () => {
      const result = await api().clear_api_key();
      $('set-message').textContent = result.message || '';
      $('set-key-hint').textContent = '还没有保存 Key';
    });

    $('btn-test').addEventListener('click', async () => {
      const result = await api().test_ai();
      if (!result.ok) {
        $('set-message').textContent = result.error || '';
        return;
      }
      $('set-message').textContent = '测试中…';
      if (state.testTimer) clearInterval(state.testTimer);
      state.testTimer = setInterval(async () => {
        const status = await api().get_test_status();
        if (status.state === 'running') return;
        clearInterval(state.testTimer);
        state.testTimer = null;
        $('set-message').textContent = status.message || '';
      }, 400);
    });
  }

  window.addEventListener('pywebviewready', async () => {
    bindEvents();
    await refreshList();
    await refreshStatus();
    setInterval(refreshStatus, 1000);
  });
})();
