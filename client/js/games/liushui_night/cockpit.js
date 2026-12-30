/* 第一视角驾驶舱：仪表台、方向盘、屏幕、后视镜与引擎盖。 */
import * as THREE from 'three';

const CJK = '"Noto Sans CJK SC","PingFang SC","Microsoft YaHei",sans-serif';
const MONO = '"SFMono-Regular",Consolas,"Liberation Mono",monospace';

function makeCanvas(w, h) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  return c;
}

function formatTime(sec) {
  if (sec === null || sec === undefined) return '--:--.--';
  const m = Math.floor(sec / 60);
  const s = sec - m * 60;
  return `${m}:${s < 10 ? '0' : ''}${s.toFixed(2)}`;
}

export function createCockpit(rig, mainCamera, mirrorTarget) {
  const group = new THREE.Group();
  group.name = 'cockpit';
  rig.add(group);

  const layer = (obj, l = 1) => { obj.layers.set(l); return obj; };
  const add = (mesh) => { layer(mesh); group.add(mesh); return mesh; };

  // ---------- 材质 ----------
  const matDash = new THREE.MeshStandardMaterial({ color: 0x1a2132, roughness: 0.82, metalness: 0.12, envMapIntensity: 0.55 });
  const matDash2 = new THREE.MeshStandardMaterial({ color: 0x252e44, roughness: 0.66, metalness: 0.22, envMapIntensity: 0.65 });
  const matTrim = new THREE.MeshStandardMaterial({ color: 0x9aa8c4, roughness: 0.28, metalness: 0.86, envMapIntensity: 1.2 });
  const matLeather = new THREE.MeshStandardMaterial({ color: 0x0d1018, roughness: 0.58, metalness: 0.08, envMapIntensity: 0.4 });
  const matDark = new THREE.MeshStandardMaterial({ color: 0x070a12, roughness: 0.5, metalness: 0.3, envMapIntensity: 0.4 });
  const matHood = new THREE.MeshPhysicalMaterial({
    color: 0x1b355f, roughness: 0.26, metalness: 0.62, clearcoat: 0.9, clearcoatRoughness: 0.12, envMapIntensity: 1.5, emissive: 0x07152e, emissiveIntensity: 0.8,
  });
  const accentCyan = new THREE.MeshBasicMaterial({ color: 0x62e6ff, toneMapped: false });
  const accentPink = new THREE.MeshBasicMaterial({ color: 0xff5f9e, toneMapped: false });
  const accentDim = new THREE.MeshBasicMaterial({ color: 0x2d7d9c, toneMapped: true });

  // ---------- 仪表台 ----------
  const dashTop = add(new THREE.Mesh(new THREE.BoxGeometry(1.84, 0.07, 0.56), matDash2));
  dashTop.position.set(0, 1.015, -0.93);
  dashTop.rotation.x = -0.045;

  const dashFront = add(new THREE.Mesh(new THREE.BoxGeometry(1.84, 0.27, 0.09), matDash));
  dashFront.position.set(0, 0.872, -0.67);

  const dashLower = add(new THREE.Mesh(new THREE.BoxGeometry(1.84, 0.75, 0.5), matDash));
  dashLower.position.set(0, 0.42, -0.82);

  // 仪表台氛围灯带
  const strip = add(new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.012, 0.012), accentDim));
  strip.position.set(0, 1.055, -0.638);
  add(new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.014, 0.014), accentCyan)).position.set(-0.76, 0.82, -0.585);
  add(new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.014, 0.014), accentPink)).position.set(0.78, 0.82, -0.585);

  // 仪表遮光罩
  const binnacle = add(new THREE.Mesh(new THREE.BoxGeometry(0.48, 0.035, 0.2), matDash2));
  binnacle.position.set(-0.36, 1.085, -0.68);
  binnacle.rotation.x = -0.12;

  // 出风口
  for (const x of [-0.78, 0.62, 0.76]) {
    const vent = add(new THREE.Mesh(new THREE.BoxGeometry(0.11, 0.055, 0.025), matDark));
    vent.position.set(x, 0.89, -0.62);
  }

  // ---------- 中控屏与仪表屏 ----------
  const clusterCanvas = makeCanvas(1024, 512);
  const clusterCtx = clusterCanvas.getContext('2d');
  const clusterTex = new THREE.CanvasTexture(clusterCanvas);
  clusterTex.colorSpace = THREE.SRGBColorSpace;
  clusterTex.anisotropy = 8;
  const clusterScreen = add(new THREE.Mesh(
    new THREE.PlaneGeometry(0.38, 0.19),
    new THREE.MeshBasicMaterial({ map: clusterTex, toneMapped: false }),
  ));
  clusterScreen.position.set(-0.36, 0.985, -0.613);

  const centerCanvas = makeCanvas(768, 384);
  const centerCtx = centerCanvas.getContext('2d');
  const centerTex = new THREE.CanvasTexture(centerCanvas);
  centerTex.colorSpace = THREE.SRGBColorSpace;
  centerTex.anisotropy = 8;
  const centerScreen = add(new THREE.Mesh(
    new THREE.PlaneGeometry(0.33, 0.165),
    new THREE.MeshBasicMaterial({ map: centerTex, toneMapped: false }),
  ));
  centerScreen.position.set(0.18, 0.975, -0.613);

  // 屏幕玻璃反光层
  const glassScreenMat = new THREE.MeshBasicMaterial({
    color: 0x9ecbff, transparent: true, opacity: 0.05, depthWrite: false,
  });
  const glassA = add(new THREE.Mesh(new THREE.PlaneGeometry(0.39, 0.2), glassScreenMat));
  glassA.position.set(-0.36, 0.985, -0.61);
  const glassB = add(new THREE.Mesh(new THREE.PlaneGeometry(0.33, 0.17), glassScreenMat));
  glassB.position.set(0.18, 0.975, -0.61);

  // ---------- A 柱 / 车顶 / 车门 ----------
  for (const side of [-1, 1]) {
    const pillar = add(new THREE.Mesh(new THREE.BoxGeometry(0.085, 0.92, 0.2), matDash));
    pillar.position.set(side * 0.85, 1.35, -0.72);
    pillar.rotation.z = side * 0.15;
    pillar.rotation.x = 0.42;

    const door = add(new THREE.Mesh(new THREE.BoxGeometry(0.075, 0.7, 1.72), matDash));
    door.position.set(side * 0.905, 0.84, 0.08);

    const doorTrim = add(new THREE.Mesh(new THREE.BoxGeometry(0.012, 0.36, 0.86), matDash2));
    doorTrim.position.set(side * 0.862, 0.9, -0.15);

    const doorStrip = add(new THREE.Mesh(new THREE.BoxGeometry(0.01, 0.012, 1.0), accentDim));
    doorStrip.position.set(side * 0.855, 1.075, 0.05);

    // 车窗玻璃（仅轻微着色）
    const glass = add(new THREE.Mesh(
      new THREE.PlaneGeometry(1.5, 0.42),
      new THREE.MeshBasicMaterial({ color: 0x7fb4ff, transparent: true, opacity: 0.08, side: THREE.DoubleSide, depthWrite: false }),
    ));
    glass.position.set(side * 0.9, 1.4, 0.1);
    glass.rotation.y = side * Math.PI / 2;

    const bPillar = add(new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.46, 0.11), matDash));
    bPillar.position.set(side * 0.895, 1.4, 0.72);

    // 座椅肩部轮廓（左右边缘）
    const seat = add(new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.5, 0.22), matDash2));
    seat.position.set(side * 0.55, 0.8, 0.66);
    seat.rotation.x = 0.12;
  }

  const header = add(new THREE.Mesh(new THREE.BoxGeometry(1.8, 0.1, 0.22), matDash));
  header.position.set(0, 1.74, -0.52);
  header.rotation.x = -0.16;

  const roof = add(new THREE.Mesh(new THREE.BoxGeometry(1.8, 0.06, 1.72), matDash));
  roof.position.set(0, 1.8, 0.3);

  // 遮阳板
  for (const side of [-1, 1]) {
    const visor = add(new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.045, 0.2), matDash2));
    visor.position.set(side * 0.42, 1.685, -0.57);
    visor.rotation.x = 0.28;
  }

  // ---------- 引擎盖 ----------
  {
    const cols = 5, rows = 5;
    const positions = [], uvs = [], indices = [];
    for (let r = 0; r <= rows; r++) {
      const t = r / rows;
      const z = -1.16 - t * 1.42;
      const y = 1.055 - t * 0.17;
      const half = 0.88 - t * 0.09;
      for (let c = 0; c <= cols; c++) {
        const u = c / cols;
        const x = (u - 0.5) * 2 * half;
        const crown = Math.sin(u * Math.PI) * (0.045 - t * 0.018) + Math.sin(u * Math.PI * 3) * 0.006;
        positions.push(x, y + crown, z);
        uvs.push(u, t);
      }
    }
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const a = r * (cols + 1) + c, b = a + 1, d = a + cols + 1, e = d + 1;
        indices.push(a, b, d, b, e, d);
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
    geo.setIndex(indices);
    geo.computeVertexNormals();
    const hood = new THREE.Mesh(geo, matHood);
    hood.layers.set(0); // 车外部分：进入后视镜与主视角，不算座舱层
    rig.add(hood);

    // 雨刮
    for (const [x, rot] of [[-0.34, 0.22], [0.24, 0.16]]) {
      const wiper = add(new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.018, 0.026), matDark));
      wiper.position.set(x, 1.075, -1.19);
      wiper.rotation.y = rot;
      wiper.rotation.z = 0.05;
    }
  }

  // ---------- 方向盘 ----------
  const wheelTilt = new THREE.Group();
  wheelTilt.position.set(-0.36, 0.895, -0.46);
  wheelTilt.rotation.x = -0.26;
  group.add(wheelTilt);
  const wheelSpin = new THREE.Group();
  layer(wheelTilt);
  wheelTilt.add(wheelSpin);

  const rim = new THREE.Mesh(new THREE.TorusGeometry(0.172, 0.022, 12, 48), matLeather);
  layer(rim); wheelSpin.add(rim);

  const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.052, 0.058, 0.042, 20), matTrim);
  hub.rotation.x = Math.PI / 2;
  layer(hub); wheelSpin.add(hub);

  const hubCap = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.032, 0.012, 20), matDark);
  hubCap.rotation.x = Math.PI / 2;
  hubCap.position.z = 0.028;
  layer(hubCap); wheelSpin.add(hubCap);

  const emblem = new THREE.Mesh(new THREE.RingGeometry(0.012, 0.022, 16), accentCyan);
  emblem.position.z = 0.036;
  layer(emblem); wheelSpin.add(emblem);

  const spokeH = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.032, 0.024), matTrim);
  spokeH.position.set(0.07, 0.008, 0); layer(spokeH); wheelSpin.add(spokeH);
  const spokeH2 = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.032, 0.024), matTrim);
  spokeH2.position.set(-0.07, 0.008, 0); layer(spokeH2); wheelSpin.add(spokeH2);
  const spokeV = new THREE.Mesh(new THREE.BoxGeometry(0.034, 0.14, 0.024), matTrim);
  spokeV.position.set(0, -0.08, 0); layer(spokeV); wheelSpin.add(spokeV);

  const column = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.055, 0.4, 12), matDash);
  column.rotation.x = Math.PI / 2;
  column.position.set(0, -0.02, -0.25);
  layer(column); wheelTilt.add(column);

  // ---------- 后视镜 ----------
  const mirrorFrame = add(new THREE.Mesh(new THREE.BoxGeometry(0.315, 0.112, 0.036), matDash2));
  mirrorFrame.position.set(0, 1.635, -0.63);
  add(new THREE.Mesh(new THREE.BoxGeometry(0.035, 0.09, 0.045), matDark)).position.set(0, 1.705, -0.63);

  const mirrorMat = new THREE.MeshBasicMaterial({ map: mirrorTarget.texture, toneMapped: false });
  const mirrorPlane = add(new THREE.Mesh(new THREE.PlaneGeometry(0.272, 0.08), mirrorMat));
  mirrorPlane.position.set(0, 1.635, -0.607);

  const mirrorCamera = new THREE.PerspectiveCamera(25, 272 / 80, 0.1, 260);
  mirrorCamera.position.set(0, 1.56, 0.95);
  mirrorCamera.rotation.y = Math.PI;
  rig.add(mirrorCamera);

  // 座舱内部的冷色补光（仅主相机可见：layer 1）
  const cabinLight = new THREE.PointLight(0x8fdcff, 1.2, 3.4, 2);
  cabinLight.position.set(0.05, 1.18, -0.25);
  cabinLight.layers.set(1);
  group.add(cabinLight);

  // ---------- 动态仪表绘制 ----------
  let lastDash = -1, lastCenter = -1;
  function drawCluster(v) {
    const ctx = clusterCtx, w = 512, h = 256;
    ctx.setTransform(2, 0, 0, 2, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const bg = ctx.createLinearGradient(0, 0, 0, h);
    bg.addColorStop(0, '#071424');
    bg.addColorStop(1, '#030812');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = 'rgba(98,230,255,.22)';
    ctx.lineWidth = 3;
    ctx.strokeRect(5, 5, w - 10, h - 10);

    // 左侧车速
    ctx.textAlign = 'left';
    ctx.textBaseline = 'alphabetic';
    ctx.fillStyle = '#7fd9ff';
    ctx.font = `700 21px ${CJK}`;
    ctx.fillText('SPEED', 26, 38);
    const kmh = Math.round(v.kmh);
    ctx.font = `900 112px ${MONO}`;
    ctx.fillStyle = '#f2fbff';
    ctx.shadowColor = '#62e6ff';
    ctx.shadowBlur = 22;
    ctx.textAlign = 'right';
    ctx.fillText(String(kmh), 330, 148);
    ctx.shadowBlur = 0;
    ctx.font = `700 22px ${CJK}`;
    ctx.fillStyle = '#62e6ff';
    ctx.textAlign = 'left';
    ctx.fillText('km/h', 342, 146);

    // 档位
    ctx.fillStyle = '#0d2b44';
    ctx.strokeStyle = '#4bc8ff';
    ctx.lineWidth = 3;
    ctx.beginPath(); ctx.roundRect(396, 36, 92, 106, 16); ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#9df0ff';
    ctx.font = `900 62px ${MONO}`;
    ctx.textAlign = 'center';
    ctx.fillText(v.gear, 442, 116);
    ctx.font = `700 15px ${CJK}`;
    ctx.fillStyle = '#7fb4d8';
    ctx.fillText(v.boosting ? 'NITRO' : 'GEAR', 442, 163);

    // 圈速
    ctx.textAlign = 'right';
    ctx.font = `700 19px ${CJK}`;
    ctx.fillStyle = '#7fd9ff';
    ctx.fillText('LAP ' + v.lap, 492, 40);
    ctx.font = `700 25px ${MONO}`;
    ctx.fillStyle = '#ffd68a';
    ctx.fillText(formatTime(v.lapTime), 492, 70);

    // 转速条
    const segs = 30;
    const lit = Math.round((v.rpm / 7600) * segs);
    const bx = 26, by = 184, bw = 460, bh = 22, gap = 4;
    const sw = (bw - gap * (segs - 1)) / segs;
    for (let i = 0; i < segs; i++) {
      let color = '#12354a';
      if (i < lit) {
        if (i > segs * 0.82) color = '#ff4d7d';
        else if (i > segs * 0.64) color = '#ffc46b';
        else color = '#58dcff';
      }
      ctx.fillStyle = color;
      ctx.fillRect(bx + i * (sw + gap), by, sw, bh);
    }
    ctx.fillStyle = '#6c8eb4';
    ctx.font = `700 16px ${CJK}`;
    ctx.textAlign = 'left';
    ctx.fillText('RPM ×1000', 26, 238);
    ctx.textAlign = 'right';
    ctx.fillStyle = v.boostFuel > 0.15 ? '#ff8fc0' : '#5b3b50';
    ctx.fillText('N₂O', 440, 238);
    ctx.fillStyle = '#17334a';
    ctx.fillRect(452, 224, 34, 14);
    ctx.fillStyle = v.boosting ? '#ffd27a' : '#62e6ff';
    ctx.fillRect(452, 224, 34 * Math.max(0, v.boostFuel), 14);
  }

  function drawCenter(v) {
    const ctx = centerCtx, w = 512, h = 256;
    ctx.setTransform(1.5, 0, 0, 1.5, 0, 0);
    ctx.clearRect(0, 0, w, h);
    const bg = ctx.createLinearGradient(0, 0, w, h);
    bg.addColorStop(0, '#0a1428');
    bg.addColorStop(0.65, '#050b18');
    bg.addColorStop(1, '#1a0c24');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = 'rgba(255,95,158,.35)';
    ctx.lineWidth = 3;
    ctx.strokeRect(5, 5, w - 10, h - 10);

    ctx.textAlign = 'left';
    ctx.fillStyle = '#ff7fb2';
    ctx.font = `900 20px ${MONO}`;
    ctx.fillText('NIGHT FLOW · FM 88.8', 26, 38);
    ctx.fillStyle = '#eaf8ff';
    ctx.font = `900 58px ${CJK}`;
    ctx.fillText('蒙扎赛道', 24, 108);
    ctx.fillStyle = '#7fd9ff';
    ctx.font = `700 22px ${CJK}`;
    ctx.fillText('AUTODROMO MONZA · 5.793 km', 26, 146);

    ctx.fillStyle = 'rgba(98,230,255,.14)';
    ctx.fillRect(26, 170, 460, 2);
    ctx.font = `700 21px ${CJK}`;
    ctx.fillStyle = '#9fb8dc';
    ctx.fillText('本圈', 26, 208);
    ctx.fillStyle = '#ffd68a';
    ctx.font = `800 30px ${MONO}`;
    ctx.fillText(formatTime(v.lapTime), 26, 240);
    ctx.textAlign = 'right';
    ctx.fillStyle = '#9fb8dc';
    ctx.font = `700 21px ${CJK}`;
    ctx.fillText('最快', 486, 208);
    ctx.fillStyle = '#8ff0ff';
    ctx.font = `800 30px ${MONO}`;
    ctx.fillText(formatTime(v.bestLap), 486, 240);
  }

  drawCluster({ kmh: 0, gear: 'N', lap: 1, lapTime: 0, rpm: 850, boostFuel: 1, boosting: false });
  drawCenter({ lapTime: 0, bestLap: null });
  clusterTex.needsUpdate = true;
  centerTex.needsUpdate = true;

  return {
    group,
    mirrorCamera,
    mirrorMesh: mirrorPlane,
    setMirrorVisible(visible) { mirrorPlane.visible = !!visible; },
    update(vehicle, dt, elapsed, mirrorEnabled, renderer, scene) {
      wheelSpin.rotation.z = -vehicle.steer * 2.15;
      // 怠速 / 路面细微抖动
      const shake = 0.0007 * (vehicle.rpm / 5000) + (vehicle.boosting ? 0.0012 : 0);
      cabinLight.position.x = 0.05 + Math.sin(elapsed * 37) * shake;
      if (elapsed - lastDash > 0.075) {
        lastDash = elapsed;
        drawCluster(vehicle);
        clusterTex.needsUpdate = true;
      }
      if (elapsed - lastCenter > 0.15) {
        lastCenter = elapsed;
        drawCenter(vehicle);
        centerTex.needsUpdate = true;
      }
      if (mirrorEnabled) {
        const prev = renderer.getRenderTarget();
        renderer.setRenderTarget(mirrorTarget);
        renderer.render(scene, mirrorCamera);
        renderer.setRenderTarget(prev);
      }
    },
  };
}
