/* 子游戏模块：LOL哥真胆大（原版深夜潜行单机游戏）
 *
 * 模块契约（LSL.games.register）：
 *   id       "lol_ge"
 *   screen   "lol-ge"
 *   enter()  首次调用时挂载 DOM + 注册路由屏幕，之后由 LSL.router 切换进入
 *
 * 本模块完全自包含：DOM 模板、画布渲染、音效合成、游戏规则、积分上报都在此文件内。
 * 它只通过以下核心服务与外部交互：
 *   LSL.auth  获取 token / 用户信息 / 登录失效处理
 *   LSL.api   上报积分 POST /api/score（携带 gameId/success，通关可能掉落囧哥）
 *   LSL.router 注册并切换屏幕，返回大厅调用 LSL.router.go('lobby')
 *   LSL.presence 上报正在玩的游戏（在线状态显示「游戏中 · LOL哥真胆大」）
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var W = 1280, H = 720;
  var FONT = '"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC","Noto Sans SC","WenQuanYi Micro Hei",sans-serif';
  var GAME_DURATION = 60;
  var ALERT_DECAY = 8.7;
  var DECAY_DELAY = 0.84;
  var WATER_COST = { initial: 8, pant: 6.5, tissue: 5.5 };
  var LEAK_COST = { initial: 2.5, rate: 7.8 };
  var BEST_KEY = LSL.config.BEST_KEY;

  function clamp(v, a, b){ return v < a ? a : (v > b ? b : v); }
  function lerp(a, b, t){ return a + (b - a) * t; }
  function smooth(a, b, x){ const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }
  function escHtml(value){
    return String(value == null ? '' : value).replace(/[&<>"']/g, function(ch){
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
    });
  }

  /* ---------------- 模块级状态 ---------------- */
  let rootEl = null;
  let stageEl = null;
  let canvas = null;
  let ctx = null;
  let renderScale = 1;
  let active = false;
  let frameStarted = false;
  let lastTs = performance.now();
  let ui = {};
  let specialDialog = null;
  const $ = (s) => rootEl.querySelector(s);

  const state = {
    screen: 'idle',       // idle | playing | fail | win
    t: 0, alert: 0, score: 0, combo: 0, maxCombo: 0,
    eventsHandled: 0, waterDone: 0, leakDone: 0,
    event: null, nextEventAt: 3.0, lastEventType: null, sameStreak: 0, eventsTotal: 0,
    lastNoiseAt: -10, lastWaterTick: 99,
    failing: false, failed: false, failT: 0, failReason: '', failAtDawn: 0,
    fx: { pantUntil: -1, tissueUntil: -1, waterRippleUntil: -1, tissueShakeUntil: -1, earbudOffUntil: -1 },
    shake: 0, muted: false, heartbeatAt: 0, leakNoteAt: 0, waterBubbleAt: 0,
    best: 0, runId: 0,
    roundId: '', roundScore: 0, roundKind: '', sync: null,
  };
  try { state.best = parseInt(localStorage.getItem(BEST_KEY) || '0', 10) || 0; } catch(e){ state.best = 0; }

  /* ============================================================
     音频引擎：全部声音由 WebAudio 实时合成（无外部文件）
     ============================================================ */
  const Audio = (function(){
    let actx = null, master = null, sfxBus = null, ambientBus = null, noiseBuf = null;
    let muted = false, ambientStarted = false, leakSession = null, zhVoice = null;

    function init(){
      if(actx){
        if(actx.state === 'suspended'){ try { actx.resume(); } catch(e){} }
        return actx;
      }
      const AC = window.AudioContext || window.webkitAudioContext;
      if(!AC) return null;
      try { actx = new AC(); } catch(e){ actx = null; return null; }
      master = actx.createGain(); master.gain.value = muted ? 0 : 0.9; master.connect(actx.destination);
      sfxBus = actx.createGain(); sfxBus.gain.value = 1; sfxBus.connect(master);
      ambientBus = actx.createGain(); ambientBus.gain.value = 1; ambientBus.connect(master);

      const len = Math.floor(actx.sampleRate * 2);
      noiseBuf = actx.createBuffer(1, len, actx.sampleRate);
      const data = noiseBuf.getChannelData(0);
      for(let i = 0; i < len; i++) data[i] = Math.random() * 2 - 1;

      startAmbient();
      loadVoices();
      if('speechSynthesis' in window){
        try { speechSynthesis.addEventListener('voiceschanged', loadVoices); } catch(e){}
      }
      if(actx.state === 'suspended'){ try { actx.resume(); } catch(e){} }
      return actx;
    }

    function loadVoices(){
      try {
        if(!('speechSynthesis' in window)) return;
        const vs = speechSynthesis.getVoices() || [];
        zhVoice = vs.find(v => /zh[-_]?CN/i.test(v.lang)) || vs.find(v => /^zh/i.test(v.lang)) || vs.find(v => /Chinese|中文|普通话|国语/i.test(v.name + ' ' + v.lang)) || null;
      } catch(e){}
    }

    function startAmbient(){
      if(!actx || ambientStarted) return;
      ambientStarted = true;
      try {
        // 夜晚房间底噪（低通白噪 + 极低频嗡鸣）
        const src = actx.createBufferSource(); src.buffer = noiseBuf; src.loop = true;
        const lp = actx.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 260; lp.Q.value = 0.3;
        const g = actx.createGain(); g.gain.value = 0.05;
        src.connect(lp); lp.connect(g); g.connect(ambientBus); src.start();
        const hum = actx.createOscillator(); hum.type = 'sine'; hum.frequency.value = 54;
        const hg = actx.createGain(); hg.gain.value = 0.012; hum.connect(hg); hg.connect(ambientBus); hum.start();
        const lfo = actx.createOscillator(); lfo.frequency.value = 0.06;
        const lg = actx.createGain(); lg.gain.value = 70; lfo.connect(lg); lg.connect(lp.frequency); lfo.start();
        // 偶尔的夏夜虫鸣
        setInterval(() => {
          if(!actx || actx.state !== 'running' || muted) return;
          if(state.screen === 'playing' && (state.failing || state.alert > 70)) return;
          if(Math.random() < 0.55) cricket();
        }, 5200);
      } catch(e){}
    }

    function cricket(){
      if(!actx) return;
      const t0 = actx.currentTime + 0.02;
      for(let i = 0; i < 4; i++){
        try {
          const o = actx.createOscillator(); o.type = 'sine';
          o.frequency.setValueAtTime(3300 + i * 45, t0 + i * 0.075);
          const g = actx.createGain();
          g.gain.setValueAtTime(0.0001, t0 + i * 0.075);
          g.gain.exponentialRampToValueAtTime(0.011, t0 + i * 0.075 + 0.015);
          g.gain.exponentialRampToValueAtTime(0.0001, t0 + i * 0.075 + 0.055);
          o.connect(g); g.connect(ambientBus);
          o.start(t0 + i * 0.075); o.stop(t0 + i * 0.075 + 0.07);
        } catch(e){}
      }
    }

    function tone(o){
      if(!actx) return;
      const opt = Object.assign({ freq: 440, freqEnd: null, type: 'sine', start: 0, dur: 0.2, vol: 0.12, attack: 0.01, bus: sfxBus, freqPoints: null }, o);
      try {
        const t0 = actx.currentTime + opt.start;
        const osc = actx.createOscillator(); osc.type = opt.type;
        osc.frequency.setValueAtTime(Math.max(20, opt.freq), t0);
        if(opt.freqPoints){
          opt.freqPoints.forEach(p => osc.frequency.exponentialRampToValueAtTime(Math.max(20, p[1]), t0 + p[0]));
        } else if(opt.freqEnd){
          osc.frequency.exponentialRampToValueAtTime(Math.max(20, opt.freqEnd), t0 + opt.dur);
        }
        const g = actx.createGain();
        g.gain.setValueAtTime(0.0001, t0);
        g.gain.exponentialRampToValueAtTime(Math.max(0.0002, opt.vol), t0 + Math.min(opt.attack, opt.dur * 0.5));
        g.gain.exponentialRampToValueAtTime(0.0001, t0 + opt.dur);
        osc.connect(g); g.connect(opt.bus);
        osc.start(t0); osc.stop(t0 + opt.dur + 0.05);
      } catch(e){}
    }

    function noise(o){
      if(!actx || !noiseBuf) return;
      const opt = Object.assign({ start: 0, dur: 0.3, vol: 0.2, filterType: 'bandpass', freq: 1000, freqEnd: null, freqPoints: null, q: 1, attack: 0.01, bus: sfxBus }, o);
      try {
        const t0 = actx.currentTime + opt.start;
        const src = actx.createBufferSource(); src.buffer = noiseBuf; src.loop = true;
        const flt = actx.createBiquadFilter(); flt.type = opt.filterType; flt.Q.value = opt.q;
        flt.frequency.setValueAtTime(Math.max(40, opt.freq), t0);
        if(opt.freqPoints){
          opt.freqPoints.forEach(p => flt.frequency.exponentialRampToValueAtTime(Math.max(40, p[1]), t0 + p[0]));
        } else if(opt.freqEnd){
          flt.frequency.exponentialRampToValueAtTime(Math.max(40, opt.freqEnd), t0 + opt.dur);
        }
        const g = actx.createGain();
        g.gain.setValueAtTime(0.0001, t0);
        g.gain.exponentialRampToValueAtTime(Math.max(0.0002, opt.vol), t0 + Math.min(opt.attack, opt.dur * 0.5));
        g.gain.exponentialRampToValueAtTime(0.0001, t0 + opt.dur);
        src.connect(flt); flt.connect(g); g.connect(opt.bus);
        src.start(t0, Math.random() * 1.5); src.stop(t0 + opt.dur + 0.05);
      } catch(e){}
    }

    /* ---- 界面 / 流程音效 ---- */
    function click(){ tone({ freq: 720, freqEnd: 980, type: 'triangle', dur: 0.07, vol: 0.09 }); }
    function jingle(){
      const notes = [[523.25, 0], [659.25, 0.09], [783.99, 0.18], [1046.5, 0.28]];
      notes.forEach(n => {
        tone({ freq: n[0], type: 'triangle', start: n[1], dur: 0.22, vol: 0.13 });
        tone({ freq: n[0] * 2, type: 'sine', start: n[1], dur: 0.15, vol: 0.035 });
      });
      noise({ start: 0.02, dur: 0.35, vol: 0.035, filterType: 'highpass', freq: 3200, q: 0.5, attack: 0.12 });
    }
    function scoreUp(level){
      const base = 660 + level * 55;
      tone({ freq: base, type: 'triangle', dur: 0.09, vol: 0.08 });
      tone({ freq: base * 1.5, type: 'triangle', start: 0.06, dur: 0.12, vol: 0.07 });
    }
    function tick(){ tone({ freq: 980, type: 'square', dur: 0.04, vol: 0.03, attack: 0.004 }); }

    /* ---- 事件提示音 ---- */
    function eventWater(){
      tone({ freq: 880, freqEnd: 420, type: 'sine', dur: 0.22, vol: 0.12 });
      tone({ freq: 660, freqEnd: 330, type: 'sine', start: 0.11, dur: 0.22, vol: 0.1 });
      noise({ start: 0.02, dur: 0.3, vol: 0.09, filterType: 'bandpass', freq: 1100, freqEnd: 600, q: 0.8, attack: 0.04 });
    }
    function eventLeak(){
      noise({ dur: 0.1, vol: 0.14, filterType: 'highpass', freq: 1300, q: 0.7, attack: 0.004 });
      tone({ freq: 1320, type: 'square', dur: 0.07, vol: 0.045 });
      tone({ freq: 990, type: 'square', start: 0.08, dur: 0.09, vol: 0.04 });
    }

    /* ---- 流水啦：哗啦啦的水声 ---- */
    function waterSound(){
      if(!actx) return;
      noise({ dur: 2.7, vol: 0.34, filterType: 'bandpass', freq: 700, freqPoints: [[0.7, 1500], [1.8, 1100], [2.7, 620]], q: 0.8, attack: 0.1 });
      noise({ dur: 2.5, vol: 0.2, filterType: 'lowpass', freq: 380, q: 0.4, attack: 0.18 });
      noise({ dur: 1.9, vol: 0.085, filterType: 'highpass', freq: 2200, q: 0.6, attack: 0.35 });
      for(let i = 0; i < 18; i++){
        const at = 0.08 + Math.random() * 2.2;
        const f = 250 + Math.random() * 480;
        tone({ freq: f, freqEnd: f * (1.5 + Math.random() * 0.8), type: 'sine', start: at, dur: 0.07 + Math.random() * 0.09, vol: 0.04 + Math.random() * 0.045, attack: 0.012 });
      }
    }

    /* ---- 耳机漏音：循环的“小喇叭”电子旋律 ---- */
    function startLeakLoop(){
      if(!actx) return;
      stopLeakLoop(true);
      const session = { cancelled: false, gain: null, timer: null, next: 0 };
      const g = actx.createGain(); g.gain.value = 0.0001; g.connect(sfxBus);
      g.gain.exponentialRampToValueAtTime(0.215, actx.currentTime + 0.08);
      session.gain = g;
      const melody = [
        [523.25, 0.16], [659.25, 0.16], [783.99, 0.16], [659.25, 0.16],
        [880.00, 0.16], [783.99, 0.16], [659.25, 0.16], [523.25, 0.32],
        [587.33, 0.16], [698.46, 0.16], [880.00, 0.16], [698.46, 0.16],
        [783.99, 0.16], [659.25, 0.16], [587.33, 0.16], [523.25, 0.32]
      ];
      const phraseDur = melody.reduce((s, n) => s + n[1], 0);
      function note(freq, t, dur){
        if(!actx || session.cancelled) return;
        try {
          const o = actx.createOscillator(); o.type = 'square'; o.frequency.setValueAtTime(freq, t);
          const o2 = actx.createOscillator(); o2.type = 'triangle'; o2.frequency.setValueAtTime(freq * 2.004, t);
          const og = actx.createGain();
          og.gain.setValueAtTime(0.0001, t);
          og.gain.exponentialRampToValueAtTime(0.5, t + 0.006);
          og.gain.exponentialRampToValueAtTime(0.0001, t + dur * 0.9);
          const g2 = actx.createGain(); g2.gain.value = 0.22;
          const hp = actx.createBiquadFilter(); hp.type = 'highpass'; hp.frequency.value = 620;
          o.connect(og); o2.connect(g2); g2.connect(og);
          og.connect(hp); hp.connect(g);
          o.start(t); o.stop(t + dur + 0.04); o2.start(t); o2.stop(t + dur + 0.04);
        } catch(e){}
      }
      function schedulePhrase(t0){
        let t = t0;
        for(const n of melody){ note(n[0], t, n[1]); t += n[1]; }
      }
      try {
        session.next = actx.currentTime + 0.03;
        schedulePhrase(session.next); session.next += phraseDur;
        session.timer = setInterval(() => {
          if(!actx || session.cancelled) return;
          while(session.next < actx.currentTime + 0.6){ schedulePhrase(session.next); session.next += phraseDur; }
        }, 150);
      } catch(e){}
      leakSession = session;
    }

    function stopLeakLoop(immediate){
      const s = leakSession; leakSession = null;
      if(!s) return;
      s.cancelled = true;
      if(s.timer) clearInterval(s.timer);
      if(actx && s.gain){
        try {
          const t = actx.currentTime;
          const g = s.gain.gain;
          if(g.cancelAndHoldAtTime) g.cancelAndHoldAtTime(t);
          else { g.cancelScheduledValues(t); g.setValueAtTime(0.0001, t); }
          if(immediate){
            s.gain.disconnect();
          } else {
            g.exponentialRampToValueAtTime(0.0001, t + 0.05);
            setTimeout(() => { try { s.gain.disconnect(); } catch(e){} }, 220);
          }
        } catch(e){}
      }
    }

    function earbudOff(){
      tone({ freq: 920, freqEnd: 620, type: 'triangle', dur: 0.09, vol: 0.12 });
      tone({ freq: 620, freqEnd: 420, type: 'triangle', start: 0.08, dur: 0.1, vol: 0.09 });
      noise({ dur: 0.04, vol: 0.11, filterType: 'highpass', freq: 2500, q: 0.6, attack: 0.003 });
    }

    /* ---- 喘气：三次“哈、哈、哈” ---- */
    function pant(){
      if(!actx) return;
      for(let i = 0; i < 3; i++){
        const s = i * 0.24;
        noise({ start: s, dur: 0.21, vol: 0.29, filterType: 'bandpass', freq: 850 + i * 60, freqEnd: 520, q: 1.0, attack: 0.035 });
        noise({ start: s, dur: 0.19, vol: 0.095, filterType: 'highpass', freq: 2300, q: 0.5, attack: 0.03 });
        const base = 150 - i * 8;
        [[700, 4, 0.11], [1150, 5, 0.07], [2500, 6, 0.024]].forEach(f => {
          try {
            const t = actx.currentTime + s;
            const o = actx.createOscillator(); o.type = 'sawtooth';
            o.frequency.setValueAtTime(base, t);
            o.frequency.exponentialRampToValueAtTime(base * 0.72, t + 0.17);
            const bp = actx.createBiquadFilter(); bp.type = 'bandpass'; bp.frequency.value = f[0]; bp.Q.value = f[1];
            const g = actx.createGain();
            g.gain.setValueAtTime(0.0001, t);
            g.gain.exponentialRampToValueAtTime(f[2], t + 0.03);
            g.gain.exponentialRampToValueAtTime(0.0001, t + 0.17);
            o.connect(bp); bp.connect(g); g.connect(sfxBus);
            o.start(t); o.stop(t + 0.2);
          } catch(e){}
        });
      }
    }

    /* ---- 抽纸：撕拉 + 抽出的声音 ---- */
    function tissue(){
      if(!actx) return;
      noise({ dur: 0.38, vol: 0.19, filterType: 'bandpass', freq: 1600, freqPoints: [[0.2, 3600], [0.38, 2400]], q: 0.8, attack: 0.05 });
      noise({ start: 0.16, dur: 0.14, vol: 0.34, filterType: 'highpass', freq: 2600, q: 0.7, attack: 0.006 });
      noise({ start: 0.22, dur: 0.4, vol: 0.23, filterType: 'bandpass', freq: 4200, freqEnd: 2000, q: 0.9, attack: 0.02 });
      tone({ freq: 520, freqEnd: 760, type: 'sine', start: 0.48, dur: 0.08, vol: 0.09 });
    }

    function heartbeat(strength){
      if(!actx) return;
      const v = 0.07 + 0.11 * strength;
      tone({ freq: 68, freqEnd: 44, type: 'sine', dur: 0.13, vol: v, attack: 0.015 });
      tone({ freq: 60, freqEnd: 40, type: 'sine', start: 0.16, dur: 0.12, vol: v * 0.75, attack: 0.015 });
    }

    /* ---- 失败：滑稽又绝望的 sting + 中文语音 ---- */
    function fail(){
      if(!actx) return;
      [[392, 0], [329.63, 0.17], [261.63, 0.34]].forEach(n => {
        tone({ freq: n[0], type: 'square', start: n[1], dur: 0.16, vol: 0.105 });
        tone({ freq: n[0] / 2, type: 'triangle', start: n[1], dur: 0.17, vol: 0.075 });
      });
      tone({ freq: 196, freqEnd: 98, type: 'sawtooth', start: 0.52, dur: 0.72, vol: 0.15, attack: 0.02 });
      tone({ freq: 160, freqEnd: 60, type: 'sine', start: 0.55, dur: 0.48, vol: 0.17, attack: 0.01 });
      noise({ start: 0.5, dur: 0.75, vol: 0.14, filterType: 'highpass', freq: 2600, q: 0.5, attack: 0.02 });
    }

    /* ---- 胜利：清晨鸟鸣 + 上行琶音 ---- */
    function win(){
      if(!actx) return;
      const notes = [[523.25, 0], [659.25, 0.11], [783.99, 0.22], [1046.5, 0.33], [1318.5, 0.44], [1046.5, 0.58], [1318.5, 0.68], [1568, 0.82]];
      notes.forEach(n => {
        tone({ freq: n[0], type: 'triangle', start: n[1], dur: 0.3, vol: 0.12 });
        tone({ freq: n[0] * 2, type: 'sine', start: n[1], dur: 0.18, vol: 0.033 });
      });
      for(let i = 0; i < 5; i++){
        const s = 0.3 + i * 0.35, f = 2200 + Math.random() * 900;
        tone({ freq: f, freqPoints: [[0.05, f * 1.35], [0.1, f * 1.1]], type: 'sine', start: s, dur: 0.12, vol: 0.045, attack: 0.01 });
        tone({ freq: f * 1.1, freqPoints: [[0.05, f * 1.5], [0.1, f * 1.2]], type: 'sine', start: s + 0.16, dur: 0.1, vol: 0.036, attack: 0.01 });
      }
      noise({ start: 0.1, dur: 1.6, vol: 0.045, filterType: 'highpass', freq: 1800, q: 0.5, attack: 0.4 });
    }

    function speak(text){
      if(muted) return;
      try {
        if(!('speechSynthesis' in window)) return;
        speechSynthesis.cancel();
        const u = new SpeechSynthesisUtterance(text);
        u.lang = 'zh-CN'; u.rate = 0.92; u.pitch = 0.72; u.volume = 1;
        if(zhVoice) u.voice = zhVoice;
        speechSynthesis.speak(u);
      } catch(e){}
    }
    function stopSpeech(){
      try { if('speechSynthesis' in window) speechSynthesis.cancel(); } catch(e){}
    }

    function setMuted(m){
      muted = !!m;
      if(actx && master){
        try {
          const t = actx.currentTime;
          master.gain.cancelScheduledValues(t);
          master.gain.setTargetAtTime(muted ? 0 : 0.9, t, 0.02);
        } catch(e){}
      }
      if(muted) stopSpeech();
    }
    function isMuted(){ return muted; }

    function stopAllSfx(){
      stopLeakLoop(false);
      if(!actx || !sfxBus) return;
      try {
        const t = actx.currentTime;
        const old = sfxBus;
        old.gain.cancelScheduledValues(t);
        old.gain.setValueAtTime(Math.max(0.0001, old.gain.value), t);
        old.gain.linearRampToValueAtTime(0.0001, t + 0.04);
        sfxBus = actx.createGain(); sfxBus.gain.value = 1; sfxBus.connect(master);
        setTimeout(() => { try { old.disconnect(); } catch(e){} }, 140);
      } catch(e){}
    }

    return { init, click, jingle, scoreUp, tick, eventWater, eventLeak, waterSound, startLeakLoop, stopLeakLoop, earbudOff, pant, tissue, heartbeat, fail, win, speak, stopSpeech, setMuted, isMuted, stopAllSfx };
  })();

  /* ============================================================
     粒子系统（由 canvas 绘制）
     ============================================================ */
  const particles = [];
  function spawnParticle(p){
    if(particles.length > 260) particles.shift();
    p.maxLife = p.maxLife || p.life;
    particles.push(p);
  }
  function updateParticles(dt){
    for(let i = particles.length - 1; i >= 0; i--){
      const p = particles[i];
      p.life -= dt;
      if(p.life <= 0){ particles.splice(i, 1); continue; }
      if(p.gravity) p.vy += p.gravity * dt;
      if(p.drag){ const d = Math.max(0, 1 - p.drag * dt); p.vx *= d; p.vy *= d; }
      p.x += (p.vx || 0) * dt;
      p.y += (p.vy || 0) * dt;
      if(p.wobble) p.x += Math.sin(p.life * (p.wobbleFreq || 6) + (p.seed || 0)) * p.wobble * dt;
      if(p.rot !== undefined && p.vr) p.rot += p.vr * dt;
    }
  }

  function spawnWaterBurst(){
    for(let i = 0; i < 22; i++){
      spawnParticle({ type: 'drop', x: 290 + Math.random() * 320, y: 262 + Math.random() * 52, vx: (Math.random() - 0.5) * 130, vy: -90 - Math.random() * 150, gravity: 250, life: 0.75 + Math.random() * 0.45, size: 4 + Math.random() * 5, color: Math.random() < 0.5 ? '#8cecff' : '#4ab8ff', rot: 0, vr: 0 });
    }
    for(let i = 0; i < 8; i++){
      spawnParticle({ type: 'spark', x: 300 + Math.random() * 300, y: 260 + Math.random() * 46, vx: (Math.random() - 0.5) * 180, vy: -120 - Math.random() * 120, gravity: 120, life: 0.5 + Math.random() * 0.3, size: 3 + Math.random() * 3, color: '#e8fbff' });
    }
    spawnParticle({ type: 'ring', x: 450, y: 290, life: 0.55, size: 40, vx: 0, vy: 0, color: '#8cecff', grow: 150 });
  }
  function spawnWaterBubble(){
    spawnParticle({ type: 'bubble', x: 320 + Math.random() * 280, y: 252 + Math.random() * 46, vx: (Math.random() - 0.5) * 22, vy: -28 - Math.random() * 26, life: 0.85, size: 3 + Math.random() * 4.5, color: '#a8f1ff', alpha: 0.75 });
  }
  function spawnPantBurst(){
    for(let i = 0; i < 3; i++){
      const life = 0.55 + i * 0.08;
      spawnParticle({ type: 'puff', x: 238, y: 258, vx: 65 + Math.random() * 25, vy: -46 - i * 10, life: life, size: 14 + i * 4, color: '#ffffff', alpha: 0.32 });
      spawnParticle({ type: 'ha', text: '哈', x: 242 + i * 10, y: 244 - i * 12, vx: 48, vy: -62, life: 0.78, size: 23, color: '#c8f6ff', rot: -0.16 + i * 0.14 });
    }
    for(let i = 0; i < 5; i++){
      spawnParticle({ type: 'puff', x: 242, y: 262, vx: 80 + Math.random() * 70, vy: -20 - Math.random() * 50, life: 0.65, size: 9 + Math.random() * 10, color: '#e2f7ff', alpha: 0.24 });
    }
  }
  function spawnTissueBurst(){
    for(let i = 0; i < 7; i++){
      spawnParticle({ type: 'tissue', x: 306 + Math.random() * 18, y: 284, vx: 55 + Math.random() * 140, vy: -115 - Math.random() * 130, gravity: 150, drag: 1.1, life: 0.72 + Math.random() * 0.4, size: 12 + Math.random() * 9, rot: Math.random() * 6, vr: (Math.random() - 0.5) * 9, color: '#ffffff' });
    }
    spawnParticle({ type: 'ring', x: 312, y: 296, life: 0.34, size: 12, vx: 0, vy: 0, color: '#ffffff', grow: 110 });
  }
  function spawnLeakNote(){
    const notes = ['♪', '♫', '♬'];
    spawnParticle({ type: 'note', text: notes[Math.floor(Math.random() * 3)], x: 228 + Math.random() * 8, y: 258, vx: 34 + Math.random() * 34, vy: -44 - Math.random() * 34, wobble: 38, wobbleFreq: 6, seed: Math.random() * 6, life: 1.15, size: 18 + Math.random() * 10, color: Math.random() < 0.5 ? '#8ff0ff' : '#ffb3d1', rot: (Math.random() - 0.5) * 0.5, vr: (Math.random() - 0.5) * 0.8 });
  }
  function spawnFailBurst(){
    for(let i = 0; i < 14; i++){
      spawnParticle({ type: 'sweat', x: 196 + Math.random() * 44, y: 246, vx: (Math.random() - 0.5) * 170, vy: -140 - Math.random() * 90, gravity: 420, life: 0.85, size: 5 + Math.random() * 4, color: '#8fe6ff' });
    }
    spawnParticle({ type: 'ring', x: 340, y: 404, life: 0.55, size: 22, vx: 0, vy: 0, color: '#ff5d7a', grow: 160 });
    spawnParticle({ type: 'ring', x: 340, y: 404, life: 0.7, size: 10, vx: 0, vy: 0, color: '#ffd166', grow: 220 });
  }
  function spawnConfetti(){
    const colors = ['#ffd166', '#6fe3ff', '#ff8fb3', '#9dffb8', '#b9a4ff', '#ffa95c'];
    for(let i = 0; i < 130; i++){
      spawnParticle({ type: 'confetti', x: Math.random() * W, y: -20 - Math.random() * 340, vx: (Math.random() - 0.5) * 130, vy: 110 + Math.random() * 190, gravity: 50, drag: 0.35, life: 3.4 + Math.random() * 1.4, size: 6 + Math.random() * 7, color: colors[i % colors.length], rot: Math.random() * 6, vr: (Math.random() - 0.5) * 9 });
    }
  }

  /* ============================================================
     模块内界面切换 & 提示工具
     ============================================================ */
  let shoutTimer = null;
  function showSubScreen(id){
    [ui.screenFail, ui.screenWin].forEach(el => {
      if(!el) return;
      const show = el.id === id;
      el.classList.toggle('hidden', !show);
      if(show){
        const card = el.querySelector('.result-card');
        if(card){ card.style.animation = 'none'; void card.offsetWidth; card.style.animation = ''; }
      }
    });
  }
  function showHud(show){
    ui.hud.classList.toggle('hidden', !show);
    if(!show) ui.dangerVignette.style.boxShadow = 'inset 0 0 150px 30px rgba(255,50,90,0)';
  }
  function hidePanels(){
    ui.leakPanel.classList.add('hidden');
    ui.waterPanel.classList.add('hidden');
    ui.waterPanel.classList.remove('urgent');
    ui.keyHints.classList.remove('hidden');
  }
  function hideEventShout(){
    if(shoutTimer) clearTimeout(shoutTimer);
    ui.eventShout.classList.remove('show', 'water', 'leak');
  }
  function hideFailBubble(){ ui.failBubble.classList.remove('show'); }
  function showEventShout(text, kind){
    const el = ui.eventShout;
    if(shoutTimer) clearTimeout(shoutTimer);
    el.textContent = text;
    el.className = kind;
    void el.offsetWidth;
    el.classList.add('show');
    shoutTimer = setTimeout(() => { el.classList.remove('show'); }, 1350);
  }
  function showFailBubble(){
    const el = ui.failBubble;
    el.classList.remove('show');
    void el.offsetWidth;
    el.classList.add('show');
  }
  function showIdleHint(text){
    if(text) ui.idleHint.textContent = text;
    ui.leakPanel.classList.add('hidden');
    ui.waterPanel.classList.add('hidden');
    ui.idleHint.classList.remove('hidden');
  }
  let popupSeq = 0;
  function popup(text, kind){
    const el = document.createElement('div');
    el.className = 'score-pop ' + (kind || '');
    el.textContent = text;
    const dx = (popupSeq++ % 3 - 1) * 44;
    el.style.left = (520 + dx + (Math.random() * 24 - 12)) + 'px';
    el.style.top = (216 + (popupSeq % 2) * 14) + 'px';
    ui.popupLayer.appendChild(el);
    setTimeout(() => { try { el.remove(); } catch(e){} }, 1300);
  }

  /* ============================================================
     累计积分同步（通过核心接口 POST /api/score）
     ============================================================ */
  function newRoundId(){
    return 'r-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10);
  }
  function startRoundSync(kind){
    state.roundKind = kind;
    state.roundScore = state.score;
    sendRoundScore(kind);
  }
  function clearWinDrop(){
    if(!ui.winDrop) return;
    ui.winDrop.classList.add('hidden');
    ui.winDrop.innerHTML = '';
  }
  function showWinDrop(pet){
    if(!ui.winDrop || !pet) return;
    const emoji = pet.elementEmoji || '🐣';
    const name = pet.fullName || '囧哥';
    const elem = pet.elementLabel || '';
    ui.winDrop.innerHTML = '<span class="drop-gift">🎁</span>' +
      '<b>' + escHtml(emoji + ' ' + name) + '</b>' +
      '<span>已放入 🏭 隆昌厂房（' + escHtml(elem) + '囧哥）</span>';
    ui.winDrop.classList.remove('hidden');
  }
  function showWinTitles(titles){
    if(!ui.winDrop || !titles || !titles.length) return;
    const items = titles.map(function(title){
      return '<span class="drop-title">🏷️ 获得称号 <b>' + escHtml(title.name || '') + '</b></span>';
    }).join('');
    if(!ui.winDrop.innerHTML) ui.winDrop.innerHTML = '';
    ui.winDrop.innerHTML += items;
    ui.winDrop.classList.remove('hidden');
  }
  function playSpecialStory(story){
    if(!active || !story) return;
    if(specialDialog) specialDialog.remove();
    Audio.stopAllSfx();
    Audio.stopSpeech();
    const token = LSL.auth.getToken();
    const dialog = document.createElement('dialog');
    specialDialog = dialog;
    dialog.className = 'lol-special-story';
    dialog.innerHTML = '<h2>特殊剧情</h2><p class="story-line"></p>' +
      '<div class="story-progress"></div><div class="story-error" role="status"></div>' +
      '<button type="button" class="story-next">继续</button>';
    rootEl.appendChild(dialog);
    const line = dialog.querySelector('.story-line');
    const progress = dialog.querySelector('.story-progress');
    const error = dialog.querySelector('.story-error');
    const next = dialog.querySelector('.story-next');
    let current = story;
    function render(){
      line.textContent = current.text;
      progress.textContent = (current.index + 1) + ' / ' + current.total;
      next.textContent = current.index === current.total - 1 ? '结束剧情' : '继续';
    }
    dialog.addEventListener('cancel', event => event.preventDefault());
    dialog.addEventListener('keydown', event => event.stopPropagation());
    next.addEventListener('click', async function(){
      if(!current){
        dialog.close();
        dialog.remove();
        specialDialog = null;
        if(state.screen === 'idle') goHome();
        return;
      }
      next.disabled = true;
      error.textContent = '';
      try {
        const data = await LSL.api.post('/api/lol_ge/special_story/advance',
          {index: current.index}, {token: token});
        if(!active || specialDialog !== dialog || token !== LSL.auth.getToken()) return;
        if(data.user) LSL.auth.updateUser(data.user);
        if(LSL.items && LSL.items.applyItemsPayload) LSL.items.applyItemsPayload(data);
        current = data.story;
        if(current) render();
        else {
          dialog.querySelector('h2').textContent = '获得特殊道具';
          line.textContent = '📘 窦尔墩文件';
          progress.textContent = '已放入道具仓库 · 流水之殇第四关专用';
          next.textContent = '确定';
        }
      } catch(err){
        error.textContent = err.message || '剧情进度保存失败，请重试';
      } finally { next.disabled = false; }
    });
    render();
    dialog.showModal();
  }

  async function sendRoundScore(kind){
    const roundId = state.roundId;
    const points = state.roundScore;
    const token = LSL.auth.getToken();
    const user = LSL.auth.getUser();
    if(!token || !user){
      state.sync = { status: 'error', message: '登录已失效，本局积分未同步', retryLabel: '重新登录', expired: true };
      updateSyncDisplay(kind);
      return;
    }
    state.sync = { status: 'syncing', message: '正在同步累计积分…', retryLabel: '重试', expired: false };
    updateSyncDisplay(kind);
    try {
      const data = await LSL.api.post('/api/score', {
        points: points,
        roundId: roundId,
        gameId: 'lol_ge',
        success: kind === 'win',
      }, { token: token });
      LSL.auth.updateUser(data.user);
      if(state.roundId !== roundId) return;
      const curUser = LSL.auth.getUser();
      const total = data.user ? data.user.totalPoints : (curUser ? curUser.totalPoints : 0);
      let message = '本局 ' + points + ' 分已计入累计积分 · 当前 ' + total + ' 分';
      if(kind === 'win' && data.droppedPet){
        const dropped = data.droppedPet;
        message += ' · 掉落【' + (dropped.fullName || '囧哥') + '】已放入隆昌厂房！';
        showWinDrop(dropped);
      }
      if(kind === 'win' && Array.isArray(data.unlockedTitles) && data.unlockedTitles.length){
        const names = data.unlockedTitles.map(function(t){ return t && t.name ? t.name : ''; }).filter(Boolean);
        if(names.length){
          message += ' · 获得称号【' + names.join('】、【') + '】';
          showWinTitles(data.unlockedTitles);
        }
      }
      state.sync = { status: 'ok', message: message, retryLabel: '', expired: false };
      updateSyncDisplay(kind);
      if(kind === "fail" && data.specialStory && active) playSpecialStory(data.specialStory);
    } catch(err){
      if(state.roundId !== roundId) return;
      if(err.status === 401){
        state.sync = { status: 'error', message: '登录已过期，本局积分未同步', retryLabel: '重新登录', expired: true };
      } else if(err.network){
        state.sync = { status: 'error', message: '网络异常，积分同步失败', retryLabel: '重试', expired: false };
      } else {
        state.sync = { status: 'error', message: err.message || '积分同步失败', retryLabel: '重试', expired: false };
      }
      updateSyncDisplay(kind);
    }
  }
  function updateSyncDisplay(kind){
    const box = kind === 'win' ? ui.winSync : ui.failSync;
    const text = kind === 'win' ? ui.winSyncText : ui.failSyncText;
    const btn = kind === 'win' ? ui.winSyncRetry : ui.failSyncRetry;
    const icon = box.querySelector('.sync-ico');
    const sync = state.sync;
    box.classList.remove('ok', 'err');
    btn.classList.add('hidden');
    if(!sync){ if(icon) icon.textContent = '🏅'; text.textContent = ''; return; }
    if(sync.status === 'syncing'){
      if(icon) icon.textContent = '⏳';
      text.textContent = sync.message;
    } else if(sync.status === 'ok'){
      box.classList.add('ok');
      if(icon) icon.textContent = '🏅';
      text.textContent = sync.message;
    } else {
      box.classList.add('err');
      if(icon) icon.textContent = '⚠️';
      text.textContent = sync.message;
      btn.textContent = sync.retryLabel || '重试';
      btn.classList.remove('hidden');
    }
  }
  function handleRetrySync(){
    if(!state.sync) return;
    if(state.sync.expired){
      const user = LSL.auth.getUser();
      LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
      return;
    }
    Audio.init(); Audio.click();
    if(state.roundKind) sendRoundScore(state.roundKind);
  }

  /* ============================================================
     HUD 更新
     ============================================================ */
  let lastHudAlert = -1;
  function updateHud(force){
    const t = state.t;
    const totalMin = 120 + t * 4; // 02:00 → 06:00
    const hh = String(Math.floor(totalMin / 60) % 24).padStart(2, '0');
    const mm = String(Math.floor(totalMin % 60)).padStart(2, '0');
    ui.clockText.textContent = hh + ':' + mm;
    const left = Math.max(0, Math.ceil(GAME_DURATION - t));
    ui.dawnLeft.textContent = left;
    const prog = clamp(t / GAME_DURATION, 0, 1);
    ui.dawnFill.style.width = (prog * 100).toFixed(1) + '%';
    ui.dawnSun.style.left = (2 + prog * 94).toFixed(1) + '%';
    ui.dawnSun.textContent = prog > 0.78 ? '🌅' : '🌙';

    const a = Math.round(state.alert);
    if(force || a !== lastHudAlert){
      lastHudAlert = a;
      ui.alertFill.style.width = clamp(state.alert, 0, 100).toFixed(1) + '%';
      ui.alertPct.textContent = a + '%';
      let label = '毫无察觉';
      if(a >= 85) label = '危！！';
      else if(a >= 68) label = '高度警觉';
      else if(a >= 42) label = '开始起疑';
      else if(a >= 18) label = '微微皱眉';
      ui.alertState.textContent = label;
      ui.alertCard.classList.toggle('warn', a >= 42 && a < 68);
      ui.alertCard.classList.toggle('danger', a >= 68);
    }
    const danger = clamp((state.alert - 55) / 45, 0, 1);
    ui.dangerVignette.style.boxShadow = 'inset 0 0 150px 30px rgba(255,50,90,' + (danger * 0.42).toFixed(3) + ')';

    ui.scoreText.textContent = state.score;
    if(state.combo >= 2){
      ui.comboBox.classList.remove('hidden');
      ui.comboText.textContent = 'x' + state.combo;
    } else {
      ui.comboBox.classList.add('hidden');
    }
  }

  function syncWaterUi(){
    const ev = state.event;
    if(!ev || ev.type !== 'water') return;
    const pct = clamp(ev.timeLeft / ev.timeLimit, 0, 1);
    ui.waterTimerFill.style.width = (pct * 100).toFixed(1) + '%';
    ui.waterTimerText.textContent = Math.max(0, ev.timeLeft).toFixed(1);
    ui.waterPanel.classList.toggle('urgent', ev.timeLeft <= 2.2);
    ui.pantBtn.classList.toggle('active', ev.stage === 0);
    ui.pantBtn.classList.toggle('done', ev.stage > 0);
    ui.pantBtn.classList.remove('locked');
    ui.tissueBtn.classList.toggle('active', ev.stage === 1);
    ui.tissueBtn.classList.toggle('locked', ev.stage === 0);
    ui.tissueBtn.classList.toggle('done', ev.stage >= 2);
  }

  /* ============================================================
     游戏流程
     ============================================================ */
  function resetRun(){
    state.runId++;
    state.roundId = newRoundId(); state.roundScore = 0; state.roundKind = ''; state.sync = null;
    state.t = 0; state.alert = 0; state.score = 0; state.combo = 0; state.maxCombo = 0;
    state.eventsHandled = 0; state.waterDone = 0; state.leakDone = 0;
    state.event = null; state.nextEventAt = 3.0; state.lastEventType = null; state.sameStreak = 0; state.eventsTotal = 0;
    state.lastNoiseAt = -10; state.lastWaterTick = 99;
    state.failing = false; state.failed = false; state.failT = 0; state.failReason = ''; state.failAtDawn = 0;
    state.fx = { pantUntil: -1, tissueUntil: -1, waterRippleUntil: -1, tissueShakeUntil: -1, earbudOffUntil: -1 };
    state.shake = 0; state.heartbeatAt = 0; state.leakNoteAt = 0; state.waterBubbleAt = 0;
    lastHudAlert = -1;
    particles.length = 0;
    ui.popupLayer.innerHTML = '';
    hidePanels();
    hideEventShout();
    hideFailBubble();
    ui.idleHint.classList.add('hidden');
    ui.waterPanel.classList.remove('urgent');
  }

  function startGame(){
    if(specialDialog || (state.screen === "fail" && state.sync && state.sync.status === "syncing")) return;
    if(!LSL.auth.isLoggedIn()){
      LSL.auth.expire('', '请先登录后再开始游戏');
      return;
    }
    try { if(document.activeElement && document.activeElement.blur) document.activeElement.blur(); } catch(e){}
    Audio.init();
    Audio.stopAllSfx();
    Audio.stopSpeech();
    resetRun();
    state.screen = 'playing';
    showSubScreen(null);
    showHud(true);
    updateHud(true);
    showIdleHint('🤫 保持安静…… 室友正在认真敲代码');
    Audio.jingle();
  }

  function goHome(){
    try { if(document.activeElement && document.activeElement.blur) document.activeElement.blur(); } catch(e){}
    Audio.stopLeakLoop(false);
    Audio.stopAllSfx();
    Audio.stopSpeech();
    state.runId++;
    state.event = null; state.failing = false; state.failed = false; state.alert = 0; state.t = 0;
    particles.length = 0;
    hidePanels(); hideEventShout(); hideFailBubble();
    showHud(false);
    const expired = !!(state.sync && state.sync.expired);
    state.sync = null;
    if(expired){
      const user = LSL.auth.getUser();
      LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
      return;
    }
    LSL.router.go('lobby');
  }

  function triggerWater(){
    const diff = clamp(state.t / GAME_DURATION, 0, 1);
    const limit = state.eventsTotal === 1 ? 7.0 : lerp(6.2, 4.6, diff);
    state.event = { type: 'water', stage: 0, timeLeft: limit, timeLimit: limit, startedAt: state.t };
    state.fx.waterRippleUntil = state.t + 1.7;
    state.lastWaterTick = Math.ceil(limit);
    state.waterBubbleAt = 0;
    Audio.eventWater();
    Audio.waterSound();
    showEventShout('流水啦——！！', 'water');
    ui.leakPanel.classList.add('hidden');
    ui.idleHint.classList.add('hidden');
    ui.keyHints.classList.add('hidden');
    ui.waterPanel.classList.remove('hidden');
    syncWaterUi();
    addAlert(WATER_COST.initial);
  }

  function triggerLeak(){
    state.event = { type: 'leak', startedAt: state.t };
    state.leakNoteAt = 0;
    Audio.eventLeak();
    Audio.startLeakLoop();
    showEventShout('耳机漏音？！', 'leak');
    ui.waterPanel.classList.add('hidden');
    ui.idleHint.classList.add('hidden');
    ui.keyHints.classList.add('hidden');
    ui.leakPanel.classList.remove('hidden');
    addAlert(LEAK_COST.initial);
  }

  function pickEventType(){
    if(state.lastEventType && state.sameStreak >= 2) return state.lastEventType === 'water' ? 'leak' : 'water';
    if(state.eventsTotal === 0) return Math.random() < 0.52 ? 'water' : 'leak';
    return Math.random() < 0.52 ? 'water' : 'leak';
  }

  function startNextEvent(){
    const type = pickEventType();
    if(type === state.lastEventType) state.sameStreak++; else { state.lastEventType = type; state.sameStreak = 1; }
    state.eventsTotal++;
    if(type === 'water') triggerWater(); else triggerLeak();
  }

  function scheduleNextEvent(){
    const diff = clamp(state.t / GAME_DURATION, 0, 1);
    const gap = lerp(2.25, 1.38, diff) + Math.random() * 0.65;
    state.nextEventAt = state.t + gap;
  }

  function addAlert(delta, noise){
    if(state.screen !== 'playing' || state.failing) return;
    state.alert = clamp(state.alert + delta, 0, 100);
    if(noise !== false) state.lastNoiseAt = state.t;
    if(state.alert >= 100){
      state.alert = 100;
      triggerFail('alert');
    }
  }

  function doPant(){
    const ev = state.event;
    if(state.screen !== 'playing' || state.failing || !ev || ev.type !== 'water' || ev.stage !== 0) return;
    ev.stage = 1;
    state.fx.pantUntil = state.t + 0.78;
    Audio.pant();
    spawnPantBurst();
    syncWaterUi();
    addAlert(WATER_COST.pant);
  }

  function doTissue(){
    const ev = state.event;
    if(state.screen !== 'playing' || state.failing || !ev || ev.type !== 'water' || ev.stage !== 1) return;
    ev.stage = 2;
    state.fx.tissueUntil = state.t + 0.58;
    state.fx.tissueShakeUntil = state.t + 0.5;
    Audio.tissue();
    spawnTissueBurst();
    syncWaterUi();
    addAlert(WATER_COST.tissue);
    if(state.failing) return;
    const timeBonus = Math.round((ev.timeLeft / ev.timeLimit) * 80);
    finishEvent('water', 100 + Math.max(0, timeBonus), ev);
  }

  function resolveLeak(){
    const ev = state.event;
    if(state.screen !== 'playing' || state.failing || !ev || ev.type !== 'leak') return;
    const reaction = state.t - ev.startedAt;
    Audio.stopLeakLoop(false);
    Audio.earbudOff();
    state.fx.earbudOffUntil = state.t + 0.4;
    state.lastNoiseAt = state.t;
    state.leakDone++;
    const speedBonus = Math.round(clamp(1 - reaction / 1.6, 0, 1) * 60);
    finishEvent('leak', 70 + speedBonus, ev);
  }

  function finishEvent(kind, base, ev){
    state.combo++;
    state.maxCombo = Math.max(state.maxCombo, state.combo);
    state.eventsHandled++;
    const mult = 1 + Math.min(state.combo - 1, 12) * 0.1;
    const gain = Math.max(5, Math.round(base * mult / 5) * 5);
    state.score += gain;
    state.event = null;
    hidePanels();
    showIdleHint(kind === 'water' ? '😮‍💨 呼……处理完毕，继续保持安静' : '🔇 耳机已静音，好险……');
    popup('+' + gain + (state.combo >= 2 ? '  ·  连击 x' + state.combo : ''), kind);
    Audio.scoreUp(Math.min(4, state.combo));
    scheduleNextEvent();
    updateHud(true);
  }

  function triggerFail(reason){
    if(state.failing || state.screen !== 'playing') return;
    state.failing = true; state.failed = true; state.failT = 0; state.failReason = reason;
    state.failAtDawn = currentDawn();
    Audio.stopLeakLoop(false);
    Audio.fail();
    const rid = state.runId;
    setTimeout(() => { if(state.runId === rid && state.failed) Audio.speak('囧哥水肥足啊！'); }, 480);
    state.alert = 100;
    state.event = null;
    hidePanels();
    hideEventShout();
    ui.idleHint.classList.add('hidden');
    ui.keyHints.classList.add('hidden');
    showFailBubble();
    state.shake = 26;
    lastHudAlert = -1;
    spawnFailBurst();
    updateHud(true);
  }

  function saveBest(){
    let isNew = false;
    if(state.score > state.best){
      state.best = state.score;
      isNew = state.score > 0;
      try { localStorage.setItem(BEST_KEY, String(state.best)); } catch(e){}
    }
    return { isNew };
  }

  function enterFailScreen(){
    state.screen = 'fail';
    state.failing = false;
    state.failed = true;
    hideFailBubble();
    showHud(false);
    const reasonMap = {
      alert: '室友的警觉性拉满了——你发出的动静实在太大！',
      timeout: '流水啦没在规定时间内处理完，水声把室友惊动了！'
    };
    ui.failReasonText.textContent = reasonMap[state.failReason] || reasonMap.alert;
    const bestInfo = saveBest();
    ui.failScore.textContent = state.score;
    ui.failTime.textContent = state.t.toFixed(1) + 's';
    ui.failEvents.textContent = state.eventsHandled;
    ui.failCombo.textContent = 'x' + state.maxCombo;
    ui.failBest.textContent = state.best;
    ui.failNewBest.classList.toggle('hidden', !bestInfo.isNew);
    startRoundSync('fail');
    showSubScreen('screenFail');
  }

  function triggerWin(){
    if(state.screen !== 'playing' || state.failing) return;
    state.screen = 'win';
    state.event = null;
    state.failAtDawn = 1;
    Audio.stopLeakLoop(false);
    Audio.stopSpeech();
    Audio.win();
    hidePanels();
    hideEventShout();
    ui.idleHint.classList.add('hidden');
    ui.keyHints.classList.add('hidden');
    state.shake = 0;
    spawnConfetti();
    const bestInfo = saveBest();
    clearWinDrop();
    ui.winScore.textContent = state.score;
    ui.winTime.textContent = '60.0s';
    ui.winEvents.textContent = state.eventsHandled;
    ui.winCombo.textContent = 'x' + state.maxCombo;
    ui.winBest.textContent = state.best;
    ui.winNewBest.classList.toggle('hidden', !bestInfo.isNew);
    startRoundSync('win');
    showHud(false);
    const rid = state.runId;
    setTimeout(() => { if(state.runId === rid && state.screen === 'win') showSubScreen('screenWin'); }, 720);
  }

  /* ============================================================
     输入
     ============================================================ */
  function toggleMute(){
    Audio.init();
    const m = !Audio.isMuted();
    Audio.setMuted(m);
    state.muted = m;
    ui.muteBtn.textContent = m ? '🔇' : '🔊';
  }

  function updatePlaying(dt){
    if(state.t >= GAME_DURATION){ triggerWin(); return; }
    const ev = state.event;
    if(ev){
      if(ev.type === 'leak'){
        state.leakNoteAt -= dt;
        if(state.leakNoteAt <= 0){ spawnLeakNote(); state.leakNoteAt = 0.24; }
        const diff = clamp(state.t / GAME_DURATION, 0, 1);
        addAlert(LEAK_COST.rate * (0.85 + 0.3 * diff) * dt);
        if(state.failing) return;
      } else if(ev.type === 'water'){
        ev.timeLeft -= dt;
        syncWaterUi();
        const sec = Math.ceil(ev.timeLeft);
        if(ev.timeLeft <= 3.0 && ev.timeLeft > 0 && sec !== state.lastWaterTick){
          state.lastWaterTick = sec;
          Audio.tick();
        }
        if(ev.timeLeft <= 0){ triggerFail('timeout'); return; }
        state.waterBubbleAt -= dt;
        if(state.waterBubbleAt <= 0 && state.t < state.fx.waterRippleUntil + 1.4){
          spawnWaterBubble(); state.waterBubbleAt = 0.17;
        }
      }
    } else {
      if(state.t - state.lastNoiseAt > DECAY_DELAY && state.alert > 0){
        state.alert = Math.max(0, state.alert - ALERT_DECAY * dt);
      }
      if(state.t >= state.nextEventAt) startNextEvent();
    }

    // 高警觉时的心跳声
    if(state.alert > 62 && !state.failing){
      if(state.t >= state.heartbeatAt){
        const s = clamp((state.alert - 62) / 38, 0, 1);
        Audio.heartbeat(s);
        state.heartbeatAt = state.t + lerp(0.95, 0.55, s);
      }
    }
    if(state.alert > 88 && !state.failing) state.shake = Math.max(state.shake, 1.1);
    updateHud(false);
  }


  /* ============================================================
     帧循环（仅在模块处于激活状态时运行）
     ============================================================ */
  function frame(ts){
    if(!active){ lastTs = ts; requestAnimationFrame(frame); return; }
    const dt = Math.min(0.05, Math.max(0, (ts - lastTs) / 1000));
    lastTs = ts;
    const now = ts / 1000;
    if(state.screen === 'playing'){
      if(state.failing){
        state.failT += dt;
        state.shake = Math.max(0, state.shake * Math.max(0, 1 - dt * 4) - dt * 2);
        updateParticles(dt);
        if(state.failT >= 1.95) enterFailScreen();
      } else {
        state.t += dt;
        state.shake = Math.max(0, state.shake - dt * 50);
        updatePlaying(dt);
        updateParticles(dt);
      }
    } else if(state.screen === 'fail' || state.screen === 'win'){
      state.shake = Math.max(0, state.shake - dt * 50);
      updateParticles(dt);
    }
    render(now);
    requestAnimationFrame(frame);
  }

  /* ============================================================
     Canvas 绘制工具
     ============================================================ */
  function rrPath(x, y, w, h, r){
    r = Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2);
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }
  function fillRR(x, y, w, h, r, fill, stroke, lw){
    rrPath(x, y, w, h, r);
    if(fill){ ctx.fillStyle = fill; ctx.fill(); }
    if(stroke){ ctx.strokeStyle = stroke; ctx.lineWidth = lw || 2.5; ctx.lineJoin = 'round'; ctx.stroke(); }
  }
  function circle(x, y, r, fill, stroke, lw){
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
    if(fill){ ctx.fillStyle = fill; ctx.fill(); }
    if(stroke){ ctx.strokeStyle = stroke; ctx.lineWidth = lw || 2.5; ctx.stroke(); }
  }
  function ellipse(x, y, rx, ry, fill, stroke, lw, rot){
    ctx.beginPath(); ctx.ellipse(x, y, Math.max(0.1, rx), Math.max(0.1, ry), rot || 0, 0, Math.PI * 2);
    if(fill){ ctx.fillStyle = fill; ctx.fill(); }
    if(stroke){ ctx.strokeStyle = stroke; ctx.lineWidth = lw || 2.5; ctx.stroke(); }
  }
  function line(x1, y1, x2, y2, color, lw, cap){
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2);
    ctx.strokeStyle = color; ctx.lineWidth = lw || 3; ctx.lineCap = cap || 'round'; ctx.stroke();
  }
  function text(str, x, y, font, color, align, baseline, strokeColor, strokeW){
    ctx.font = font; ctx.textAlign = align || 'center'; ctx.textBaseline = baseline || 'middle';
    if(strokeColor){ ctx.lineJoin = 'round'; ctx.strokeStyle = strokeColor; ctx.lineWidth = strokeW || 4; ctx.strokeText(str, x, y); }
    ctx.fillStyle = color; ctx.fillText(str, x, y);
  }
  function limb(points, color, width, outline){
    const ol = outline === undefined ? '#14152e' : outline;
    ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    if(ol){
      ctx.beginPath();
      points.forEach((p, i) => i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]));
      ctx.strokeStyle = ol; ctx.lineWidth = width + 5; ctx.stroke();
    }
    ctx.beginPath();
    points.forEach((p, i) => i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]));
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.stroke();
  }
  function drawStar(x, y, r, color){
    ctx.save(); ctx.fillStyle = color; ctx.beginPath();
    for(let i = 0; i < 8; i++){
      const a = i / 8 * Math.PI * 2 - Math.PI / 2;
      const rad = i % 2 === 0 ? r : r * 0.42;
      const px = x + Math.cos(a) * rad, py = y + Math.sin(a) * rad;
      if(i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    }
    ctx.closePath(); ctx.fill(); ctx.restore();
  }
  function drawDropShape(x, y, size, color, alpha, rot){
    ctx.save();
    ctx.translate(x, y); if(rot) ctx.rotate(rot);
    if(alpha !== undefined) ctx.globalAlpha *= alpha;
    ctx.beginPath();
    ctx.moveTo(0, -size * 1.55);
    ctx.bezierCurveTo(size * 0.9, -size * 0.4, size, size * 0.25, 0, size);
    ctx.bezierCurveTo(-size, size * 0.25, -size * 0.9, -size * 0.4, 0, -size * 1.55);
    ctx.closePath(); ctx.fillStyle = color; ctx.fill();
    ctx.restore();
  }
  function hexToRgb(h){
    h = h.replace('#', '');
    if(h.length === 3) h = h.split('').map(c => c + c).join('');
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }
  function mixColor(a, b, t){
    const ca = hexToRgb(a), cb = hexToRgb(b);
    const c = ca.map((v, i) => Math.round(v + (cb[i] - v) * t));
    return 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')';
  }

  function currentDawn(){
    if(state.screen === 'win') return 1;
    if(state.screen === 'fail') return state.failAtDawn || 0;
    if(state.screen === 'playing') return clamp((state.t - 44) / 16, 0, 1) * (state.failing ? 0.85 : 1);
    return 0;
  }

  /* ============================================================
     场景：背景 / 窗户 / 墙面 / 地板
     ============================================================ */
  const WX = 800, WY = 48, WW = 280, WH = 178;

  function drawCurtain(x, y, w, h, right){
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(x, y); ctx.lineTo(x + w, y);
    const seg = 4, step = h / seg;
    for(let i = 0; i < seg; i++){
      const yy = y + i * step;
      const dir = right ? 1 : -1;
      ctx.bezierCurveTo(x + w + dir * 7, yy + step * 0.3, x + w - dir * 5, yy + step * 0.7, x + w + (i % 2 ? 3 : -3), yy + step);
    }
    ctx.lineTo(x, y + h); ctx.closePath();
    const g = ctx.createLinearGradient(x, 0, x + w, 0);
    g.addColorStop(0, '#2f366b'); g.addColorStop(0.5, '#47518f'); g.addColorStop(1, '#2b3263');
    ctx.fillStyle = g; ctx.fill();
    ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.5; ctx.lineJoin = 'round'; ctx.stroke();
    ctx.strokeStyle = 'rgba(18,22,56,.4)'; ctx.lineWidth = 2;
    for(let i = 1; i <= 2; i++){
      const fx = x + w * i / 3;
      ctx.beginPath(); ctx.moveTo(fx, y + 5); ctx.lineTo(fx + (i % 2 ? 2 : -2), y + h - 5); ctx.stroke();
    }
    fillRR(x - 2, y + h * 0.56, w + 4, 9, 4, '#e8b15c', '#14152e', 2);
    ctx.restore();
  }

  function drawWindow(now, dawn){
    // 外框
    ctx.save();
    ctx.shadowColor = 'rgba(120,180,255,' + ((0.35 * (1 - dawn) + 0.2 * dawn).toFixed(3)) + ')';
    ctx.shadowBlur = 26;
    fillRR(WX - 12, WY - 12, WW + 24, WH + 24, 16, '#333c6e', '#14152e', 3);
    ctx.restore();

    // 玻璃内景
    rrPath(WX, WY, WW, WH, 8);
    ctx.save();
    ctx.clip();
    const sky = ctx.createLinearGradient(0, WY, 0, WY + WH);
    sky.addColorStop(0, mixColor('#070d2c', '#36489a', dawn));
    sky.addColorStop(0.55, mixColor('#172759', '#b95f88', dawn));
    sky.addColorStop(1, mixColor('#2f4685', '#ffb062', dawn));
    ctx.fillStyle = sky; ctx.fillRect(WX, WY, WW, WH);

    // 星星
    if(dawn < 0.96){
      const stars = [[26,22,1.4,0.2],[58,44,1.1,1.3],[110,20,1.6,2.4],[150,52,1.0,3.1],[190,28,1.5,4.0],[232,42,1.2,5.2],[252,72,1.0,0.8],[72,74,1.2,2.0],[136,84,1.0,3.7],[64,102,1.1,1.1],[200,98,1.2,4.4],[34,58,0.9,5.6]];
      stars.forEach(s => {
        const a = (0.4 + 0.6 * Math.abs(Math.sin(now * 1.2 + s[3]))) * (1 - dawn);
        ctx.fillStyle = 'rgba(230,240,255,' + a.toFixed(3) + ')';
        ctx.beginPath(); ctx.arc(WX + s[0], WY + s[1], s[2], 0, Math.PI * 2); ctx.fill();
      });
      // 月亮
      const ma = 1 - dawn;
      const mx = WX + WW - 60, my = WY + 46;
      const mg = ctx.createRadialGradient(mx, my, 4, mx, my, 46);
      mg.addColorStop(0, 'rgba(255,245,200,' + (0.5 * ma).toFixed(3) + ')'); mg.addColorStop(1, 'rgba(255,245,200,0)');
      ctx.fillStyle = mg; ctx.beginPath(); ctx.arc(mx, my, 46, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = ma;
      circle(mx, my, 20, '#fff2bf', null);
      circle(mx - 6, my - 4, 4.2, 'rgba(226,206,146,.65)', null);
      circle(mx + 7, my + 5, 3.2, 'rgba(226,206,146,.55)', null);
      ctx.globalAlpha = 1;
    }

    // 太阳
    if(dawn > 0.02){
      const sx = WX + WW * 0.34, sy = WY + WH + 30 - dawn * 96;
      const sg = ctx.createRadialGradient(sx, sy, 4, sx, sy, 96);
      sg.addColorStop(0, 'rgba(255,224,160,' + (0.9 * dawn).toFixed(3) + ')'); sg.addColorStop(1, 'rgba(255,200,120,0)');
      ctx.fillStyle = sg; ctx.beginPath(); ctx.arc(sx, sy, 96, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = Math.min(1, dawn * 1.25);
      circle(sx, sy, 26, '#ffe7a8', null);
      ctx.globalAlpha = 1;
    }

    // 云
    const cloud = (cx, cy, s, alpha) => {
      ctx.fillStyle = 'rgba(205,218,255,' + alpha.toFixed(3) + ')';
      ctx.beginPath();
      ctx.ellipse(cx, cy, 30 * s, 10 * s, 0, 0, Math.PI * 2);
      ctx.ellipse(cx + 22 * s, cy - 6 * s, 22 * s, 11 * s, 0, 0, Math.PI * 2);
      ctx.ellipse(cx - 24 * s, cy + 2 * s, 20 * s, 8 * s, 0, 0, Math.PI * 2);
      ctx.fill();
    };
    cloud(WX + 72 + Math.sin(now * 0.12) * 10, WY + 66, 0.9, 0.15 * (1 - dawn * 0.5));
    cloud(WX + 188 + Math.sin(now * 0.09 + 2) * 12, WY + 100, 0.7, 0.11 * (1 - dawn * 0.4));

    // 城市天际线
    ctx.fillStyle = mixColor('#0a1130', '#3b2a55', dawn * 0.6);
    [[0,38],[20,52],[42,34],[62,60],[86,42],[108,66],[132,40],[154,56],[178,36],[200,62],[224,46],[246,58],[268,42]].forEach(b => {
      ctx.fillRect(WX + b[0], WY + WH - b[1], 18, b[1]);
    });
    ctx.fillStyle = 'rgba(255,210,120,' + (0.75 * (1 - dawn * 0.7)).toFixed(3) + ')';
    [[8,34],[28,44],[48,28],[70,52],[94,36],[116,58],[142,34],[164,48],[186,30],[210,54],[234,40],[256,50]].forEach(w => {
      ctx.fillRect(WX + w[0], WY + w[1], 4, 5);
    });
    ctx.restore();

    // 窗棂
    ctx.fillStyle = '#333c6e'; ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.5;
    ctx.fillRect(WX + WW / 2 - 4, WY, 8, WH); ctx.strokeRect(WX + WW / 2 - 4, WY, 8, WH);
    ctx.fillRect(WX, WY + WH * 0.46, WW, 7); ctx.strokeRect(WX, WY + WH * 0.46, WW, 7);
    rrPath(WX, WY, WW, WH, 8); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 3; ctx.stroke();

    // 窗台 & 小盆栽
    fillRR(WX - 20, WY + WH + 4, WW + 40, 14, 5, '#3e4a82', '#14152e', 3);
    fillRR(WX + 14, WY + WH - 20, 26, 26, 5, '#c9745b', '#14152e', 2.5);
    ellipse(WX + 27, WY + WH - 26, 17, 12, '#4fae7a', '#14152e', 2.5);
    ellipse(WX + 17, WY + WH - 30, 9, 7, '#6fcf99', '#14152e', 2.2);
    ellipse(WX + 38, WY + WH - 31, 9, 7, '#3f9870', '#14152e', 2.2);

    // 窗帘
    drawCurtain(WX - 30, WY - 18, 46, WH + 34, false);
    drawCurtain(WX + WW - 16, WY - 18, 46, WH + 34, true);
  }

  function drawWallClock(cx, cy, r, t){
    circle(cx, cy, r + 5, '#2c3564', '#14152e', 3);
    circle(cx, cy, r, '#f6f0df', '#14152e', 2.5);
    for(let i = 0; i < 12; i++){
      const a = i / 12 * Math.PI * 2;
      const r1 = i % 3 === 0 ? r - 10 : r - 6;
      line(cx + Math.sin(a) * (r - 3), cy - Math.cos(a) * (r - 3), cx + Math.sin(a) * r1, cy - Math.cos(a) * r1, i % 3 === 0 ? '#2a2748' : '#8b84a0', i % 3 === 0 ? 2.5 : 1.5);
    }
    const frac = clamp(t / GAME_DURATION, 0, 1);
    const hours = 2 + 4 * frac;
    const ha = (hours % 12) / 12 * Math.PI * 2;
    const ma = ((hours * 60) % 60) / 60 * Math.PI * 2;
    line(cx, cy, cx + Math.sin(ha) * (r * 0.46), cy - Math.cos(ha) * (r * 0.46), '#2a2748', 4);
    line(cx, cy, cx + Math.sin(ma) * (r * 0.66), cy - Math.cos(ma) * (r * 0.66), '#2a2748', 2.8);
    circle(cx, cy, 3.5, '#e0637a', '#14152e', 1.5);
  }

  function drawWallDecor(now, t){
    // 彩灯串
    ctx.strokeStyle = 'rgba(16,20,48,.9)'; ctx.lineWidth = 2;
    ctx.beginPath();
    for(let i = 0; i <= 48; i++){
      const p = i / 48, x = p * W, y = 14 + Math.sin(p * Math.PI) * 11 + Math.sin(p * Math.PI * 3) * 2;
      if(i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    }
    ctx.stroke();
    const bulbCols = ['#ffd27a', '#8fe6ff', '#ff9bc2'];
    for(let i = 0; i < 25; i++){
      const p = (i + 0.5) / 25, x = p * W, y = 14 + Math.sin(p * Math.PI) * 11 + Math.sin(p * Math.PI * 3) * 2 + 6;
      const col = bulbCols[i % 3];
      const glow = 0.55 + 0.35 * Math.sin(now * 1.8 + i * 1.3);
      ctx.save(); ctx.shadowColor = col; ctx.shadowBlur = 12 * glow;
      circle(x, y + 3, 3.8, col, null); ctx.restore();
      ctx.fillStyle = '#1a2145'; ctx.fillRect(x - 2, y - 3, 4, 5);
    }

    // 404 门牌（游戏中会被 HUD 挡住，只在菜单展示）
    if(state.screen !== 'playing'){
      fillRR(84, 52, 252, 50, 12, '#5d4672', '#14152e', 3);
      fillRR(90, 56, 240, 42, 9, null, 'rgba(255,220,170,.22)', 2);
      text('404 四人间', 210, 78, '900 25px ' + FONT, '#ffebc7');
    }

    // 四位室友头像：囧 / 强 / 胖 / 王
    const names = ['囧', '强', '胖', '王'];
    const cols = ['#ffd166', '#7fe0ff', '#ff9bb5', '#b9a8ff'];
    names.forEach((n, i) => {
      const x = 122 + i * 52, y = 126;
      circle(x, y, 16, cols[i], '#14152e', 2.5);
      text(n, x, y + 1, '900 15px ' + FONT, '#231d3a');
    });

    // 置物架
    fillRR(352, 118, 318, 10, 4, '#5b456f', '#14152e', 2.5);
    line(380, 128, 380, 142, '#4a3960', 5); line(380, 142, 396, 128, '#4a3960', 5);
    line(642, 128, 642, 142, '#4a3960', 5); line(642, 142, 626, 128, '#4a3960', 5);

    // 四个马克杯（代表四人间）
    const mugCols = ['#5fd0c4', '#ff8fa8', '#ffc766', '#a796ff'];
    for(let i = 0; i < 4; i++){
      const x = 368 + i * 46, y = 84;
      ctx.beginPath(); ctx.arc(x + 24, y + 20, 8, -Math.PI / 2, Math.PI / 2); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 5.5; ctx.stroke();
      ctx.beginPath(); ctx.arc(x + 24, y + 20, 8, -Math.PI / 2, Math.PI / 2); ctx.strokeStyle = mugCols[i]; ctx.lineWidth = 2.6; ctx.stroke();
      fillRR(x, y + 6, 24, 28, 5, mugCols[i], '#14152e', 2.5);
      ellipse(x + 12, y + 8, 11, 3.5, '#e9f4ff', '#14152e', 2);
      if(i === 0){
        ctx.strokeStyle = 'rgba(230,240,255,.35)'; ctx.lineWidth = 2.2; ctx.lineCap = 'round';
        for(let k = 0; k < 2; k++){
          const bx = x + 8 + k * 8, by = y - 2;
          ctx.beginPath(); ctx.moveTo(bx, by);
          ctx.bezierCurveTo(bx - 4 + Math.sin(now * 2 + k) * 3, by - 8, bx + 4, by - 14, bx + Math.sin(now * 2 + k) * 2, by - 20);
          ctx.stroke();
        }
      }
    }
    // 书 & 小盆栽 & 小相框
    fillRR(556, 96, 36, 7, 2, '#ff8f6b', '#14152e', 2);
    fillRR(560, 103, 32, 7, 2, '#7fe0ff', '#14152e', 2);
    fillRR(557, 110, 36, 8, 2, '#ffd166', '#14152e', 2);
    fillRR(604, 100, 26, 18, 4, '#c9745b', '#14152e', 2.2);
    ellipse(617, 94, 12, 10, '#5bb885', '#14152e', 2.2);
    ellipse(608, 92, 8, 7, '#6fcf99', '#14152e', 2.2);
    ellipse(626, 92, 8, 7, '#4aa574', '#14152e', 2.2);
    fillRR(638, 88, 24, 30, 3, '#f1e4c8', '#14152e', 2.2);
    fillRR(642, 92, 16, 17, 2, '#7f9ae0', null);
    circle(646, 97, 2, '#ffe08c', null);

    // 挂钟
    drawWallClock(720, 110, 33, t);

    // 右侧海报
    ctx.save();
    ctx.translate(1162, 144); ctx.rotate(0.04);
    fillRR(-62, -62, 124, 124, 6, '#f2e6cf', '#14152e', 3);
    ctx.fillStyle = 'rgba(255,225,150,.75)'; ctx.fillRect(-34, -70, 28, 13); ctx.fillRect(10, -70, 28, 13);
    text('拒绝熬夜', 0, -24, '900 23px ' + FONT, '#2a2748');
    text('NO LATE NIGHT', 0, 0, '800 9px ' + FONT, '#7c6f8f');
    circle(-22, 32, 14, '#ffd166', '#14152e', 2.2);
    circle(-15, 28, 11, '#f2e6cf', null);
    text('早八人', 26, 30, '800 14px ' + FONT, '#e0637a');
    text('早八魂', 26, 48, '800 14px ' + FONT, '#e0637a');
    ctx.restore();
  }

  function drawFloor(now, dawn){
    // 踢脚线
    ctx.fillStyle = '#111630'; ctx.fillRect(0, 616, W, 14);
    ctx.fillStyle = '#2a3566'; ctx.fillRect(0, 616, W, 3);
    // 地板
    const g = ctx.createLinearGradient(0, 630, 0, H);
    g.addColorStop(0, mixColor('#2e264c', '#4a3258', dawn * 0.5));
    g.addColorStop(1, '#191630');
    ctx.fillStyle = g; ctx.fillRect(0, 630, W, 90);
    ctx.strokeStyle = 'rgba(10,10,26,.35)'; ctx.lineWidth = 2;
    [652, 680, 710].forEach(y => { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); });
    ctx.strokeStyle = 'rgba(255,255,255,.035)'; ctx.lineWidth = 1.5;
    [650, 678, 708].forEach(y => { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); });
    ctx.strokeStyle = 'rgba(10,10,26,.3)'; ctx.lineWidth = 2;
    [[180,652,680],[520,652,680],[940,652,680],[360,680,710],[760,680,710],[1120,680,710],[100,710,740],[620,710,740],[1040,710,740]].forEach(s => {
      ctx.beginPath(); ctx.moveTo(s[0], s[1]); ctx.lineTo(s[0], s[2]); ctx.stroke();
    });
    // 地上的月光 / 晨光
    ctx.save(); ctx.globalCompositeOperation = 'lighter';
    ctx.fillStyle = 'rgba(120,170,255,' + (0.05 * (1 - dawn)).toFixed(3) + ')';
    ctx.beginPath(); ctx.moveTo(800, 632); ctx.lineTo(1080, 632); ctx.lineTo(1180, 720); ctx.lineTo(640, 720); ctx.closePath(); ctx.fill();
    ctx.fillStyle = 'rgba(255,170,100,' + (0.09 * dawn).toFixed(3) + ')';
    ctx.beginPath(); ctx.moveTo(760, 632); ctx.lineTo(1080, 632); ctx.lineTo(1200, 720); ctx.lineTo(520, 720); ctx.closePath(); ctx.fill();
    ctx.restore();
    // 地毯
    ellipse(505, 678, 240, 34, '#3c2d61', '#14152e', 3);
    ellipse(505, 678, 190, 23, null, 'rgba(160,130,230,.35)', 3);
    ellipse(505, 678, 110, 12, 'rgba(111,227,255,.06)', null);
    ctx.strokeStyle = '#6a5899'; ctx.lineWidth = 2.5; ctx.lineCap = 'round';
    for(let i = -5; i <= 5; i++){
      const x = 505 + i * 22;
      ctx.beginPath(); ctx.moveTo(x, 709 - Math.abs(i) * 0.5); ctx.lineTo(x + (i < 0 ? -4 : 4), 716); ctx.stroke();
    }
  }

  function drawBackdrop(now, dawn, t){
    // 墙面
    const g = ctx.createLinearGradient(0, 0, 0, 630);
    g.addColorStop(0, mixColor('#141b3d', '#3d3a72', dawn * 0.25));
    g.addColorStop(0.65, '#1e274f');
    g.addColorStop(1, '#252e5c');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, 630);
    // 天花板横梁
    ctx.fillStyle = '#0c1028'; ctx.fillRect(0, 0, W, 26);
    ctx.fillStyle = '#1c2447'; ctx.fillRect(0, 24, W, 5);
    // 窗户
    drawWindow(now, dawn);
    // 窗光柱
    ctx.save(); ctx.globalCompositeOperation = 'lighter';
    const shaft = ctx.createLinearGradient(850, 100, 650, 640);
    shaft.addColorStop(0, 'rgba(130,180,255,' + (0.12 * (1 - dawn)).toFixed(3) + ')');
    shaft.addColorStop(1, 'rgba(130,180,255,0)');
    ctx.fillStyle = shaft;
    ctx.beginPath(); ctx.moveTo(808, 232); ctx.lineTo(1076, 232); ctx.lineTo(900, 660); ctx.lineTo(560, 660); ctx.closePath(); ctx.fill();
    ctx.restore();
    // 墙面装饰
    drawWallDecor(now, t);
    // 地板
    drawFloor(now, dawn);
  }

  /* ============================================================
     右侧床位（熟睡的室友小胖）
     ============================================================ */
  function drawRightLoft(now, dawn){
    // 床下阴影
    fillRR(742, 366, 470, 264, 10, 'rgba(8,10,26,.45)', null);

    // 立柱
    fillRR(726, 254, 16, 378, 5, '#4d3a63', '#14152e', 3);
    fillRR(1210, 254, 16, 378, 5, '#4d3a63', '#14152e', 3);
    fillRR(731, 262, 4, 360, 2, 'rgba(255,220,190,.12)', null);
    // 护栏
    fillRR(726, 256, 500, 13, 6, '#6a4b70', '#14152e', 2.8);
    line(740, 258.5, 1214, 258.5, 'rgba(160,130,180,.5)', 2);
    for(let i = 0; i < 7; i++){
      const x = 772 + i * 64;
      fillRR(x, 266, 8, 58, 4, '#5b4268', '#14152e', 2.2);
    }
    // 床板
    fillRR(720, 352, 512, 18, 7, '#604468', '#14152e', 3);
    // 床垫
    fillRR(738, 320, 478, 34, 10, '#bfc9ee', '#14152e', 2.8);
    line(752, 330, 1200, 330, 'rgba(120,135,195,.35)', 2);
    // 枕头
    fillRR(1082, 296, 118, 38, 16, '#eef2ff', '#14152e', 2.8);
    line(1100, 310, 1170, 308, 'rgba(130,145,200,.5)', 2.5);

    // 熟睡的小胖
    const breathe = Math.sin(now * 1.3) * 2.2;
    // 头
    circle(1122, 306, 25, '#f2c39d', '#14152e', 2.8);
    ctx.beginPath();
    ctx.arc(1122, 306, 26, Math.PI * 0.95, Math.PI * 1.95);
    ctx.quadraticCurveTo(1132, 286, 1096, 300);
    ctx.closePath();
    ctx.fillStyle = '#231d3b'; ctx.fill(); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.5; ctx.lineJoin = 'round'; ctx.stroke();
    // 闭眼 & 小嘴
    ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.2; ctx.lineCap = 'round';
    ctx.beginPath(); ctx.arc(1113, 308, 4, Math.PI * 0.15, Math.PI * 0.85); ctx.stroke();
    ctx.beginPath(); ctx.arc(1127, 308, 4, Math.PI * 0.15, Math.PI * 0.85); ctx.stroke();
    ctx.beginPath(); ctx.arc(1120, 318, 3.4, Math.PI * 0.15, Math.PI * 0.85); ctx.stroke();
    ellipse(1105, 314, 4.2, 2.6, 'rgba(255,130,140,.5)', null);

    // 星星被子
    ctx.beginPath();
    ctx.moveTo(760, 350);
    ctx.bezierCurveTo(748, 316, 790, 296 + breathe, 850, 296 + breathe);
    ctx.bezierCurveTo(900, 276 + breathe, 970, 278 + breathe, 1020, 294 + breathe);
    ctx.bezierCurveTo(1050, 288 + breathe, 1082, 302 + breathe, 1100, 320 + breathe * 0.5);
    ctx.bezierCurveTo(1112, 330, 1100, 350, 1070, 352);
    ctx.closePath();
    const bg = ctx.createLinearGradient(0, 280, 0, 355);
    bg.addColorStop(0, '#8b74d8'); bg.addColorStop(1, '#6a55b8');
    ctx.fillStyle = bg; ctx.fill();
    ctx.strokeStyle = '#14152e'; ctx.lineWidth = 3; ctx.lineJoin = 'round'; ctx.stroke();
    ctx.save(); ctx.clip();
    [[810,316,3],[860,304,2.5],[905,292,3],[950,310,2.5],[995,296,3],[1040,318,2.5],[790,338,2.5],[880,332,2],[1000,334,3]].forEach(s => drawStar(s[0], s[1], s[2], 'rgba(255,230,150,.72)'));
    ctx.strokeStyle = 'rgba(255,255,255,.14)'; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.moveTo(840, 296); ctx.bezierCurveTo(832, 310, 842, 330, 836, 348); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(960, 286); ctx.bezierCurveTo(972, 304, 956, 326, 964, 346); ctx.stroke();
    ctx.restore();

    // 小熊玩偶
    circle(1062, 318, 12, '#d9a066', '#14152e', 2.2);
    circle(1054, 309, 4.5, '#d9a066', '#14152e', 2);
    circle(1070, 309, 4.5, '#d9a066', '#14152e', 2);
    circle(1059, 318, 1.6, '#14152e', null);
    circle(1066, 318, 1.6, '#14152e', null);

    // Zzz
    for(let i = 0; i < 3; i++){
      const ph = (now * 0.32 + i / 3) % 1;
      const alpha = Math.sin(ph * Math.PI) * 0.85;
      const zx = 1146 + ph * 26 + i * 2, zy = 282 - ph * 46;
      ctx.save(); ctx.globalAlpha = alpha; ctx.translate(zx, zy); ctx.rotate(-0.15);
      text('Z', 0, 0, '900 ' + (13 + ph * 13).toFixed(0) + 'px ' + FONT, '#c9d4ff');
      ctx.restore();
    }

    // 右侧书桌
    fillRR(770, 522, 410, 13, 5, '#6e4f68', '#14152e', 3);
    fillRR(772, 535, 13, 95, 4, '#553c5c', '#14152e', 2.5);
    fillRR(1088, 535, 92, 64, 5, '#5b4263', '#14152e', 2.5);
    line(1098, 566, 1170, 566, '#14152e', 2.2);
    fillRR(1116, 556, 26, 5, 2.5, '#e8b15c', null);
    fillRR(1116, 576, 26, 5, 2.5, '#e8b15c', null);
    // 合上的笔记本、书、杯子
    fillRR(842, 506, 92, 14, 5, '#454e7c', '#14152e', 2.5);
    fillRR(846, 502, 84, 6, 3, '#5b66a0', '#14152e', 2.2);
    circle(884, 513, 3, '#8fe6ff', null);
    fillRR(962, 508, 52, 7, 2, '#ff8f6b', '#14152e', 2);
    fillRR(966, 500, 44, 8, 2, '#7fe0ff', '#14152e', 2);
    ctx.beginPath(); ctx.arc(1062, 510, 7, -Math.PI / 2, Math.PI / 2); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 4.5; ctx.stroke();
    fillRR(1036, 498, 24, 24, 5, '#ffd166', '#14152e', 2.3);
    // 桌下收纳箱
    fillRR(804, 578, 66, 50, 6, '#4b5b8f', '#14152e', 2.5);
    fillRR(812, 590, 50, 5, 2, 'rgba(255,255,255,.25)', null);
    fillRR(882, 590, 58, 38, 6, '#7b5a88', '#14152e', 2.5);
    fillRR(890, 600, 42, 5, 2, 'rgba(255,255,255,.22)', null);
    // 小凳子
    fillRR(988, 566, 56, 9, 4, '#8b6a88', '#14152e', 2.3);
    line(996, 575, 992, 626, '#6e5270', 5); line(1036, 575, 1040, 626, '#6e5270', 5);
  }

  /* ============================================================
     主角床位：室友阿强 + 书桌 + 床铺 + 囧哥
     ============================================================ */
  function drawRoommate(now){
    const inGame = (state.screen === 'playing' || state.screen === 'fail');
    const alert = inGame ? state.alert : 0;
    const a = clamp(alert / 100, 0, 1);
    const failed = inGame && state.failed && (state.screen === 'fail' || state.failing);

    // 椅子阴影
    ellipse(306, 634, 64, 9, 'rgba(6,8,20,.45)', null);
    // 椅子靠背
    fillRR(238, 438, 24, 106, 10, '#3f4d82', '#14152e', 2.8);
    fillRR(243, 444, 7, 88, 3.5, 'rgba(160,190,255,.18)', null);
    // 椅座
    fillRR(250, 538, 112, 18, 8, '#4a5a92', '#14152e', 2.8);
    fillRR(255, 541, 100, 4, 2, 'rgba(180,205,255,.2)', null);
    // 椅子腿 & 轮子
    fillRR(299, 556, 14, 58, 4, '#2f3760', '#14152e', 2.4);
    limb([[306, 612], [264, 628]], '#2f3760', 6);
    limb([[306, 612], [348, 628]], '#2f3760', 6);
    limb([[306, 612], [306, 632]], '#2f3760', 5);
    circle(264, 630, 7, '#1d2346', '#14152e', 2);
    circle(348, 630, 7, '#1d2346', '#14152e', 2);
    circle(306, 633, 7, '#1d2346', '#14152e', 2);

    // 双腿
    limb([[300, 530], [388, 548], [396, 610]], '#313f6e', 24);
    ellipse(412, 620, 24, 11, '#d8d3ee', '#14152e', 2.4);
    limb([[308, 528], [400, 538], [410, 606]], '#3b4c82', 26);
    ellipse(428, 616, 26, 12, '#efecfa', '#14152e', 2.6);

    // 身体（连帽卫衣）
    const lean = failed ? -10 : lerp(0, -6, a);
    const shx = 330 + lean, shy = failed ? 450 : 456;
    limb([[308, 526], [318, 494], [shx, shy]], '#df9558', 52);
    // 衣服细节
    ctx.strokeStyle = '#9a5728'; ctx.lineWidth = 2.6; ctx.lineCap = 'round';
    ctx.beginPath(); ctx.moveTo(shx - 6, shy + 30); ctx.quadraticCurveTo(shx + 10, shy + 40, shx + 24, shy + 28); ctx.stroke();
    ctx.strokeStyle = '#ffe1b8'; ctx.lineWidth = 2.2;
    ctx.beginPath(); ctx.moveTo(shx + 6, shy + 2); ctx.lineTo(shx + 8, shy + 22); ctx.moveTo(shx + 16, shy); ctx.lineTo(shx + 17, shy + 20); ctx.stroke();

    // 连帽
    ellipse(shx - 9, shy - 8, 20, 15, '#c97d45', '#14152e', 2.8);

    // 打字的手臂 / 失败时指着床
    const typeAmp = (!failed && a < 0.25) ? 1 : 0;
    const bob = Math.sin(now * 11) * 3 * typeAmp;
    if(!failed){
      limb([[shx + 6, shy + 8], [386, 482], [424, 470 - bob]], '#c9824a', 14);
      circle(428, 469 - bob, 7.5, '#f2c39d', '#14152e', 2.2);
      limb([[shx + 4, shy + 16], [378, 494], [414, 478 + bob]], '#df9558', 16);
      circle(418, 477 + bob, 8, '#f2c39d', '#14152e', 2.2);
    } else {
      limb([[shx + 2, shy + 10], [288, 432], [260, 372]], '#df9558', 15);
      circle(258, 366, 9, '#f2c39d', '#14152e', 2.4);
      limb([[258, 362], [251, 344]], '#f2c39d', 6, '#14152e');
    }

    // 头部
    const hx = failed ? 336 : lerp(351, 339, smooth(0.15, 0.7, a));
    const hy = failed ? 395 : lerp(416, 398, smooth(0.15, 0.7, a));
    const bobHead = Math.sin(now * 4.2) * 1.5 * typeAmp;
    const HHX = hx, HHY = hy + bobHead;

    // 后发
    circle(HHX - 4, HHY - 7, 29, '#221d3b', '#14152e', 2.8);
    // 脸
    circle(HHX + 2, HHY + 2, 25, '#f2c39d', '#14152e', 2.8);
    // 刘海
    ctx.beginPath();
    ctx.moveTo(HHX - 25, HHY - 4);
    ctx.quadraticCurveTo(HHX - 22, HHY - 30, HHX + 8, HHY - 26);
    ctx.quadraticCurveTo(HHX + 24, HHY - 24, HHX + 26, HHY - 6);
    ctx.quadraticCurveTo(HHX + 14, HHY - 14, HHX + 4, HHY - 9);
    ctx.quadraticCurveTo(HHX - 8, HHY - 16, HHX - 16, HHY - 8);
    ctx.quadraticCurveTo(HHX - 20, HHY - 4, HHX - 25, HHY - 4);
    ctx.closePath(); ctx.fillStyle = '#221d3b'; ctx.fill();
    ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.4; ctx.lineJoin = 'round'; ctx.stroke();
    // 耳朵
    circle(HHX - 20, HHY + 4, 6.5, '#f2c39d', '#14152e', 2.2);

    // 眼睛与眼镜
    const lx = HHX + 7, rx = HHX + 19, ey = HHY + 1;
    const look = smooth(0.18, 0.55, a);
    const pdx = -2.3 * look, pdy = -2.3 * look;
    const eyeR = failed ? 3.2 : (a > 0.5 ? 3.4 : 2.6);
    // 镜片
    ctx.save();
    if(a > 0.5 || failed){ ctx.shadowColor = '#dff4ff'; ctx.shadowBlur = 8; }
    circle(lx, ey, 8, 'rgba(255,255,255,.55)', '#1d2348', 2.4);
    circle(rx, ey, 8, 'rgba(255,255,255,.55)', '#1d2348', 2.4);
    ctx.restore();
    line(lx + 8, ey, rx - 8, ey, '#1d2348', 2.2);
    line(lx - 8, ey - 1, HHX - 18, ey + 1, '#1d2348', 2.2);
    // 瞳孔
    circle(lx + pdx, ey + pdy, eyeR, failed ? '#ff3d6e' : '#1b1736', null);
    circle(rx + pdx, ey + pdy, eyeR, failed ? '#ff3d6e' : '#1b1736', null);

    // 眉毛
    ctx.strokeStyle = '#14152e'; ctx.lineWidth = 3; ctx.lineCap = 'round';
    ctx.beginPath(); ctx.moveTo(lx - 7, ey - 10 - look * 2); ctx.lineTo(lx + 5, ey - 9 + (failed ? 4 : 0)); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(rx + 7, ey - 10 - look * 2); ctx.lineTo(rx - 5, ey - 9 + (failed ? 4 : 0)); ctx.stroke();

    // 腮红
    ellipse(lx - 6, ey + 11, 4.5, 2.8, 'rgba(255,130,140,.36)', null);

    // 嘴
    const mx = HHX + 13, my = HHY + 15;
    if(failed){
      ellipse(mx, my + 2, 9.5, 8.5, '#3a1522', '#14152e', 2.6);
      fillRR(mx - 6, my - 4, 12, 4, 2, '#ffffff', null);
      ellipse(mx, my + 5.5, 4.5, 2.6, '#ff8f96', null);
    } else if(a > 0.56){
      ellipse(mx, my + 1, 5.8, 6.8, '#4a1f2a', '#14152e', 2.4);
      ellipse(mx, my + 3.5, 3, 1.8, '#ff8f96', null);
    } else if(a > 0.2){
      ellipse(mx, my, 3.8, 4.8, '#4a1f2a', '#14152e', 2.2);
    } else {
      ctx.strokeStyle = '#2a1d2e'; ctx.lineWidth = 2.5; ctx.lineCap = 'round';
      ctx.beginPath(); ctx.moveTo(mx - 5, my - 1); ctx.quadraticCurveTo(mx, my + 4, mx + 5, my - 1); ctx.stroke();
    }

    // 冷汗
    if(a > 0.46 && !failed){
      const ph = (now * 1.2) % 1;
      drawDropShape(HHX + 33, HHY - 20 + ph * 20, 4, '#8fe6ff', 0.85);
      drawDropShape(HHX - 34, HHY - 16 + ((now * 0.9 + 0.4) % 1) * 16, 3.2, '#8fe6ff', 0.7);
    }

    // 头顶的“？”与“！”
    if(!failed){
      if(a >= 0.2 && a < 0.58){
        const fy = HHY - 40 + Math.sin(now * 3.5) * 3;
        text('?', HHX + 40, fy, '900 36px ' + FONT, '#ffd166', 'center', 'middle', '#14152e', 7);
      } else if(a >= 0.58){
        const fy = HHY - 42 + Math.sin(now * 9) * 2;
        text('!', HHX + 40, fy, '900 44px ' + FONT, '#ff5d7a', 'center', 'middle', '#14152e', 8);
      }
    }
  }

  function drawUnderBedGlow(now){
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';
    const flick = 0.94 + 0.06 * Math.sin(now * 6.3) + 0.02 * Math.sin(now * 17);
    let g = ctx.createRadialGradient(584, 440, 8, 584, 440, 210);
    g.addColorStop(0, 'rgba(255,196,110,' + (0.4 * flick).toFixed(3) + ')');
    g.addColorStop(0.45, 'rgba(255,165,80,' + (0.15 * flick).toFixed(3) + ')');
    g.addColorStop(1, 'rgba(255,165,80,0)');
    ctx.fillStyle = g; ctx.fillRect(300, 330, 620, 310);
    g = ctx.createRadialGradient(518, 432, 6, 518, 432, 140);
    g.addColorStop(0, 'rgba(100,210,255,.26)'); g.addColorStop(1, 'rgba(100,210,255,0)');
    ctx.fillStyle = g; ctx.fillRect(360, 330, 360, 280);
    ctx.restore();
  }

  function drawLadder(){
    limb([[654, 336], [674, 630]], '#8a6480', 7);
    limb([[690, 336], [710, 630]], '#8a6480', 7);
    for(let i = 0; i < 7; i++){
      const p = 0.12 + i * 0.125;
      const x1 = 654 + 20 * p, y1 = 336 + 294 * p;
      const x2 = 690 + 20 * p, y2 = 336 + 294 * p;
      limb([[x1, y1], [x2, y2]], '#a07a94', 6);
    }
  }

  function drawMainLoft(now, dawn){
    // 床下暗部
    const ug = ctx.createLinearGradient(0, 344, 0, 630);
    ug.addColorStop(0, 'rgba(8,10,26,.62)'); ug.addColorStop(1, 'rgba(10,12,32,.3)');
    fillRR(66, 344, 588, 286, 8, ug, null);

    // 桌腿 / 抽屉
    fillRR(108, 494, 14, 136, 4, '#563c53', '#14152e', 2.5);
    fillRR(468, 494, 144, 66, 6, '#68495d', '#14152e', 2.8);
    line(470, 527, 610, 527, '#14152e', 2.2);
    fillRR(522, 506, 36, 5, 2.5, '#e8b15c', '#14152e', 1.8);
    fillRR(522, 539, 36, 5, 2.5, '#e8b15c', '#14152e', 1.8);
    // 桌面
    fillRR(100, 480, 516, 14, 6, '#7c596d', '#14152e', 3);
    fillRR(106, 483, 504, 4, 2, 'rgba(255,220,190,.22)', null);

    // 书堆 & 马克杯
    fillRR(132, 472, 52, 8, 2.5, '#ffd166', '#14152e', 2.2);
    fillRR(136, 464, 56, 8, 2.5, '#ff8f6b', '#14152e', 2.2);
    fillRR(142, 456, 50, 8, 2.5, '#7fe0ff', '#14152e', 2.2);
    ctx.beginPath(); ctx.arc(236, 466, 7, -Math.PI / 2, Math.PI / 2); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 5; ctx.stroke();
    fillRR(204, 452, 24, 28, 5, '#a796ff', '#14152e', 2.3);
    if(state.screen === 'idle' || (!state.event && state.alert < 35)){
      ctx.strokeStyle = 'rgba(230,240,255,.32)'; ctx.lineWidth = 2; ctx.lineCap = 'round';
      for(let k = 0; k < 2; k++){
        const bx = 212 + k * 8, by = 448;
        ctx.beginPath(); ctx.moveTo(bx, by);
        ctx.bezierCurveTo(bx - 4 + Math.sin(now * 2 + k) * 3, by - 7, bx + 4, by - 13, bx + Math.sin(now * 2 + k) * 2, by - 19);
        ctx.stroke();
      }
    }

    // 笔记本电脑
    fillRR(430, 468, 122, 12, 4, '#3c456f', '#14152e', 2.5);
    for(let i = 0; i < 5; i++){
      const kx = 446 + i * 12;
      ctx.strokeStyle = 'rgba(180,205,255,.25)'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(kx, 472); ctx.lineTo(kx + 20, 472); ctx.stroke();
    }
    ctx.beginPath();
    ctx.moveTo(548, 470); ctx.lineTo(570, 470); ctx.lineTo(552, 386); ctx.lineTo(526, 386); ctx.closePath();
    ctx.fillStyle = '#202850'; ctx.fill(); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.8; ctx.lineJoin = 'round'; ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(549, 465); ctx.lineTo(564, 465); ctx.lineTo(548, 391); ctx.lineTo(531, 391); ctx.closePath();
    const sg = ctx.createLinearGradient(0, 391, 0, 465);
    sg.addColorStop(0, '#a6f1ff'); sg.addColorStop(1, '#4a9dff');
    ctx.fillStyle = sg; ctx.fill();
    ctx.strokeStyle = 'rgba(10,40,80,.45)'; ctx.lineWidth = 2;
    [[534,405,544],[532,416,548],[536,427,542],[533,438,549],[535,449,545]].forEach(c => {
      ctx.beginPath(); ctx.moveTo(c[0], c[1]); ctx.lineTo(c[2], c[1]); ctx.stroke();
    });

    // 台灯
    ellipse(590, 478, 21, 7, '#e8b15c', '#14152e', 2.4);
    limb([[592, 474], [610, 438], [590, 414]], '#d9a557', 5.5);
    ctx.beginPath(); ctx.moveTo(568, 420); ctx.lineTo(614, 402); ctx.lineTo(622, 424); ctx.lineTo(578, 440); ctx.closePath();
    ctx.fillStyle = '#ffcf7a'; ctx.fill(); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.6; ctx.lineJoin = 'round'; ctx.stroke();
    ellipse(598, 431, 9, 4.5, '#fff3c4', null, 0, 0.5);

    // 室友阿强
    drawRoommate(now);
    // 灯光
    drawUnderBedGlow(now);
    // 梯子
    drawLadder();

    // 床架立柱
    fillRR(50, 144, 18, 486, 6, '#5b4166', '#14152e', 3);
    fillRR(55, 150, 5, 470, 2.5, 'rgba(255,220,190,.16)', null);
    fillRR(632, 144, 18, 486, 6, '#5b4166', '#14152e', 3);
    fillRR(637, 150, 5, 470, 2.5, 'rgba(255,220,190,.12)', null);
    // 上护栏
    fillRR(50, 156, 600, 14, 7, '#6a4b70', '#14152e', 3);
    fillRR(60, 159, 580, 3, 1.5, 'rgba(255,225,195,.22)', null);
    circle(59, 144, 11, '#7a587e', '#14152e', 2.8);
    circle(641, 144, 11, '#7a587e', '#14152e', 2.8);
    [96, 118, 140].forEach(x => fillRR(x, 170, 7, 118, 3.5, '#5b4166', '#14152e', 2.2));
    [556, 578, 600].forEach(x => fillRR(x, 170, 7, 118, 3.5, '#5b4166', '#14152e', 2.2));
    // 挂在护栏上的姓名牌
    line(430, 170, 430, 188, '#d8b37a', 2.5);
    circle(430, 202, 15, '#ffd166', '#14152e', 2.5);
    text('囧', 430, 203, '900 15px ' + FONT, '#2a2340');

    // 床板
    fillRR(40, 326, 620, 18, 8, '#6a4b70', '#14152e', 3);
    fillRR(50, 329, 600, 4, 2, 'rgba(255,225,195,.2)', null);
    // 床垫
    fillRR(58, 284, 586, 44, 12, '#bcc7ea', '#14152e', 2.8);
    line(72, 296, 636, 296, 'rgba(120,135,195,.4)', 2);
    // 枕头
    fillRR(92, 242, 186, 58, 24, '#eef2ff', '#14152e', 2.8);
    ctx.strokeStyle = 'rgba(140,155,210,.5)'; ctx.lineWidth = 2.5;
    ctx.beginPath(); ctx.moveTo(112, 256); ctx.quadraticCurveTo(130, 278, 114, 290); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(252, 254); ctx.quadraticCurveTo(244, 272, 258, 288); ctx.stroke();

    // 主角
    drawProtagonist(now, dawn);
  }

  /* ---------------- 主角表情 ---------------- */
  function protagonistExpr(){
    if(state.screen === 'win') return 'win';
    if(state.screen === 'fail' || state.failed) return 'dead';
    if(state.screen !== 'playing') return 'calm';
    const t = state.t;
    if(state.fx.pantUntil > t) return 'pant';
    const ev = state.event;
    if(ev){
      if(ev.type === 'leak') return 'leak';
      if(ev.type === 'water') return ev.stage === 1 ? 'grit' : 'panic';
    }
    if(state.fx.tissueUntil > t || state.fx.earbudOffUntil > t) return 'relief';
    if(state.alert > 80) return 'nervous';
    return 'calm';
  }

  function drawProtagonist(now, dawn){
    const t = state.t;
    const playing = state.screen === 'playing';
    const panting = playing && state.fx.pantUntil > t;
    const tissueShaking = playing && state.fx.tissueShakeUntil > t;
    const expr = protagonistExpr();
    const b = Math.sin(now * 1.7) * 2 + (panting ? Math.sin(now * 24) * 4 : 0);

    // ---------- 被子 ----------
    const blanketPath = () => {
      ctx.beginPath();
      ctx.moveTo(250, 326);
      ctx.bezierCurveTo(246, 296, 276, 278, 312, 272 + b * 0.25);
      ctx.bezierCurveTo(350, 242 + b, 414, 238 + b, 450, 255 + b * 0.6);
      ctx.bezierCurveTo(500, 245 + b * 0.8, 560, 256 + b * 0.5, 604, 280 + b * 0.2);
      ctx.bezierCurveTo(628, 292, 638, 308, 640, 326);
      ctx.closePath();
    };
    const blanketGrad = ctx.createLinearGradient(0, 232, 0, 330);
    blanketGrad.addColorStop(0, '#45b9c4'); blanketGrad.addColorStop(1, '#27798c');
    blanketPath(); ctx.fillStyle = blanketGrad; ctx.fill();
    ctx.save(); ctx.clip();
    ctx.strokeStyle = 'rgba(255,255,255,.085)'; ctx.lineWidth = 13;
    for(let x = 230; x < 720; x += 46){ ctx.beginPath(); ctx.moveTo(x, 330); ctx.lineTo(x + 86, 226); ctx.stroke(); }
    ctx.strokeStyle = 'rgba(10,50,66,.35)'; ctx.lineWidth = 3; ctx.lineCap = 'round';
    ctx.beginPath(); ctx.moveTo(392, 258 + b); ctx.bezierCurveTo(384, 280, 394, 304, 386, 326); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(520, 264 + b * 0.7); ctx.bezierCurveTo(532, 284, 514, 306, 524, 326); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(600, 282); ctx.bezierCurveTo(592, 296, 600, 312, 596, 326); ctx.stroke();
    ctx.fillStyle = 'rgba(160,245,250,.12)'; ctx.fillRect(250, 314, 390, 12);
    ctx.restore();
    blanketPath(); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 3; ctx.lineJoin = 'round'; ctx.stroke();
    // 被子上沿高光
    ctx.beginPath();
    ctx.moveTo(258, 308);
    ctx.bezierCurveTo(258, 290, 280, 278, 312, 272 + b * 0.25);
    ctx.bezierCurveTo(350, 242 + b, 414, 238 + b, 450, 255 + b * 0.6);
    ctx.bezierCurveTo(500, 245 + b * 0.8, 560, 256 + b * 0.5, 604, 280 + b * 0.2);
    ctx.strokeStyle = 'rgba(150,240,248,.5)'; ctx.lineWidth = 4; ctx.lineCap = 'round'; ctx.stroke();

    // ---------- 流水啦的水波 ----------
    const waterActive = (playing && state.event && state.event.type === 'water') || (playing && state.fx.waterRippleUntil > t);
    if(waterActive){
      const k = (playing && state.event && state.event.type === 'water') ? 1 : clamp((state.fx.waterRippleUntil - t) / 1.0, 0.3, 1);
      ctx.save(); ctx.globalCompositeOperation = 'lighter';
      const wg = ctx.createRadialGradient(450, 278, 10, 450, 278, 170);
      wg.addColorStop(0, 'rgba(86,205,255,' + (0.22 * k).toFixed(3) + ')'); wg.addColorStop(1, 'rgba(86,205,255,0)');
      ctx.fillStyle = wg; ctx.beginPath(); ctx.ellipse(450, 278, 175, 52, 0, 0, Math.PI * 2); ctx.fill();
      ctx.restore();
      ctx.save(); ctx.strokeStyle = 'rgba(140,235,255,' + (0.5 * k).toFixed(3) + ')'; ctx.lineWidth = 3; ctx.lineCap = 'round';
      for(let i = 0; i < 2; i++){
        const ph = now * 5 + i * 2.2;
        ctx.beginPath();
        for(let x = 0; x <= 150; x += 10){
          const y = 284 + i * 13 + Math.sin(x * 0.1 + ph) * 4;
          if(x === 0) ctx.moveTo(300 + x, y); else ctx.lineTo(300 + x, y);
        }
        ctx.globalAlpha = 0.65 - i * 0.25;
        ctx.stroke();
      }
      ctx.restore();
    }

    drawProtagonistHead(now, expr);
    drawPhoneAndArm(now, expr);
    drawTissueBox(now, tissueShaking);
    drawTargetHighlights(now);
    if(playing && state.event && state.event.type === 'leak') drawLeakWaves(now);
  }

  function drawProtagonistHead(now, expr){
    const jx = (expr === 'panic' || expr === 'leak' || expr === 'dead') ? Math.sin(now * 46) * 1.1 : 0;
    const tilt = expr === 'win' ? -0.06 : (expr === 'dead' ? 0.08 : 0);
    ctx.save();
    ctx.translate(200 + jx, 264);
    ctx.rotate(tilt);
    // 后脑勺头发
    circle(-8, -12, 32, '#221d3b', '#14152e', 3);
    // 脸
    circle(2, 4, 28, '#f6c9a2', '#14152e', 2.8);
    // 耳朵（右耳）
    circle(29, 4, 8, '#f6c9a2', '#14152e', 2.4);
    // 刘海
    ctx.beginPath();
    ctx.moveTo(-26, -2);
    ctx.quadraticCurveTo(-28, -28, -2, -31);
    ctx.quadraticCurveTo(20, -32, 27, -14);
    ctx.quadraticCurveTo(16, -20, 8, -14);
    ctx.quadraticCurveTo(2, -22, -8, -16);
    ctx.quadraticCurveTo(-14, -22, -20, -10);
    ctx.quadraticCurveTo(-22, -4, -26, -2);
    ctx.closePath(); ctx.fillStyle = '#221d3b'; ctx.fill();
    ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.5; ctx.lineJoin = 'round'; ctx.stroke();
    // 呆毛
    ctx.beginPath(); ctx.moveTo(-2, -29); ctx.quadraticCurveTo(4, -42, 14, -34);
    ctx.strokeStyle = '#221d3b'; ctx.lineWidth = 5; ctx.lineCap = 'round'; ctx.stroke();

    const eL = [-7, 2], eR = [12, 1];
    ctx.lineCap = 'round';
    if(expr === 'calm' || expr === 'relief'){
      ctx.strokeStyle = '#14152e'; ctx.lineWidth = 3.2;
      ctx.beginPath(); ctx.arc(eL[0], eL[1] + 2, 5, Math.PI * 1.1, Math.PI * 1.9); ctx.stroke();
      ctx.beginPath(); ctx.arc(eR[0], eR[1] + 2, 5, Math.PI * 1.1, Math.PI * 1.9); ctx.stroke();
    } else if(expr === 'win'){
      ctx.strokeStyle = '#14152e'; ctx.lineWidth = 3.4;
      ctx.beginPath(); ctx.arc(eL[0], eL[1] + 3, 5.5, Math.PI * 1.08, Math.PI * 1.92); ctx.stroke();
      ctx.beginPath(); ctx.arc(eR[0], eR[1] + 3, 5.5, Math.PI * 1.08, Math.PI * 1.92); ctx.stroke();
    } else if(expr === 'pant'){
      ctx.strokeStyle = '#14152e'; ctx.lineWidth = 3.2;
      ctx.beginPath(); ctx.moveTo(eL[0] - 5, eL[1] - 4); ctx.lineTo(eL[0] + 4, eL[1]); ctx.lineTo(eL[0] - 5, eL[1] + 4); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(eR[0] + 5, eR[1] - 4); ctx.lineTo(eR[0] - 4, eR[1]); ctx.lineTo(eR[0] + 5, eR[1] + 4); ctx.stroke();
    } else if(expr === 'grit'){
      ctx.fillStyle = '#ffffff';
      ctx.beginPath(); ctx.ellipse(eL[0], eL[1], 6.5, 5, 0, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.2; ctx.stroke();
      ctx.beginPath(); ctx.ellipse(eR[0], eR[1], 6.5, 5, 0, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      circle(eL[0] + 1.5, eL[1], 2.6, '#1b1736', null);
      circle(eR[0] + 1.5, eR[1], 2.6, '#1b1736', null);
      ctx.strokeStyle = '#14152e'; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.moveTo(eL[0] - 7, eL[1] - 8); ctx.lineTo(eL[0] + 3, eL[1] - 6); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(eR[0] + 7, eR[1] - 8); ctx.lineTo(eR[0] - 3, eR[1] - 6); ctx.stroke();
    } else if(expr === 'dead'){
      ctx.strokeStyle = '#14152e'; ctx.lineWidth = 3.6;
      [eL, eR].forEach(e => {
        ctx.beginPath();
        ctx.moveTo(e[0] - 5, e[1] - 5); ctx.lineTo(e[0] + 5, e[1] + 5);
        ctx.moveTo(e[0] + 5, e[1] - 5); ctx.lineTo(e[0] - 5, e[1] + 5);
        ctx.stroke();
      });
    } else {
      const big = (expr === 'panic' || expr === 'leak') ? 7.5 : 6.5;
      ctx.fillStyle = '#ffffff';
      ctx.beginPath(); ctx.ellipse(eL[0], eL[1], big, big + 0.5, 0, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.4; ctx.stroke();
      ctx.beginPath(); ctx.ellipse(eR[0], eR[1], big, big + 0.5, 0, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      circle(eL[0] + 2.2, eL[1] - 1.8, 2.6, '#1b1736', null);
      circle(eR[0] + 2.2, eR[1] - 1.8, 2.6, '#1b1736', null);
      ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.8;
      ctx.beginPath(); ctx.moveTo(eL[0] - 6, eL[1] - 10); ctx.lineTo(eL[0] + 3, eL[1] - 7); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(eR[0] + 6, eR[1] - 10); ctx.lineTo(eR[0] - 3, eR[1] - 7); ctx.stroke();
    }

    // 腮红
    if(expr === 'pant' || expr === 'panic' || expr === 'leak' || expr === 'dead' || expr === 'grit' || expr === 'win'){
      ellipse(-14, 11, 6, 3.4, 'rgba(255,125,140,.48)', null);
      ellipse(21, 10, 5.5, 3.2, 'rgba(255,125,140,.48)', null);
    }

    // 嘴巴
    if(expr === 'calm'){
      ctx.strokeStyle = '#2a1d2e'; ctx.lineWidth = 2.6; ctx.lineCap = 'round';
      ctx.beginPath(); ctx.moveTo(1, 16); ctx.quadraticCurveTo(5, 20, 9, 16); ctx.stroke();
    } else if(expr === 'relief' || expr === 'win'){
      ctx.strokeStyle = '#2a1d2e'; ctx.lineWidth = 2.8; ctx.lineCap = 'round';
      ctx.beginPath(); ctx.moveTo(-1, 15); ctx.quadraticCurveTo(5, 22 + (expr === 'win' ? 2 : 0), 11, 15); ctx.stroke();
    } else if(expr === 'pant'){
      const open = 0.5 + 0.5 * Math.abs(Math.sin(now * 24));
      ellipse(4, 17, 5.2, 3 + open * 4.5, '#4a1f2a', '#14152e', 2.4);
      ellipse(4, 19 + open * 2.5, 3, 1.8, '#ff8f96', null);
    } else if(expr === 'grit'){
      fillRR(-2, 14, 12, 7, 3, '#ffffff', '#14152e', 2.2);
      ctx.strokeStyle = '#14152e'; ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.moveTo(-2, 17.5); ctx.lineTo(10, 17.5); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(4, 14); ctx.lineTo(4, 21); ctx.stroke();
    } else if(expr === 'dead'){
      ctx.strokeStyle = '#2a1d2e'; ctx.lineWidth = 2.8; ctx.lineCap = 'round';
      ctx.beginPath();
      for(let i = 0; i <= 4; i++){
        const x = -2 + i * 3.2, y = 17 + (i % 2 === 0 ? -2 : 2);
        if(i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.stroke();
    } else {
      const big = expr === 'panic' ? 5.6 : 4.4;
      ellipse(4, 17, big, big + 2, '#4a1f2a', '#14152e', 2.5);
      ellipse(4, 19.5, big * 0.5, big * 0.42, '#ff8f96', null);
    }

    // 汗珠
    if(expr === 'panic' || expr === 'leak' || expr === 'nervous' || expr === 'dead' || expr === 'pant'){
      const phase = (now * 1.1) % 1;
      drawDropShape(-30, -8 + phase * 16, 4.5, '#8fe6ff', 0.85);
      if(expr === 'panic' || expr === 'leak' || expr === 'dead'){
        drawDropShape(-38, -2 + ((now * 0.9 + 0.5) % 1) * 16, 3.5, '#8fe6ff', 0.75);
      }
    }

    // 蓝牙耳机
    const leakActive = state.screen === 'playing' && state.event && state.event.type === 'leak';
    const off = state.screen === 'playing' && state.fx.earbudOffUntil > state.t;
    ctx.strokeStyle = '#dfe7ff'; ctx.lineWidth = 2.6; ctx.lineCap = 'round';
    ctx.beginPath(); ctx.moveTo(30, 12); ctx.bezierCurveTo(36, 26, 34, 30, 46, 36); ctx.stroke();
    ctx.save();
    if(leakActive){ ctx.shadowColor = '#ff6b9d'; ctx.shadowBlur = 16 + Math.sin(now * 16) * 5; }
    else if(off){ ctx.shadowColor = '#7df0a8'; ctx.shadowBlur = 12; }
    else { ctx.shadowColor = '#6fe3ff'; ctx.shadowBlur = 8; }
    ctx.beginPath(); ctx.ellipse(31, 3, 7.5, 10, -0.22, 0, Math.PI * 2);
    ctx.fillStyle = '#f6f9ff'; ctx.fill(); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.4; ctx.stroke();
    ctx.restore();
    circle(32, 4, 3.2, leakActive ? '#ff5d8f' : (off ? '#7df0a8' : '#6fe3ff'), '#14152e', 1.5);
    ctx.restore();
  }

  function drawPhoneAndArm(now, expr){
    const jig = (expr === 'panic' || expr === 'leak' || expr === 'dead') ? Math.sin(now * 34) * 1.6 : 0;
    limb([[322, 274], [352, 256]], '#3d9aa8', 17);
    // 手机
    ctx.save();
    ctx.translate(398 + jig, 234);
    ctx.rotate(-0.2);
    const glow = ctx.createRadialGradient(0, 0, 4, 0, 0, 52);
    glow.addColorStop(0, 'rgba(120,225,255,.3)'); glow.addColorStop(1, 'rgba(120,225,255,0)');
    ctx.fillStyle = glow; ctx.beginPath(); ctx.arc(0, 0, 52, 0, Math.PI * 2); ctx.fill();
    fillRR(-18, -27, 36, 54, 8, '#1a2350', '#14152e', 2.6);
    fillRR(-14, -22, 28, 42, 4, '#7fe3ff', null);
    ctx.fillStyle = 'rgba(255,255,255,.55)'; ctx.fillRect(-10, -16, 20, 16);
    ctx.fillStyle = 'rgba(10,40,80,.35)'; ctx.fillRect(-10, 4, 16, 3); ctx.fillRect(-10, 10, 11, 3);
    ctx.restore();
    // 手
    circle(366 + jig, 250, 10, '#f6c9a2', '#14152e', 2.5);
    circle(384 + jig, 242, 5.5, '#f6c9a2', '#14152e', 2.2);
  }

  function drawTissueBox(now, shaking){
    ctx.save();
    if(shaking){
      const k = clamp((state.fx.tissueShakeUntil - state.t) / 0.5, 0, 1);
      ctx.translate(303, 304); ctx.rotate(Math.sin(now * 58) * 0.12 * k); ctx.translate(-303, -304);
    }
    // 露出的纸巾
    ctx.beginPath();
    ctx.moveTo(288, 286);
    ctx.quadraticCurveTo(284, 264, 300, 268);
    ctx.quadraticCurveTo(312, 258, 320, 284);
    ctx.closePath();
    ctx.fillStyle = '#ffffff'; ctx.fill();
    ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.4; ctx.lineJoin = 'round'; ctx.stroke();
    ctx.strokeStyle = 'rgba(150,170,220,.5)'; ctx.lineWidth = 1.8;
    ctx.beginPath(); ctx.moveTo(300, 270); ctx.lineTo(304, 282); ctx.stroke();
    // 盒身
    fillRR(270, 282, 66, 42, 8, '#58cbbc', '#14152e', 2.7);
    ctx.save(); rrPath(270, 282, 66, 42, 8); ctx.clip();
    ctx.strokeStyle = 'rgba(255,255,255,.3)'; ctx.lineWidth = 4;
    for(let x = 272; x < 340; x += 20){
      ctx.beginPath(); ctx.moveTo(x, 324); ctx.quadraticCurveTo(x + 8, 306, x + 6, 282); ctx.stroke();
    }
    ctx.restore();
    // 标签
    fillRR(288, 301, 30, 15, 5, '#e7fbff', null);
    text('抽纸', 303, 309, '900 11px ' + FONT, '#165159');
    // 盒顶开口
    ellipse(303, 284, 15, 4, '#e7fbff', '#14152e', 2);
    ctx.restore();
  }

  function drawTargetHighlights(now){
    if(state.screen !== 'playing' || state.failing) return;
    const ev = state.event; if(!ev) return;
    const ring = (x, y, r, color, phase) => {
      ctx.save();
      ctx.strokeStyle = color; ctx.lineWidth = 4; ctx.setLineDash([10, 8]); ctx.lineDashOffset = -now * 34;
      ctx.globalAlpha = 0.62 + 0.3 * Math.sin(now * 6 + phase);
      ctx.shadowColor = color; ctx.shadowBlur = 14;
      ctx.beginPath(); ctx.arc(x, y, r + Math.sin(now * 5 + phase) * 3, 0, Math.PI * 2); ctx.stroke();
      ctx.restore();
    };
    if(ev.type === 'leak'){
      ring(231, 267, 38, '#ff7aa8', 0);
    } else if(ev.type === 'water'){
      if(ev.stage === 0) ring(200, 262, 54, '#7fe7ff', 0);
      else if(ev.stage === 1) ring(303, 296, 58, '#8fffd0', 1.2);
    }
  }

  function drawLeakWaves(now){
    ctx.save();
    ctx.lineCap = 'round';
    for(let i = 0; i < 3; i++){
      const ph = (now * 2.2 + i / 3) % 1;
      const r = 18 + ph * 48;
      ctx.strokeStyle = i % 2 === 0 ? 'rgba(255,120,170,' + ((1 - ph) * 0.75).toFixed(3) + ')' : 'rgba(140,235,255,' + ((1 - ph) * 0.7).toFixed(3) + ')';
      ctx.lineWidth = 4 - ph * 2;
      ctx.beginPath(); ctx.arc(231, 267, r, -0.9, 0.5); ctx.stroke();
    }
    ctx.restore();
  }

  /* ============================================================
     前景 / 粒子 / 灯光 / 暗角
     ============================================================ */
  function drawForeground(now, dawn){
    // 拖鞋
    ellipse(256, 660, 26, 12, '#5a86d8', '#14152e', 2.6, -0.15);
    ellipse(250, 655, 14, 6, '#8fb6f5', null, 0, -0.15);
    ellipse(300, 666, 26, 12, '#5a86d8', '#14152e', 2.6, 0.08);
    ellipse(296, 661, 14, 6, '#8fb6f5', null, 0, 0.08);
    // 保温杯
    fillRR(606, 592, 28, 42, 7, '#6fb7e8', '#14152e', 2.6);
    fillRR(610, 582, 20, 12, 4, '#e8efff', '#14152e', 2.6);
    ctx.beginPath(); ctx.arc(638, 604, 9, -Math.PI / 2, Math.PI / 2); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 5; ctx.stroke();
    ctx.beginPath(); ctx.arc(638, 604, 9, -Math.PI / 2, Math.PI / 2); ctx.strokeStyle = '#6fb7e8'; ctx.lineWidth = 2.5; ctx.stroke();
    // 薯片袋
    ctx.save(); ctx.translate(858, 678); ctx.rotate(-0.12);
    ctx.beginPath(); ctx.moveTo(-34, -16); ctx.lineTo(30, -22); ctx.lineTo(38, 4); ctx.lineTo(30, 22); ctx.lineTo(-30, 24); ctx.lineTo(-38, 4); ctx.closePath();
    ctx.fillStyle = '#ff8f6b'; ctx.fill(); ctx.strokeStyle = '#14152e'; ctx.lineWidth = 2.6; ctx.lineJoin = 'round'; ctx.stroke();
    ctx.fillStyle = '#ffe08c'; ctx.beginPath(); ctx.ellipse(0, 2, 19, 12, 0, 0, Math.PI * 2); ctx.fill();
    text('薯片', 0, 2, '900 12px ' + FONT, '#8b3b1e');
    ctx.restore();
    // 充电线
    ctx.strokeStyle = 'rgba(20,21,46,.75)'; ctx.lineWidth = 3; ctx.lineCap = 'round';
    ctx.beginPath(); ctx.moveTo(122, 628); ctx.bezierCurveTo(100, 642, 124, 654, 96, 662); ctx.bezierCurveTo(78, 668, 74, 656, 84, 650); ctx.stroke();
  }

  function drawParticles(){
    for(const p of particles){
      const lifeRatio = clamp(p.life / p.maxLife, 0, 1);
      ctx.save();
      if(p.type === 'drop' || p.type === 'sweat'){
        drawDropShape(p.x, p.y, p.size, p.color, lifeRatio);
        ctx.globalAlpha = lifeRatio * 0.7; ctx.fillStyle = '#ffffff';
        ctx.beginPath(); ctx.arc(p.x - p.size * 0.25, p.y - p.size * 0.2, p.size * 0.22, 0, Math.PI * 2); ctx.fill();
      } else if(p.type === 'note'){
        ctx.globalAlpha = Math.min(1, lifeRatio * 1.6);
        ctx.translate(p.x, p.y); ctx.rotate(p.rot || 0);
        text(p.text, 0, 0, '900 ' + p.size.toFixed(0) + 'px ' + FONT, p.color, 'center', 'middle', 'rgba(14,18,42,.85)', 5);
      } else if(p.type === 'bubble'){
        ctx.globalAlpha = lifeRatio * 0.8;
        ctx.strokeStyle = p.color; ctx.lineWidth = 2.4;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2); ctx.fillStyle = 'rgba(160,240,255,.14)'; ctx.fill(); ctx.stroke();
      } else if(p.type === 'puff'){
        const rad = p.size * (1.7 - lifeRatio * 0.5);
        const g = ctx.createRadialGradient(p.x, p.y, 1, p.x, p.y, rad);
        g.addColorStop(0, 'rgba(255,255,255,.5)'); g.addColorStop(1, 'rgba(255,255,255,0)');
        ctx.globalAlpha = lifeRatio * (p.alpha !== undefined ? p.alpha : 1) * 1.4;
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(p.x, p.y, rad, 0, Math.PI * 2); ctx.fill();
      } else if(p.type === 'ha'){
        ctx.globalAlpha = Math.min(1, lifeRatio * 1.8);
        ctx.translate(p.x, p.y); ctx.rotate(p.rot || 0);
        text(p.text, 0, 0, '900 ' + p.size + 'px ' + FONT, p.color, 'center', 'middle', '#14152e', 5);
      } else if(p.type === 'tissue'){
        ctx.globalAlpha = Math.min(1, lifeRatio * 2);
        ctx.translate(p.x, p.y); ctx.rotate(p.rot || 0);
        fillRR(-p.size * 0.7, -p.size * 0.45, p.size * 1.4, p.size * 0.9, 4, p.color, 'rgba(30,35,70,.75)', 2);
        ctx.strokeStyle = 'rgba(150,165,210,.5)'; ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(-p.size * 0.3, -p.size * 0.2); ctx.lineTo(p.size * 0.25, p.size * 0.15); ctx.stroke();
      } else if(p.type === 'ring'){
        const grow = 1 - lifeRatio;
        ctx.globalAlpha = Math.max(0, lifeRatio * 0.9);
        ctx.strokeStyle = p.color; ctx.lineWidth = 4 * lifeRatio + 1;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.size + grow * (p.grow || 100), 0, Math.PI * 2); ctx.stroke();
      } else if(p.type === 'spark' || p.type === 'confetti'){
        ctx.globalAlpha = p.type === 'confetti' ? Math.min(1, lifeRatio * 3) : lifeRatio;
        ctx.translate(p.x, p.y); ctx.rotate(p.rot || 0);
        if(p.type === 'spark'){ drawStar(0, 0, p.size, p.color); }
        else { ctx.fillStyle = p.color; ctx.fillRect(-p.size / 2, -p.size * 0.3, p.size, p.size * 0.6); }
      }
      ctx.restore();
    }
  }

  function drawGlobalLight(now, dawn){
    if(dawn > 0.01){
      ctx.save(); ctx.globalCompositeOperation = 'lighter';
      const g = ctx.createRadialGradient(930, 140, 20, 930, 140, 560);
      g.addColorStop(0, 'rgba(255,190,110,' + (0.16 * dawn).toFixed(3) + ')'); g.addColorStop(1, 'rgba(255,190,110,0)');
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
      ctx.restore();
    }
    // 光柱里的浮尘
    ctx.save(); ctx.globalCompositeOperation = 'lighter';
    for(let i = 0; i < 16; i++){
      const seed = i * 37.7 + 3;
      const bx = 700 + ((seed * 13.3) % 320);
      const by = 120 + ((seed * 7.7) % 460);
      const x = bx + Math.sin(now * 0.25 + seed) * 22 - (by - 120) * 0.18;
      const y = by + Math.cos(now * 0.2 + seed * 1.7) * 14;
      const a = (0.16 + 0.14 * Math.sin(now * 0.9 + seed)) * (1 - dawn * 0.4);
      if(a > 0){
        ctx.fillStyle = 'rgba(220,235,255,' + Math.min(0.4, a).toFixed(3) + ')';
        ctx.beginPath(); ctx.arc(x, y, 1.4 + (i % 3) * 0.7, 0, Math.PI * 2); ctx.fill();
      }
    }
    ctx.restore();
  }

  function drawVignette(now, dawn){
    const g = ctx.createRadialGradient(W / 2, H / 2, 240, W / 2, H / 2, 760);
    g.addColorStop(0, 'rgba(4,6,18,0)');
    g.addColorStop(1, 'rgba(4,6,18,' + (0.56 - dawn * 0.18).toFixed(3) + ')');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    if(state.failing){
      const a = Math.max(0, 1 - state.failT / 0.55) * 0.3;
      if(a > 0){ ctx.fillStyle = 'rgba(255,60,95,' + a.toFixed(3) + ')'; ctx.fillRect(0, 0, W, H); }
    }
  }

  function render(now){
    ctx.setTransform(renderScale, 0, 0, renderScale, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const sh = state.shake;
    const ox = sh > 0.05 ? (Math.random() - 0.5) * sh : 0;
    const oy = sh > 0.05 ? (Math.random() - 0.5) * sh : 0;
    ctx.save();
    ctx.translate(ox, oy);
    const dawn = currentDawn();
    const t = (state.screen === 'playing' || state.screen === 'fail' || state.screen === 'win') ? state.t : 0;
    drawBackdrop(now, dawn, t);
    drawRightLoft(now, dawn);
    drawMainLoft(now, dawn);
    drawForeground(now, dawn);
    drawParticles();
    drawGlobalLight(now, dawn);
    ctx.restore();
    drawVignette(now, dawn);
  }

  /* ============================================================
     模块挂载、生命周期与事件绑定
     ============================================================ */
  const TEMPLATE = `
<section id="screenLolGe" class="screen lol-ge-root hidden">
    <canvas id="game" width="1280" height="720" aria-label="大学宿舍场景"></canvas>
    <div id="dangerVignette"></div>
    <div id="popupLayer"></div>

    <!-- ================= 游戏内 HUD ================= -->
    <div id="hud" class="hidden">
      <div class="hud-top">
        <div class="hud-card hud-time">
          <div class="hud-label"><span class="dot live"></span> LOL哥真胆大 · 404 寝室</div>
          <div class="time-row">
            <span id="clockText">02:00</span>
            <span class="dawn-left">距天亮 <b id="dawnLeft">60</b> s</span>
          </div>
          <div class="dawn-track">
            <div id="dawnFill" style="width:0%"></div>
            <span id="dawnSun" style="left:2%">🌙</span>
          </div>
        </div>
        <div class="hud-card hud-alert" id="alertCard">
          <div class="alert-head">
            <span class="alert-title">👀 室友警觉性</span>
            <span id="alertState">毫无察觉</span>
            <span id="alertPct">0%</span>
          </div>
          <div class="alert-track"><div id="alertFill"></div></div>
        </div>
        <div class="hud-card hud-score">
          <div class="score-box">
            <div class="hud-label">得分</div>
            <div id="scoreText">0</div>
          </div>
          <div class="combo-box hidden" id="comboBox">连击<b id="comboText">x2</b></div>
          <button class="icon-btn" id="muteBtn" title="音效开关 (M)" aria-label="音效开关">🔊</button>
          <button class="icon-btn" id="homeBtn" title="返回首页" aria-label="返回首页">🏠</button>
        </div>
      </div>

      <div id="idleHint" class="idle-hint hidden">🤫 保持安静…… 室友正在认真敲代码</div>

      <div class="key-hints">
        <span><span class="keycap">Q</span> 喘气</span>
        <span class="sep">·</span>
        <span><span class="keycap">W</span> 抽纸</span>
        <span class="sep">·</span>
        <span><span class="keycap">E</span> 关耳机</span>
      </div>

      <!-- 耳机漏音面板 -->
      <div id="leakPanel" class="event-panel leak-panel hidden">
        <div class="leak-eq" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
        <div>
          <div class="panel-title">🎧 耳机漏音中！</div>
          <div class="panel-sub">再不管，室友就要跟着哼起来了</div>
        </div>
        <button id="leakBtn" class="action-btn"><span class="keycap">E</span> 立刻关闭耳机</button>
      </div>

      <!-- 流水啦面板 -->
      <div id="waterPanel" class="event-panel water-panel hidden">
        <div class="water-head">
          <div class="water-title"><span class="drop-ico">💧</span> 流水啦！！<span class="panel-sub">限时依次完成：先喘气，再抽纸</span></div>
          <div class="timer-wrap"><span id="waterTimerText">6.0</span><span class="timer-unit">s</span></div>
        </div>
        <div class="timer-track"><div id="waterTimerFill"></div></div>
        <div class="water-steps">
          <button class="step-btn locked" id="pantBtn" data-step="0">
            <span class="step-no">①</span><span class="step-emoji">😮‍💨</span><span class="step-name">喘气</span><span class="keycap">Q</span><span class="step-check">✓</span>
          </button>
          <div class="step-arrow">➜</div>
          <button class="step-btn locked" id="tissueBtn" data-step="1">
            <span class="step-no">②</span><span class="step-emoji">🧻</span><span class="step-name">抽纸</span><span class="keycap">W</span><span class="step-check">✓</span>
          </button>
        </div>
      </div>
    </div>

    <!-- 喊话气泡 -->
    <div id="eventShout"></div>
    <div id="failBubble">
      <div class="bubble">囧哥<em>水肥足</em>啊！</div>
      <div class="tail"></div>
    </div>

    <section id="screenFail" class="screen hidden">
      <div class="result-card fail">
        <div class="res-emoji">😱</div>
        <h2 class="res-title">被室友发现了！</h2>
        <p class="res-sub">404 寝室今夜无人入睡，只有囧哥当场社死……</p>
        <div class="res-quote">“囧哥<em>水肥足</em>啊！”<small>—— 室友阿强</small></div>
        <p class="res-reason" id="failReasonText">室友的警觉性拉满了！</p>
        <div class="res-stats">
          <div class="stat"><span>得分</span><b class="score" id="failScore">0</b></div>
          <div class="stat"><span>坚持时间</span><b id="failTime">0.0s</b></div>
          <div class="stat"><span>化解事件</span><b id="failEvents">0</b></div>
          <div class="stat"><span>最高连击</span><b id="failCombo">x0</b></div>
        </div>
        <div class="res-best">🏆 历史最高分 <b id="failBest">0</b> <span class="new-best hidden" id="failNewBest">新纪录！</span></div>
        <div class="res-sync" id="failSync"><span class="sync-ico">🏅</span><span id="failSyncText"></span><button type="button" class="sync-retry hidden" id="failSyncRetry">重试</button></div>
        <div class="res-actions">
          <button id="btnRetryFail" class="btn btn-primary btn-sm"><span class="btn-ico">↻</span> 再来一局</button>
          <button id="btnHomeFail" class="btn btn-ghost btn-sm">返回首页</button>
        </div>
      </div>
    </section>

    <!-- ================= 胜利 ================= -->
    <section id="screenWin" class="screen hidden">
      <div class="result-card win">
        <div class="res-emoji">🌅</div>
        <h2 class="res-title">天亮了！成功苟到清晨</h2>
        <p class="res-sub">你守护了 404 寝室的宁静，也守护了囧哥最后的尊严。</p>
        <div class="res-quote" style="transform:rotate(1.2deg);">“早八人，起床！”<small>—— 阿强（毫不知情）</small></div>
        <div class="res-stats">
          <div class="stat"><span>得分</span><b class="score" id="winScore">0</b></div>
          <div class="stat"><span>坚持时间</span><b id="winTime">60.0s</b></div>
          <div class="stat"><span>化解事件</span><b id="winEvents">0</b></div>
          <div class="stat"><span>最高连击</span><b id="winCombo">x0</b></div>
        </div>
        <div class="res-best">🏆 历史最高分 <b id="winBest">0</b> <span class="new-best hidden" id="winNewBest">新纪录！</span></div>
        <div class="res-drop-tip">🎁 成功通关有 20% 概率掉落一只随机系别囧哥，直接进入 🏭 隆昌厂房；每天 23:00-23:30 限时提升至 80%</div>
        <div class="res-drop hidden" id="winDrop"></div>
        <div class="res-sync" id="winSync"><span class="sync-ico">🏅</span><span id="winSyncText"></span><button type="button" class="sync-retry hidden" id="winSyncRetry">重试</button></div>
        <div class="res-actions">
          <button id="btnRetryWin" class="btn btn-amber"><span>↻</span> 再来一局</button>
          <button id="btnHomeWin" class="btn btn-ghost btn-sm">返回首页</button>
        </div>
      </div>
    </section>
</section>
`;

  function cacheUi(){
    ui = {
      hud: $('#hud'), clockText: $('#clockText'), dawnLeft: $('#dawnLeft'), dawnFill: $('#dawnFill'), dawnSun: $('#dawnSun'),
      alertCard: $('#alertCard'), alertFill: $('#alertFill'), alertState: $('#alertState'), alertPct: $('#alertPct'),
      scoreText: $('#scoreText'), comboBox: $('#comboBox'), comboText: $('#comboText'),
      muteBtn: $('#muteBtn'), homeBtn: $('#homeBtn'), idleHint: $('#idleHint'),
      leakPanel: $('#leakPanel'), leakBtn: $('#leakBtn'),
      waterPanel: $('#waterPanel'), waterTimerText: $('#waterTimerText'), waterTimerFill: $('#waterTimerFill'),
      pantBtn: $('#pantBtn'), tissueBtn: $('#tissueBtn'),
      eventShout: $('#eventShout'), failBubble: $('#failBubble'), popupLayer: $('#popupLayer'), dangerVignette: $('#dangerVignette'),
      screenFail: $('#screenFail'), screenWin: $('#screenWin'),
      failReasonText: $('#failReasonText'), failScore: $('#failScore'), failTime: $('#failTime'), failEvents: $('#failEvents'),
      failCombo: $('#failCombo'), failBest: $('#failBest'), failNewBest: $('#failNewBest'),
      failSync: $('#failSync'), failSyncText: $('#failSyncText'), failSyncRetry: $('#failSyncRetry'),
      winScore: $('#winScore'), winTime: $('#winTime'), winEvents: $('#winEvents'), winCombo: $('#winCombo'),
      winBest: $('#winBest'), winNewBest: $('#winNewBest'), winDrop: $('#winDrop'),
      winSync: $('#winSync'), winSyncText: $('#winSyncText'), winSyncRetry: $('#winSyncRetry'),
      keyHints: $('.key-hints'),
    };
  }

  function fitCanvas(){
    const s = Math.min(window.innerWidth / W, window.innerHeight / H);
    const q = Math.min(2.5, Math.max(1, (window.devicePixelRatio || 1) * s));
    if(Math.abs(q - renderScale) > 0.01){
      renderScale = q;
      canvas.width = Math.round(W * renderScale);
      canvas.height = Math.round(H * renderScale);
    }
  }

  async function handleShow(){
    active = true;
    state.screen = 'idle';
    lastTs = performance.now();
    if(LSL.presence) LSL.presence.setGame('lol_ge');
    const token = LSL.auth.getToken();
    const runId = state.runId;
    try {
      const data = await LSL.api.get('/api/lol_ge/special_story', {token: token});
      if(!active || state.runId !== runId) return;
      if(data.story){ playSpecialStory(data.story); return; }
    } catch(err) {
      if(!active || state.runId !== runId) return;
    }
    startGame();
  }

  function handleHide(){
    active = false;
    if(specialDialog){ specialDialog.close(); specialDialog.remove(); specialDialog = null; }
    if(LSL.presence) LSL.presence.setGame('');
    state.runId++;
    state.failing = false;
    Audio.stopLeakLoop(false);
    Audio.stopAllSfx();
    Audio.stopSpeech();
    hidePanels(); hideEventShout(); hideFailBubble();
    showHud(false);
  }

  function bindEvents(){
    $('#btnRetryFail').addEventListener('click', () => { Audio.init(); Audio.click(); startGame(); });
    $('#btnRetryWin').addEventListener('click', () => { Audio.init(); Audio.click(); startGame(); });
    $('#btnHomeFail').addEventListener('click', () => { Audio.init(); Audio.click(); goHome(); });
    $('#btnHomeWin').addEventListener('click', () => { Audio.init(); Audio.click(); goHome(); });
    ui.muteBtn.addEventListener('click', toggleMute);
    ui.homeBtn.addEventListener('click', () => { Audio.click(); goHome(); });
    ui.leakBtn.addEventListener('click', resolveLeak);
    ui.pantBtn.addEventListener('click', doPant);
    ui.tissueBtn.addEventListener('click', doTissue);
    ui.failSyncRetry.addEventListener('click', handleRetrySync);
    ui.winSyncRetry.addEventListener('click', handleRetrySync);

    // 点击场景里的耳机也可以关掉漏音
    canvas.addEventListener('pointerdown', (e) => {
      if(!active || state.screen !== 'playing' || state.failing) return;
      if(!state.event || state.event.type !== 'leak') return;
      const r = stageEl.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width * W;
      const y = (e.clientY - r.top) / r.height * H;
      if(Math.hypot(x - 228, y - 266) < 72) resolveLeak();
    });

    window.addEventListener('keydown', (e) => {
      if(!active || e.repeat || specialDialog) return;
      const k = e.key.toLowerCase();
      const targetTag = e.target && e.target.tagName ? e.target.tagName.toLowerCase() : '';
      const onControl = targetTag === 'button' || targetTag === 'input' || targetTag === 'textarea' || targetTag === 'select' || targetTag === 'a';
      if(state.screen === 'fail' || state.screen === 'win'){
        if(k === 'enter' && !onControl){ Audio.init(); Audio.click(); startGame(); }
        else if(k === 'escape'){ goHome(); }
        return;
      }
      if(state.screen === 'playing' && !state.failing){
        const code = e.code || '';
        if(k === 'e' || code === 'KeyE' || k === ' ' || code === 'Space'){
          e.preventDefault();
          if(state.event && state.event.type === 'leak') resolveLeak();
        }
        else if(k === 'q' || code === 'KeyQ'){ doPant(); }
        else if(k === 'w' || code === 'KeyW'){ doTissue(); }
        else if(k === 'm' || code === 'KeyM'){ toggleMute(); }
      }
    });
    window.addEventListener('resize', fitCanvas);
  }

  function mount(){
    if(rootEl) return;
    const holder = document.createElement('div');
    holder.innerHTML = TEMPLATE;
    rootEl = holder.firstElementChild;
    document.getElementById('stage').appendChild(rootEl);
    stageEl = document.getElementById('stage');
    canvas = $('#game');
    ctx = canvas.getContext('2d');
    cacheUi();
    fitCanvas();
    bindEvents();
    LSL.router.register('lol-ge', rootEl, { onShow: handleShow, onHide: handleHide });
    if(!frameStarted){
      frameStarted = true;
      requestAnimationFrame((ts) => { lastTs = ts; frame(ts); });
    }
  }

  LSL.games.register({
    id: 'lol_ge',
    screen: 'lol-ge',
    enter: function(){
      mount();
      return LSL.router.go('lol-ge');
    }
  });
})();

