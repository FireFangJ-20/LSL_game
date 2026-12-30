/* 界面路由：管理所有顶层 .screen 屏幕的显示/隐藏与生命周期钩子。
 *
 * 注册屏幕：
 *   LSL.router.register('lobby', element, {
 *     onShow(params) { ... },   // 每次进入该屏幕时调用
 *     onHide(info)   { ... }    // 每次离开该屏幕时调用（info.nextId 为目标屏幕）
 *   });
 * 切换屏幕：
 *   LSL.router.go('lobby')
 *
 * 各子游戏模块拥有自己的屏幕 DOM，只需在进入时注册到 router；
 * 核心模块不需要知道任何子游戏内部细节。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var screens = new Map();
  var currentId = null;

  function register(id, element, hooks) {
    if (!id || !element) throw new Error('LSL.router.register: id and element are required');
    var h = hooks || {};
    screens.set(id, { el: element, onShow: h.onShow || null, onHide: h.onHide || null });
    element.classList.add('hidden');
  }

  function has(id) { return screens.has(id); }
  function current() { return currentId; }

  function go(id, params) {
    var next = screens.get(id);
    if (!next) {
      console.error('[LSL.router] screen not registered:', id);
      return false;
    }
    if (currentId === id) {
      return true;
    }
    var prev = currentId ? screens.get(currentId) : null;
    if (prev && typeof prev.onHide === 'function') {
      try { prev.onHide({ nextId: id }); } catch (e) { console.error('[LSL.router] onHide error:', e); }
    }
    screens.forEach(function (scr, sid) {
      if (sid !== id) scr.el.classList.add('hidden');
    });
    next.el.classList.remove('hidden');
    var card = next.el.querySelector('.result-card');
    if (card) { card.style.animation = 'none'; void card.offsetWidth; card.style.animation = ''; }
    currentId = id;
    if (typeof next.onShow === 'function') {
      try { next.onShow(params || {}); } catch (e) { console.error('[LSL.router] onShow error:', e); }
    }
    return true;
  }

  function blurActive() {
    try { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); } catch (e) {}
  }

  LSL.router = { register: register, go: go, has: has, current: current, blurActive: blurActive };
})();
