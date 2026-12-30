/* 街机化车辆动力学（赛道坐标）与环境车流。 */
import * as THREE from 'three';
import { ROAD_HALF, PLAYER_START_LANE, LANE_CENTERS } from './track.js';
import { makePoolTexture, mulberry32 } from './textures.js';

const MAX_SPEED = 56;      // m/s ≈ 202 km/h
const BOOST_SPEED = 74;    // m/s ≈ 266 km/h
const REVERSE_MAX = 11;
const WALL_LIMIT = ROAD_HALF - 1.05;
const GEAR_KMH = [0, 34, 62, 96, 134, 174, 320];

function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
function damp(current, target, rate, dt) {
  return current + (target - current) * (1 - Math.exp(-rate * dt));
}
function wrapDelta(a, b, len) {
  let d = (a - b) % len;
  if (d > len / 2) d -= len;
  if (d < -len / 2) d += len;
  return d;
}

export class Vehicle {
  constructor(track) {
    this.track = track;
    this.reset();
  }

  reset() {
    this.s = 4;
    this.lateral = PLAYER_START_LANE;
    this.speed = 0;
    this.yawOffset = 0;
    this.steer = 0;
    this.lap = 1;
    this.lapTime = 0;
    this.bestLap = null;
    this.lastLap = null;
    this.totalDist = 0;
    this.boostFuel = 1;
    this.boosting = false;
    this.collisionCooldown = 0;
    this.wallContact = 0;
    this.rpm = 850;
    this.gear = 'N';
    this.kmh = 0;
    this.accelG = 0;
    this.slip = 0;
    this.finishedLaps = 0;
  }

  /**
   * @param {number} dt 秒
   * @param {{throttle:number,steer:number,handbrake:boolean,boost:boolean}} input
   * @param {{type:string,detail?:any}[]} events 事件输出
   */
  update(dt, input, events) {
    dt = Math.min(Math.max(dt, 0), 0.05);
    if (dt <= 0) return;
    const throttle = clamp(input.throttle || 0, -1, 1);
    const steerInput = clamp(input.steer || 0, -1, 1);
    const handbrake = !!input.handbrake;
    let speed = this.speed;

    // ---- 氮气 ----
    const wantBoost = !!input.boost && throttle > 0.1 && speed > 1 && this.boostFuel > 0.015;
    this.boosting = wantBoost;
    if (wantBoost) this.boostFuel = Math.max(0, this.boostFuel - 0.26 * dt);
    else if (speed > 4) this.boostFuel = Math.min(1, this.boostFuel + 0.055 * dt);
    const speedCap = wantBoost ? BOOST_SPEED : MAX_SPEED;

    // ---- 纵向动力 ----
    const prevSpeed = speed;
    if (throttle > 0.01) {
      if (speed < -0.4) {
        speed = Math.min(0, speed + 24 * throttle * dt);
      } else {
        const n = clamp(speed / speedCap, 0, 1);
        let accel = 14.8 * (1 - Math.pow(n, 1.55)) + 0.45;
        if (wantBoost) accel *= 1.5;
        speed += accel * throttle * dt;
      }
    } else if (throttle < -0.01) {
      if (speed > 0.4) {
        speed = Math.max(0, speed + 25 * throttle * dt);
      } else {
        speed = Math.max(-REVERSE_MAX, speed + 7.5 * throttle * dt);
      }
    } else {
      const drag = 1.05 + 0.0026 * speed * speed;
      speed -= Math.sign(speed) * Math.min(Math.abs(speed), drag * dt);
    }
    // 空气阻力（油门状态下也轻微存在）
    if (throttle > 0.01) speed -= speed * 0.0035 * dt;
    if (speed > speedCap) speed = Math.max(speedCap, speed - 10 * dt);
    if (handbrake) {
      speed -= Math.sign(speed) * Math.min(Math.abs(speed), 15 * dt);
    }
    if (Math.abs(speed) < 0.06 && Math.abs(throttle) < 0.05) speed = 0;
    this.accelG = (speed - prevSpeed) / Math.max(dt, 1e-4) / 9.81;

    // ---- 转向与横向 ----
    this.steer = damp(this.steer, steerInput, steerInput === 0 ? 9.0 : 7.0, dt);
    if (Math.abs(this.steer) < 0.002) this.steer = 0;

    const speedAbs = Math.abs(speed);
    const speedN = clamp(speedAbs / MAX_SPEED, 0, 1);
    // 先定义“满舵偏航角速度”，再换算成目标侧滑角，高速时自动变沉稳
    const maxYawRate = THREE.MathUtils.lerp(0.85, 0.18, Math.pow(speedN, 0.55));
    const response = handbrake ? 1.45 : 2.6 + 1.5 * speedN;
    const slipLimit = (maxYawRate / response) * (handbrake ? 1.45 : 1);
    const dir = speed < -0.3 ? -1 : 1;
    const targetYaw = -this.steer * slipLimit * dir * clamp(speedAbs / 3.5, 0, 1);
    this.yawOffset += (targetYaw - this.yawOffset) * (1 - Math.exp(-response * dt));

    const curvature = this.track.curvatureAt(this.s);
    const ds = speed * Math.cos(this.yawOffset) * dt;
    // 赛道坐标系自身在弯曲：车辆航向不变时，相对偏航角随之改变
    this.yawOffset -= curvature * ds * (handbrake ? 0.78 : 0.72);
    this.yawOffset = clamp(this.yawOffset, -0.85, 0.85);

    this.speed = speed;
    this.s += ds;
    this.totalDist += Math.abs(ds);
    this.lateral -= speed * Math.sin(this.yawOffset) * dt;
    this.slip = Math.abs(Math.sin(this.yawOffset)) * speedAbs;

    // ---- 护栏碰撞 ----
    this.collisionCooldown = Math.max(0, this.collisionCooldown - dt);
    if (Math.abs(this.lateral) > WALL_LIMIT) {
      const side = Math.sign(this.lateral);
      this.lateral = side * WALL_LIMIT;
      const intoWall = side > 0 ? this.yawOffset < 0 : this.yawOffset > 0;
      const impact = intoWall ? Math.abs(Math.sin(this.yawOffset)) * speedAbs : 0;
      if (intoWall) {
        this.yawOffset = -this.yawOffset * 0.22 - side * 0.035;
      } else {
        this.yawOffset = damp(this.yawOffset, 0, 6, dt);
      }
      this.speed = speed * Math.exp(-0.55 * dt);
      if (impact > 1.6) {
        this.speed *= clamp(1 - impact * 0.024, 0.62, 0.92);
        if (this.collisionCooldown <= 0) {
          this.collisionCooldown = 0.8;
          events.push({ type: 'collision', side, strength: Math.min(1, impact / 18) });
        }
      }
      this.wallContact = 1;
    } else {
      this.wallContact = Math.max(0, this.wallContact - dt * 4);
    }

    // ---- 圈数 ----
    this.lapTime += dt;
    const len = this.track.length;
    if (this.s >= len) {
      this.s -= len;
      this.finishedLaps += 1;
      this.lastLap = this.lapTime;
      if (this.bestLap === null || this.lapTime < this.bestLap) this.bestLap = this.lapTime;
      this.lap += 1;
      this.lapTime = 0;
      events.push({ type: 'lap', lapTime: this.lastLap, best: this.bestLap, lap: this.lap });
    } else if (this.s < 0) {
      this.s += len;
    }

    // ---- 仪表 ----
    this.kmh = Math.abs(this.speed) * 3.6;
    let gearIdx = 1;
    for (let i = 1; i < GEAR_KMH.length; i++) {
      if (this.kmh >= GEAR_KMH[i - 1] && this.kmh < GEAR_KMH[i]) { gearIdx = i; break; }
      gearIdx = i;
    }
    gearIdx = Math.min(gearIdx, 6);
    if (this.speed < -0.3) this.gear = 'R';
    else if (this.kmh < 1.5 && throttle <= 0.01) this.gear = 'N';
    else this.gear = 'D' + gearIdx;
    const low = GEAR_KMH[gearIdx - 1], high = GEAR_KMH[gearIdx];
    const within = clamp((this.kmh - low) / Math.max(1, high - low), 0, 1);
    const targetRpm = 850 + within * 5600 + Math.max(0, throttle) * 450 + (this.boosting ? 350 : 0);
    this.rpm = damp(this.rpm, targetRpm, 7, dt);
    this.turning = this.steer * clamp(speedAbs / 20, 0, 1);
  }

  idle(dt) {
    // 停车菜单状态下只维持怠速
    this.rpm = damp(this.rpm, 850, 2, dt);
    this.kmh = 0;
    this.gear = 'N';
    this.steer = damp(this.steer, 0, 4, dt);
    this.lapTime = 0;
  }

  get slipAngle() { return this.yawOffset; }
}

function makeTrafficCarMesh(color, poolTex) {
  const group = new THREE.Group();
  const paint = new THREE.MeshStandardMaterial({ color, roughness: 0.32, metalness: 0.72, envMapIntensity: 1.1 });
  const dark = new THREE.MeshStandardMaterial({ color: 0x0a0d16, roughness: 0.55, metalness: 0.4 });
  const body = new THREE.Mesh(new THREE.BoxGeometry(1.84, 0.56, 4.35), paint);
  body.position.y = 0.62;
  group.add(body);
  const lower = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.2, 4.45), dark);
  lower.position.y = 0.34;
  group.add(lower);
  const cabin = new THREE.Mesh(new THREE.BoxGeometry(1.58, 0.54, 2.15), paint);
  cabin.position.set(0, 1.12, 0.16);
  group.add(cabin);
  const glass = new THREE.Mesh(
    new THREE.BoxGeometry(1.61, 0.34, 1.7),
    new THREE.MeshStandardMaterial({ color: 0x0c1830, roughness: 0.12, metalness: 0.85, envMapIntensity: 1.4 }),
  );
  glass.position.set(0, 1.16, 0.12);
  group.add(glass);
  // 车轮
  for (const x of [-0.92, 0.92]) {
    for (const z of [-1.38, 1.38]) {
      const wheel = new THREE.Mesh(new THREE.CylinderGeometry(0.34, 0.34, 0.24, 12), dark);
      wheel.rotation.z = Math.PI / 2;
      wheel.position.set(x, 0.34, z);
      group.add(wheel);
    }
  }
  // 尾灯（朝后 +Z）
  const tailMat = new THREE.MeshBasicMaterial({ color: 0xff2444, toneMapped: false, fog: true });
  for (const x of [-0.62, 0.62]) {
    const lamp = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.11, 0.05), tailMat);
    lamp.position.set(x, 0.74, 2.19);
    group.add(lamp);
  }
  const tailBar = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.045, 0.045), tailMat);
  tailBar.position.set(0, 0.74, 2.195);
  group.add(tailBar);
  // 前灯
  const headMat = new THREE.MeshBasicMaterial({ color: 0xd8efff, toneMapped: false });
  for (const x of [-0.62, 0.62]) {
    const lamp = new THREE.Mesh(new THREE.BoxGeometry(0.38, 0.1, 0.05), headMat);
    lamp.position.set(x, 0.68, -2.19);
    group.add(lamp);
  }
  // 尾灯在地面的红色光晕
  const glowGeo = new THREE.PlaneGeometry(4.2, 6.5);
  glowGeo.rotateX(-Math.PI / 2);
  const glow = new THREE.Mesh(glowGeo, new THREE.MeshBasicMaterial({
    map: poolTex, color: 0xff2545, transparent: true, opacity: 0.2, blending: THREE.AdditiveBlending,
    depthWrite: false, fog: true,
  }));
  glow.position.set(0, 0.07, 3.4);
  glow.renderOrder = 2;
  group.add(glow);
  return group;
}

export class Traffic {
  constructor(scene, track) {
    this.track = track;
    this.cars = [];
    this.poolTex = makePoolTexture();
    const rng = mulberry32(424242);
    const palette = [0x5a6a85, 0x7a2d3d, 0x2d4d70, 0x8c7a4a, 0x3a3f52, 0x2f6158];
    const specs = [
      { lane: LANE_CENTERS[0], offset: 95, speed: 21 },
      { lane: LANE_CENTERS[0], offset: 320, speed: 20 },
      { lane: LANE_CENTERS[1], offset: 190, speed: 24 },
      { lane: LANE_CENTERS[1], offset: 560, speed: 23 },
      { lane: LANE_CENTERS[3], offset: 280, speed: 19 },
      { lane: LANE_CENTERS[3], offset: 740, speed: 20 },
    ];
    specs.forEach((spec, i) => {
      const mesh = makeTrafficCarMesh(palette[i % palette.length], this.poolTex);
      scene.add(mesh);
      this.cars.push({
        ...spec, s: spec.offset, mesh, color: palette[i % palette.length],
        baseSpeed: spec.speed, lateral: spec.lane + (rng() - 0.5) * 0.25, wheel: 0,
      });
    });
  }

  reset() {}

  update(dt, player, events) {
    const len = this.track.length;
    for (const car of this.cars) {
      car.s = this.track.wrapS(car.s + car.speed * dt);
      const f = this.track.frameAt(car.s, this._f || (this._f = {}));
      const x = f.center.x + f.right.x * car.lateral;
      const z = f.center.z + f.right.z * car.lateral;
      car.mesh.position.set(x, 0, z);
      car.mesh.rotation.y = f.heading;

      // 玩家与车流的简化碰撞
      if (!player) continue;
      const ds = wrapDelta(player.s - car.s, 0, len);
      const dl = player.lateral - car.lateral;
      if (Math.abs(ds) < 4.7 && Math.abs(dl) < 1.65) {
        if (player.collisionCooldown <= 0 && player.speed > car.speed + 1.5) {
          const push = dl >= 0 ? 1 : -1;
          player.lateral = clamp(player.lateral + push * 0.55, -WALL_LIMIT, WALL_LIMIT);
          player.speed *= 0.6;
          player.collisionCooldown = 0.9;
          events.push({ type: 'traffic', side: push, strength: 0.8 });
        }
      }
    }
  }
}
