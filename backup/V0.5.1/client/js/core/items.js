/* 道具系统：道具仓库 / 道具商店弹窗与战斗道具库存缓存。
 * 数据接口：GET /api/items、POST /api/items/buy。
 * 在战斗界面中通过 LSL.items.getItems() / getCount() 读取库存，
 * 使用道具后可用 LSL.items.applyItemsPayload(data) 或 LSL.items.refresh() 同步数量。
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
    tab: 'warehouse',
    loading: false,
    busy: false
  };
  var cache = {
    items: [],
    inventory: {},
    loaded: false
  };

  function init() {
    ui.modal = $('#itemModal');
    if (!ui.modal) return;
    ui.list = $('#itemList');
    ui.msg = $('#itemMsg');
    ui.points = $('#itemPoints');
    ui.warehouseCount = $('#itemWarehouseCount');
    ui.shopCount = $('#itemShopCount');
    ui.tabs = $$('.item-tab');
    ui.btnClose = $('#btnItemClose');
    ui.btnRefresh = $('#btnItemRefresh');

    ui.btnClose.addEventListener('click', function () { LSL.sfx.click(); close(); });
    ui.btnRefresh.addEventListener('click', function () {
      LSL.sfx.click();
      setMsg('', '');
      load();
    });
    ui.modal.addEventListener('click', function (e) { if (e.target === ui.modal) close(); });
    ui.tabs.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var tab = btn.getAttribute('data-item-tab');
        if (tab !== 'warehouse' && tab !== 'shop') return;
        if (tab === state.tab) return;
        LSL.sfx.ensureContext();
        LSL.sfx.click();
        state.tab = tab;
        setMsg('', '');
        render();
      });
    });
    ui.list.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-item-action]') : null;
      if (!btn || btn.disabled) return;
      var action = btn.getAttribute('data-item-action');
      var itemId = btn.getAttribute('data-item-id');
      LSL.sfx.ensureContext();
      LSL.sfx.click();
      if (action === 'buy' && itemId) buyItem(itemId);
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
    state.tab = tab === 'shop' ? 'shop' : 'warehouse';
    state.busy = false;
    state.data = null;
    setMsg('', '');
    ui.modal.classList.remove('hidden');
    ui.list.innerHTML = '<div class="item-empty">正在加载道具仓库…</div>';
    load();
  }

  function openWarehouse() { open('warehouse'); }
  function openShop() { open('shop'); }

  function close() {
    if (ui.modal) ui.modal.classList.add('hidden');
    state.loading = false;
    state.busy = false;
  }

  function setMsg(text, kind) {
    if (!ui.msg) return;
    ui.msg.textContent = text || '';
    ui.msg.className = 'item-msg' + (kind ? ' ' + kind : '');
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

  function applyItemsPayload(data) {
    if (!data || !Array.isArray(data.items)) return false;
    cache.items = data.items.map(function (item) {
      return Object.assign({}, item, { count: Number(item.count) || 0 });
    });
    cache.inventory = {};
    cache.items.forEach(function (item) {
      cache.inventory[item.id] = Number(item.count) || 0;
    });
    cache.loaded = true;
    try {
      document.dispatchEvent(new CustomEvent('lsl:items-change', { detail: { items: cache.items.slice() } }));
    } catch (e) {}
    return true;
  }

  function applyData(data) {
    if (!data) return;
    state.data = data;
    applyItemsPayload(data);
    if (data.user) LSL.auth.updateUser(data.user);
    render();
  }

  async function load() {
    if (state.loading) return;
    state.loading = true;
    try {
      var data = await LSL.api.get('/api/items', { token: LSL.auth.getToken() });
      applyData(data);
    } catch (err) {
      if (handleAuthError(err)) return;
      if (!isOpen()) return;
      ui.list.innerHTML = '<div class="item-empty">' + esc(err.message || '道具加载失败，请稍后重试') + '</div>';
    } finally {
      state.loading = false;
    }
  }

  async function refresh() {
    if (!LSL.auth.isLoggedIn() || LSL.version.isBlocked()) return null;
    try {
      var data = await LSL.api.get('/api/items', { token: LSL.auth.getToken() });
      applyItemsPayload(data);
      if (data.user) LSL.auth.updateUser(data.user);
      if (isOpen() && state.data) applyData(data);
      return data;
    } catch (err) {
      return null;
    }
  }

  function sync() {
    return refresh();
  }

  function getItems() {
    return cache.items.map(function (item) { return Object.assign({}, item); });
  }

  function getCount(itemId) {
    return Number(cache.inventory[itemId]) || 0;
  }

  function isLoaded() {
    return !!cache.loaded;
  }

  function findItem(itemId) {
    var list = (state.data && state.data.items) || cache.items || [];
    for (var i = 0; i < list.length; i++) {
      if (list[i].id === itemId) return list[i];
    }
    return null;
  }

  async function buyItem(itemId) {
    if (state.busy) return;
    var item = findItem(itemId);
    if (!item) return;
    var price = Number(item.price) || 0;
    var points = Number(state.data && state.data.user ? state.data.user.totalPoints : 0) || 0;
    if (points < price) {
      setMsg('积分不足，购买【' + item.name + '】需要 ' + price + ' 积分', 'error');
      return;
    }
    if (!window.confirm('确定花费 ' + price + ' 积分购买【' + item.name + '】×1 吗？')) return;
    state.busy = true;
    setMsg('', '');
    render();
    try {
      var data = await LSL.api.post('/api/items/buy', { itemId: itemId, quantity: 1 }, {
        token: LSL.auth.getToken()
      });
      state.busy = false;
      if (!isOpen()) return;
      applyData(data);
      if (data.message) setMsg(data.message, 'success');
    } catch (err) {
      state.busy = false;
      if (handleAuthError(err)) return;
      if (!isOpen()) return;
      setMsg(err.message || '购买失败，请稍后重试', 'error');
      render();
    }
  }

  function renderHeader() {
    var data = state.data || {};
    var items = data.items || [];
    var ownedCount = 0;
    items.forEach(function (item) { ownedCount += Number(item.count) || 0; });
    ui.points.textContent = String(Number(data.user ? data.user.totalPoints : 0) || 0);
    ui.warehouseCount.textContent = String(ownedCount);
    ui.shopCount.textContent = String(items.filter(function (item) { return item.purchasable !== false; }).length);
    ui.tabs.forEach(function (btn) {
      var active = btn.getAttribute('data-item-tab') === state.tab;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
  }

  function renderWarehouse(items) {
    var owned = items.filter(function (item) { return (Number(item.count) || 0) > 0; });
    if (!owned.length) {
      ui.list.innerHTML = '<div class="item-empty"><b>🎒 道具仓库还是空的</b>' +
        '<small>切换到「道具商店」，可以花费积分购买 PP 药水等战斗道具</small></div>';
      return;
    }
    ui.list.innerHTML = owned.map(function (item) {
      return '<div class="item-row">' +
        '<span class="item-ico">' + esc(item.emoji || '🎒') + '</span>' +
        '<div class="item-main">' +
          '<div class="item-head"><b>' + esc(item.name || '') + '</b>' +
            '<span class="item-count">持有 ×' + (Number(item.count) || 0) + '</span></div>' +
          '<div class="item-short">' + esc(item.short || '') + '</div>' +
          '<div class="item-desc">' + esc(item.description || '') + '</div>' +
        '</div>' +
        '<div class="item-side"><span class="item-usage">战斗中在「道具」面板使用</span></div>' +
      '</div>';
    }).join('');
  }

  function renderShop(items) {
    items = items.filter(function (item) { return item.purchasable !== false; });
    if (!items.length) {
      ui.list.innerHTML = '<div class="item-empty">道具商店暂时没有商品</div>';
      return;
    }
    var points = Number(state.data && state.data.user ? state.data.user.totalPoints : 0) || 0;
    var busyAttr = state.busy ? ' disabled' : '';
    ui.list.innerHTML = items.map(function (item) {
      var price = Number(item.price) || 0;
      var count = Number(item.count) || 0;
      var short = points < price;
      var disabled = state.busy || short;
      var label = short ? '积分不足' : ('购买 · ' + price + ' 积分');
      return '<div class="item-row shop">' +
        '<span class="item-ico">' + esc(item.emoji || '🛒') + '</span>' +
        '<div class="item-main">' +
          '<div class="item-head"><b>' + esc(item.name || '') + '</b>' +
            '<span class="item-price">🏅 ' + price + ' 积分 / 个</span>' +
            (count > 0 ? '<span class="item-count">已有 ×' + count + '</span>' : '') + '</div>' +
          '<div class="item-short">' + esc(item.short || '') + '</div>' +
          '<div class="item-desc">' + esc(item.description || '') + '</div>' +
        '</div>' +
        '<div class="item-side">' +
          '<button type="button" class="item-buy-btn" data-item-action="buy" data-item-id="' + esc(item.id) + '"' +
            (disabled ? ' disabled' : busyAttr) + '>' + esc(label) + '</button>' +
        '</div>' +
      '</div>';
    }).join('');
  }

  function render() {
    if (!ui.list) return;
    var data = state.data;
    if (!data) return;
    var items = data.items || [];
    renderHeader();
    if (state.tab === 'shop') renderShop(items);
    else renderWarehouse(items);
  }

  LSL.items = {
    init: init,
    open: open,
    openWarehouse: openWarehouse,
    openShop: openShop,
    close: close,
    refresh: refresh,
    sync: sync,
    getItems: getItems,
    getCount: getCount,
    isLoaded: isLoaded,
    applyItemsPayload: applyItemsPayload,
    isOpen: isOpen
  };
})();
