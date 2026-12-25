/* 排行榜弹窗：积分排行榜 / 农贸市场排行榜。
 * 积分排行榜数据来自 GET /api/leaderboard（rank / username，不含积分）；
 * 农贸市场排行榜数据来自 GET /api/market/leaderboard（rank / username / wins / games / winRate）。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var $ = LSL.util.$;
  var $$ = LSL.util.$$;
  var esc = LSL.util.escHtml;
  var ui = {};
  var currentTab = 'points';
  var loadSeq = 0;

  var TABS = {
    points: {
      title: '积分排行榜',
      subtitle: '只公布名次与玩家昵称，不公开具体积分',
      emoji: '🏆',
      url: '/api/leaderboard',
      empty: '还没有上榜玩家，快来做第一名！'
    },
    market: {
      title: '农贸市场排行榜',
      subtitle: '统计获胜场数与胜率，按胜场与胜率排名',
      emoji: '⚔️',
      url: '/api/market/leaderboard',
      empty: '还没有玩家，快去农贸市场赢下第一场吧！'
    }
  };

  function init() {
    ui.modal = $('#leaderboardModal');
    ui.list = $('#leaderList');
    ui.count = $('#leaderCount');
    ui.btnClose = $('#btnLeaderboardClose');
    ui.btnRefresh = $('#btnLeaderboardRefresh');
    ui.title = $('#lbTitle');
    ui.subtitle = $('#lbSubtitle');
    ui.emoji = $('#lbEmoji');
    ui.tabs = $$('.leader-tab');

    ui.btnClose.addEventListener('click', function () { LSL.sfx.click(); close(); });
    ui.btnRefresh.addEventListener('click', function () { LSL.sfx.click(); load(); });
    ui.modal.addEventListener('click', function (e) { if (e.target === ui.modal) close(); });
    ui.tabs.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var tab = btn.getAttribute('data-leader-tab');
        if (!TABS[tab] || tab === currentTab) return;
        LSL.sfx.ensureContext();
        LSL.sfx.click();
        switchTab(tab, true);
      });
    });
    switchTab('points', false);
  }

  function isOpen() {
    return !!(ui.modal && !ui.modal.classList.contains('hidden'));
  }

  function switchTab(tab, reload) {
    if (!TABS[tab]) tab = 'points';
    currentTab = tab;
    var info = TABS[tab];
    if (ui.title) ui.title.textContent = info.title;
    if (ui.subtitle) ui.subtitle.textContent = info.subtitle;
    if (ui.emoji) ui.emoji.textContent = info.emoji;
    ui.tabs.forEach(function (btn) {
      var active = btn.getAttribute('data-leader-tab') === tab;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    if (reload && isOpen()) load();
  }

  function open(tab) {
    if (LSL.router.current() !== 'lobby' || LSL.version.isBlocked()) return;
    LSL.sfx.ensureContext();
    LSL.sfx.click();
    switchTab(TABS[tab] ? tab : 'points', false);
    ui.modal.classList.remove('hidden');
    load();
  }

  function close() {
    if (ui.modal) ui.modal.classList.add('hidden');
  }

  async function load() {
    var tab = currentTab;
    var seq = ++loadSeq;
    var info = TABS[tab] || TABS.points;
    ui.list.innerHTML = '<div class="leader-empty">正在加载排行榜…</div>';
    try {
      var data = await LSL.api.get(info.url, { token: LSL.auth.getToken() });
      if (seq !== loadSeq || tab !== currentTab) return;
      render(tab, data.leaderboard || []);
    } catch (err) {
      if (seq !== loadSeq || tab !== currentTab) return;
      if (LSL.version.isBlocked()) return;
      if (err.status === 401) {
        close();
        var user = LSL.auth.getUser();
        LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
        return;
      }
      ui.list.innerHTML = '<div class="leader-empty">' + esc(err.message || '排行榜加载失败，请稍后重试') + '</div>';
    }
  }

  function formatRate(value) {
    var rate = Number(value) || 0;
    return (Math.round(rate * 10) / 10) + '%';
  }

  function rankDisplay(rank) {
    if (rank === 1) return { text: '🥇', cls: ' top1' };
    if (rank === 2) return { text: '🥈', cls: ' top2' };
    if (rank === 3) return { text: '🥉', cls: ' top3' };
    return { text: '#' + rank, cls: '' };
  }

  function render(tab, board) {
    var me = LSL.auth.getUser() ? LSL.auth.getUser().username : '';
    var info = TABS[tab] || TABS.points;
    ui.count.textContent = '共 ' + board.length + ' 位玩家';
    if (!board.length) {
      ui.list.innerHTML = '<div class="leader-empty">' + esc(info.empty) + '</div>';
      return;
    }
    var html = '';
    board.forEach(function (item) {
      var rank = Number(item.rank) || 0;
      var rd = rankDisplay(rank);
      var isMe = item.username === me;
      var extra = '';
      if (tab === 'market') {
        var wins = Number(item.wins) || 0;
        var games = Number(item.games) || 0;
        extra = '<span class="leader-market-stats" title="共 ' + games + ' 场对局">' +
          '<span>获胜 <b>' + wins + '</b> 场</span>' +
          '<span>胜率 <b>' + esc(formatRate(item.winRate)) + '</b></span>' +
          '</span>';
      }
      html += '<div class="leader-row' + rd.cls + (isMe ? ' me' : '') + '">' +
        '<span class="leader-rank">' + rd.text + '</span>' +
        '<span class="leader-avatar">' + esc(LSL.util.firstChar(item.username)) + '</span>' +
        '<span class="leader-name-wrap">' +
          '<span class="leader-name">' + esc(item.username) + (isMe ? '<em>我</em>' : '') + '</span>' +
          LSL.util.titleBadge(item.title) +
        '</span>' +
        extra +
        '</div>';
    });
    ui.list.innerHTML = html;
  }

  LSL.leaderboard = {
    init: init,
    open: open,
    openMarket: function () { open('market'); },
    close: close,
    refresh: load,
    isOpen: isOpen
  };
})();
