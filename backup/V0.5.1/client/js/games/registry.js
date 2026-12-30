/* 客户端子游戏注册表。
 *
 * 新增子游戏时，在 client/js/games/ 下创建模块并调用：
 *   LSL.games.register({
 *     id: 'my_game',
 *     screen: 'my-game',          // 该模块注册到 LSL.router 的屏幕 id
 *     enter: function () { ... }  // 可选；不存在时默认 LSL.router.go(screen)
 *   });
 *
 * 大厅点击卡片时只会调用 LSL.games.enter(gameId)。
 * 游戏 id 必须与 GET /api/games 返回的 id 以及服务端模块的 id 一致。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var modules = new Map();

  function register(mod) {
    if (!mod || typeof mod.id !== 'string' || !mod.id) throw new Error('LSL.games.register: module.id is required');
    if (typeof mod.screen !== 'string' || !mod.screen) throw new Error('LSL.games.register: module.screen is required');
    if (modules.has(mod.id)) throw new Error('LSL.games.register: duplicate game id ' + mod.id);
    modules.set(mod.id, mod);
    return mod;
  }

  function get(id) { return modules.get(id) || null; }
  function has(id) { return modules.has(id); }

  function enter(id) {
    var mod = modules.get(id);
    if (!mod) {
      console.warn('[LSL.games] client module not registered for game:', id);
      return false;
    }
    if (typeof mod.enter === 'function') return mod.enter();
    return LSL.router.go(mod.screen);
  }

  function ids() { return Array.from(modules.keys()); }

  LSL.games = { register: register, get: get, has: has, enter: enter, ids: ids };
})();
