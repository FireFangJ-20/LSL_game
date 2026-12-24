/* 所有用户弹窗：展示所有玩家昵称、已装配称号与在线状态（在线 / 离线 / 游戏中，含具体游戏）。
 * 数据来自 GET /api/users；弹窗打开期间每 5 秒自动刷新。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var $ = LSL.util.$;
  var esc = LSL.util.escHtml;
  var ui = {};
  var loading = false;
  var timer = null;
  var REFRESH_MS = 5000;

  function init() {
    ui.modal = $('#usersModal');
    ui.list = $('#usersList');
    ui.summary = $('#usersSummary');
    ui.count = $('#usersCount');
    ui.btnClose = $('#btnUsersClose');
    ui.btnRefresh = $('#btnUsersRefresh');

    ui.btnClose.addEventListener('click', function () { LSL.sfx.click(); close(); });
    ui.btnRefresh.addEventListener('click', function () { LSL.sfx.click(); load(); });
    ui.modal.addEventListener('click', function (e) { if (e.target === ui.modal) close(); });
    document.addEventListener('lsl:auth-change', function (e) {
      if (!(e.detail && e.detail.loggedIn)) close();
    });
    document.addEventListener('lsl:version-blocked', close);
  }

  function isOpen() {
    return !!(ui.modal && !ui.modal.classList.contains('hidden'));
  }

  function open() {
    if (LSL.router.current() !== 'lobby' || LSL.version.isBlocked() || !LSL.auth.isLoggedIn()) return;
    LSL.sfx.ensureContext();
    LSL.sfx.click();
    ui.modal.classList.remove('hidden');
    ui.summary.textContent = '正在加载所有用户…';
    ui.list.innerHTML = '<div class="users-empty">正在加载用户列表…</div>';
    load();
    if (timer) clearInterval(timer);
    timer = setInterval(function () { if (isOpen()) load(); }, REFRESH_MS);
  }

  function close() {
    if (ui.modal) ui.modal.classList.add('hidden');
    if (timer) { clearInterval(timer); timer = null; }
  }

  async function load() {
    if (loading) return;
    loading = true;
    try {
      var data = await LSL.api.get('/api/users', { token: LSL.auth.getToken() });
      if (!isOpen()) return;
      render(data);
    } catch (err) {
      if (LSL.version.isBlocked()) return;
      if (err.status === 401) {
        close();
        var user = LSL.auth.getUser();
        LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
        return;
      }
      if (!isOpen()) return;
      ui.summary.textContent = '用户列表加载失败';
      ui.list.innerHTML = '<div class="users-empty">' + esc(err.message || '用户列表加载失败，请稍后重试') + '</div>';
    } finally {
      loading = false;
    }
  }

  function render(data) {
    var rows = data.users || [];
    var me = LSL.auth.getUser() ? LSL.auth.getUser().username : '';
    var total = data.total == null ? rows.length : data.total;
    var ingame = Number(data.ingame) || 0;
    var online = Number(data.online) || 0;
    var offline = Number(data.offline) || 0;
    ui.summary.textContent = '共 ' + total + ' 位玩家 · 游戏中 ' + ingame + ' · 在线 ' + online + ' · 离线 ' + offline;
    ui.count.textContent = '共 ' + rows.length + ' 位玩家';
    if (!rows.length) {
      ui.list.innerHTML = '<div class="users-empty">还没有任何玩家</div>';
      return;
    }
    var html = '';
    rows.forEach(function (item) {
      var status = item.status || 'offline';
      var cls = 'offline';
      var label = '离线';
      if (status === 'ingame') {
        cls = 'ingame';
        label = '游戏中 · ' + (item.gameName || item.gameId || '未知游戏');
      } else if (status === 'online') {
        cls = 'online';
        label = '在线';
      }
      var isMe = item.username === me;
      html += '<div class="users-row ' + cls + (isMe ? ' me' : '') + '">' +
        '<span class="users-avatar">' + esc(LSL.util.firstChar(item.username)) + '</span>' +
        '<span class="users-name-wrap">' +
          '<span class="users-name">' + esc(item.username) + (isMe ? '<em>我</em>' : '') + '</span>' +
          LSL.util.titleBadge(item.title) +
        '</span>' +
        '<span class="users-status ' + cls + '">' + esc(label) + '</span>' +
        '</div>';
    });
    ui.list.innerHTML = html;
  }

  LSL.users = { init: init, open: open, close: close, refresh: load, isOpen: isOpen };
})();
