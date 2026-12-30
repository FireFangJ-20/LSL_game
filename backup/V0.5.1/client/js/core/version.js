/* 客户端版本校验与更新提示覆盖层。
 * API 层收到 HTTP 426 / VERSION_OUTDATED 时调用 showBlocked()；
 * 该函数会广播 "lsl:version-blocked" 事件，游戏模块可监听并停止轮询。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var $ = LSL.util.$;
  var blocked = false;

  function showBlocked(message, requiredVersion) {
    if (blocked) return;
    blocked = true;
    var mine = $('#versionGateMine');
    var need = $('#versionGateNeed');
    var text = $('#versionGateText');
    var gate = $('#versionGate');
    if (mine) mine.textContent = LSL.config.CLIENT_VERSION;
    if (need) need.textContent = requiredVersion || '请更新到最新版本';
    if (text) text.textContent = message || '客户端版本校验失败，请更新版本后再进入游戏。';
    if (gate) gate.classList.remove('hidden');
    try {
      document.dispatchEvent(new CustomEvent('lsl:version-blocked', { detail: { message: message, requiredVersion: requiredVersion } }));
    } catch (e) {}
  }

  async function check() {
    // 校验失败（426）时 API 层已经弹出更新提示，这里返回 false 即可
    try {
      await LSL.api.get('/api/version');
      return true;
    } catch (err) {
      if (err && (err.code === 'VERSION_OUTDATED' || err.status === 426)) return false;
      throw err;
    }
  }

  function isBlocked() { return blocked; }

  function init() {
    var mine = $('#versionGateMine');
    if (mine) mine.textContent = LSL.config.CLIENT_VERSION;
    var reload = $('#btnVersionReload');
    if (reload) reload.addEventListener('click', function () { try { location.reload(); } catch (e) {} });
  }

  LSL.version = { init: init, check: check, showBlocked: showBlocked, isBlocked: isBlocked };
})();
