/* 流水夜行 · 第六席入口（普通脚本，懒加载 3D 模块）。
 *
 * 流程：
 *   1. 大厅点击卡片 → enter() → 挂载屏幕并进入路由。
 *   2. 所有已登录玩家：立即显示图片加载界面 → 服务端准入校验 →
 *      动态 import 3D 模块并构建场景 → 图片加载界面至少展示 3.2 秒后再进入标题页。
 *   3. 离开屏幕（onHide）时销毁渲染器、音频与事件监听，释放 WebGL 上下文。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var COMING_SOON = '游戏开发中，敬请期待';
  var MIN_LOADING_MS = 3200;
  var LOADING_IMAGE = 'img/liushui_night/loading.png';
  var BEST_KEY = 'liushui_night_best_lap_v2';
  var MODULE_URL = 'js/games/liushui_night/main.js';

  var TEMPLATE = `
    <section id="screenLiuShuiNight" class="screen nd-root hidden" aria-label="流水夜行">
      <div id="ndAccess" class="nd-access nd-hidden">
        <div class="nd-access-card">
          <div class="nd-access-emoji">🌃</div>
          <div class="nd-access-kicker">LSL 第六席 · 流水夜行</div>
          <h2>敬请期待</h2>
          <p id="ndAccessMsg">游戏开发中，敬请期待</p>
          <button type="button" id="ndAccessBack" class="nd-btn nd-btn-primary">返回大厅</button>
        </div>
      </div>

      <div id="ndLoading" class="nd-loading nd-hidden">
        <img id="ndLoadingImg" class="nd-loading-img" alt="" draggable="false">
        <div class="nd-loading-veil"></div>
        <div class="nd-loading-content">
          <div class="nd-loading-top">
            <button type="button" id="ndLoadingBack" class="nd-btn nd-btn-ghost">← 返回大厅</button>
          </div>
          <div id="ndLoadingProgress" class="nd-loading-bottom">
            <div class="nd-loading-kicker">LSL 第六席 · 蒙扎夜色 · 5.793 km</div>
            <h1>流水夜行</h1>
            <p id="ndLoadingPhase">正在驶入蒙扎赛道…</p>
            <div class="nd-loading-track"><i id="ndLoadingBar"></i></div>
            <div class="nd-loading-meta"><span>NIGHT FLOW · 蒙扎计时赛</span><b id="ndLoadingPct">0%</b></div>
          </div>
          <div id="ndLoadingError" class="nd-loading-error nd-hidden">
            <div class="nd-loading-kicker">LSL 第六席 · 流水夜行</div>
            <h2>暂时无法进入夜之城</h2>
            <p id="ndLoadingErrorMsg">加载失败，请稍后重试。</p>
            <div class="nd-loading-error-actions">
              <button type="button" id="ndLoadingRetry" class="nd-btn nd-btn-primary">重新加载</button>
              <button type="button" id="ndLoadingErrorBack" class="nd-btn nd-btn-ghost">返回大厅</button>
            </div>
          </div>
        </div>
      </div>

      <div id="ndHost" class="nd-host nd-hidden"></div>
    </section>`;

  var mounted = false;
  var rootEl = null;
  var ui = {};
  var session = 0;
  var game = null;
  var presenceSet = false;
  var loadState = null;

  function mount() {
    if (mounted) return;
    mounted = true;
    var holder = document.createElement('div');
    holder.innerHTML = TEMPLATE;
    rootEl = holder.firstElementChild;
    document.getElementById('stage').appendChild(rootEl);
    ui.access = rootEl.querySelector('#ndAccess');
    ui.accessMsg = rootEl.querySelector('#ndAccessMsg');
    ui.accessBack = rootEl.querySelector('#ndAccessBack');
    ui.loading = rootEl.querySelector('#ndLoading');
    ui.loadingImg = rootEl.querySelector('#ndLoadingImg');
    ui.loadingProgress = rootEl.querySelector('#ndLoadingProgress');
    ui.loadingPhase = rootEl.querySelector('#ndLoadingPhase');
    ui.loadingBar = rootEl.querySelector('#ndLoadingBar');
    ui.loadingPct = rootEl.querySelector('#ndLoadingPct');
    ui.loadingBack = rootEl.querySelector('#ndLoadingBack');
    ui.loadingError = rootEl.querySelector('#ndLoadingError');
    ui.loadingErrorMsg = rootEl.querySelector('#ndLoadingErrorMsg');
    ui.loadingRetry = rootEl.querySelector('#ndLoadingRetry');
    ui.loadingErrorBack = rootEl.querySelector('#ndLoadingErrorBack');
    ui.host = rootEl.querySelector('#ndHost');

    ui.accessBack.addEventListener('click', function () { LSL.router.go('lobby'); });
    ui.loadingBack.addEventListener('click', function () { LSL.router.go('lobby'); });
    ui.loadingErrorBack.addEventListener('click', function () { LSL.router.go('lobby'); });
    ui.loadingRetry.addEventListener('click', function () {
      if (LSL.sfx) { LSL.sfx.ensureContext(); LSL.sfx.click(); }
      beginSession();
    });
    ui.loadingImg.addEventListener('load', function () { ui.loadingImg.classList.add('ready'); });
    ui.loadingImg.addEventListener('error', function () { ui.loadingImg.classList.add('broken'); });

    LSL.router.register('liushui-night', rootEl, { onShow: onShow, onHide: onHide });
  }

  function bestStorageKey() {
    var user = LSL.auth.getUser();
    return BEST_KEY + ':' + ((user && user.username) || 'guest');
  }

  function readBestLap() {
    try {
      var value = parseFloat(localStorage.getItem(bestStorageKey()) || '');
      // 与排行榜一致：仅接受 65–3600 秒区间内的有效圈速，避免旧版本脏数据污染 HUD
      return (isFinite(value) && value >= 65 && value <= 3600) ? value : null;
    } catch (e) { return null; }
  }

  function writeBestLap(seconds) {
    try {
      var value = Number(seconds);
      if (!isFinite(value) || value < 65 || value > 3600) return;
      localStorage.setItem(bestStorageKey(), String(value));
    } catch (e) { /* 忽略存储异常 */ }
  }

  function fetchNightLeaderboard() {
    return LSL.api.get('/api/liushui_night/leaderboard', { token: LSL.auth.getToken() });
  }

  function submitNightLap(seconds) {
    return LSL.api.post('/api/liushui_night/lap', { lapTime: seconds }, { token: LSL.auth.getToken() });
  }

  function clearLoadTimers() {
    if (!loadState) return;
    if (loadState.timer) clearInterval(loadState.timer);
    if (loadState.finishTimer) clearTimeout(loadState.finishTimer);
    if (loadState.revealTimer) clearTimeout(loadState.revealTimer);
    loadState = null;
  }

  function disposeGame() {
    if (game) {
      try { if (typeof game.dispose === 'function') game.dispose(); } catch (err) { console.warn('[流水夜行] 销毁游戏失败', err); }
      game = null;
    }
    if (ui.host) ui.host.innerHTML = '';
  }

  function resetViews() {
    if (!ui.loading) return;
    ui.access.classList.add('nd-hidden');
    ui.loading.classList.add('nd-hidden');
    ui.loading.classList.remove('nd-leaving', 'nd-error');
    ui.loadingProgress.classList.remove('nd-hidden');
    ui.loadingError.classList.add('nd-hidden');
    ui.host.classList.add('nd-hidden');
  }

  function hideAllInternal() {
    if (!ui.loading) return;
    ui.access.classList.add('nd-hidden');
    ui.loading.classList.add('nd-hidden');
    ui.loading.classList.remove('nd-leaving', 'nd-error');
    ui.loadingProgress.classList.remove('nd-hidden');
    ui.loadingError.classList.add('nd-hidden');
    ui.host.innerHTML = '';
    ui.host.classList.add('nd-hidden');
  }

  function onShow() {
    var my = ++session;
    clearLoadTimers();
    disposeGame();
    resetViews();
    if (presenceSet) {
      presenceSet = false;
      if (LSL.presence) LSL.presence.setGame('');
    }
    var user = LSL.auth.getUser();
    if (!user || !user.username) return;
    document.body.classList.add('nd-immersive');
    beginSession();
  }

  function beginSession() {
    var my = ++session;
    clearLoadTimers();
    disposeGame();
    hideAllInternal();
    document.body.classList.add('nd-immersive');
    showLoading(my);
    verifyAndBoot(my);
  }

  function onHide() {
    session += 1;
    clearLoadTimers();
    disposeGame();
    resetViews();
    document.body.classList.remove('nd-immersive');
    if (presenceSet) {
      presenceSet = false;
      if (LSL.presence) LSL.presence.setGame('');
    }
    if (document.fullscreenElement && document.exitFullscreen) {
      try { document.exitFullscreen().catch(function () {}); } catch (e) { /* 忽略 */ }
    }
  }

  // ---------------- 加载界面 ----------------
  function showLoading(my) {
    ui.access.classList.add('nd-hidden');
    ui.host.classList.add('nd-hidden');
    ui.loading.classList.remove('nd-hidden', 'nd-leaving', 'nd-error');
    ui.loadingProgress.classList.remove('nd-hidden');
    ui.loadingError.classList.add('nd-hidden');
    if (!ui.loadingImg.getAttribute('src')) {
      ui.loadingImg.src = LOADING_IMAGE;
    }
    var now = (window.performance && performance.now) ? performance.now() : Date.now();
    loadState = {
      my: my,
      start: now,
      actual: 0.02,
      label: '正在驶入蒙扎赛道…',
      ready: false,
      timer: 0,
      finishTimer: 0,
      revealTimer: 0,
    };
    updateLoadingUI();
    loadState.timer = setInterval(updateLoadingUI, 60);
  }

  function nowMs() {
    return (window.performance && performance.now) ? performance.now() : Date.now();
  }

  function setActual(progress, text) {
    if (!loadState) return;
    var p = Math.max(0, Math.min(1, Number(progress) || 0));
    if (p > loadState.actual) loadState.actual = p;
    if (text) loadState.label = text;
  }

  function updateLoadingUI() {
    if (!loadState) return;
    var elapsed = nowMs() - loadState.start;
    if (loadState.ready) {
      ui.loadingPhase.textContent = '即将到达起点…';
    } else {
      ui.loadingPhase.textContent = loadState.label;
    }
    var timeProgress = Math.min(0.9, (elapsed / MIN_LOADING_MS) * 0.9);
    // 进度条跟随最短加载时长平滑推进；实际工作更慢时以实际进度为准
    var shown = Math.min(0.99, Math.max(timeProgress, Math.min(loadState.actual, timeProgress + 0.08)));
    if (loadState.ready && elapsed >= MIN_LOADING_MS) shown = 1;
    ui.loadingBar.style.width = (shown * 100).toFixed(1) + '%';
    ui.loadingPct.textContent = Math.round(shown * 100) + '%';
  }

  function finishLoading(my) {
    if (!loadState || loadState.my !== my) return;
    loadState.ready = true;
    loadState.actual = 1;
    loadState.label = '准备就绪';
    updateLoadingUI();
    var elapsed = nowMs() - loadState.start;
    var wait = Math.max(0, MIN_LOADING_MS - elapsed);
    loadState.finishTimer = setTimeout(function () {
      if (my !== session || !loadState || loadState.my !== my) return;
      if (loadState.timer) { clearInterval(loadState.timer); loadState.timer = 0; }
      ui.loadingBar.style.width = '100%';
      ui.loadingPct.textContent = '100%';
      ui.loadingPhase.textContent = '准备就绪';
      // 淡出加载遮罩后再恢复 3D 渲染循环，避免低端设备上渲染与遮罩过渡互相抢占
      ui.loading.classList.add('nd-leaving');
      loadState.revealTimer = setTimeout(function () {
        if (my !== session) return;
        ui.loading.classList.add('nd-hidden');
        ui.loading.classList.remove('nd-leaving');
        ui.host.classList.remove('nd-hidden');
        if (game && typeof game.resume === 'function') game.resume();
        clearLoadTimers();
      }, 460);
    }, wait);
  }

  function showLoadError(my, message) {
    if (my !== session) return;
    if (loadState && loadState.timer) { clearInterval(loadState.timer); loadState.timer = 0; }
    if (loadState) {
      if (loadState.finishTimer) { clearTimeout(loadState.finishTimer); loadState.finishTimer = 0; }
      if (loadState.revealTimer) { clearTimeout(loadState.revealTimer); loadState.revealTimer = 0; }
    }
    ui.loading.classList.remove('nd-hidden', 'nd-leaving');
    ui.loading.classList.add('nd-error');
    ui.loadingProgress.classList.add('nd-hidden');
    ui.loadingErrorMsg.textContent = message || '加载失败，请稍后重试。';
    ui.loadingError.classList.remove('nd-hidden');
    ui.host.classList.add('nd-hidden');
    disposeGame();
  }

  function showComingSoon(message) {
    clearLoadTimers();
    disposeGame();
    hideAllInternal();
    document.body.classList.add('nd-immersive');
    ui.accessMsg.textContent = message || COMING_SOON;
    ui.access.classList.remove('nd-hidden');
  }

  // ---------------- 准入与启动 ----------------
  async function verifyAndBoot(my) {
    var token = LSL.auth.getToken();
    var me = LSL.auth.getUser();
    var access;
    try {
      access = await LSL.api.get('/api/liushui_night/access', { token: token });
    } catch (err) {
      if (my !== session) return;
      if (LSL.version && LSL.version.isBlocked()) return;
      if (err && err.status === 401) {
        var user = LSL.auth.getUser();
        LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
        return;
      }
      showLoadError(my, '无法连接服务器，请检查网络后重试。');
      return;
    }
    if (my !== session) return;
    if (!access || !access.allowed) {
      showComingSoon((access && access.message) || COMING_SOON);
      return;
    }
    if (LSL.presence) {
      LSL.presence.setGame('liushui_night');
      presenceSet = true;
    }
    setActual(0.1, '正在加载夜之城资源…');

    var mod;
    try {
      mod = await import(new URL(MODULE_URL, document.baseURI).href);
    } catch (err) {
      if (my !== session) return;
      console.error('[流水夜行] 3D 模块加载失败', err);
      showLoadError(my, '3D 模块加载失败，请使用较新版本的 Chrome / Edge / Safari 并检查网络后重试。');
      return;
    }
    if (my !== session) return;
    if (!mod || typeof mod.bootNightDrive !== 'function') {
      showLoadError(my, '3D 模块版本不匹配，请刷新页面后重试。');
      return;
    }
    setActual(0.24, '正在搭建夜之城…');

    try {
      var instance = await mod.bootNightDrive({
        host: ui.host,
        onExit: function () { if (my === session) LSL.router.go('lobby'); },
        onProgress: function (p, text) {
          if (my !== session || !loadState) return;
          setActual(0.24 + Math.max(0, Math.min(1, Number(p) || 0)) * 0.74, text);
        },
        getBestLap: readBestLap,
        saveBestLap: writeBestLap,
        getLeaderboard: fetchNightLeaderboard,
        submitLap: submitNightLap,
        username: (me && me.username) || '',
      });
      if (my !== session) {
        if (instance && typeof instance.dispose === 'function') instance.dispose();
        return;
      }
      game = instance;
      finishLoading(my);
    } catch (err) {
      if (my !== session) return;
      console.error('[流水夜行] 3D 场景初始化失败', err);
      var text = String((err && err.message) || err || '');
      var msg = /webgl/i.test(text)
        ? '当前浏览器不支持 WebGL 2，请更换浏览器或开启硬件加速后重试。'
        : '3D 场景初始化失败，请重试或更换浏览器。';
      showLoadError(my, msg);
    }
  }

  LSL.games.register({
    id: 'liushui_night',
    screen: 'liushui-night',
    enter: function () {
      mount();
      return LSL.router.go('liushui-night');
    },
  });
})();
