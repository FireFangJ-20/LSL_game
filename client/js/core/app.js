/* 应用启动入口：
 *  1. 舞台缩放（1280×720 固定设计稿，按窗口等比缩放）
 *  2. 初始化核心模块（版本/排行榜/用户系统/大厅）
 *  3. 首屏版本校验，通过后恢复本地登录态或展示登录界面
 *
 * 子游戏模块不在这里初始化；它们在各自脚本加载时调用 LSL.games.register() 注册，
 * 首次进入时才挂载 DOM 与游戏状态。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var $ = LSL.util.$;
  var W = LSL.config.STAGE_WIDTH;
  var H = LSL.config.STAGE_HEIGHT;

  function fitStage() {
    var stage = $('#stage');
    if (!stage) return;
    var s = Math.min(window.innerWidth / W, window.innerHeight / H);
    stage.style.transform = 'scale(' + s + ')';
  }

  function bindGlobalKeys() {
    window.addEventListener('keydown', function (e) {
      if (e.repeat) return;
      var k = (e.key || '').toLowerCase();
      var gate = $('#versionGate');
      if (gate && !gate.classList.contains('hidden')) return;
      if (LSL.users && LSL.users.isOpen()) {
        if (k === 'escape') LSL.users.close();
        return;
      }
      if (LSL.pets && LSL.pets.isOpen()) {
        if (k === 'escape') LSL.pets.close();
        return;
      }
      if (LSL.titles && LSL.titles.isOpen()) {
        if (k === 'escape') LSL.titles.close();
        return;
      }
      if (LSL.items && LSL.items.isOpen()) {
        if (k === 'escape') LSL.items.close();
        return;
      }
      if (LSL.leaderboard && LSL.leaderboard.isOpen()) {
        if (k === 'escape') LSL.leaderboard.close();
      }
    });
  }

  async function boot() {
    fitStage();
    window.addEventListener('resize', fitStage);

    LSL.version.init();
    LSL.leaderboard.init();
    LSL.users.init();
    LSL.pets.init();
    LSL.titles.init();
    LSL.items.init();
    LSL.auth.init();
    LSL.presence.init();
    LSL.lobby.init();
    bindGlobalKeys();

    LSL.router.go('auth');

    // 首屏版本校验：校验失败时 API 层会弹出更新提示覆盖层
    LSL.auth.setMessage('正在校验客户端版本…', 'info');
    var versionOk = false;
    try {
      versionOk = await LSL.version.check();
    } catch (err) {
      if (LSL.version.isBlocked()) return;
      LSL.auth.setMessage(err.message || '无法连接服务器，请稍后重试', 'error');
      return;
    }
    if (!versionOk) return;

    LSL.auth.setMessage('', '');
    if (LSL.auth.hasStoredSession()) {
      await LSL.auth.restore();
    } else {
      LSL.auth.prepareLogin();
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
