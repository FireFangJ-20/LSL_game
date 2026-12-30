/* 程序化夜之城：路面、标线、楼群、路灯、龙门架、LED 广告与全景夜空。 */
import * as THREE from 'three';
import {
  ROAD_HALF, makeRibbonGeometry, makeWallGeometry, makeStartLineGeometry,
} from './track.js';
import {
  mulberry32, makeAsphaltTexture, makeConcreteTexture, makeSidewalkTexture,
  makeWindowTexture, makePoolTexture, makeBillboardTexture,
  makeRoadSignTexture, makeEnvTexture, makeKerbTexture,
} from './textures.js';

const BILLBOARDS = [
  { title: '流水夜行', sub: 'NIGHT FLOW · MONZA 5.793 KM', c1: '#62e6ff', c2: '#ff5f9e', badge: '06' },
  { title: '蒙扎赛道', sub: 'AUTODROMO NAZIONALE MONZA', c1: '#7df0a8', c2: '#ff5f9e', badge: 'IT' },
  { title: 'LOL哥真胆大', sub: 'MIDNIGHT SURVIVAL · 60s', c1: '#ffc46b', c2: '#ff5f9e', badge: '01' },
  { title: '八圣农贸市场', sub: 'MARKET BATTLE · 1V1', c1: '#7df0a8', c2: '#62e6ff', badge: '02' },
  { title: '流水之殇', sub: 'BOSS RAID · STAGE 01-08', c1: '#6fb4ff', c2: '#ffb35c', badge: '03' },
  { title: '灵跑', sub: 'CHAT RUNNER · KEEP THE TOPIC', c1: '#9dffd9', c2: '#b39bff', badge: '04' },
  { title: '军协的分裂', sub: 'THE SPLIT · 18 MOVES', c1: '#ff9cc5', c2: '#ffd27a', badge: '05' },
];

function pushVert(arr, x, y, z) { arr.push(x, y, z); }

function pushTriPos(positions, a, b, c) {
  positions.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
}

function pushTriUV(uvs, a, b, c) { uvs.push(a[0], a[1], b[0], b[1], c[0], c[1]); }

/** 合并盒体（仅四个立面），UV 以 12m 为周期与窗格贴图对齐。 */
class BoxBatch {
  constructor() {
    this.positions = []; this.normals = []; this.uvs = []; this.colors = []; this.indices = [];
  }

  addFace(a, b, c, d, normal, uvW, uvH, cos, sin, tx, ty, tz, color, tile = 12) {
    const rot = (p) => [
      cos * p[0] + sin * p[2] + tx,
      p[1] + ty,
      -sin * p[0] + cos * p[2] + tz,
    ];
    const rn = [cos * normal[0] + sin * normal[2], normal[1], -sin * normal[0] + cos * normal[2]];
    const A = rot(a), B = rot(b), C = rot(c), D = rot(d);
    const e1 = [B[0] - A[0], B[1] - A[1], B[2] - A[2]];
    const e2 = [C[0] - A[0], C[1] - A[1], C[2] - A[2]];
    const cx = e1[1] * e2[2] - e1[2] * e2[1];
    const cy = e1[2] * e2[0] - e1[0] * e2[2];
    const cz = e1[0] * e2[1] - e1[1] * e2[0];
    let pts = [A, B, C, D];
    let uv = [[0, 0], [uvW / tile, 0], [uvW / tile, uvH / tile], [0, uvH / tile]];
    if (cx * rn[0] + cy * rn[1] + cz * rn[2] < 0) {
      pts = [A, D, C, B];
      uv = [[0, 0], [0, uvH / tile], [uvW / tile, uvH / tile], [uvW / tile, 0]];
    }
    const base = this.positions.length / 3;
    for (let i = 0; i < 4; i++) {
      this.positions.push(pts[i][0], pts[i][1], pts[i][2]);
      this.normals.push(rn[0], rn[1], rn[2]);
      this.uvs.push(uv[i][0], uv[i][1]);
      this.colors.push(color[0], color[1], color[2]);
    }
    this.indices.push(base, base + 1, base + 2, base, base + 2, base + 3);
  }

  addBox(cx, baseY, cz, heading, dimX, dimZ, height, color, tile = 12) {
    const cos = Math.cos(heading), sin = Math.sin(heading);
    const hx = dimX / 2, hz = dimZ / 2;
    // +X / -X 面：宽度沿 Z
    this.addFace(
      [hx, 0, hz], [hx, 0, -hz], [hx, height, -hz], [hx, height, hz],
      [1, 0, 0], dimZ, height, cos, sin, cx, baseY, cz, color, tile,
    );
    this.addFace(
      [-hx, 0, -hz], [-hx, 0, hz], [-hx, height, hz], [-hx, height, -hz],
      [-1, 0, 0], dimZ, height, cos, sin, cx, baseY, cz, color, tile,
    );
    // +Z / -Z 面：宽度沿 X
    this.addFace(
      [-hx, 0, hz], [hx, 0, hz], [hx, height, hz], [-hx, height, hz],
      [0, 0, 1], dimX, height, cos, sin, cx, baseY, cz, color, tile,
    );
    this.addFace(
      [hx, 0, -hz], [-hx, 0, -hz], [-hx, height, -hz], [hx, height, -hz],
      [0, 0, -1], dimX, height, cos, sin, cx, baseY, cz, color, tile,
    );
  }

  build() {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(this.positions, 3));
    geo.setAttribute('normal', new THREE.Float32BufferAttribute(this.normals, 3));
    geo.setAttribute('uv', new THREE.Float32BufferAttribute(this.uvs, 2));
    geo.setAttribute('color', new THREE.Float32BufferAttribute(this.colors, 3));
    geo.setIndex(this.indices);
    return geo;
  }
}

class SimpleBatch {
  constructor() { this.positions = []; this.normals = []; this.indices = []; }
  addBox(cx, baseY, cz, sx, sy, sz, rotY = 0) {
    const hx = sx / 2, hy = sy / 2, hz = sz / 2;
    const cos = Math.cos(rotY), sin = Math.sin(rotY);
    const faces = [
      [[hx, -hy, hz], [hx, -hy, -hz], [hx, hy, -hz], [hx, hy, hz], [1, 0, 0]],
      [[-hx, -hy, -hz], [-hx, -hy, hz], [-hx, hy, hz], [-hx, hy, -hz], [-1, 0, 0]],
      [[-hx, hy, hz], [hx, hy, hz], [hx, hy, -hz], [-hx, hy, -hz], [0, 1, 0]],
      [[-hx, -hy, -hz], [hx, -hy, -hz], [hx, -hy, hz], [-hx, -hy, hz], [0, -1, 0]],
      [[-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz], [0, 0, 1]],
      [[hx, -hy, -hz], [-hx, -hy, -hz], [-hx, hy, -hz], [hx, hy, -hz], [0, 0, -1]],
    ];
    for (const [a, b, c, d, n] of faces) {
      const base = this.positions.length / 3;
      for (const p of [a, b, c, d]) {
        this.positions.push(
          cos * p[0] + sin * p[2] + cx,
          p[1] + baseY + hy,
          -sin * p[0] + cos * p[2] + cz,
        );
        this.normals.push(
          cos * n[0] + sin * n[2],
          n[1],
          -sin * n[0] + cos * n[2],
        );
      }
      this.indices.push(base, base + 1, base + 2, base, base + 2, base + 3);
    }
  }
  build() {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(this.positions, 3));
    geo.setAttribute('normal', new THREE.Float32BufferAttribute(this.normals, 3));
    if (this.indices) geo.setIndex(this.indices);
    return geo;
  }
}

function stringToSeed(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
  return h >>> 0;
}

function makeStartCheckerTexture() {
  const c = document.createElement('canvas');
  c.width = 4; c.height = 1;
  const ctx = c.getContext('2d');
  ctx.fillStyle = '#e9eef8'; ctx.fillRect(0, 0, 2, 1);
  ctx.fillStyle = '#0a0d16'; ctx.fillRect(2, 0, 2, 1);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.minFilter = THREE.NearestFilter;
  tex.magFilter = THREE.NearestFilter;
  return tex;
}

export function buildCity(scene, track) {
  const rng = mulberry32(20261230);

  // ---------- 环境与雾 ----------
  // 夜景使用无光照 Basic 材质，不再生成 PMREM 环境反射贴图，也不挂载实时灯光。
  const envTex = makeEnvTexture();
  scene.background = envTex;
  // 雾更淡、可视距离更远，方便提前看到弯道；远裁剪面同步由 main.js 调整到 1800m。
  scene.fog = new THREE.FogExp2(0x080b20, 0.00095);

  // ---------- 路面 ----------
  const asphalt = makeAsphaltTexture();
  asphalt.repeat.set(6, 1);
  const roadMat = new THREE.MeshBasicMaterial({ map: asphalt, color: 0xdfe7f7, fog: true });
  const roadGeo = makeRibbonGeometry(track, -ROAD_HALF, ROAD_HALF, 0.02, 6, 1 / 9);
  const road = new THREE.Mesh(roadGeo, roadMat);
  road.frustumCulled = false;
  scene.add(road);

  // 人行道 / 路肩
  const concrete = makeConcreteTexture();
  const sidewalkTex = makeSidewalkTexture();
  const sidewalkMat = new THREE.MeshBasicMaterial({ map: sidewalkTex, color: 0xdfe6f5, fog: true });
  for (const side of [-1, 1]) {
    const a = Math.min(side * ROAD_HALF, side * (ROAD_HALF + 2.2));
    const b = Math.max(side * ROAD_HALF, side * (ROAD_HALF + 2.2));
    const walk = new THREE.Mesh(makeRibbonGeometry(track, a, b, 0.13, 2, 1 / 3), sidewalkMat);
    walk.frustumCulled = false;
    scene.add(walk);

    // 路缘立面
    const wallMat = new THREE.MeshBasicMaterial({
      map: concrete, color: 0xcfd8ea, side: THREE.DoubleSide, fog: true,
    });
    const outer = side * (ROAD_HALF + 2.2);
    const curb = new THREE.Mesh(makeWallGeometry(track, side * ROAD_HALF, 0.02, 0.13), wallMat);
    curb.frustumCulled = false;
    scene.add(curb);

    const wall = new THREE.Mesh(makeWallGeometry(track, outer, 0.13, 1.18), wallMat);
    wall.frustumCulled = false;
    scene.add(wall);

    // 护栏顶部霓虹灯带：右侧青蓝、左侧洋红
    const railMat = new THREE.MeshBasicMaterial({
      color: side > 0 ? 0x4bdcff : 0xff4f97, fog: true,
    });
    const railGeo = makeRibbonGeometry(track, outer - 0.13, outer + 0.13, 1.2, 1, 1 / 10);
    const rail = new THREE.Mesh(railGeo, railMat);
    rail.frustumCulled = false;
    scene.add(rail);

    // 内侧低反光饰条
    const railLowMat = new THREE.MeshBasicMaterial({ color: side > 0 ? 0x1b6b8c : 0x7a2450, fog: true });
    const railLow = new THREE.Mesh(makeRibbonGeometry(track, outer - 0.06, outer + 0.06, 0.22, 1, 1 / 10), railLowMat);
    railLow.frustumCulled = false;
    scene.add(railLow);
  }

  // 蒙扎赛道边界：白色边线 + 红白路肩（没有城市车道线）
  const lineMat = new THREE.MeshBasicMaterial({ color: 0xd8e2f2, fog: true });
  const kerbMat = new THREE.MeshBasicMaterial({ map: makeKerbTexture(), fog: true });
  for (const side of [-1, 1]) {
    const lineOff = side * (ROAD_HALF - 0.5);
    const line = new THREE.Mesh(makeRibbonGeometry(track, lineOff - 0.09, lineOff + 0.09, 0.052, 1, 0.2), lineMat);
    line.frustumCulled = false;
    scene.add(line);
    const k0 = side > 0 ? ROAD_HALF - 0.12 : -(ROAD_HALF + 0.55);
    const k1 = side > 0 ? ROAD_HALF + 0.55 : -(ROAD_HALF - 0.12);
    const kerb = new THREE.Mesh(makeRibbonGeometry(track, k0, k1, 0.045, 1, 1 / 4.5), kerbMat);
    kerb.frustumCulled = false;
    scene.add(kerb);
  }
  // 起终点棋盘格
  const startLine = new THREE.Mesh(
    makeStartLineGeometry(track, ROAD_HALF * 2 - 1.4, 2.8, 0.062),
    new THREE.MeshBasicMaterial({ map: makeStartCheckerTexture(), fog: true }),
  );
  startLine.frustumCulled = false;
  scene.add(startLine);

  // ---------- 楼群 ----------
  const styles = ['warm', 'cool', 'mixed', 'dim'];
  const batches = {};
  styles.forEach((style, i) => {
    batches[style] = new BoxBatch();
  });
  const materialByStyle = {};
  styles.forEach((style, i) => {
    const tex = makeWindowTexture(style, i + 1);
    materialByStyle[style] = new THREE.MeshBasicMaterial({
      map: tex, color: style === 'dim' ? 0xe8e8e8 : 0xffffff, vertexColors: true, fog: true,
    });
  });
  const beacons = new SimpleBatch();
  const billboardItems = [];

  for (const side of [-1, 1]) {
    // 内排（临街）
    let s = 6 + rng() * 12;
    while (s < track.length - 12) {
      if (rng() < 0.13) { s += 14 + rng() * 16; continue; }
      const along = 3 * Math.round((10 + rng() * 8) / 3);        // 沿路宽度 9~18m
      const depth = 3 * Math.round((12 + rng() * 10) / 3);       // 径向进深 12~21m
      const t = rng();
      const height = 3 * Math.round((15 + t * t * 72 + rng() * 12) / 3);
      const dist = ROAD_HALF + 2.2 + 3.2 + depth / 2 + rng() * 1.8;
      const frame = track.frameAt(s, {});
      const px = frame.center.x + frame.right.x * side * dist;
      const pz = frame.center.z + frame.right.z * side * dist;
      const style = rng() < 0.36 ? 'warm' : rng() < 0.42 ? 'cool' : rng() < 0.55 ? 'mixed' : 'dim';
      const tint = 0.8 + rng() * 0.25;
      const color = [tint, tint * (0.93 + rng() * 0.08), tint * (0.9 + rng() * 0.14)];
      batches[style].addBox(px, 0.1, pz, frame.heading, depth, along, height, color);

      if (height > 42 && rng() < 0.55) {
        beacons.addBox(px, height + 0.1, pz, 0.55, 0.55, 0.55);
      }

      // 部分临街建筑挂 LED 广告牌
      if (height > 27 && along >= 12 && rng() < 0.3 && billboardItems.length < BILLBOARDS.length) {
        const bb = BILLBOARDS[billboardItems.length % BILLBOARDS.length];
        const frontDist = dist - depth / 2 - 0.15;
        const bx = frame.center.x + frame.right.x * side * frontDist;
        const bz = frame.center.z + frame.right.z * side * frontDist;
        billboardItems.push({
          x: bx, y: 7.6 + rng() * 2.2, z: bz, heading: frame.heading, side, width: Math.min(10.5, along - 2), ...bb,
        });
      }
      s += along + 4 + rng() * 9;
    }

    // 外排（高楼天际线）
    let s2 = 14 + rng() * 18;
    while (s2 < track.length - 18) {
      const along = 3 * Math.round((16 + rng() * 14) / 3);
      const depth = 3 * Math.round((15 + rng() * 12) / 3);
      const height = 3 * Math.round((42 + rng() * 76) / 3);
      const dist = ROAD_HALF + 2.2 + 30 + rng() * 15 + depth / 2;
      const frame = track.frameAt(s2, {});
      const px = frame.center.x + frame.right.x * side * dist;
      const pz = frame.center.z + frame.right.z * side * dist;
      const style = rng() < 0.32 ? 'warm' : rng() < 0.4 ? 'cool' : rng() < 0.6 ? 'mixed' : 'dim';
      const tint = 0.85 + rng() * 0.2;
      batches[style].addBox(px, 0.1, pz, frame.heading, depth, along, height,
        [tint, tint * (0.94 + rng() * 0.08), tint * (0.92 + rng() * 0.12)]);
      if (rng() < 0.75) beacons.addBox(px, height + 0.1, pz, 0.7, 0.7, 0.7);
      s2 += along + 3 + rng() * 10;
    }
  }

  styles.forEach((style) => {
    const geo = batches[style].build();
    if (!geo.getAttribute('position').count) return;
    const mesh = new THREE.Mesh(geo, materialByStyle[style]);
    mesh.frustumCulled = false;
    scene.add(mesh);
  });
  if (beacons.positions.length) {
    const mesh = new THREE.Mesh(
      beacons.build(),
      new THREE.MeshBasicMaterial({ color: 0xff335c, fog: true, toneMapped: false }),
    );
    mesh.frustumCulled = false;
    scene.add(mesh);
  }

  // LED 广告牌（屏幕共用每个版面 1 张纹理；背板合并进同一批次，减少 draw call）
  const backingMat = new THREE.MeshBasicMaterial({ color: 0x0c1020, fog: true });
  const backingBatch = new SimpleBatch();
  for (const item of billboardItems) {
    const rot = item.heading + (item.side > 0 ? -Math.PI / 2 : Math.PI / 2);
    const w = item.width, h = w * 0.39;
    const tex = makeBillboardTexture(item);
    const screen = new THREE.Mesh(
      new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({ map: tex, fog: true }),
    );
    screen.position.set(item.x + Math.sin(rot) * 0.14, item.y, item.z + Math.cos(rot) * 0.14);
    screen.rotation.y = rot;
    scene.add(screen);
    backingBatch.addBox(item.x, item.y - (h + 0.35) / 2, item.z, w + 0.35, h + 0.35, 0.22, rot);
  }

  // ---------- 路灯与地面光斑 ----------
  const lightCountPerSide = Math.floor(track.length / 30);
  const totalLights = lightCountPerSide * 2;
  const poleGeo = new THREE.CylinderGeometry(0.07, 0.12, 8.6, 6);
  poleGeo.translate(0, 4.3, 0);
  const armGeo = new THREE.BoxGeometry(2.5, 0.09, 0.12);
  armGeo.translate(-1.25, 8.5, 0);
  const lampGeo = new THREE.BoxGeometry(0.72, 0.1, 0.28);
  lampGeo.translate(-2.35, 8.43, 0);
  const poleMat = new THREE.MeshBasicMaterial({ color: 0x3a4666, fog: true });
  const lampMat = new THREE.MeshBasicMaterial({ color: 0xffd49a, toneMapped: true, fog: true });
  const poles = new THREE.InstancedMesh(poleGeo, poleMat, totalLights);
  const arms = new THREE.InstancedMesh(armGeo, poleMat, totalLights);
  const lamps = new THREE.InstancedMesh(lampGeo, lampMat, totalLights);
  poles.frustumCulled = arms.frustumCulled = lamps.frustumCulled = false;

  const poolGeo = new THREE.PlaneGeometry(17, 28);
  poolGeo.rotateX(-Math.PI / 2);
  const poolMat = new THREE.MeshBasicMaterial({
    map: makePoolTexture(), color: 0xffb36b, transparent: true, opacity: 0.4,
    depthWrite: false, fog: true,
  });
  const pools = new THREE.InstancedMesh(poolGeo, poolMat, totalLights);
  pools.frustumCulled = false;
  pools.renderOrder = 2;

  const dummy = new THREE.Object3D();
  let li = 0;
  for (const side of [-1, 1]) {
    for (let k = 0; k < lightCountPerSide; k++) {
      const s = (k + 0.35) * (track.length / lightCountPerSide) + (side > 0 ? 0 : 7);
      const f = track.frameAt(s, {});
      const off = side * (ROAD_HALF + 2.2 + 0.6);
      const px = f.center.x + f.right.x * off;
      const pz = f.center.z + f.right.z * off;
      const armYaw = f.heading + (side > 0 ? 0 : Math.PI);
      dummy.position.set(px, 0.1, pz); dummy.rotation.set(0, f.heading, 0); dummy.scale.set(1, 1, 1); dummy.updateMatrix();
      poles.setMatrixAt(li, dummy.matrix);
      dummy.position.set(px, 0.1, pz); dummy.rotation.set(0, armYaw, 0); dummy.updateMatrix();
      arms.setMatrixAt(li, dummy.matrix);
      lamps.setMatrixAt(li, dummy.matrix);

      // 地面光斑投在灯具下方偏路内
      const poolOff = side * (ROAD_HALF - 2.0);
      dummy.position.set(f.center.x + f.right.x * poolOff, 0.075, f.center.z + f.right.z * poolOff);
      dummy.rotation.set(0, f.heading, 0);
      dummy.scale.set(1, 1, 1.1);
      dummy.updateMatrix();
      pools.setMatrixAt(li, dummy.matrix);
      li++;
    }
  }
  poles.instanceMatrix.needsUpdate = true;
  arms.instanceMatrix.needsUpdate = true;
  lamps.instanceMatrix.needsUpdate = true;
  pools.instanceMatrix.needsUpdate = true;
  scene.add(poles, arms, lamps, pools);

  // ---------- 龙门架与路牌（立柱/横梁/灯带/背板合并批次，路牌保留独立贴图） ----------
  const gantryFrameMat = new THREE.MeshBasicMaterial({ color: 0x3c4868, fog: true });
  const gantryStripMat = new THREE.MeshBasicMaterial({ color: 0x62e6ff, toneMapped: false, fog: true });
  const gantryFrameBatch = new SimpleBatch();
  const gantryStripBatch = new SimpleBatch();
  const gantrySpecs = [
    { p: 0.012, title: '蒙扎赛道', sub: 'AUTODROMO NAZIONALE MONZA · 5.793 km' },
    { p: 0.115, title: 'SECTOR 1', sub: 'VARIANTE DEL RETTIFILO → CURVA GRANDE' },
    { p: 0.33, title: 'SECTOR 2', sub: 'LESMO → VARIANTE ASCARI' },
    { p: 0.6, title: 'SECTOR 3', sub: 'RETTIFILO → CURVA PARABOLICA' },
    { p: 0.86, title: 'CURVA PARABOLICA', sub: 'MONZA · 5.793 km' },
  ];
  for (const spec of gantrySpecs) {
    const s = spec.p * track.length;
    const f = track.frameAt(s, {});
    const yaw = f.heading;
    const cos = Math.cos(yaw), sin = Math.sin(yaw);
    const toWorld = (lx, lz) => ({
      x: f.center.x + cos * lx + sin * lz,
      z: f.center.z - sin * lx + cos * lz,
    });
    const placeBox = (batch, lx, ly, lz, sx, sy, sz) => {
      const pos = toWorld(lx, lz);
      batch.addBox(pos.x, f.center.y + ly - sy / 2, pos.z, sx, sy, sz, yaw);
    };
    const span = ROAD_HALF + 2.2 + 0.25; // 龙门架立柱放在护栏外侧
    for (const x of [-span, span]) placeBox(gantryFrameBatch, x, 3.7, 0, 0.3, 7.2, 0.3);
    placeBox(gantryFrameBatch, 0, 6.95, 0, span * 2 + 0.4, 0.36, 0.4);
    placeBox(gantryStripBatch, 0, 6.74, 0.18, span * 2 - 0.6, 0.06, 0.12);
    placeBox(backingBatch, 0, 5.55, 0.16, 7.6, 2.42, 0.14);

    const signPos = toWorld(0, 0.245);
    const sign = new THREE.Mesh(
      new THREE.PlaneGeometry(7.4, 2.24),
      new THREE.MeshBasicMaterial({ map: makeRoadSignTexture(spec.title, spec.sub), fog: true }),
    );
    sign.position.set(signPos.x, 5.55, signPos.z);
    sign.rotation.y = yaw;
    scene.add(sign);
  }
  const addBatchMesh = (batch, material) => {
    if (!batch.positions.length) return;
    const mesh = new THREE.Mesh(batch.build(), material);
    mesh.frustumCulled = false;
    scene.add(mesh);
  };
  addBatchMesh(backingBatch, backingMat);
  addBatchMesh(gantryFrameBatch, gantryFrameMat);
  addBatchMesh(gantryStripBatch, gantryStripMat);

  return { envTex, roadMat, materialByStyle };
}
