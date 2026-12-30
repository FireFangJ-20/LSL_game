/* 第五关。攻击、锁和无敌均使用跑道的游戏时钟，暂停与选牌不消耗时间。 */
(function(){
  'use strict';
  const forms=[
    {name:'白丝',effect:'跑道加速',detail:'每秒一墙',icon:'white',color:'#ebfaff',gap:1000},
    {name:'黑丝',effect:'可可果',detail:'可可果 +36',icon:'black',color:'#c9a6ff',gap:1500},
    {name:'裸足',effect:'连续飞踢',detail:'每墙出脚',icon:'bare',color:'#ffb882',gap:1500}
  ];
  function create() {
    return {hp:900,max:900,form:null,bag:[],held:false,tap:false,used:0,nextShot:0,lastShot:-Infinity,
      cool:0,lock:0,power:0,dodgeUntil:0,hitAt:-Infinity};
  }
  const pick=(s,list)=>list.splice(Math.floor(LSL.runnerSkills.roll(s.build)*list.length),1)[0];
  // 每轮打乱三种形态，轮与轮之间也不连续重复。换形只发生在穿墙时。
  function change(s) {
    const b=s.boss;
    if (s.index%8===0) {
      if (!b.bag.length) b.bag=forms.slice();
      const pool=b.bag.filter(f=>f!==b.form);
      b.form=pick(s,pool);
      b.changedAt=s.time;
      b.bag.splice(b.bag.indexOf(b.form),1);
    }
    return b.form.gap;
  }
  function hazards(s,row) {
    const b=s.boss, from=s.move.to;
    const target=row.green.lanes.reduce((a,b)=>Math.abs(a-from)<Math.abs(b-from)?a:b);
    const roll=()=>LSL.runnerSkills.roll(s.build);
    const kick=b.form===forms[2] || s.index%3===1;
    const fruit=b.form===forms[1] && s.index%2===0;
    const hair=s.index%5===2;
    if (!kick && !fruit && !hair) return;
    // 中点留一整道。可先换到目标道，也可等脚收回后再换一道。
    const delay=from!==target && roll()<.35;
    const safe=delay?from:target, cells=[],pool=[];
    for (const lane of [-1,0,1]) if (lane!==safe) {
      for (const level of [-1,0,1]) pool.push({lane,level});
    }
    function place(kind,options) {
      const cell=pick(s,options);
      pool.splice(pool.indexOf(cell),1);
      cells.push({...cell,kind});
    }
    if (hair) place('毛',pool.filter(c=>c.level===-1));
    if (fruit) place('可可果',pool.filter(c=>c.level!==1));
    if (kick) {
      const count=2+Math.floor(roll()*3);
      for(let n=0;n<count;n++) place('飞踢',pool.slice());
    }
    row.wave={at:row.at-row.gap/2,safe,cells};
  }
  function immune(s) {return s.boss.power>s.time;}
  function impact(s,pose) {
    const b=s.boss,cells=s.next.wave.cells;
    s.next.wave=null;
    if (immune(s)) return;
    const hits=cells.filter(c=>c.lane===pose.lane && LSL.runnerWalls.body[pose.level].includes(c.level));
    if (!hits.length) return;
    const effects=[];
    if (hits.some(c=>c.kind==='毛')) {
      b.tap=false;
      const duration=LSL.runnerSkills.lockSeconds(s.build.owned.trim||0);
      b.lock=s.time+duration*1000;
      effects.push('毛 · 锁 '+duration+'s');
    }
    // 同一脚覆盖多个格时只计一次，取所撞格中较重的一击。
    const kick=hits.find(c=>c.kind==='飞踢');
    const dodge=kick && b.dodgeUntil>s.time;
    if (dodge) effects.push('金钟罩 · 免疫飞踢');
    const hit=(!dodge && kick)||hits.find(c=>c.kind==='可可果');
    if (hit) {
      if (s.gear.shield) {
        s.gear.shield=false;
        effects.push('护盾挡住'+hit.kind);
      } else {
        const amount=LSL.runnerSkills.penalty(s,hit.kind==='飞踢'?48:36);
        s.tired=Math.min(s.tiredMax,s.tired+amount);
        s.reason='boss';
        s.lastTrap=hit.kind;
        effects.push(hit.kind+(amount?' +'+amount+' 厌烦':' · 好印象'));
      }
    }
    b.hitAt=s.time;
    b.feedback=effects.join('　');
  }
  // 一管 50 发，每 100 ms 一发。短点也占用弹量，松开再按不能绕过射速和冷却。
  function fire(s,down) {
    if (!s.boss) return;
    const b=s.boss;
    // 同一帧内按下并松开也要射出一发，冷却与锁定期间的点按不缓存。
    if (down && !b.held && Math.max(b.nextShot,b.cool,b.lock)<=s.time) b.tap=true;
    b.held=down;
    if (down) b.nextShot=Math.max(s.time,b.nextShot);
  }
  function shotAt(b) {
    return b.held||b.tap?Math.max(b.nextShot,b.cool,b.lock):Infinity;
  }
  // 每发伤害用十分之一点表示，避免小数扣血在零点残留。
  function damageTenths(s) {
    const bonus=LSL.runnerSkills.pressurePercent(s.build.owned.pressure||0);
    return (10+bonus/10)*(immune(s)?2:1);
  }
  function shoot(s) {
    const b=s.boss;
    b.tap=false;
    b.hp=Math.max(0,Math.round(b.hp*10)-damageTenths(s))/10;
    b.lastShot=s.time;
    b.nextShot=s.time+100;
    if (++b.used===50) {
      b.cool=b.nextShot+1000;
      b.used=0;
    }
  }
  LSL.runnerBoss={forms,create,change,hazards,impact,immune,fire,shotAt,damageTenths,shoot};
})();
