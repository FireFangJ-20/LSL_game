/* 称号系统弹窗：查看已获得 / 未获得称号并装配称号。
 * 数据接口：GET /api/titles、POST /api/titles/equip、POST /api/titles/unequip。
 * 装配结果会广播 "lsl:titles-change" 事件（detail: { equippedTitle, equippedTitleInfo }），
 * 大厅账号栏据此刷新当前称号徽章。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var $ = LSL.util.$;
  var $$ = LSL.util.$$;
  var esc = LSL.util.escHtml;
  var ui = {};
  var state = {
    data: null,
    tab: 'obtained',
    loading: false,
    busy: false
  };

  function init() {
    ui.modal = $('#titleModal');
    if (!ui.modal) return;
    ui.list = $('#titleList');
    ui.msg = $('#titleMsg');
    ui.obtainedCount = $('#titleObtainedCount');
    ui.unobtainedCount = $('#titleUnobtainedCount');
    ui.equippedName = $('#titleEquippedName');
    ui.tabs = $$('.title-tab');
    ui.btnClose = $('#btnTitleClose');
    ui.btnRefresh = $('#btnTitleRefresh');

    ui.btnClose.addEventListener('click', function () { LSL.sfx.click(); close(); });
    ui.btnRefresh.addEventListener('click', function () {
      LSL.sfx.click();
      setMsg('', '');
      load();
    });
    ui.modal.addEventListener('click', function (e) { if (e.target === ui.modal) close(); });
    ui.tabs.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var tab = btn.getAttribute('data-title-tab');
        if (tab !== 'obtained' && tab !== 'unobtained') return;
        if (tab === state.tab) return;
        LSL.sfx.ensureContext();
        LSL.sfx.click();
        state.tab = tab;
        setMsg('', '');
        render();
      });
    });
    ui.list.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-title-action]') : null;
      if (!btn || btn.disabled) return;
      var action = btn.getAttribute('data-title-action');
      var titleId = btn.getAttribute('data-title-id');
      LSL.sfx.ensureContext();
      LSL.sfx.click();
      if (action === 'equip' && titleId) equipTitle(titleId);
      else if (action === 'unequip') unequipTitle();
    });
    document.addEventListener('lsl:auth-change', function (e) {
      if (!(e.detail && e.detail.loggedIn)) close();
    });
    document.addEventListener('lsl:version-blocked', close);
  }

  function isOpen() {
    return !!(ui.modal && !ui.modal.classList.contains('hidden'));
  }

  function open(tab) {
    if (!ui.modal) return;
    if (LSL.router.current() !== 'lobby' || LSL.version.isBlocked() || !LSL.auth.isLoggedIn()) return;
    LSL.sfx.ensureContext();
    LSL.sfx.click();
    state.tab = tab === 'unobtained' ? 'unobtained' : 'obtained';
    state.busy = false;
    state.data = null;
    setMsg('', '');
    ui.modal.classList.remove('hidden');
    ui.list.innerHTML = '<div class="title-empty">正在加载称号…</div>';
    load();
  }

  function close() {
    if (ui.modal) ui.modal.classList.add('hidden');
    state.loading = false;
    state.busy = false;
  }

  function setMsg(text, kind) {
    if (!ui.msg) return;
    ui.msg.textContent = text || '';
    ui.msg.className = 'title-msg' + (kind ? ' ' + kind : '');
  }

  function handleAuthError(err) {
    if (LSL.version.isBlocked() || (err && err.code === 'VERSION_OUTDATED')) {
      close();
      return true;
    }
    if (err && err.status === 401) {
      close();
      var user = LSL.auth.getUser();
      LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
      return true;
    }
    return false;
  }

  function notifyChange(data) {
    var detail = {
      equippedTitle: data.equippedTitle || '',
      equippedTitleInfo: data.equippedTitleInfo || null
    };
    try {
      document.dispatchEvent(new CustomEvent('lsl:titles-change', { detail: detail }));
    } catch (e) {}
  }

  function applyData(data) {
    if (!data) return;
    state.data = data;
    if (data.user) LSL.auth.updateUser(data.user);
    notifyChange(data);
    render();
  }

  async function fetchTitles(silent) {
    if (state.loading) return;
    state.loading = true;
    try {
      var data = await LSL.api.get('/api/titles', { token: LSL.auth.getToken() });
      applyData(data);
    } catch (err) {
      if (handleAuthError(err)) return;
      if (silent) return;
      if (!isOpen()) return;
      ui.list.innerHTML = '<div class="title-empty">' + esc(err.message || '称号加载失败，请稍后重试') + '</div>';
    } finally {
      state.loading = false;
    }
  }

  function load() { return fetchTitles(false); }
  function sync() {
    if (!LSL.auth.isLoggedIn() || LSL.version.isBlocked()) return Promise.resolve();
    return fetchTitles(true);
  }

  async function runTitleAction(path, body) {
    if (state.busy) return;
    state.busy = true;
    setMsg('', '');
    render();
    try {
      var data = await LSL.api.post(path, body, { token: LSL.auth.getToken() });
      state.busy = false;
      applyData(data);
      if (isOpen() && data.message) setMsg(data.message, 'success');
    } catch (err) {
      state.busy = false;
      if (handleAuthError(err)) return;
      if (!isOpen()) return;
      setMsg(err.message || '操作失败，请稍后重试', 'error');
      render();
    }
  }

  function equipTitle(titleId) {
    return runTitleAction('/api/titles/equip', { titleId: titleId });
  }

  function unequipTitle() {
    return runTitleAction('/api/titles/unequip', {});
  }

  function renderCard(title) {
    var obtained = !!title.obtained;
    var equipped = !!title.equipped;
    var emoji = obtained ? (title.emoji || '🏷️') : '🔒';
    var stateBadge = obtained
      ? (equipped
        ? '<span class="title-state equipped">当前装配</span>'
        : '<span class="title-state owned">已获得</span>')
      : '<span class="title-state locked">未获得</span>';
    var action = '';
    if (obtained) {
      if (equipped) {
        action = '<button type="button" class="title-action-btn" data-title-action="unequip"' +
          (state.busy ? ' disabled' : '') + '>卸下</button>';
      } else {
        action = '<button type="button" class="title-action-btn equip" data-title-action="equip" data-title-id="' +
          esc(title.id) + '"' + (state.busy ? ' disabled' : '') + '>装配</button>';
      }
    } else {
      action = '<button type="button" class="title-action-btn" disabled>未获得</button>';
    }
    return '<div class="title-item' + (obtained ? '' : ' locked') + (equipped ? ' equipped' : '') + '">' +
      '<span class="title-item-emoji">' + esc(emoji) + '</span>' +
      '<div class="title-item-main">' +
        '<div class="title-item-head"><b>' + esc(title.name || '') + '</b>' + stateBadge + '</div>' +
        '<div class="title-item-desc">' + esc(title.description || '') + '</div>' +
      '</div>' +
      action +
      '</div>';
  }

  function render() {
    if (!ui.list) return;
    var data = state.data;
    if (!data) return;
    var titles = data.titles || [];
    var owned = titles.filter(function (item) { return !!item.obtained; });
    var locked = titles.filter(function (item) { return !item.obtained; });
    ui.obtainedCount.textContent = String(owned.length);
    ui.unobtainedCount.textContent = String(locked.length);
    var equipped = data.equippedTitleInfo;
    ui.equippedName.textContent = equipped
      ? ((equipped.emoji ? equipped.emoji + ' ' : '') + equipped.name)
      : '未装配';
    ui.tabs.forEach(function (btn) {
      var active = btn.getAttribute('data-title-tab') === state.tab;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    var list = state.tab === 'unobtained' ? locked : owned;
    if (!list.length) {
      ui.list.innerHTML = '<div class="title-empty">' +
        (state.tab === 'unobtained'
          ? '太厉害了，已经获得全部称号！'
          : '还没有获得任何称号，完成条件后即可自动获得') + '</div>';
      return;
    }
    ui.list.innerHTML = list.map(renderCard).join('');
  }

  LSL.titles = {
    init: init,
    open: open,
    close: close,
    refresh: load,
    sync: sync,
    isOpen: isOpen
  };
})();
