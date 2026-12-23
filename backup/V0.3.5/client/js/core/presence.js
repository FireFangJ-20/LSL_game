/* 在线心跳与当前游戏活动上报（LSL.presence）。
 *
 * 登录后每 15 秒发送一次 POST /api/presence/heartbeat，保持在线状态并上报当前游戏：
 *   LSL.presence.setGame('lol_ge')  进入游戏时调用
 *   LSL.presence.setGame('')        离开游戏时调用
 * 页面关闭时用 keepalive 请求主动标记离线；退出登录由 auth.js 调用 /api/logout。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var cfg = LSL.config;
  var HEARTBEAT_MS = 15000;
  var timer = null;
  var inFlight = false;
  var pending = false;
  var gameId = '';

  function isLoggedIn() {
    return !!(LSL.auth && LSL.auth.isLoggedIn());
  }

  async function flush() {
    if (!isLoggedIn()) return;
    if (inFlight) { pending = true; return; }
    inFlight = true;
    pending = false;
    var token = LSL.auth.getToken();
    try {
      await LSL.api.post('/api/presence/heartbeat', { gameId: gameId }, { token: token });
    } catch (err) {
      // 心跳静默失败；401 / 版本失效由正常业务请求处理，下个周期继续重试
    } finally {
      inFlight = false;
      if (pending) { pending = false; flush(); }
    }
  }

  function startTimer() {
    if (timer) return;
    flush();
    timer = setInterval(flush, HEARTBEAT_MS);
  }

  function stopTimer() {
    if (timer) { clearInterval(timer); timer = null; }
  }

  function setGame(nextId) {
    var next = nextId || '';
    if (gameId === next) return;
    gameId = next;
    if (isLoggedIn()) flush();
  }

  function reset() {
    stopTimer();
    gameId = '';
    pending = false;
  }

  function sendOffline() {
    if (!isLoggedIn()) return;
    var token = LSL.auth.getToken();
    if (!token) return;
    try {
      fetch(cfg.API_BASE + '/api/presence/offline', {
        method: 'POST',
        keepalive: true,
        mode: 'cors',
        cache: 'no-store',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': 'Bearer ' + token,
          'X-LSL-Version': cfg.CLIENT_VERSION,
          'X-LSL-Code': cfg.VERSION_CODE
        },
        body: '{}'
      }).catch(function () {});
    } catch (e) {}
  }

  function init() {
    document.addEventListener('lsl:auth-change', function (e) {
      var loggedIn = !!(e.detail && e.detail.loggedIn);
      if (loggedIn) startTimer();
      else reset();
    });
    window.addEventListener('pagehide', sendOffline);
    window.addEventListener('pageshow', function (e) {
      if (e.persisted && isLoggedIn()) startTimer();
    });
    if (isLoggedIn()) startTimer();
  }

  LSL.presence = { init: init, setGame: setGame, reset: reset };
})();
