/* 轻量 UI 音效与循环音频。
 * 提供大厅/登录等核心界面的点击音；循环播放共用音频给胜利弹窗等场景。
 * LOL哥真胆大 的完整音频引擎在自己的模块内。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var actx = null;

  function ensureContext() {
    if (actx) {
      if (actx.state === 'suspended') { try { actx.resume(); } catch (e) {} }
      return actx;
    }
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    try { actx = new AC(); } catch (e) { actx = null; return null; }
    if (actx.state === 'suspended') { try { actx.resume(); } catch (e) {} }
    return actx;
  }

  function tone(freq, freqEnd, dur, vol, type) {
    var a = ensureContext();
    if (!a) return;
    try {
      var t = a.currentTime;
      var osc = a.createOscillator();
      var gain = a.createGain();
      osc.type = type || 'triangle';
      osc.frequency.setValueAtTime(freq, t);
      if (freqEnd) osc.frequency.exponentialRampToValueAtTime(Math.max(20, freqEnd), t + dur);
      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.exponentialRampToValueAtTime(Math.max(0.0002, vol), t + 0.008);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      osc.connect(gain);
      gain.connect(a.destination);
      osc.start(t);
      osc.stop(t + dur + 0.04);
    } catch (e) {}
  }

  function click() { tone(720, 980, 0.07, 0.07); }

  // 循环背景/庆祝音频：同一时间只播放一段；浏览器拦截自动播放时，在下次点击或按键后恢复。
  var loopAudio = null;
  var loopAudioSrc = '';
  var loopSrc = '';
  var loopDesired = false;
  var loopVolume = 0.55;
  var loopUnlockBound = false;
  var loopUnlockHandler = null;

  function removeLoopUnlock() {
    if (!loopUnlockBound || !loopUnlockHandler) return;
    document.removeEventListener('pointerdown', loopUnlockHandler, true);
    document.removeEventListener('keydown', loopUnlockHandler, true);
    document.removeEventListener('touchstart', loopUnlockHandler, true);
    loopUnlockBound = false;
    loopUnlockHandler = null;
  }

  function bindLoopUnlock() {
    if (loopUnlockBound) return;
    loopUnlockBound = true;
    loopUnlockHandler = function () {
      if (!loopDesired) return;
      var a = ensureLoopAudio();
      if (a) playLoopAudio(a);
    };
    document.addEventListener('pointerdown', loopUnlockHandler, true);
    document.addEventListener('keydown', loopUnlockHandler, true);
    document.addEventListener('touchstart', loopUnlockHandler, true);
  }

  function ensureLoopAudio() {
    if (!loopSrc || typeof Audio === 'undefined') return null;
    if (!loopAudio || loopAudioSrc !== loopSrc) {
      if (loopAudio) { try { loopAudio.pause(); } catch (e) {} }
      loopAudio = new Audio(loopSrc);
      loopAudioSrc = loopSrc;
      loopAudio.loop = true;
      loopAudio.preload = 'auto';
    }
    loopAudio.volume = loopVolume;
    return loopAudio;
  }

  function playLoopAudio(audio) {
    if (!loopDesired || !audio) return;
    if (!audio.paused) { removeLoopUnlock(); return; }
    var p;
    try { p = audio.play(); } catch (e) { bindLoopUnlock(); return; }
    if (p && p.then) {
      p.then(function () {
        if (!loopDesired || loopAudio !== audio) { try { audio.pause(); } catch (e) {} }
        else removeLoopUnlock();
      }).catch(function () { bindLoopUnlock(); });
    } else {
      removeLoopUnlock();
    }
  }

  function startLoop(src, volume) {
    if (!src) return;
    if (loopDesired && loopSrc === src) return;
    stopLoop();
    loopSrc = src;
    loopVolume = typeof volume === 'number' ? volume : 0.55;
    loopDesired = true;
    var a = ensureLoopAudio();
    if (a) playLoopAudio(a);
  }

  function stopLoop() {
    loopDesired = false;
    loopSrc = '';
    removeLoopUnlock();
    if (!loopAudio) return;
    try { loopAudio.pause(); } catch (e) {}
    try { loopAudio.currentTime = 0; } catch (e) {}
  }

  LSL.sfx = {
    ensureContext: ensureContext,
    tone: tone,
    click: click,
    startLoop: startLoop,
    stopLoop: stopLoop
  };
})();
