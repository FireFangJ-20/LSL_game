/* 程序化 Canvas 纹理：不依赖任何外部图片文件。 */
import * as THREE from 'three';

export function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function canvas(w, h) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  return c;
}

function canvasTexture(c, { repeat = false, srgb = true, anisotropy = 8 } = {}) {
  const tex = new THREE.CanvasTexture(c);
  if (repeat) {
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
  }
  if (srgb) tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = anisotropy;
  tex.needsUpdate = true;
  return tex;
}

export function makeAsphaltTexture() {
  const size = 512;
  const c = canvas(size, size);
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#151823';
  ctx.fillRect(0, 0, size, size);
  const rng = mulberry32(20261230);
  const img = ctx.getImageData(0, 0, size, size);
  const d = img.data;
  for (let i = 0; i < d.length; i += 4) {
    const n = (rng() - 0.5) * 26;
    const spec = rng() < 0.012 ? 60 : 0;
    d[i] = Math.max(0, Math.min(255, d[i] + n + spec));
    d[i + 1] = Math.max(0, Math.min(255, d[i + 1] + n + spec));
    d[i + 2] = Math.max(0, Math.min(255, d[i + 2] + n * 1.15 + spec));
  }
  ctx.putImageData(img, 0, 0);
  // 沥青修补带与车辙，打破规则重复感
  for (let i = 0; i < 16; i++) {
    const x = rng() * size;
    const w = 6 + rng() * 34;
    const grad = ctx.createLinearGradient(x, 0, x + w, 0);
    grad.addColorStop(0, 'rgba(0,0,0,0)');
    grad.addColorStop(0.5, rng() > 0.5 ? 'rgba(0,0,0,.16)' : 'rgba(120,140,180,.07)');
    grad.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = grad;
    ctx.fillRect(x, 0, w, size);
  }
  ctx.globalAlpha = 0.09;
  for (let i = 0; i < 160; i++) {
    ctx.fillStyle = rng() > 0.5 ? '#8aa0c8' : '#000';
    ctx.fillRect(rng() * size, rng() * size, 1 + rng() * 2, 1 + rng() * 2);
  }
  ctx.globalAlpha = 1;
  return canvasTexture(c, { repeat: true });
}

export function makeConcreteTexture() {
  const c = canvas(256, 256);
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#202535';
  ctx.fillRect(0, 0, 256, 256);
  const rng = mulberry32(77);
  for (let y = 0; y < 256; y += 32) {
    ctx.fillStyle = 'rgba(0,0,0,.25)';
    ctx.fillRect(0, y, 256, 2);
  }
  for (let i = 0; i < 2600; i++) {
    ctx.fillStyle = `rgba(${rng() > 0.5 ? '170,190,225' : '0,0,0'},${rng() * 0.09})`;
    ctx.fillRect(rng() * 256, rng() * 256, 1 + rng() * 3, 1 + rng() * 2);
  }
  return canvasTexture(c, { repeat: true });
}

export function makeSidewalkTexture() {
  const c = canvas(256, 256);
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#1b2030';
  ctx.fillRect(0, 0, 256, 256);
  ctx.strokeStyle = 'rgba(110,135,190,.16)';
  ctx.lineWidth = 2;
  for (let i = 0; i <= 256; i += 64) {
    ctx.beginPath(); ctx.moveTo(i, 0); ctx.lineTo(i, 256); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, i); ctx.lineTo(256, i); ctx.stroke();
  }
  const rng = mulberry32(31);
  for (let i = 0; i < 900; i++) {
    ctx.fillStyle = `rgba(0,0,0,${rng() * 0.12})`;
    ctx.fillRect(rng() * 256, rng() * 256, 2, 2);
  }
  return canvasTexture(c, { repeat: true });
}

/**
 * 楼宇窗格：一张贴图覆盖 4 窗 × 4 层（12m × 12m），
 * 建筑宽高按 3m 取整，UV 按 faceWidth / 12 铺贴即可对齐。
 */
export function makeWindowTexture(style = 'warm', seed = 1) {
  const size = 512;
  const cell = 128;
  const c = canvas(size, size);
  const ctx = c.getContext('2d');
  const rng = mulberry32(seed * 9973 + 13);
  ctx.fillStyle = '#080c18';
  ctx.fillRect(0, 0, size, size);

  const palettes = {
    warm: ['#ffd08a', '#f5b064', '#ffe0b0', '#e89a4d'],
    cool: ['#8bd6f5', '#66b8e8', '#b3aef2', '#cfeaff'],
    mixed: ['#ffd08a', '#ffe0b0', '#8bd6f5', '#b3a8e8', '#f08cb0'],
    dim: ['#f5c27a', '#ffd9a0', '#8fb7e8'],
  };
  const palette = palettes[style] || palettes.warm;
  const litProb = style === 'dim' ? 0.18 : 0.3;

  for (let row = 0; row < 4; row++) {
    for (let col = 0; col < 4; col++) {
      const x = col * cell, y = row * cell;
      // 立面楼层线
      ctx.fillStyle = 'rgba(120,145,205,.08)';
      ctx.fillRect(x, y + cell - 10, cell, 3);
      ctx.fillStyle = 'rgba(0,0,0,.35)';
      ctx.fillRect(x, y + cell - 7, cell, 7);

      const wx = x + 24, wy = y + 22, ww = cell - 48, wh = cell - 58;
      const lit = rng() < litProb;
      ctx.save();
      ctx.shadowBlur = lit ? 10 : 0;
      ctx.shadowColor = lit ? palette[Math.floor(rng() * palette.length)] : 'transparent';
      if (lit) {
        const color = palette[Math.floor(rng() * palette.length)];
        const grad = ctx.createLinearGradient(wx, wy, wx, wy + wh);
        grad.addColorStop(0, color);
        grad.addColorStop(0.55, color);
        grad.addColorStop(1, '#3d2a22');
        ctx.fillStyle = grad;
        ctx.fillRect(wx, wy, ww, wh);
        // 百叶窗 / 室内剪影
        if (rng() < 0.45) {
          ctx.fillStyle = 'rgba(10,14,28,.45)';
          const cut = 8 + rng() * 25;
          ctx.fillRect(wx, wy, ww, cut);
        }
        if (rng() < 0.24) {
          ctx.fillStyle = 'rgba(10,12,24,.6)';
          ctx.fillRect(wx + ww * (0.25 + rng() * 0.4), wy + wh * 0.35, ww * 0.16, wh * 0.65);
        }
      } else {
        const grad = ctx.createLinearGradient(wx, wy, wx + ww, wy + wh);
        grad.addColorStop(0, '#0e1930');
        grad.addColorStop(0.5, '#070c1a');
        grad.addColorStop(1, '#101b33');
        ctx.fillStyle = grad;
        ctx.fillRect(wx, wy, ww, wh);
      }
      ctx.restore();
      // 窗框
      ctx.strokeStyle = 'rgba(4,7,14,.85)';
      ctx.lineWidth = 4;
      ctx.strokeRect(wx, wy, ww, wh);
      ctx.beginPath();
      ctx.moveTo(wx + ww / 2, wy); ctx.lineTo(wx + ww / 2, wy + wh);
      ctx.stroke();
    }
  }
  return canvasTexture(c, { repeat: true });
}

export function makeGlowTexture() {
  const c = canvas(128, 128);
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, 'rgba(255,255,255,1)');
  g.addColorStop(0.25, 'rgba(255,255,255,.72)');
  g.addColorStop(0.6, 'rgba(255,255,255,.2)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  return canvasTexture(c, { srgb: false, anisotropy: 1 });
}

/** 路灯在地面上的椭圆光斑（长度方向为画布 Y）。 */
export function makePoolTexture() {
  const c = canvas(128, 256);
  const ctx = c.getContext('2d');
  ctx.save();
  ctx.translate(64, 128);
  ctx.scale(0.52, 1);
  const g = ctx.createRadialGradient(0, 0, 0, 0, 0, 124);
  g.addColorStop(0, 'rgba(255,255,255,.95)');
  g.addColorStop(0.35, 'rgba(255,255,255,.48)');
  g.addColorStop(0.72, 'rgba(255,255,255,.12)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = g;
  ctx.beginPath(); ctx.arc(0, 0, 124, 0, Math.PI * 2); ctx.fill();
  ctx.restore();
  return canvasTexture(c, { srgb: false, anisotropy: 2 });
}

export function makeHeadlightTexture() {
  const c = canvas(256, 512);
  const ctx = c.getContext('2d');
  const g = ctx.createLinearGradient(0, 512, 0, 0);
  g.addColorStop(0, 'rgba(220,240,255,.95)');
  g.addColorStop(0.2, 'rgba(180,220,255,.52)');
  g.addColorStop(0.65, 'rgba(140,190,255,.16)');
  g.addColorStop(1, 'rgba(120,170,255,0)');
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.moveTo(88, 512);
  ctx.lineTo(168, 512);
  ctx.lineTo(238, 0);
  ctx.lineTo(18, 0);
  ctx.closePath();
  ctx.fill();
  // 柔化边缘
  ctx.globalCompositeOperation = 'destination-in';
  const h = ctx.createLinearGradient(0, 0, 256, 0);
  h.addColorStop(0, 'rgba(0,0,0,0)');
  h.addColorStop(0.45, 'rgba(0,0,0,1)');
  h.addColorStop(0.55, 'rgba(0,0,0,1)');
  h.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = h;
  ctx.fillRect(0, 0, 256, 512);
  return canvasTexture(c, { srgb: false, anisotropy: 2 });
}

export function makeBillboardTexture({ title, sub, c1 = '#62e6ff', c2 = '#ff5f9e', badge = 'LSL' }) {
  const w = 1024, h = 400;
  const c = canvas(w, h);
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#050914';
  ctx.fillRect(0, 0, w, h);
  const bg = ctx.createLinearGradient(0, 0, w, h);
  bg.addColorStop(0, 'rgba(20,42,88,.75)');
  bg.addColorStop(0.55, 'rgba(8,12,28,.2)');
  bg.addColorStop(1, 'rgba(64,18,58,.6)');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, w, h);

  // 斜向装饰条
  ctx.save();
  ctx.globalAlpha = 0.22;
  for (let i = -2; i < 9; i++) {
    ctx.fillStyle = i % 2 ? c1 : c2;
    ctx.beginPath();
    ctx.moveTo(i * 150, h);
    ctx.lineTo(i * 150 + 56, h);
    ctx.lineTo(i * 150 + 300, 0);
    ctx.lineTo(i * 150 + 244, 0);
    ctx.closePath();
    ctx.fill();
  }
  ctx.restore();

  ctx.strokeStyle = c1;
  ctx.lineWidth = 10;
  ctx.shadowColor = c1;
  ctx.shadowBlur = 26;
  ctx.strokeRect(18, 18, w - 36, h - 36);
  ctx.shadowBlur = 0;
  ctx.strokeStyle = 'rgba(255,255,255,.4)';
  ctx.lineWidth = 3;
  ctx.strokeRect(34, 34, w - 68, h - 68);

  // 徽标
  ctx.fillStyle = c2;
  ctx.fillRect(70, 62, 12, 58);
  ctx.font = '900 44px "Noto Sans CJK SC","PingFang SC","Microsoft YaHei",sans-serif';
  ctx.fillStyle = c2;
  ctx.shadowColor = c2;
  ctx.shadowBlur = 16;
  ctx.fillText(badge, 98, 106);
  ctx.shadowBlur = 0;

  // 主标题
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = '900 172px "Noto Sans CJK SC","PingFang SC","Microsoft YaHei",sans-serif';
  ctx.shadowColor = c1;
  ctx.shadowBlur = 36;
  ctx.fillStyle = '#ffffff';
  const tw = ctx.measureText(title).width;
  const fit = Math.min(1, (w - 140) / tw);
  ctx.save();
  ctx.translate(w / 2, 208);
  ctx.scale(fit, 1);
  ctx.fillStyle = c1;
  ctx.fillText(title, 5, 6);
  ctx.fillStyle = '#ffffff';
  ctx.fillText(title, 0, 0);
  ctx.restore();
  ctx.shadowBlur = 0;

  // 副标题
  ctx.font = '700 34px "SFMono-Regular",Consolas,monospace';
  ctx.fillStyle = c2;
  ctx.fillText(sub, w / 2, 342);
  return canvasTexture(c);
}

export function makeRoadSignTexture(title, sub, arrow = '↑') {
  const w = 1024, h = 320;
  const c = canvas(w, h);
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#0a6240';
  ctx.fillRect(0, 0, w, h);
  const g = ctx.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0, 'rgba(255,255,255,.13)');
  g.addColorStop(1, 'rgba(0,0,0,.22)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = '#e8fff4';
  ctx.lineWidth = 12;
  ctx.strokeRect(20, 20, w - 40, h - 40);
  ctx.fillStyle = '#f4fff9';
  ctx.textBaseline = 'middle';
  ctx.font = '900 138px "Noto Sans CJK SC","PingFang SC","Microsoft YaHei",sans-serif';
  ctx.textAlign = 'left';
  ctx.fillText(title, 76, 130);
  ctx.font = '700 42px "SFMono-Regular",Consolas,monospace';
  ctx.fillStyle = '#c8f5dd';
  ctx.fillText(sub, 82, 246);
  ctx.textAlign = 'center';
  ctx.font = '900 150px "Noto Sans CJK SC",sans-serif';
  ctx.fillText(arrow, 906, 160);
  return canvasTexture(c);
}

export function makeBillboardMiniTexture() {
  return null;
}

/** 2048×1024 等距柱状全景：夜空、星点、月亮、城市地平线光污染与剪影。 */
export function makeEnvTexture() {
  const w = 2048, h = 1024, horizon = 512;
  const c = canvas(w, h);
  const ctx = c.getContext('2d');
  const sky = ctx.createLinearGradient(0, 0, 0, horizon);
  sky.addColorStop(0, '#01030c');
  sky.addColorStop(0.42, '#07102c');
  sky.addColorStop(0.72, '#152157');
  sky.addColorStop(0.9, '#342b66');
  sky.addColorStop(1, '#6a326e');
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, w, horizon);
  const ground = ctx.createLinearGradient(0, horizon, 0, h);
  ground.addColorStop(0, '#171a38');
  ground.addColorStop(0.12, '#080a19');
  ground.addColorStop(1, '#020309');
  ctx.fillStyle = ground;
  ctx.fillRect(0, horizon, w, h - horizon);

  const rng = mulberry32(9001);
  // 星星
  for (let i = 0; i < 520; i++) {
    const x = rng() * w;
    const y = rng() * (horizon - 70);
    const a = (1 - y / horizon) * (0.25 + rng() * 0.7);
    const r = rng() < 0.08 ? 1.8 : 0.6 + rng() * 0.9;
    ctx.fillStyle = `rgba(${190 + Math.floor(rng() * 60)},${210 + Math.floor(rng() * 40)},255,${a})`;
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
  }
  // 月亮
  const moonX = 1460, moonY = 165;
  const halo = ctx.createRadialGradient(moonX, moonY, 8, moonX, moonY, 190);
  halo.addColorStop(0, 'rgba(205,232,255,.5)');
  halo.addColorStop(0.25, 'rgba(150,190,255,.16)');
  halo.addColorStop(1, 'rgba(100,140,255,0)');
  ctx.fillStyle = halo;
  ctx.fillRect(moonX - 200, moonY - 200, 400, 400);
  const moon = ctx.createRadialGradient(moonX - 12, moonY - 12, 2, moonX, moonY, 44);
  moon.addColorStop(0, '#ffffff');
  moon.addColorStop(0.6, '#dcecff');
  moon.addColorStop(1, '#9dbcf0');
  ctx.fillStyle = moon;
  ctx.beginPath(); ctx.arc(moonX, moonY, 42, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = 'rgba(10,18,44,.35)';
  for (const [dx, dy, r] of [[-14, -8, 8], [12, 10, 11], [18, -14, 6], [-22, 14, 5]]) {
    ctx.beginPath(); ctx.arc(moonX + dx, moonY + dy, r, 0, Math.PI * 2); ctx.fill();
  }

  // 地平线光污染
  const blobs = [
    [180, 170, 'rgba(255,90,150,.35)'], [620, 150, 'rgba(80,150,255,.32)'],
    [1050, 200, 'rgba(255,170,80,.3)'], [1780, 160, 'rgba(130,90,255,.34)'],
    [1420, 120, 'rgba(70,220,255,.24)'],
  ];
  for (const [x, r, color] of blobs) {
    ctx.save();
    ctx.translate(x, horizon);
    ctx.scale(1, 0.42);
    const g = ctx.createRadialGradient(0, 0, 0, 0, 0, r * 2.1);
    g.addColorStop(0, color);
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    ctx.beginPath(); ctx.arc(0, 0, r * 2.1, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
  }

  // 远景天际线
  ctx.fillStyle = '#040712';
  let x = 0;
  while (x < w) {
    const bw = 18 + rng() * 46;
    const bh = 18 + rng() * 82;
    ctx.fillRect(x, horizon - bh, bw, bh + 4);
    if (rng() < 0.5) {
      for (let k = 0; k < 4; k++) {
        ctx.fillStyle = rng() < 0.55 ? 'rgba(255,205,130,.75)' : 'rgba(120,210,255,.7)';
        ctx.fillRect(x + 4 + rng() * Math.max(2, bw - 8), horizon - bh + 6 + rng() * Math.max(2, bh - 10), 2, 2);
      }
      ctx.fillStyle = '#040712';
    }
    x += bw + 3 + rng() * 9;
  }
  // 地平线雾带
  const mist = ctx.createLinearGradient(0, horizon - 110, 0, horizon + 29);
  mist.addColorStop(0, 'rgba(70,80,150,0)');
  mist.addColorStop(0.65, 'rgba(96,86,160,.25)');
  mist.addColorStop(1, 'rgba(20,24,52,0)');
  ctx.fillStyle = mist;
  ctx.fillRect(0, horizon - 110, w, 140);

  const tex = canvasTexture(c, { anisotropy: 2 });
  tex.mapping = THREE.EquirectangularReflectionMapping;
  return tex;
}

/** 红白相间的赛道路肩（沿赛道方向交替）。 */
export function makeKerbTexture() {
  const c = canvas(8, 64);
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#e9edf5';
  ctx.fillRect(0, 0, 8, 64);
  ctx.fillStyle = '#d82f3f';
  ctx.fillRect(0, 32, 8, 32);
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.LinearFilter;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}
