/* 蒙扎赛道（Autodromo Nazionale Monza）布局：闭合样条、全长 5.793 km。
 * 控制点顺序即行驶方向：起终点大直道 → T1/T2 减速弯 → Curva Grande →
 * Roggia 减速弯 → Lesmo 1/2 → 后直道 → Ascari 减速弯 → Sector 3 → Parabolica。
 */
import * as THREE from 'three';

export const ROAD_HALF = 7.2;          // 赛道半宽（米），约 14.4m 宽
export const BARRIER_OFFSET = ROAD_HALF + 2.2; // 护栏距中心线距离（含 2.2m 路肩）
export const PLAYER_START_LANE = 1.8;  // 发车位置：赛道中心偏右
export const TARGET_LENGTH = 5793;     // 蒙扎赛道全长（米）
export const TRACK_SAMPLES = 3600;

// 以示意图为蓝本的原始控制点（x 向右、z 向下，单位任意；随后统一缩放到 5793m）
const MONZA_POINTS = [
  // 起终点直道（示意图下方，自右向左驶向 T1）
  [823, 499],
  [746, 501],
  [612, 498],
  [466, 499],
  // Variante del Rettifilo（T1/T2）：先右后左
  [408, 498],
  [398, 491],
  [391, 481],
  [377, 479],
  [363, 487],
  [352, 496],
  // T1 出弯后直道
  [315, 501],
  [258, 500],
  // Curva Grande：高速右弯，沿左侧上行
  [242, 493],
  [224, 486],
  [205, 474],
  [187, 456],
  [176, 439],
  [169, 427],
  [163, 415],
  [157, 398],
  [153, 379],
  [148, 349],
  [144, 325],
  [140, 301],
  [137, 277],
  [134, 261],
  [129, 229],
  // Variante della Roggia：左-右小减速弯
  [121, 224],
  [111, 217],
  [105, 200],
  [98, 183],
  // Sector 2 左侧直道（原图被文字覆盖处按直线连接）
  [86, 150],
  [72, 115],
  // Lesmo 1 / Lesmo 2：左上角连续右弯
  [63, 101],
  [66, 86],
  [79, 72],
  [100, 62],
  [133, 56],
  [163, 52],
  [185, 50],
  [193, 52],
  [300, 201],
  [430, 326],
  // 后直道（DRS Zone 1），向东南斜向下
  [448, 344],
  [460, 355],
  [474, 366],
  [486, 366],
  // Variante Ascari：左-右-左
  [501, 363],
  [516, 366],
  [531, 376],
  [546, 388],
  [561, 389],
  [700, 392],
  [820, 395],
  // Sector 3 直道
  [901, 396],
  [928, 396],
  [940, 399],
  // Curva Parabolica：长右弯回到起终点直道
  [952, 407],
  [959, 419],
  [960, 431],
  [959, 443],
  [953, 455],
  [944, 467],
  [932, 477],
  [920, 484],
  [908, 488],
  [896, 492],
  [884, 494],
  [872, 496],
  [848, 497],
  [836, 498],
];

function normAngle(a) {
  while (a > Math.PI) a -= Math.PI * 2;
  while (a < -Math.PI) a += Math.PI * 2;
  return a;
}

export function headingFromTangent(t) {
  // Three.js 车辆 / 相机默认朝向 -Z
  return Math.atan2(-t.x, -t.z);
}

function buildScaledCurve(scale) {
  const pts = MONZA_POINTS.map(([x, z]) => new THREE.Vector3(x * scale, 0, z * scale));
  const curve = new THREE.CatmullRomCurve3(pts, true, 'centripetal');
  curve.arcLengthDivisions = 6000;
  return curve;
}

export class Track {
  constructor() {
    // 两次缩放让弧长精确落在 5793m
    let scale = 1;
    let curve = buildScaledCurve(scale);
    let length = curve.getLength();
    scale *= TARGET_LENGTH / length;
    curve = buildScaledCurve(scale);
    length = curve.getLength();
    scale *= TARGET_LENGTH / length;
    curve = buildScaledCurve(scale);

    this.curve = curve;
    this.length = curve.getLength();
    this.scale = scale;
    this.count = TRACK_SAMPLES;
    this.step = this.length / this.count;

    this.centers = [];
    this.tangents = [];
    this.rights = [];
    this.headings = new Float32Array(this.count);
    this.curvatures = new Float32Array(this.count);

    for (let i = 0; i < this.count; i++) {
      const u = i / this.count;
      const p = this.curve.getPointAt(u);
      const t = this.curve.getTangentAt(u);
      t.y = 0;
      t.normalize();
      this.centers.push(p);
      this.tangents.push(t);
      this.rights.push(new THREE.Vector3(-t.z, 0, t.x));
      this.headings[i] = headingFromTangent(t);
    }
    let maxCurv = 0;
    for (let i = 0; i < this.count; i++) {
      const prev = this.headings[(i - 1 + this.count) % this.count];
      const next = this.headings[(i + 1) % this.count];
      const dh = normAngle(next - prev);
      const k = dh / (2 * this.step);
      this.curvatures[i] = k;
      maxCurv = Math.max(maxCurv, Math.abs(k));
    }
    this.maxCurvature = maxCurv;
    this.minRadius = maxCurv > 0 ? 1 / maxCurv : Infinity;
  }

  wrapS(s) {
    const len = this.length;
    return ((s % len) + len) % len;
  }

  indexAt(s) {
    return Math.floor(this.wrapS(s) / this.step) % this.count;
  }

  curvatureAt(s) {
    const f = this.wrapS(s) / this.step;
    const i0 = Math.floor(f) % this.count;
    const i1 = (i0 + 1) % this.count;
    const a = f - Math.floor(f);
    return this.curvatures[i0] * (1 - a) + this.curvatures[i1] * a;
  }

  /** 精确采样：位置、切线、右向量、朝向。用于起终点线与车辆初始位置。 */
  frameAt(s, out) {
    const u = this.wrapS(s) / this.length;
    const p = out.center || (out.center = new THREE.Vector3());
    const t = out.tangent || (out.tangent = new THREE.Vector3());
    const r = out.right || (out.right = new THREE.Vector3());
    this.curve.getPointAt(u, p);
    this.curve.getTangentAt(u, t);
    t.y = 0;
    t.normalize();
    r.set(-t.z, 0, t.x);
    out.heading = headingFromTangent(t);
    out.curvature = this.curvatureAt(s);
    return out;
  }

  /** 基于预采样数组的快速帧（造景用）。 */
  sample(i, out) {
    const idx = ((i % this.count) + this.count) % this.count;
    out.center = this.centers[idx];
    out.tangent = this.tangents[idx];
    out.right = this.rights[idx];
    out.heading = this.headings[idx];
    out.curvature = this.curvatures[idx];
    return out;
  }

  /**
   * 根据世界坐标求最近赛道进度 s。只在 hintS 附近的采样窗口内搜索，
   * 适合每帧调用；返回 { s, lateral }（lateral 以右为正）。
   */
  locate(x, z, hintS, windowSamples = 36) {
    const base = Math.floor(this.wrapS(hintS) / this.step);
    let bestI = base;
    let bestD = Infinity;
    for (let d = -windowSamples; d <= windowSamples; d++) {
      const i = ((base + d) % this.count + this.count) % this.count;
      const c = this.centers[i];
      const dx = x - c.x, dz = z - c.z;
      const dist = dx * dx + dz * dz;
      if (dist < bestD) { bestD = dist; bestI = i; }
    }
    const c = this.centers[bestI];
    const t = this.tangents[bestI];
    const r = this.rights[bestI];
    const dx = x - c.x, dz = z - c.z;
    const along = dx * t.x + dz * t.z;
    const lateral = dx * r.x + dz * r.z;
    return { s: this.wrapS((bestI * this.step) + along), lateral };
  }
}

/** 沿赛道生成带状网格（路面、路肩、发光路缘等）。
 * 偏移以右为正；返回带 uv 的 BufferGeometry，法线朝上。 */
export function makeRibbonGeometry(track, minOffset, maxOffset, y, uvU = 1, uvVPerMeter = 0.125) {
  const positions = [];
  const uvs = [];
  const indices = [];
  const count = Math.min(track.count, 2400);
  const stride = track.length / count;
  for (let i = 0; i <= count; i++) {
    const idx = Math.floor((i / count) * track.count) % track.count;
    const c = track.centers[idx];
    const r = track.rights[idx];
    const s = i * stride;
    positions.push(
      c.x + r.x * minOffset, y, c.z + r.z * minOffset,
      c.x + r.x * maxOffset, y, c.z + r.z * maxOffset,
    );
    const v = s * uvVPerMeter;
    uvs.push(0, v, uvU, v);
    if (i < count) {
      const a = i * 2, b = a + 1, cIdx = a + 2, d = a + 3;
      indices.push(a, b, cIdx, b, d, cIdx);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

/** 沿某个横向偏移的竖直墙带（护栏 / 路缘立面）。 */
export function makeWallGeometry(track, offset, y0, y1, uvVPerMeter = 0.25) {
  const positions = [];
  const uvs = [];
  const indices = [];
  const count = Math.min(track.count, 1800);
  const stride = track.length / count;
  for (let i = 0; i <= count; i++) {
    const idx = Math.floor((i / count) * track.count) % track.count;
    const c = track.centers[idx];
    const r = track.rights[idx];
    const x = c.x + r.x * offset;
    const z = c.z + r.z * offset;
    positions.push(x, y0, z, x, y1, z);
    const v = i * stride * uvVPerMeter;
    uvs.push(v, 0, v, 1);
    if (i < count) {
      const a = i * 2, b = a + 1, cIdx = a + 2, d = a + 3;
      indices.push(a, cIdx, b, b, cIdx, d);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

/** 棋盘格起终点线。 */
export function makeStartLineGeometry(track, width = ROAD_HALF * 2 - 1.2, depth = 2.8, y = 0.06) {
  const f = track.frameAt(0, {});
  const positions = [];
  const uvs = [];
  const indices = [];
  const cols = 16, rows = 3;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const x0 = -width / 2 + (c / cols) * width;
      const x1 = -width / 2 + ((c + 1) / cols) * width;
      const z0 = -depth / 2 + (r / rows) * depth;
      const z1 = -depth / 2 + ((r + 1) / rows) * depth;
      const base = positions.length / 3;
      for (const [lx, lz] of [[x0, z0], [x1, z0], [x0, z1], [x1, z1]]) {
        positions.push(f.center.x + f.right.x * lx + f.tangent.x * lz, y, f.center.z + f.right.z * lx + f.tangent.z * lz);
      }
      const shade = (r + c) % 2 === 0 ? 1 : 0;
      uvs.push(shade, 0, shade, 0, shade, 0, shade, 0);
      indices.push(base, base + 1, base + 2, base + 1, base + 3, base + 2);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}
