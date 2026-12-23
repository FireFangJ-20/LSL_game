/* 游戏大厅：账户栏、动态游戏卡片（来自 GET /api/games）、排行榜入口。
 *
 * 大厅不包含任何子游戏逻辑。点击卡片按钮时通过 LSL.games.enter(gameId)
 * 交给对应子游戏客户端模块处理。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var $ = LSL.util.$;
  var esc = LSL.util.escHtml;
  var cfg = LSL.config;
  var ui = {};
  var games = [];
  var loadingGames = false;
  var noticeTimer = null;

  function init() {
    ui.screen = $('#screenMenu');
    ui.grid = $('#lobbyGameGrid');
    ui.notice = $('#lobbyNotice');
    ui.avatar = $('#menuAvatar');
    ui.username = $('#menuUsername');
    ui.points = $('#menuPoints');
    ui.best = $('#menuBest');
    ui.versionTags = LSL.util.$$('.js-client-version');
    ui.btnLeaderboard = $('#btnLeaderboard');
    ui.btnMarketLeaderboard = $('#btnMarketLeaderboard');
    ui.btnUsers = $('#btnUsers');
    ui.btnPetsBackpack = $('#btnPetsBackpack');
    ui.btnPetsWarehouse = $('#btnPetsWarehouse');
    ui.btnTitles = $('#btnTitles');
    ui.btnItemsWarehouse = $('#btnItemsWarehouse');
    ui.btnItemsShop = $('#btnItemsShop');
    ui.titleBadge = $('#menuTitle');
    ui.btnChangePwd = $('#btnChangePwd');
    ui.btnLogout = $('#btnLogout');

    var versionLabel = cfg.CLIENT_VERSION + (cfg.VERSION_NAME ? '「' + cfg.VERSION_NAME + '」' : '');
    ui.versionTags.forEach(function (el) { el.textContent = versionLabel; });
    ui.btnLeaderboard.addEventListener('click', function () { closeModals(); LSL.leaderboard.open('points'); });
    ui.btnMarketLeaderboard.addEventListener('click', function () { closeModals(); LSL.leaderboard.open('market'); });
    ui.btnUsers.addEventListener('click', function () { closeModals(); LSL.users.open(); });
    ui.btnPetsBackpack.addEventListener('click', function () { closeModals(); if (LSL.pets) LSL.pets.openBackpack(); });
    ui.btnPetsWarehouse.addEventListener('click', function () { closeModals(); if (LSL.pets) LSL.pets.openWarehouse(); });
    ui.btnTitles.addEventListener('click', function () { closeModals(); if (LSL.titles) LSL.titles.open(); });
    ui.btnItemsWarehouse.addEventListener('click', function () { closeModals(); if (LSL.items) LSL.items.openWarehouse(); });
    ui.btnItemsShop.addEventListener('click', function () { closeModals(); if (LSL.items) LSL.items.openShop(); });
    ui.btnChangePwd.addEventListener('click', function () {
      LSL.sfx.ensureContext(); LSL.sfx.click();
      closeModals();
      var user = LSL.auth.getUser();
      LSL.auth.openChangePassword(user ? user.username : '');
    });
    ui.btnLogout.addEventListener('click', function () {
      closeModals();
      LSL.auth.logout();
    });

    ui.grid.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-game-action]') : null;
      if (!btn) return;
      var action = btn.getAttribute('data-game-action');
      if (action === 'reload') {
        LSL.sfx.click();
        loadGames();
        return;
      }
      if (action === 'enter') {
        var id = btn.getAttribute('data-game-id');
        LSL.sfx.ensureContext(); LSL.sfx.click();
        var entered = LSL.games.enter(id);
        if (entered === false) showNotice('该子游戏的客户端模块尚未接入：' + id, true);
      }
    });

    document.addEventListener('lsl:auth-change', function (e) {
      updateAccount();
      if (!(e.detail && e.detail.loggedIn)) updateTitleBadge(null);
    });
    document.addEventListener('lsl:titles-change', function (e) {
      updateTitleBadge(e.detail ? e.detail.equippedTitleInfo : null);
    });
    LSL.router.register('lobby', ui.screen, { onShow: onShow });
  }

  function closeModals() {
    LSL.leaderboard.close();
    LSL.users.close();
    if (LSL.pets) LSL.pets.close();
    if (LSL.titles) LSL.titles.close();
    if (LSL.items) LSL.items.close();
  }

  function updateTitleBadge(title) {
    if (!ui.titleBadge) return;
    if (title && title.name) {
      ui.titleBadge.innerHTML = LSL.util.titleBadge(title);
      ui.titleBadge.classList.remove('hidden');
    } else {
      ui.titleBadge.innerHTML = '';
      ui.titleBadge.classList.add('hidden');
    }
  }

  function onShow() {
    closeModals();
    updateAccount();
    loadGames();
    if (LSL.titles) LSL.titles.sync();
    if (LSL.items && LSL.items.sync) LSL.items.sync();
  }

  function updateAccount() {
    var user = LSL.auth.getUser();
    var name = user ? user.username : '';
    ui.username.textContent = name || '—';
    ui.points.textContent = String(user ? (Number(user.totalPoints) || 0) : 0);
    ui.avatar.textContent = name ? LSL.util.firstChar(name).toUpperCase() : '💧';
    updateBest();
  }

  function updateBest() {
    var best = 0;
    try { best = parseInt(localStorage.getItem(cfg.BEST_KEY) || '0', 10) || 0; } catch (e) { best = 0; }
    ui.best.textContent = String(best);
  }

  function showNotice(text, isError) {
    if (!ui.notice) return;
    ui.notice.textContent = text || '';
    ui.notice.classList.toggle('err', !!isError);
    ui.notice.classList.remove('hidden');
    if (noticeTimer) clearTimeout(noticeTimer);
    noticeTimer = setTimeout(function () { ui.notice.classList.add('hidden'); }, 2600);
  }

  async function loadGames() {
    if (loadingGames) return;
    loadingGames = true;
    if (!games.length) {
      ui.grid.innerHTML = '<div class="game-grid-message">正在加载游戏列表…</div>';
    }
    try {
      var data = await LSL.api.get('/api/games', { token: LSL.auth.getToken() });
      games = data.games || [];
      renderGames(games);
    } catch (err) {
      if (LSL.version.isBlocked()) return;
      if (err.status === 401) {
        var user = LSL.auth.getUser();
        LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
        return;
      }
      ui.grid.innerHTML = '<div class="game-grid-message"><span>😵 ' + esc(err.message || '游戏列表加载失败') +
        '</span><button type="button" class="btn btn-ghost btn-sm" data-game-action="reload">↻ 重新加载</button></div>';
    } finally {
      loadingGames = false;
    }
  }

  function renderGames(list) {
    if (!list.length) {
      ui.grid.innerHTML = '<div class="game-grid-message">大厅暂时没有可玩的子游戏</div>';
      return;
    }
    var themes = ['cool', 'warm', 'violet', 'forest'];
    var html = list.map(function (g) {
      var available = g.status === 'available';
      var theme = themes.indexOf(g.theme) >= 0 ? g.theme : 'cool';
      var chips = (g.chips || []).map(function (chip) {
        return '<span class="gchip">' + esc(chip) + '</span>';
      }).join('');
      var icon = g.action_icon ? esc(g.action_icon) + ' ' : '';
      var button = available
        ? '<button type="button" class="lobby-play" data-game-action="enter" data-game-id="' + esc(g.id) + '">' + icon + esc(g.action_label || '进入') + '</button>'
        : '<button type="button" class="lobby-play play-disabled" disabled>' + icon + esc(g.action_label || '敬请期待') + '</button>';
      return '<article class="game-card theme-' + theme + (available ? '' : ' coming-soon') + '" data-game-id="' + esc(g.id) + '">' +
        '<div class="game-card-top"><span class="game-tag">' + esc(g.tag || '') + '</span><span class="game-emoji">' + esc(g.emoji || '🎮') + '</span></div>' +
        '<h2 class="game-name">' + esc(g.name || '') + '</h2>' +
        '<p class="game-desc">' + esc(g.description || '') + '</p>' +
        '<div class="game-chips">' + chips + '</div>' +
        '<div class="game-card-foot"><span class="game-reward">' + esc(g.footer_note || '') + '</span>' + button + '</div>' +
        '</article>';
    }).join('');
    ui.grid.innerHTML = html;
  }

  LSL.lobby = { init: init, refresh: loadGames, updateAccount: updateAccount, updateBest: updateBest };
})();
