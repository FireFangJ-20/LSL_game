/* 程序化环城赛道：闭合样条、采样帧、路面 / 标线 / 护栏网格。 */
import * as THREE from 'three';

export const ROAD_HALF = 8.4;          // 路面半宽（米）
export const LANE_CENTERS = [-5.1, -1.7, 1.7, 5.1];
export const PLAYER_START_LANE = 1.7;  // 右侧第二车道
export const TRACK_SAMPLES = 1800;

const CONTROL_POINTS = [
  [-110, 30], [-120, -80], [-90, -180], [-10, -260], [100, -280],
  [200, -240], [260, -160], [250, -50], [300, 40], [280, 140],
  [190, 190], [80, 170], [10, 210], [-70, 180], [-100, 110],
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

export class Track {
  constructor() {
    const pts = CONTROL_POINTS.map(([x, z]) => new THREE.Vector3(x, 0, z));
    this.curve = new THREE.CatmullRomCurve3(pts, true, 'centripetal');
    this.curve.arcLengthDivisions = 4000;
    this.length = this.curve.getLength();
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

  /** 精确采样：位置、切线、右向量、朝向。用于车辆和相机。 */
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
}

/**
 * 沿赛道生成带状网格（路面、人行道、发光路缘等）。
 * 偏移以右为正；返回带 uv 的 BufferGeometry，法线朝上。
 */
export function makeRibbonGeometry(track, minOffset, maxOffset, y, uvU = 1, uvVPerMeter = 0.125) {
  const positions = [];
  const uvs = [];
  const indices = [];
  const count = Math.min(track.count, 1600);
  const stride = track.length / count;
  for (let i = 0; i <= count; i++) {
    const idx = i % track.count;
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
  const count = Math.min(track.count, 1200);
  const stride = track.length / count;
  for (let i = 0; i <= count; i++) {
    const idx = i % track.count;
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

/** 虚线：沿 offset 偏移，dash 米实线 + gap 米空段。 */
export function makeDashGeometry(track, offset, width, dash = 4, gap = 6, y = 0.045) {
  const positions = [];
  const uvs = [];
  const indices = [];
  let vIndex = 0;
  for (let s = 0; s < track.length - 0.5; s += dash + gap) {
    const s2 = Math.min(s + dash, track.length - 0.01);
    const n = Math.max(1, Math.ceil((s2 - s) / 12));
    for (let k = 0; k < n; k++) {
      const sa = s + (s2 - s) * (k / n);
      const sb = s + (s2 - s) * ((k + 1) / n);
      const fa = track.frameAt(sa, {});
      const fb = track.frameAt(sb, {});
      const ax0 = fa.center.x + fa.right.x * (offset - width / 2), az0 = fa.center.z + fa.right.z * (offset - width / 2);
      const ax1 = fa.center.x + fa.right.x * (offset + width / 2), az1 = fa.center.z + fa.right.z * (offset + width / 2);
      const bx0 = fb.center.x + fb.right.x * (offset - width / 2), bz0 = fb.center.z + fb.right.z * (offset - width / 2);
      const bx1 = fb.center.x + fb.right.x * (offset + width / 2), bz1 = fb.center.z + fb.right.z * (offset + width / 2);
      positions.push(ax0, y, az0, ax1, y, az1, bx0, y, bz0, bx1, y, bz1);
      uvs.push(0, 0, 1, 0, 0, 1, 1, 1);
      indices.push(vIndex, vIndex + 1, vIndex + 2, vIndex + 1, vIndex + 3, vIndex + 2);
      vIndex += 4;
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
export function makeStartLineGeometry(track, width = ROAD_HALF * 2 - 1.6, depth = 2.6, y = 0.06) {
  const f = track.frameAt(0, {});
  const positions = [];
  const uvs = [];
  const indices = [];
  const cols = 14, rows = 3;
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
