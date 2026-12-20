/* 排行榜弹窗：只展示名次与昵称，不展示具体积分。
 * 数据来自 GET /api/leaderboard（返回项仅含 rank / username）。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var $ = LSL.util.$;
  var esc = LSL.util.escHtml;
  var ui = {};
  var loading = false;

  function init() {
    ui.modal = $('#leaderboardModal');
    ui.list = $('#leaderList');
    ui.count = $('#leaderCount');
    ui.btnClose = $('#btnLeaderboardClose');
    ui.btnRefresh = $('#btnLeaderboardRefresh');

    ui.btnClose.addEventListener('click', function () { LSL.sfx.click(); close(); });
    ui.btnRefresh.addEventListener('click', function () { LSL.sfx.click(); load(); });
    ui.modal.addEventListener('click', function (e) { if (e.target === ui.modal) close(); });
  }

  function isOpen() {
    return !!(ui.modal && !ui.modal.classList.contains('hidden'));
  }

  function open() {
    if (LSL.router.current() !== 'lobby' || LSL.version.isBlocked()) return;
    LSL.sfx.ensureContext(); LSL.sfx.click();
    ui.modal.classList.remove('hidden');
    load();
  }

  function close() {
    if (ui.modal) ui.modal.classList.add('hidden');
  }

  async function load() {
    if (loading) return;
    loading = true;
    ui.list.innerHTML = '<div class="leader-empty">正在加载排行榜…</div>';
    try {
      var data = await LSL.api.get('/api/leaderboard', { token: LSL.auth.getToken() });
      render(data.leaderboard || []);
    } catch (err) {
      if (LSL.version.isBlocked()) return;
      if (err.status === 401) {
        close();
        var user = LSL.auth.getUser();
        LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
        return;
      }
      ui.list.innerHTML = '<div class="leader-empty">' + esc(err.message || '排行榜加载失败，请稍后重试') + '</div>';
    } finally {
      loading = false;
    }
  }

  function render(board) {
    var me = LSL.auth.getUser() ? LSL.auth.getUser().username : '';
    ui.count.textContent = '共 ' + board.length + ' 位玩家';
    if (!board.length) {
      ui.list.innerHTML = '<div class="leader-empty">还没有上榜玩家，快来做第一名！</div>';
      return;
    }
    var html = '';
    board.forEach(function (item) {
      var rank = Number(item.rank) || 0;
      var rankText = '#' + rank;
      var topClass = '';
      if (rank === 1) { rankText = '🥇'; topClass = ' top1'; }
      else if (rank === 2) { rankText = '🥈'; topClass = ' top2'; }
      else if (rank === 3) { rankText = '🥉'; topClass = ' top3'; }
      var isMe = item.username === me;
      html += '<div class="leader-row' + topClass + (isMe ? ' me' : '') + '">' +
        '<span class="leader-rank">' + rankText + '</span>' +
        '<span class="leader-avatar">' + esc(LSL.util.firstChar(item.username)) + '</span>' +
        '<span class="leader-name">' + esc(item.username) + (isMe ? '<em>我</em>' : '') + '</span>' +
        '</div>';
    });
    ui.list.innerHTML = html;
  }

  LSL.leaderboard = { init: init, open: open, close: close, refresh: load, isOpen: isOpen };
})();
