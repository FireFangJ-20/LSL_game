/* 逼近现实的街机赛车动力学（世界坐标 + 自行车模型 + 轮胎抓地限制）。
 *
 * 设计要点：
 *  - 车头朝向只由方向盘决定，赛道曲率不提供任何辅助转向；不转向就会直行冲出弯道。
 *  - 最大前轮转角由轮胎抓地力上限反推：速度越高，可用的转向角越小，转弯半径越大。
 *  - 需要提前直道重刹，把速度降到弯道允许范围后再入弯；弯心/出弯给油。
 *  - 速度方向与车头存在侧滑角（抓地衰减），手刹会降低侧向抓地形成甩尾。
 *  - 只有护栏碰撞：擦墙时只消除撞向护栏的法向速度，保留切向速度并轻微回弹，
 *    不再持续大幅掉速或把车头强行吸附到护栏方向。
 */
import { BARRIER_OFFSET, PLAYER_START_LANE } from './track.js';

export const MAX_SPEED = 86;        // m/s ≈ 310 km/h
export const BOOST_SPEED = 96;      // m/s ≈ 346 km/h
export const REVERSE_MAX = 12;
export const WHEELBASE = 2.65;
export const STEER_LOCK = 0.52;     // 低速最大前轮转角（约 30°）
export const GRIP_ACCEL = 16.0;     // 侧向抓地加速度上限（m/s²，约 1.63g，接近赛车设定）
export const BRAKE_DECEL = 30;      // 刹车减速度（m/s²）
export const CAR_HALF_WIDTH = 0.95;
export const WALL_LIMIT = BARRIER_OFFSET - CAR_HALF_WIDTH;

const GEAR_KMH = [0, 55, 95, 140, 190, 245, 360];
const START_S = 4;

function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
function damp(current, target, rate, dt) {
  return current + (target - current) * (1 - Math.exp(-rate * dt));
}

export class Vehicle {
  constructor(track) {
    this.track = track;
    this._f = {};
    this.reset();
  }

  reset() {
    this.s = START_S;
    this.lateral = PLAYER_START_LANE;
    const f = this.track.frameAt(START_S, this._f);
    this.x = f.center.x + f.right.x * PLAYER_START_LANE;
    this.z = f.center.z + f.right.z * PLAYER_START_LANE;
    this.yaw = f.heading;
    this.vx = 0;
    this.vz = 0;
    this.steer = 0;
    this.speed = 0;
    this.kmh = 0;
    this.gear = 'N';
    this.rpm = 850;
    this.lap = 1;
    this.lapTime = 0;
    this.bestLap = null;
    this.lastLap = null;
    this.finishedLaps = 0;
    this.boostFuel = 1;
    this.boosting = false;
    this.collisionCooldown = 0;
    this.wallContact = 0;
    this.accelG = 0;
    this.slip = 0;
    this.totalDist = 0;
  }

  /**
   * @param {number} dt 秒
   * @param {{throttle:number,steer:number,handbrake:boolean,boost:boolean}} input
   * @param {{type:string,detail?:any,strength?:number,side?:number}[]} events 事件输出
   */
  update(dt, input, events) {
    dt = Math.min(Math.max(dt, 0), 0.05);
    if (dt <= 0) return;
    const throttle = clamp(input.throttle || 0, -1, 1);
    const steerInput = clamp(input.steer || 0, -1, 1);
    const handbrake = !!input.handbrake;

    const sinY = Math.sin(this.yaw);
    const cosY = Math.cos(this.yaw);
    const fx = -sinY, fz = -cosY;   // 车头方向（前进）
    const rx = cosY, rz = -sinY;    // 车身右侧
    let vLong = this.vx * fx + this.vz * fz;
    const vLat0 = this.vx * rx + this.vz * rz;

    // ---- 氮气 ----
    const wantBoost = !!input.boost && throttle > 0.1 && vLong > 2 && this.boostFuel > 0.015;
    this.boosting = wantBoost;
    if (wantBoost) this.boostFuel = Math.max(0, this.boostFuel - 0.24 * dt);
    else if (vLong > 4) this.boostFuel = Math.min(1, this.boostFuel + 0.05 * dt);
    const speedCap = wantBoost ? BOOST_SPEED : MAX_SPEED;

    // ---- 纵向动力（油门 / 刹车 / 倒车 / 滑行） ----
    const prevVLong = vLong;
    if (throttle > 0.01) {
      if (vLong < -0.5) {
        vLong = Math.min(0, vLong + BRAKE_DECEL * throttle * dt);
      } else {
        const n = clamp(vLong / speedCap, 0, 1);
        let accel = 12.6 * (1 - Math.pow(n, 1.75)) + 1.1;
        if (wantBoost) accel *= 1.32;
        vLong += accel * throttle * dt;
      }
    } else if (throttle < -0.01) {
      if (vLong > 0.5) {
        vLong = Math.max(0, vLong + BRAKE_DECEL * throttle * dt);
      } else {
        vLong = Math.max(-REVERSE_MAX, vLong + 7.5 * throttle * dt);
      }
    } else {
      const coast = 1.1 + 0.0014 * vLong * vLong;
      vLong -= Math.sign(vLong) * Math.min(Math.abs(vLong), coast * dt);
    }
    if (vLong > speedCap) vLong = Math.max(speedCap, vLong - 8 * dt);
    if (handbrake) {
      vLong -= Math.sign(vLong) * Math.min(Math.abs(vLong), 10 * dt);
    }
    if (Math.abs(vLong) < 0.05 && Math.abs(throttle) < 0.05) vLong = 0;
    this.accelG = (vLong - prevVLong) / Math.max(dt, 1e-4) / 9.81;

    // ---- 转向：方向盘输入直接映射为前轮转角，不读取赛道曲率 ----
    this.steer = damp(this.steer, steerInput, steerInput === 0 ? 9.0 : 5.2, dt);
    if (Math.abs(this.steer) < 0.002) this.steer = 0;

    const absVLong = Math.abs(vLong);
    // 由侧向抓地上限反推当前速度下的最大前轮转角：v 越高，可转角度越小
    const deltaGrip = Math.atan((WHEELBASE * GRIP_ACCEL) / Math.max(absVLong * absVLong, 1e-4));
    const deltaMax = Math.min(STEER_LOCK, deltaGrip);
    const delta = this.steer * deltaMax;
    const yawRate = -(vLong / WHEELBASE) * Math.tan(delta);
    if (absVLong > 0.05) this.yaw += yawRate * dt;

    // ---- 速度矢量在新车身坐标系列分解，再按轮胎抓地衰减侧滑 ----
    const sin2 = Math.sin(this.yaw);
    const cos2 = Math.cos(this.yaw);
    const nfx = -sin2, nfz = -cos2;
    const nrx = cos2, nrz = -sin2;
    // 转向前的世界速度（保留上一步的侧向速度）
    const wx = fx * vLong + rx * vLat0;
    const wz = fz * vLong + rz * vLat0;
    let vLong2 = wx * nfx + wz * nfz;
    let vLat = wx * nrx + wz * nrz;

    const speedN = clamp(Math.abs(vLong2) / MAX_SPEED, 0, 1);
    const gripRate = handbrake ? 1.35 : (8.5 + 2.0 * speedN);
    vLat *= Math.exp(-gripRate * dt);
    // 大侧滑角持续消耗一点车速（轮胎摩擦）
    if (Math.abs(vLat) > 0.5) {
      vLong2 -= Math.sign(vLong2) * Math.min(Math.abs(vLong2), 0.035 * Math.abs(vLat) * dt);
    }

    this.vx = nfx * vLong2 + nrx * vLat;
    this.vz = nfz * vLong2 + nrz * vLat;
    this.x += this.vx * dt;
    this.z += this.vz * dt;
    const moved = Math.hypot(this.vx, this.vz) * dt;
    this.totalDist += moved;

    // ---- 赛道定位（仅用于圈数、护栏边界与小地图，不参与转向） ----
    const prevS = this.s;
    const loc = this.track.locate(this.x, this.z, prevS, 40);
    let s = loc.s;
    let lateral = loc.lateral;

    // ---- 护栏碰撞 ----
    this.collisionCooldown = Math.max(0, this.collisionCooldown - dt);
    this.wallContact = Math.max(0, this.wallContact - dt * 4);
    const wasContact = this.wallContact > 0.05;
    if (Math.abs(lateral) > WALL_LIMIT) {
      const side = Math.sign(lateral);
      const f = this.track.frameAt(s, this._f);
      const nx = f.right.x * side;
      const nz = f.right.z * side;
      const pen = Math.abs(lateral) - WALL_LIMIT;
      this.x -= nx * pen;
      this.z -= nz * pen;
      lateral = side * WALL_LIMIT;

      const vn = this.vx * nx + this.vz * nz;
      if (vn > 0) {
        // 只消除撞向护栏的法向速度，给很小的回弹（6%），切向速度保留
        const restitution = 0.06;
        this.vx -= nx * vn * (1 + restitution);
        this.vz -= nz * vn * (1 + restitution);
        // 刚接触护栏或重撞时上报一次碰撞/刮蹭事件（冷却避免刷屏）
        if ((!wasContact || vn > 3.5) && this.collisionCooldown <= 0) {
          const strength = clamp(vn / 22, 0, 1);
          const keep = 1 - 0.08 * strength;
          this.vx *= keep;
          this.vz *= keep;
          this.collisionCooldown = strength > 0.2 ? 0.65 : 0.9;
          events.push({ type: 'collision', side, strength });
        }
        // 护栏轻推车头顺着护栏方向，避免车头一直顶在墙上（不是强制回正）
        const t = f.tangent;
        const movingForward = (this.vx * t.x + this.vz * t.z) >= 0;
        const wallYaw = f.heading + (movingForward ? 0 : Math.PI);
        let dy = wallYaw - this.yaw;
        dy = Math.atan2(Math.sin(dy), Math.cos(dy));
        this.yaw += dy * Math.min(1, 2.2 * dt);
      }
      // 贴墙滑行仅有很小的切向摩擦，不再“粘”在护栏上
      const scrub = Math.exp(-0.1 * dt);
      this.vx *= scrub;
      this.vz *= scrub;
      this.wallContact = 1;
    }

    // 用碰撞后的真实位置校正一次进度/横向偏移
    const after = this.track.locate(this.x, this.z, s, 8);
    s = after.s;
    lateral = after.lateral;
    this.s = s;
    this.lateral = lateral;
    this.speed = this.vx * nfx + this.vz * nfz;
    const totalSpeed = Math.hypot(this.vx, this.vz);
    this.kmh = totalSpeed * 3.6;
    this.slip = Math.abs(vLat);

    // ---- 圈数 ----
    this.lapTime += dt;
    const len = this.track.length;
    if (prevS > len * 0.7 && s < len * 0.3) {
      const f0 = this.track.frameAt(0, this._f);
      const forwardCross = (this.vx * f0.tangent.x + this.vz * f0.tangent.z) > 0;
      if (forwardCross && this.lapTime > 5) {
        this.finishedLaps += 1;
        this.lastLap = this.lapTime;
        if (this.bestLap === null || this.lapTime < this.bestLap) this.bestLap = this.lapTime;
        this.lap += 1;
        this.lapTime = 0;
        events.push({ type: 'lap', lapTime: this.lastLap, best: this.bestLap, lap: this.lap });
      }
    }

    // ---- 仪表 ----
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
  }

  idle(dt) {
    this.vx = 0;
    this.vz = 0;
    this.speed = 0;
    this.kmh = 0;
    this.gear = 'N';
    this.slip = 0;
    this.rpm = damp(this.rpm, 850, 2, dt);
    this.steer = damp(this.steer, 0, 4, dt);
    this.lapTime = 0;
  }
}
