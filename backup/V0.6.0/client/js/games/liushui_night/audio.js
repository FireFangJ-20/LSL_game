/* 程序化 Web Audio 引擎声：不加载任何音频文件。 */
export class EngineAudio {
  constructor() {
    this.ctx = null;
    this.master = null;
    this.muted = false;
    this.ready = false;
  }

  async start() {
    if (this.ready) {
      if (this.ctx.state === 'suspended') await this.ctx.resume();
      return;
    }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    const ctx = this.ctx = new AC();
    this.master = ctx.createGain();
    this.master.gain.value = this.muted ? 0 : 0.3;
    this.master.connect(ctx.destination);

    // 噪声源
    const len = Math.floor(ctx.sampleRate * 2);
    const buffer = ctx.createBuffer(1, len, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    let last = 0;
    for (let i = 0; i < len; i++) {
      const white = Math.random() * 2 - 1;
      last = last * 0.55 + white * 0.45;
      data[i] = last;
    }
    const noise = ctx.createBufferSource();
    noise.buffer = buffer; noise.loop = true;

    // 引擎：锯齿波 + 方波 + 低通
    this.engineFilter = ctx.createBiquadFilter();
    this.engineFilter.type = 'lowpass';
    this.engineFilter.frequency.value = 420;
    this.engineFilter.Q.value = 2.4;
    this.engineGain = ctx.createGain();
    this.engineGain.gain.value = 0.0001;
    this.engineFilter.connect(this.engineGain).connect(this.master);

    this.osc1 = ctx.createOscillator();
    this.osc1.type = 'sawtooth';
    this.osc1.frequency.value = 42;
    const g1 = ctx.createGain(); g1.gain.value = 0.5;
    this.osc1.connect(g1).connect(this.engineFilter);

    this.osc2 = ctx.createOscillator();
    this.osc2.type = 'square';
    this.osc2.frequency.value = 84;
    const g2 = ctx.createGain(); g2.gain.value = 0.16;
    this.osc2.connect(g2).connect(this.engineFilter);

    this.osc3 = ctx.createOscillator();
    this.osc3.type = 'triangle';
    this.osc3.frequency.value = 21;
    const g3 = ctx.createGain(); g3.gain.value = 0.35;
    this.osc3.connect(g3).connect(this.engineFilter);

    // 风噪 / 胎噪
    this.windFilter = ctx.createBiquadFilter();
    this.windFilter.type = 'lowpass';
    this.windFilter.frequency.value = 500;
    this.windGain = ctx.createGain();
    this.windGain.gain.value = 0.0001;
    noise.connect(this.windFilter).connect(this.windGain).connect(this.master);

    // 胎噪 / 手刹摩擦
    this.roadFilter = ctx.createBiquadFilter();
    this.roadFilter.type = 'bandpass';
    this.roadFilter.frequency.value = 145;
    this.roadFilter.Q.value = 0.7;
    this.roadGain = ctx.createGain();
    this.roadGain.gain.value = 0.0001;
    noise.connect(this.roadFilter).connect(this.roadGain).connect(this.master);

    this.squealFilter = ctx.createBiquadFilter();
    this.squealFilter.type = 'bandpass';
    this.squealFilter.frequency.value = 1750;
    this.squealFilter.Q.value = 7;
    this.squealGain = ctx.createGain();
    this.squealGain.gain.value = 0.0001;
    noise.connect(this.squealFilter).connect(this.squealGain).connect(this.master);

    // 氮气喷射
    this.boostFilter = ctx.createBiquadFilter();
    this.boostFilter.type = 'highpass';
    this.boostFilter.frequency.value = 1400;
    this.boostGain = ctx.createGain();
    this.boostGain.gain.value = 0.0001;
    noise.connect(this.boostFilter).connect(this.boostGain).connect(this.master);

    this.osc1.start(); this.osc2.start(); this.osc3.start(); noise.start();
    this.ready = true;
    if (ctx.state === 'suspended') await ctx.resume();
  }

  setMuted(muted) {
    this.muted = !!muted;
    if (this.master) {
      this.master.gain.setTargetAtTime(this.muted ? 0 : 0.3, this.ctx.currentTime, 0.05);
    }
  }

  dispose() {
    if (!this.ready) return;
    this.ready = false;
    try {
      for (const node of [this.osc1, this.osc2, this.osc3]) {
        if (node) node.stop();
      }
    } catch (_) { /* 节点可能已经停止 */ }
    try { if (this.ctx) this.ctx.close(); } catch (_) { /* 忽略关闭异常 */ }
    this.ctx = null;
    this.master = null;
  }

  update(vehicle, throttle, active, paused) {
    if (!this.ready) return;
    const ctx = this.ctx, t = ctx.currentTime;
    const rpm = vehicle.rpm;
    const base = Math.max(24, (rpm / 60) * 3.05);
    this.osc1.frequency.setTargetAtTime(base, t, 0.04);
    this.osc2.frequency.setTargetAtTime(base * 2.01, t, 0.04);
    this.osc3.frequency.setTargetAtTime(base * 0.5, t, 0.06);

    const load = Math.max(0, throttle);
    const speedN = Math.min(1, Math.abs(vehicle.speed) / 56);
    const engineLevel = paused ? 0.07 : 0.055 + load * 0.085 + speedN * 0.035 + (vehicle.boosting ? 0.035 : 0);
    this.engineGain.gain.setTargetAtTime(engineLevel, t, 0.06);
    this.engineFilter.frequency.setTargetAtTime(
      360 + (rpm / 7600) * 1400 + load * 650 + (vehicle.boosting ? 400 : 0), t, 0.06,
    );

    const wind = paused ? 0.0001 : Math.pow(speedN, 1.7) * 0.16 + 0.006;
    this.windGain.gain.setTargetAtTime(wind, t, 0.1);
    this.windFilter.frequency.setTargetAtTime(380 + speedN * 1300, t, 0.1);

    const road = paused ? 0.0001 : speedN * 0.055;
    this.roadGain.gain.setTargetAtTime(road, t, 0.08);

    const slip = vehicle.slip || 0;
    const squealOn = !paused && active && slip > 3.0 && Math.abs(vehicle.speed) > 4;
    this.squealGain.gain.setTargetAtTime(squealOn ? Math.min(0.085, 0.02 + slip * 0.012) : 0.0001, t, 0.05);
    this.squealFilter.frequency.setTargetAtTime(1450 + slip * 70, t, 0.1);

    const boostOn = !paused && vehicle.boosting;
    this.boostGain.gain.setTargetAtTime(boostOn ? 0.12 : 0.0001, t, boostOn ? 0.03 : 0.12);
    this.boostFilter.frequency.setTargetAtTime(1200 + speedN * 1500, t, 0.15);
  }
}
