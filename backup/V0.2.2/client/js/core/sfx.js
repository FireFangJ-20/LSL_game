/* 轻量 UI 音效（代码合成，无外部音频文件）。
 * 仅提供大厅/登录等核心界面的点击音；LOL哥真胆大 的完整音频引擎在自己的模块内。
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

  LSL.sfx = { ensureContext: ensureContext, tone: tone, click: click };
})();
