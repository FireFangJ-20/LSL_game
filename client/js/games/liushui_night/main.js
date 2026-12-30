/* 流水夜行 · 第一视角 3D 驾驶（生产模块）
 * 由 client/js/games/liushui_night.js 在通过准入校验后动态加载，
 * 通过 bootNightDrive(options) 在指定容器内创建独立游戏实例，并返回 dispose()。
 */
import * as THREE from 'three';
import { Track } from './track.js';
import { buildCity } from './city.js';
import { Vehicle } from './vehicle.js';
import { EngineAudio } from './audio.js';

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const formatTime = (sec) => {
  if (sec === null || sec === undefined) return '--:--.--';
  const value = Number(sec);
  if (!Number.isFinite(value) || value < 0) return '--:--.--';
  // 先按百分之一秒取整再拆分分/秒，避免 59.999 被格式化成 0:60.00
  const totalCs = Math.round(value * 100);
  const m = Math.floor(totalCs / 6000);
  const s = Math.floor((totalCs % 6000) / 100);
  const cs = totalCs % 100;
  return `${m}:${s < 10 ? '0' : ''}${s}.${String(cs).padStart(2, '0')}`;
};
const nextTick = () => new Promise((resolve) => setTimeout(resolve, 0));
const waitForImage = (img) => {
  if (!img || img.complete) return Promise.resolve();
  return new Promise((resolve) => {
    let settled = false;
    let timer = 0;
    const finish = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      img.removeEventListener('load', finish);
      img.removeEventListener('error', finish);
      resolve();
    };
    img.addEventListener('load', finish);
    img.addEventListener('error', finish);
    timer = setTimeout(finish, 4000);
  });
};

const GAME_TEMPLATE = `
<div class="nd-game">
  <canvas id="ndCanvas" class="nd-canvas" aria-label="第一视角驾驶画面"></canvas>
  <img id="ndCockpit" class="nd-cockpit" src="img/liushui_night/cockpit.png" alt="" draggable="false" aria-hidden="true">

  <div id="ndHud" class="nd-hud nd-hidden">
    <div class="nd-hud-left">
      <div class="nd-hud-card"><span class="nd-hud-label">圈数</span><b id="ndHudLap">1</b></div>
      <div class="nd-hud-card"><span class="nd-hud-label">本圈</span><b id="ndHudLapTime">0:00.00</b></div>
      <div class="nd-hud-card nd-hud-best"><span class="nd-hud-label">最快</span><b id="ndHudBest">--:--.--</b></div>
      <div class="nd-hud-card nd-hud-crash"><span class="nd-hud-label">碰撞 / 罚时</span><b id="ndHudCrash">0 / 3</b></div>
    </div>
    <div class="nd-hud-right">
      <div class="nd-speed"><b id="ndHudSpeed">0</b><span>km/h</span></div>
      <div class="nd-gear" id="ndHudGear">N</div>
    </div>
    <canvas id="ndMinimap" width="176" height="176" aria-hidden="true"></canvas>
    <div id="ndToast" class="nd-toast"></div>
  </div>

  <div class="nd-tools nd-hidden">
    <button id="ndBtnPause" class="nd-tool nd-hidden" title="暂停 (P)" aria-label="暂停">❚❚</button>
    <button id="ndBtnMute" class="nd-tool" title="声音开关 (M)" aria-label="声音开关">🔊</button>
    <button id="ndBtnFull" class="nd-tool" title="全屏 (F)" aria-label="全屏">⛶</button>
    <button id="ndBtnDebug" class="nd-tool" title="性能面板 (I)" aria-label="性能面板">📊</button>
    <button id="ndBtnRestart" class="nd-tool nd-hidden" title="重新开始 (R)" aria-label="重新开始">↻</button>
  </div>

  <pre id="ndDebug" class="nd-debug nd-hidden"></pre>

  <div id="ndTouch" class="nd-touch nd-hidden">
    <div class="nd-touch-left">
      <button type="button" data-key="left" aria-label="左转">◀</button>
      <button type="button" data-key="right" aria-label="右转">▶</button>
    </div>
    <div class="nd-touch-right">
      <button type="button" data-key="brake" class="nd-touch-small" aria-label="刹车">刹</button>
      <button type="button" data-key="gas" class="nd-touch-gas" aria-label="油门">油</button>
    </div>
  </div>

  <section id="ndStart" class="nd-overlay nd-start">
    <div class="nd-start-panel">
      <div class="nd-eyebrow"><span class="nd-dot"></span> LSL 第六席 · 蒙扎夜色驾驶</div>
      <h1>流水<span>夜行</span></h1>
      <p class="nd-subtitle">NIGHT FLOW · FIRST-PERSON NIGHT DRIVE</p>
      <p class="nd-desc">蒙扎赛道，全长 5.793 km。直道重刹、弯心给油，在夜色霓虹里刷新你的最快圈速。</p>
      <p class="nd-rule">每圈前 3 次碰撞不罚时，第 4 次起每多一次罚时 +10 秒；碰撞会瞬间大幅掉速。</p>
      <div class="nd-chips">
        <span>🏁 蒙扎赛道</span><span>📏 5.793 km</span><span>⏱️ 最快圈</span><span>🏆 圈速榜</span>
      </div>
      <div class="nd-controls nd-kb-hints">
        <div><kbd>W</kbd><kbd>↑</kbd><span>油门</span></div>
        <div><kbd>S</kbd><kbd>↓</kbd><span>刹车 / 倒车</span></div>
        <div><kbd>A</kbd><kbd>D</kbd><span>转向</span></div>
      </div>
      <div class="nd-controls nd-touch-hints">
        <div><kbd>◀</kbd><kbd>▶</kbd><span>左下转向</span></div>
        <div><kbd>油</kbd><span>右下油门</span></div>
        <div><kbd>刹</kbd><span>右下刹车</span></div>
      </div>
      <div class="nd-quality-row">
        <span>画质</span>
        <button type="button" class="nd-q-btn active" data-quality="high">高</button>
        <button type="button" class="nd-q-btn" data-quality="low">低</button>
      </div>
      <div class="nd-start-actions">
        <button id="ndBtnStart" class="nd-btn-start">点火出发 <span>→</span></button>
        <button id="ndBtnLobby" class="nd-btn-ghost">返回大厅</button>
      </div>
      <div class="nd-start-note">首次点击后开启引擎声与霓虹灯效 · 所有玩家均可游玩</div>
    </div>
    <aside id="ndBoard" class="nd-board" aria-label="蒙扎圈速排行榜">
      <div class="nd-board-head">
        <div>
          <span class="nd-board-kicker">MONZA TIME ATTACK</span>
          <h2>圈速排行榜</h2>
        </div>
        <button type="button" id="ndBoardRefresh" class="nd-board-refresh" title="刷新排行榜" aria-label="刷新排行榜">↻</button>
      </div>
      <div class="nd-board-cols"><span>名次</span><span>车手</span><span>最快圈</span></div>
      <div id="ndBoardList" class="nd-board-list">
        <div class="nd-board-empty">正在加载圈速…</div>
      </div>
      <div class="nd-board-foot"><span>按最佳有效圈速排序</span><b id="ndBoardCount">共 0 人</b></div>
    </aside>
  </section>

  <section id="ndPause" class="nd-overlay nd-pause nd-hidden">
    <div class="nd-pause-panel">
      <h2 id="ndPauseTitle">已暂停</h2>
      <p id="ndPauseText">引擎怠速中 · 按 <kbd>P</kbd> 或点击继续</p>
      <div class="nd-pause-actions">
        <button id="ndBtnResume" class="nd-btn-start">继续驾驶</button>
        <button id="ndBtnReset" class="nd-btn-ghost">回到起点</button>
        <button id="ndBtnExit" class="nd-btn-ghost">返回游戏大厅</button>
      </div>
    </div>
  </section>

  <div id="ndRotateHint" class="nd-rotate-hint nd-hidden">↻ 横屏游玩视野更完整</div>
</div>`;

/**
 * @param {{
 *   host: HTMLElement,
 *   onExit: () => void,
 *   onProgress?: (progress: number, text: string) => void,
 *   getBestLap?: () => number|null,
 *   saveBestLap?: (seconds: number) => void,
 *   getLeaderboard?: () => Promise<object>,
 *   submitLap?: (seconds: number) => Promise<object>,
 *   username?: string
 * }} options
 */
export async function bootNightDrive(options) {
  const host = options.host;
  const onExit = options.onExit || function () {};
  const onProgress = options.onProgress || function () {};
  const getBestLap = options.getBestLap || function () { return null; };
  const saveBestLap = options.saveBestLap || function () {};
  const getLeaderboard = typeof options.getLeaderboard === 'function' ? options.getLeaderboard : null;
  const submitLap = typeof options.submitLap === 'function' ? options.submitLap : null;
  const currentUser = options.username || '';
  const report = (p, text) => {
    try { onProgress(p, text); } catch (_) { /* 进度回调不应影响启动 */ }
  };
  const escHtml = (value) => String(value === null || value === undefined ? '' : value)
    .replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));

  host.innerHTML = GAME_TEMPLATE;
  const $ = (sel) => host.querySelector(sel);
  const dom = {
    game: $('.nd-game'),
    canvas: $('#ndCanvas'),
    cockpitImg: $('#ndCockpit'),
    hud: $('#ndHud'),
    lap: $('#ndHudLap'),
    lapTime: $('#ndHudLapTime'),
    best: $('#ndHudBest'),
    crash: $('#ndHudCrash'),
    speed: $('#ndHudSpeed'),
    gear: $('#ndHudGear'),
    minimap: $('#ndMinimap'),
    toast: $('#ndToast'),
    tools: $('.nd-tools'),
    btnPause: $('#ndBtnPause'),
    btnMute: $('#ndBtnMute'),
    btnFull: $('#ndBtnFull'),
    btnDebug: $('#ndBtnDebug'),
    btnRestart: $('#ndBtnRestart'),
    debug: $('#ndDebug'),
    touch: $('#ndTouch'),
    start: $('#ndStart'),
    boardList: $('#ndBoardList'),
    boardCount: $('#ndBoardCount'),
    btnBoardRefresh: $('#ndBoardRefresh'),
    pause: $('#ndPause'),
    pauseTitle: $('#ndPauseTitle'),
    pauseText: $('#ndPauseText'),
    btnStart: $('#ndBtnStart'),
    btnLobby: $('#ndBtnLobby'),
    btnResume: $('#ndBtnResume'),
    btnReset: $('#ndBtnReset'),
    btnExit: $('#ndBtnExit'),
    rotateHint: $('#ndRotateHint'),
    qBtns: Array.from(host.querySelectorAll('.nd-q-btn')),
  };

  const isCoarse = window.matchMedia('(pointer: coarse)').matches ||
    ('ontouchstart' in window && navigator.maxTouchPoints > 0);
  const ZERO_INPUT = { throttle: 0, steer: 0 };
  const state = {
    mode: 'menu',
    quality: isCoarse ? 'low' : 'high',
    resolutionScale: 1,
    pixelRatio: 1,
    elapsed: 0,
    fps: 60,
    shake: 0,
    muted: false,
    showDebug: false,
  };
  dom.qBtns.forEach((b) => b.classList.toggle('active', b.dataset.quality === state.quality));
  const keys = new Set();
  const touchState = { left: false, right: false, gas: false, brake: false };
  const events = [];
  const controller = new AbortController();
  const signal = controller.signal;
  let disposed = false;
  let rafId = 0;
  let loopActive = false;
  let resolveFirstFrames = null;
  let firstFramesPromise = new Promise((resolve) => { resolveFirstFrames = resolve; });
  let toastTimer = 0;
  let minimapPts = null;
  let minimapMap = null;
  let boardSeq = 0;
  let personalBest = getBestLap();
  if (typeof personalBest !== 'number' || !(personalBest > 0)) personalBest = null;

  let renderer, scene, camera, track, rig;
  let vehicle, audio, city;

  // ---------------- 渲染初始化 ----------------
  report(0.04, '正在准备渲染器…');
  await nextTick();
  renderer = new THREE.WebGLRenderer({
    canvas: dom.canvas, antialias: !isCoarse, alpha: false, stencil: false, powerPreference: 'high-performance',
  });
  renderer.setClearColor(0x03050e, 1);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.08;
  renderer.info.autoReset = false;

  scene = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(62, window.innerWidth / window.innerHeight, 0.03, 1800);
  camera.rotation.order = 'YXZ';
  camera.position.set(-0.34, 1.3, 0.2);
  camera.layers.enable(1);

  rig = new THREE.Group();
  rig.rotation.order = 'YXZ';
  rig.add(camera);
  scene.add(rig);

  report(0.14, '正在铺设蒙扎赛道（5.793 km）…');
  await nextTick();
  track = new Track();
  city = buildCity(scene, track);

  report(0.56, '正在点亮霓虹与夜色…');
  await nextTick();
  vehicle = new Vehicle(track);
  if (personalBest !== null) vehicle.bestLap = personalBest;
  audio = new EngineAudio();

  report(0.72, '正在装配驾驶舱…');
  await waitForImage(dom.cockpitImg);

  report(0.84, '正在校准仪表与视野…');
  await nextTick();
  buildMinimap();

  function viewportSize() {
    const w = window.innerWidth || document.documentElement.clientWidth || 1280;
    const h = window.innerHeight || document.documentElement.clientHeight || 720;
    return { w: Math.max(1, w), h: Math.max(1, h) };
  }

  function applyRenderSize() {
    const size = viewportSize();
    const cap = state.quality === 'high' ? 1.25 : 1.0;
    const base = state.quality === 'high' ? 1.0 : 0.75;
    const dpr = Math.min(window.devicePixelRatio || 1, cap);
    const pr = Math.max(0.5, dpr * base * state.resolutionScale);
    state.pixelRatio = pr;
    renderer.setPixelRatio(pr);
    renderer.setSize(size.w, size.h, false);
    camera.aspect = size.w / size.h;
    camera.updateProjectionMatrix();
    updateRotateHint();
  }

  function updateRotateHint() {
    if (!dom.rotateHint) return;
    const portrait = window.innerHeight > window.innerWidth * 1.15;
    const show = state.mode === 'playing' && portrait && window.innerWidth <= 760;
    dom.rotateHint.classList.toggle('nd-hidden', !show);
  }

  function setQuality(q) {
    state.quality = q === 'low' ? 'low' : 'high';
    state.resolutionScale = 1;
    dom.qBtns.forEach((b) => b.classList.toggle('active', b.dataset.quality === state.quality));
    applyRenderSize();
  }

  // ---------------- 小地图 ----------------
  function buildMinimap() {
    const c = dom.minimap;
    if (!c) return;
    const size = c.width;
    let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity;
    for (const p of track.centers) {
      minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x);
      minZ = Math.min(minZ, p.z); maxZ = Math.max(maxZ, p.z);
    }
    const pad = 18;
    const scale = Math.min((size - pad * 2) / (maxX - minX), (size - pad * 2) / (maxZ - minZ));
    const ox = (size - (maxX - minX) * scale) / 2 - minX * scale;
    const oz = (size - (maxZ - minZ) * scale) / 2 - minZ * scale;
    minimapMap = { scale, ox, oz };
    minimapPts = [];
    const step = Math.max(1, Math.floor(track.count / 180));
    for (let i = 0; i < track.count; i += step) {
      const p = track.centers[i];
      minimapPts.push([p.x * scale + ox, p.z * scale + oz]);
    }
  }

  function drawMinimap() {
    const c = dom.minimap;
    if (!c || !minimapPts) return;
    const ctx = c.getContext('2d');
    const W = c.width, H = c.height;
    ctx.clearRect(0, 0, W, H);
    ctx.save();
    ctx.beginPath();
    ctx.roundRect(1, 1, W - 2, H - 2, 20);
    ctx.fillStyle = 'rgba(6,10,26,.62)';
    ctx.fill();
    ctx.strokeStyle = 'rgba(140,185,255,.28)';
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.clip();

    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.beginPath();
    minimapPts.forEach(([x, y], i) => { if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); });
    ctx.closePath();
    ctx.strokeStyle = 'rgba(45,95,170,.5)';
    ctx.lineWidth = 8;
    ctx.stroke();
    ctx.strokeStyle = '#59dcff';
    ctx.lineWidth = 2.2;
    ctx.shadowColor = '#59dcff';
    ctx.shadowBlur = 7;
    ctx.stroke();
    ctx.shadowBlur = 0;

    const p0 = minimapPts[0];
    ctx.fillStyle = '#ffd27a';
    ctx.beginPath(); ctx.arc(p0[0], p0[1], 3.2, 0, Math.PI * 2); ctx.fill();

    const px = vehicle.x * minimapMap.scale + minimapMap.ox;
    const pz = vehicle.z * minimapMap.scale + minimapMap.oz;
    ctx.save();
    ctx.translate(px, pz);
    ctx.rotate(-vehicle.yaw);
    ctx.fillStyle = '#ffffff';
    ctx.shadowColor = '#ff5f9e';
    ctx.shadowBlur = 10;
    ctx.beginPath();
    ctx.moveTo(0, -8); ctx.lineTo(5.5, 6); ctx.lineTo(0, 3.2); ctx.lineTo(-5.5, 6);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
    ctx.restore();
  }

  // ---------------- 圈速排行榜 ----------------
  function applyPersonalBest(seconds) {
    const value = Number(seconds);
    if (!Number.isFinite(value) || value <= 0) return;
    if (personalBest === null || value < personalBest - 1e-6) {
      personalBest = value;
      try { saveBestLap(personalBest); } catch (_) { /* 忽略本地存储异常 */ }
    }
    if (vehicle && (vehicle.bestLap === null || personalBest < vehicle.bestLap - 1e-6)) {
      vehicle.bestLap = personalBest;
    }
  }

  function renderLeaderboard(board, total) {
    if (!dom.boardList) return;
    const rows = Array.isArray(board) ? board : [];
    if (currentUser) {
      const mine = rows.find((item) => item && item.username === currentUser);
      if (mine) applyPersonalBest(mine.lapTime);
    }
    if (dom.boardCount) {
      const count = Number.isFinite(Number(total)) ? Number(total) : rows.length;
      dom.boardCount.textContent = '共 ' + count + ' 人';
    }
    if (!rows.length) {
      dom.boardList.innerHTML = '<div class="nd-board-empty">还没有圈速记录<br><small>完成一圈后即可登上排行榜</small></div>';
      return;
    }
    let html = '';
    rows.forEach((item) => {
      const rank = Number(item.rank) || 0;
      const isMe = item.username === currentUser;
      const rankText = rank === 1 ? '🥇' : rank === 2 ? '🥈' : rank === 3 ? '🥉' : '#' + rank;
      const title = item.title && typeof item.title === 'object' ? item.title : null;
      const titleHtml = title && title.emoji
        ? '<span class="nd-board-title" title="' + escHtml(title.name || '') + '">' + escHtml(title.emoji) + '</span>'
        : '';
      const lap = Number(item.lapTime);
      html += '<div class="nd-board-row' + (isMe ? ' me' : '') + (rank > 0 && rank <= 3 ? ' top' + rank : '') + '">' +
        '<span class="nd-board-rank">' + rankText + '</span>' +
        '<span class="nd-board-name"><b>' + escHtml(item.username || '匿名车手') + '</b>' +
        (isMe ? '<em>我</em>' : '') + titleHtml + '</span>' +
        '<span class="nd-board-lap">' + (Number.isFinite(lap) ? formatTime(lap) : '--:--.--') + '</span>' +
        '</div>';
    });
    dom.boardList.innerHTML = html;
  }

  async function refreshLeaderboard() {
    if (!dom.boardList) return;
    const seq = ++boardSeq;
    dom.boardList.innerHTML = '<div class="nd-board-empty">正在刷新圈速…</div>';
    if (!getLeaderboard) {
      dom.boardList.innerHTML = '<div class="nd-board-empty err">排行榜暂不可用</div>';
      return;
    }
    try {
      const data = await getLeaderboard();
      if (disposed || seq !== boardSeq) return;
      renderLeaderboard(data && data.leaderboard, data && data.total);
    } catch (err) {
      if (disposed || seq !== boardSeq) return;
      dom.boardList.innerHTML = '<div class="nd-board-empty err">' +
        escHtml((err && err.message) || '排行榜加载失败，请点击右上角刷新') + '</div>';
    }
  }

  async function submitLapTime(lapTime) {
    if (!submitLap) return;
    const seq = ++boardSeq;
    try {
      const data = await submitLap(lapTime);
      if (disposed || seq !== boardSeq) return;
      if (data && data.bestLap !== undefined) applyPersonalBest(data.bestLap);
      if (data && Array.isArray(data.leaderboard)) {
        renderLeaderboard(data.leaderboard, data.total);
      } else {
        refreshLeaderboard();
      }
    } catch (err) {
      if (disposed) return;
      console.warn('[流水夜行] 圈速上传失败', err);
    }
  }

  // ---------------- 提示 / 事件 ----------------
  function showToast(text, ms = 1500) {
    if (!dom.toast) return;
    dom.toast.textContent = text;
    dom.toast.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => dom.toast.classList.remove('show'), ms);
  }

  function handleEvents(list) {
    for (const ev of list) {
      if (ev.type === 'collision') {
        state.shake = Math.max(state.shake, 0.45 + ev.strength * 0.55);
        if (ev.penalty > 0) {
          showToast('撞上护栏！碰撞 ' + ev.count + ' 次 · 罚时 +' + ev.penalty + ' 秒', 2200);
        } else {
          showToast('撞上护栏！速度骤降 · 碰撞 ' + ev.count + '/3', 1600);
        }
      } else if (ev.type === 'lap') {
        const isBest = ev.best === ev.lapTime || Math.abs(ev.best - ev.lapTime) < 1e-6;
        if (ev.best !== null) applyPersonalBest(ev.best);
        showToast((isBest ? '新最快圈 ' : '完成一圈 ') + formatTime(ev.lapTime), 2200);
        // 上报当前最佳圈速（若本地已有更快有效圈速，也一并同步到排行榜）
        submitLapTime(vehicle.bestLap !== null ? vehicle.bestLap : ev.lapTime);
      }
    }
  }

  // ---------------- 相机与渲染 ----------------
  function updateRig(dt) {
    rig.position.x = vehicle.x;
    rig.position.z = vehicle.z;
    const playing = state.mode === 'playing';
    const speedN = clamp(Math.abs(vehicle.speed) / 86, 0, 1);
    const bounce = playing ? Math.sin(vehicle.totalDist * 0.42) * 0.007 * speedN + Math.sin(state.elapsed * 13) * 0.001 * speedN : 0;
    rig.position.y = bounce;
    rig.rotation.y = vehicle.yaw;
    rig.rotation.z = playing ? vehicle.steer * 0.034 * speedN : 0;
    rig.rotation.x = playing ? clamp(vehicle.accelG * 0.006, -0.02, 0.02) : 0;

    const shake = state.shake;
    camera.position.set(
      -0.34 + Math.sin(state.elapsed * 71) * 0.006 * shake,
      1.3 + bounce * 0.7 + Math.sin(state.elapsed * 53) * 0.004 * shake + Math.sin(state.elapsed * 47) * 0.0005 * speedN,
      0.2,
    );
    // 照片座舱的挡风玻璃位于画面上半部，镜头略向下俯视让前方路面落在玻璃视野内
    const BASE_PITCH = -0.2;
    const menuYaw = state.mode === 'menu' ? Math.sin(state.elapsed * 0.32) * 0.03 : 0;
    const menuPitch = state.mode === 'menu' ? Math.sin(state.elapsed * 0.27) * 0.006 : 0;
    camera.rotation.set(
      BASE_PITCH + menuPitch + Math.sin(state.elapsed * 67) * 0.0006 * speedN + Math.sin(state.elapsed * 61) * 0.012 * shake,
      menuYaw,
      Math.sin(state.elapsed * 49) * 0.01 * shake,
      'YXZ',
    );
    const targetFov = state.mode === 'menu' ? 60 : 62 + speedN * 6;
    if (Math.abs(camera.fov - targetFov) > 0.01) {
      camera.fov += (targetFov - camera.fov) * (1 - Math.exp(-2.6 * dt));
      camera.updateProjectionMatrix();
    }
  }

  function updateHud() {
    if (!dom.hud || dom.hud.classList.contains('nd-hidden')) return;
    dom.speed.textContent = String(Math.round(vehicle.kmh));
    dom.gear.textContent = vehicle.gear;
    dom.lap.textContent = String(vehicle.lap);
    dom.lapTime.textContent = formatTime(vehicle.lapTime + vehicle.penaltyTime);
    dom.best.textContent = formatTime(vehicle.bestLap);
    if (dom.crash) {
      const c = vehicle.collisionCount;
      dom.crash.textContent = vehicle.penaltyTime > 0 ? (c + ' / 3 · +' + vehicle.penaltyTime + 's') : (c + ' / 3');
      dom.crash.classList.toggle('over', c > 3);
    }
  }

  // ---------------- 输入 ----------------
  const drivingCodes = new Set([
    'KeyW', 'ArrowUp', 'KeyS', 'ArrowDown', 'KeyA', 'ArrowLeft', 'KeyD', 'ArrowRight',
  ]);

  function readInput() {
    const k = (code) => keys.has(code);
    const throttle = ((k('KeyW') || k('ArrowUp') || touchState.gas) ? 1 : 0) -
      ((k('KeyS') || k('ArrowDown') || touchState.brake) ? 1 : 0);
    const steer = ((k('KeyD') || k('ArrowRight') || touchState.right) ? 1 : 0) -
      ((k('KeyA') || k('ArrowLeft') || touchState.left) ? 1 : 0);
    return {
      throttle: clamp(throttle, -1, 1),
      steer: clamp(steer, -1, 1),
    };
  }

  function clearInputs() {
    keys.clear();
    for (const k of Object.keys(touchState)) touchState[k] = false;
    dom.touch.querySelectorAll('button').forEach((b) => b.classList.remove('pressed'));
  }

  function bindInput() {
    window.addEventListener('keydown', (e) => {
      if (disposed) return;
      if (e.target && /^(INPUT|TEXTAREA)$/.test(e.target.tagName)) return;
      const code = e.code;
      if (drivingCodes.has(code) && state.mode === 'playing') e.preventDefault();
      if (state.mode === 'playing' && drivingCodes.has(code)) keys.add(code);
      if (e.repeat) return;
      if (code === 'KeyP' || code === 'Escape') {
        if (state.mode === 'playing') pauseGame();
        else if (state.mode === 'paused') resumeGame();
      } else if (code === 'KeyR') {
        if (state.mode === 'playing' || state.mode === 'paused') restartRun(true);
      } else if (code === 'KeyM') {
        toggleMute();
      } else if (code === 'KeyF') {
        toggleFullscreen();
      } else if (code === 'KeyI' || code === 'Backquote') {
        toggleDebug();
      }
    }, { signal });
    window.addEventListener('keyup', (e) => keys.delete(e.code), { signal });
    window.addEventListener('blur', () => { if (state.mode === 'playing') clearInputs(); }, { signal });
    document.addEventListener('visibilitychange', () => {
      if (document.hidden && state.mode === 'playing') pauseGame();
    }, { signal });

    const canvas = dom.canvas;
    canvas.addEventListener('contextmenu', (e) => e.preventDefault(), { signal });
    canvas.addEventListener('webglcontextlost', (e) => {
      e.preventDefault();
      if (!disposed) pauseGame('画面渲染已中断，请返回游戏大厅后重新进入');
    }, false);

    dom.touch.querySelectorAll('button').forEach((btn) => {
      const key = btn.dataset.key;
      const down = (e) => {
        e.preventDefault();
        touchState[key] = true;
        btn.classList.add('pressed');
        try { btn.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
      };
      const up = () => { touchState[key] = false; btn.classList.remove('pressed'); };
      btn.addEventListener('pointerdown', down);
      btn.addEventListener('pointerup', up);
      btn.addEventListener('pointercancel', up);
      btn.addEventListener('lostpointercapture', up);
    });
  }

  // ---------------- 工具与流程 ----------------
  function toggleDebug() {
    state.showDebug = !state.showDebug;
    dom.debug.classList.toggle('nd-hidden', !state.showDebug);
  }

  function toggleMute() {
    state.muted = !state.muted;
    if (audio) audio.setMuted(state.muted);
    dom.btnMute.textContent = state.muted ? '🔇' : '🔊';
    dom.btnMute.classList.toggle('off', state.muted);
    showToast(state.muted ? '已静音' : '声音已开启', 900);
  }

  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      const req = document.documentElement.requestFullscreen;
      if (req) req.call(document.documentElement).catch(() => {});
    } else if (document.exitFullscreen) {
      document.exitFullscreen().catch(() => {});
    }
  }

  async function startDriving() {
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    if (state.mode === 'menu') {
      vehicle.reset();
      vehicle.bestLap = personalBest;
    }
    state.mode = 'playing';
    dom.start.classList.add('nd-hidden');
    dom.pause.classList.add('nd-hidden');
    dom.hud.classList.remove('nd-hidden');
    dom.tools.classList.remove('nd-hidden');
    dom.btnPause.classList.remove('nd-hidden');
    dom.btnRestart.classList.remove('nd-hidden');
    dom.debug.classList.toggle('nd-hidden', !state.showDebug);
    if (isCoarse) dom.touch.classList.remove('nd-hidden');
    try { await audio.start(); } catch (err) { console.warn('[流水夜行] 无法启动 Web Audio', err); }
    audio.setMuted(state.muted);
    updateRotateHint();
    drawMinimap();
  }

  function pauseGame(message) {
    if (state.mode !== 'playing') return;
    state.mode = 'paused';
    clearInputs();
    dom.pauseTitle.textContent = message ? '画面已中断' : '已暂停';
    dom.pauseText.innerHTML = message || '引擎怠速中 · 按 <kbd>P</kbd> 或点击继续';
    dom.pause.classList.remove('nd-hidden');
    dom.touch.classList.add('nd-hidden');
    updateRotateHint();
  }

  function resumeGame() {
    if (state.mode !== 'paused') return;
    state.mode = 'playing';
    dom.pause.classList.add('nd-hidden');
    dom.pauseTitle.textContent = '已暂停';
    dom.pauseText.innerHTML = '引擎怠速中 · 按 <kbd>P</kbd> 或点击继续';
    if (isCoarse) dom.touch.classList.remove('nd-hidden');
    updateRotateHint();
    if (audio && audio.ctx && audio.ctx.state === 'suspended') audio.ctx.resume().catch(() => {});
  }

  function restartRun(alsoResume) {
    vehicle.reset();
    vehicle.bestLap = personalBest;
    state.shake = 0;
    if (alsoResume && state.mode === 'paused') resumeGame();
    showToast('已回到起点', 1100);
  }

  // 返回子游戏自己的大厅/标题界面（保留当前会话与排行榜），不直接退出到主大厅
  function returnToMenu() {
    if (state.mode === 'menu') return;
    state.mode = 'menu';
    clearInputs();
    state.shake = 0;
    vehicle.reset();
    vehicle.bestLap = personalBest;
    dom.pause.classList.add('nd-hidden');
    dom.hud.classList.add('nd-hidden');
    dom.tools.classList.add('nd-hidden');
    dom.touch.classList.add('nd-hidden');
    dom.debug.classList.add('nd-hidden');
    dom.rotateHint.classList.add('nd-hidden');
    dom.start.classList.remove('nd-hidden');
    if (audio && audio.ctx && audio.ctx.state === 'running') {
      try { audio.ctx.suspend().catch(() => {}); } catch (_) { /* ignore */ }
    }
    refreshLeaderboard();
  }

  function exitToLobby() {
    onExit();
  }

  function bindUI() {
    dom.btnStart.addEventListener('click', () => { startDriving(); });
    dom.btnLobby.addEventListener('click', exitToLobby);
    dom.btnPause.addEventListener('click', () => pauseGame());
    dom.btnResume.addEventListener('click', resumeGame);
    dom.btnReset.addEventListener('click', () => restartRun(true));
    dom.btnExit.addEventListener('click', returnToMenu);
    dom.btnRestart.addEventListener('click', () => restartRun(false));
    dom.btnMute.addEventListener('click', toggleMute);
    dom.btnFull.addEventListener('click', toggleFullscreen);
    dom.btnDebug.addEventListener('click', toggleDebug);
    if (dom.btnBoardRefresh) dom.btnBoardRefresh.addEventListener('click', () => { refreshLeaderboard(); });
    dom.qBtns.forEach((b) => b.addEventListener('click', () => setQuality(b.dataset.quality)));
    window.addEventListener('resize', applyRenderSize, { signal });
    window.addEventListener('orientationchange', () => setTimeout(applyRenderSize, 60), { signal });
    document.addEventListener('fullscreenchange', () => {
      dom.btnFull.textContent = document.fullscreenElement ? '🗗' : '⛶';
    }, { signal });
    if (state.showDebug) dom.debug.classList.remove('nd-hidden');
  }

  // ---------------- 主循环 ----------------
  let lastTime = 0;
  let fpsAcc = 0, fpsFrames = 0;
  let hudAcc = 0, mapAcc = 0, debugAcc = 0, degradeAcc = 0, renderedFrames = 0;

  function updateDebug() {
    const info = renderer.info;
    const lines = [
      `FPS ${state.fps.toFixed(1)}  |  ${renderer.domElement.width}×${renderer.domElement.height} @${state.pixelRatio.toFixed(2)}x  |  ${state.quality}${state.resolutionScale < 1 ? ' / scale ' + state.resolutionScale.toFixed(2) : ''}`,
      `draw ${info.render.calls}  tri ${(info.render.triangles / 1000).toFixed(1)}k  geo ${info.memory.geometries}  tex ${info.memory.textures}`,
      `mode ${state.mode}  |  s ${vehicle.s.toFixed(1)}/${track.length.toFixed(1)}m  lat ${vehicle.lateral.toFixed(2)}m  yaw ${vehicle.yaw.toFixed(3)}`,
      `steer ${vehicle.steer.toFixed(2)}  slip ${vehicle.slip.toFixed(2)}  accel ${vehicle.accelG.toFixed(2)}g  crash ${vehicle.collisionCount}/3  penalty +${vehicle.penaltyTime}s`,
      `track ${track.length.toFixed(0)}m  minR ${track.minRadius.toFixed(1)}m  far ${camera.far.toFixed(0)}m  viewport ${window.innerWidth}×${window.innerHeight}@${(window.devicePixelRatio || 1).toFixed(1)}`,
    ];
    dom.debug.textContent = lines.join('\n');
  }

  function startLoop() {
    if (disposed || rafId) return;
    loopActive = true;
    lastTime = 0;
    rafId = requestAnimationFrame(frame);
  }

  function stopLoop() {
    loopActive = false;
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
  }

  function frame(now) {
    if (disposed || !loopActive) { rafId = 0; return; }
    rafId = requestAnimationFrame(frame);
    if (!lastTime) lastTime = now;
    let dt = (now - lastTime) / 1000;
    lastTime = now;
    if (dt <= 0) return;
    if (dt > 0.1) dt = 0.1;
    state.elapsed += dt;
    renderedFrames += 1;

    const playing = state.mode === 'playing';
    const input = playing ? readInput() : ZERO_INPUT;
    events.length = 0;

    if (playing) vehicle.update(dt, input, events);
    else if (state.mode === 'menu') vehicle.idle(dt);
    if (playing && events.length) handleEvents(events);

    state.shake = Math.max(0, state.shake - dt * 2.4);

    updateRig(dt);
    if (audio) audio.update(vehicle, playing ? input.throttle : 0, playing, state.mode === 'paused');

    hudAcc += dt;
    if (hudAcc >= 0.04) {
      updateHud();
      hudAcc = 0;
    }
    mapAcc += dt;
    if (mapAcc >= 0.1 && playing) {
      mapAcc = 0;
      drawMinimap();
    }

    fpsAcc += dt; fpsFrames += 1;
    if (fpsAcc >= 0.5) {
      state.fps = fpsFrames / fpsAcc;
      fpsAcc = 0; fpsFrames = 0;
    }

    if (playing && renderedFrames > 45) {
      degradeAcc += dt;
      if (degradeAcc >= 1.5) {
        degradeAcc = 0;
        if (state.fps < 42 && state.fps > 0.5 && state.resolutionScale > 0.56) {
          state.resolutionScale = Math.max(0.55, state.resolutionScale - 0.12);
          applyRenderSize();
        }
      }
    }

    renderer.info.reset();
    renderer.render(scene, camera);

    if (state.showDebug) {
      debugAcc += dt;
      if (debugAcc >= 0.2) {
        debugAcc = 0;
        updateDebug();
      }
    }

    if (renderedFrames >= 2 && resolveFirstFrames) {
      const resolve = resolveFirstFrames;
      resolveFirstFrames = null;
      resolve();
    }
  }

  // ---------------- 清理 ----------------
  function dispose() {
    if (disposed) return;
    disposed = true;
    loopActive = false;
    controller.abort();
    if (rafId) cancelAnimationFrame(rafId);
    rafId = 0;
    clearTimeout(toastTimer);
    if (resolveFirstFrames) {
      const resolve = resolveFirstFrames;
      resolveFirstFrames = null;
      resolve();
    }
    const canvas = dom.canvas;
    if (canvas && document.pointerLockElement === canvas) {
      try { document.exitPointerLock(); } catch (_) { /* ignore */ }
    }
    try { if (audio) audio.dispose(); } catch (err) { console.warn('[流水夜行] 音频清理失败', err); }
    try {
      const textures = new Set(), materials = new Set(), geometries = new Set();
      scene.traverse((obj) => {
        if (obj.geometry) geometries.add(obj.geometry);
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        mats.forEach((mat) => { if (mat) materials.add(mat); });
      });
      materials.forEach((mat) => {
        Object.keys(mat).forEach((key) => {
          const val = mat[key];
          if (val && val.isTexture) textures.add(val);
        });
        mat.dispose();
      });
      geometries.forEach((g) => g.dispose());
      textures.forEach((t) => t.dispose());
      if (city && city.envTex) city.envTex.dispose();
      if (renderer) {
        renderer.dispose();
        if (typeof renderer.forceContextLoss === 'function') renderer.forceContextLoss();
      }
    } catch (err) {
      console.warn('[流水夜行] 渲染资源清理失败', err);
    }
    host.innerHTML = '';
  }

  // ---------------- 启动 ----------------
  try {
    bindUI();
    bindInput();
    refreshLeaderboard();
    report(0.94, '正在校准仪表与视野…');
    await nextTick();
    applyRenderSize();
    startLoop();
    await firstFramesPromise;
    stopLoop();
    if (disposed) throw new Error('游戏已取消加载');
    report(1, '准备就绪');
  } catch (err) {
    dispose();
    throw err;
  }

  return {
    dispose,
    resume: startLoop,
    isDisposed: () => disposed,
    start: () => { startDriving(); },
  };
}
