const test=require('node:test');
const assert=require('node:assert/strict');
global.LSL={};
for (const file of ['walls','skills','boss','level']) require('../client/js/games/chat_runner_'+file+'.js');
const {create,advance,control,choose,settle,points}=LSL.runnerLevel;
const {fire}=LSL.runnerBoss;
function run(seed,priority) {
  const s=create(false,'hello',5,seed),route=[],forms=new Set();
  let powered=0,kicks=0,fruit=0,hair=0;
  const to=t=>{
    const es=advance(s,t-s.time);
    if(s.tired || s.mistakes || s.boss.lock || es.some(e=>e.type==='blocked') || s.boss.feedback)
      throw Error(JSON.stringify([seed,s.time,s.tired,s.mistakes,s.boss,s.result,route.slice(-4)]));
  };
  const input=(t,key)=>{to(t); if(!s.outcome) {route.push([t,key]);control(s,key);}};
  fire(s,true);
  to(2000);
  while(!s.outcome && s.time<175000) {
    if (s.choices) {
      const ids=s.choices.map(c=>c.id);
      const id=priority.find(k=>ids.includes(k))||ids[0];
      route.push([s.time,ids.indexOf(id)]);choose(s,id);
      continue;
    }
    const row=s.next,from=s.move.to,t=row.at;
    assert.equal(row.gap,s.boss.form.name==='白丝'?1000:1500);
    forms.add(s.boss.form.name);
    if(s.boss.power && !powered) powered=s.time;

    if (row.wave) {
      const names=row.wave.cells.map(c=>c.kind);
      assert.equal(row.wave.at,s.time+row.gap/2);
      assert.ok(row.wave.cells.every(c=>c.lane!==row.wave.safe));
      const count=names.filter(k=>k==='飞踢').length;
      if(count) assert.ok(count>=2 && count<=4);
      if(s.boss.form.name==='裸足') assert.ok(count>0);
      if(names.includes('可可果')) assert.equal(s.boss.form.name,'黑丝');
      if(names.includes('飞踢')) kicks++;
      if(names.includes('可可果')) fruit++;
      if(names.includes('毛')) hair++;
    }
    const lane=row.green.lanes.reduce((a,b)=>Math.abs(a-from)<Math.abs(b-from)?a:b);
    if (lane!==from) input(row.wave?.safe===from?row.wave.at+75:s.time+300,lane<from?'left':'right');
    if (row.level) input(t-310,row.level===1?'up':'down');
    to(t);
  }
  return {seed,forms:forms.size,kicks,fruit,hair,powered,like:s.like,won:s.outcome,time:s.time,level:s.build.level,points:points(s),route};
}

test('第五关 100 种子 × 五种选牌，走位和发射就能无伤击败心魔，不消耗护盾',()=>{
  for(const priority of [[],['read','duo','spark'],['raise','save','green'],['limit','shield','vip'],['pressure','dodge','trim']]) {
    for(let seed=1;seed<=100;seed++) {
      const r=run(seed,priority);
      assert.deepEqual([r.forms,r.won,r.points],[3,'won',50000]);
      assert.ok(r.kicks && r.fruit && r.hair);
    }
  }
});

// 把问候墙延后，隔离武器计时与伤害判定。
function isolated() {
  const s=create(false,'hello',5,23);
  s.next.at=s.next.gap=60000;
  return s;
}
test('同帧点按能射一发，长按五秒耗尽，松开重按不能取消一秒冷却',()=>{
  const s=isolated();
  fire(s,true);fire(s,false);advance(s,10);
  assert.equal(s.boss.hp,899);
  fire(s,true);advance(s,4990);
  assert.deepEqual([s.boss.hp,s.boss.cool],[850,6000]);
  fire(s,false);fire(s,true);advance(s,999);
  assert.equal(s.boss.hp,850);
  advance(s,1);
  assert.equal(s.boss.hp,849);
  fire(s,false);advance(s,1500);
  assert.equal(s.boss.hp,849);
});

function wave(s,...kinds) {
  s.next.wave={at:s.time+200,cells:kinds.map((kind,i)=>({kind,level:i-1,lane:0}))};
  advance(s,200);
}
test('脚踢按一次双倍红屏计算，可可果增加36，起跳可越过毛，锁枪三秒后自动续射',()=>{
  const s=isolated();
  wave(s,'飞踢','飞踢');
  assert.equal(s.tired,48);
  wave(s,'可可果');
  assert.equal(s.tired,84);
  wave(s,'飞踢');
  assert.deepEqual([s.outcome,s.reason,points(s)],['lost','boss',0]);
  const f=isolated();
  control(f,'up');
  wave(f,'毛');
  assert.equal(f.boss.lock,0);
  advance(f,800);
  fire(f,true);
  wave(f,'毛');
  const hp=f.boss.hp;
  assert.equal(f.boss.lock,f.time+3000);
  advance(f,2999);
  assert.equal(f.boss.hp,hp);
  advance(f,1);
  assert.equal(f.boss.hp,hp-1);
});

test('兴趣满触发一次 20 秒无敌，伤害翻倍，保护黑墙、毛、飞踢和冷场',()=>{
  const s=isolated();
  s.like=s.goal;
  settle(s);
  assert.equal(s.outcome,null);
  fire(s,true);
  wave(s,'毛','飞踢');
  assert.deepEqual([s.boss.hp,s.boss.lock,s.tired],[894,0,0]);
  fire(s,false);
  s.coldAt=1000;
  advance(s,19799);
  assert.equal(s.tired,0);
  advance(s,1);
  assert.equal(s.tired,2);
  fire(s,true);
  advance(s,1);
  assert.equal(s.boss.hp,893);
  assert.equal(s.boss.power,20000);
  const f=create(false,'hello',5,23);
  advance(f,2000);
  f.like=f.goal;settle(f);
  f.next=LSL.runnerWalls.makeWall({at:3500,lane:1,level:0,taboo:true},1,f);
  const events=advance(f,1500);
  assert.ok(events.some(e=>e.immune && e.item.name==='丝袜'));
  assert.deepEqual([f.outcome,f.mistakes],[null,0]);
});

test('兴趣没满也能击败心魔，一至四关与练习没有武器',()=>{
  const s=isolated();
  s.boss.hp=1;
  fire(s,true);
  advance(s,1);
  assert.deepEqual([s.like,s.outcome,s.boss.hp,points(s)],[12,'won',0,50000]);
  for(let i=1;i<=5;i++) assert.equal(create(i===5,'hello',i,23).boss,undefined);
});

// 通过真实抽牌入口拿到目标技能，保留抽到的等级和生效条件。
function pick(s,id) {
  for(let i=0;i<80;i++) {
    s.build.coins=s.build.need;
    LSL.runnerSkills.draft(s);
    if (s.choices.some(c=>c.id===id)) {
      assert.ok(LSL.runnerSkills.choose(s,id));
      return;
    }
  }
  assert.fail('未抽到 '+id);
}

test('基础牌仅在终战每次升两级，按实际等级修正厌烦上限和免疫间隔，满级退池',()=>{
  const s=isolated();
  for(const n of [2,4,5]) {
    pick(s,'limit');
    assert.equal(s.build.owned.limit,n);
    assert.equal(s.tiredMax,100+n*20);
  }
  pick(s,'shield');
  assert.equal(LSL.runnerSkills.penalty(s,24),0);
  assert.equal(s.build.shieldAt,17000);
  pick(s,'shield');
  assert.equal(s.build.shieldAt,11000);
  pick(s,'shield');
  assert.equal(s.build.shieldAt,8000);
  for (const stage of [3,4,5]) {
    const r=stage===5?s:create(false,'hello',stage,23);
    for (let i=0;i<100;i++) {
      LSL.runnerSkills.draft(r);
      const special=r.choices.filter(c=>c.special);
      assert.equal(special.length,stage===5?1:0);
      assert.ok(r.choices.every(c=>c.rank===(stage===5 && !c.special?2:1)));
      if (stage===5) assert.ok(!r.choices.some(c=>['calm','limit','shield'].includes(c.id)));
    }
  }
});

test('金钟罩挡飞踢，不消耗护盾，可可果、毛、红屏和黑墙分别独立判定',()=>{
  const s=isolated();
  pick(s,'dodge');
  assert.equal(s.boss.dodgeUntil,6000);
  s.gear.shield=true;
  wave(s,'飞踢');
  assert.deepEqual([s.tired,s.gear.shield],[0,true]);
  s.gear.shield=false;
  wave(s,'可可果','飞踢');
  assert.deepEqual([s.tired,s.lastTrap],[36,'可可果']);
  wave(s,'毛','飞踢');
  assert.equal(s.boss.lock,s.time+3000);
  advance(s,5200);
  wave(s,'飞踢');
  assert.deepEqual([s.time,s.tired],[6000,84]);
  for(const taboo of [false,true]) {
    const f=create(false,'hello',5,23);
    advance(f,2000);
    pick(f,'dodge');
    f.next=LSL.runnerWalls.makeWall({at:3500,lane:1,level:0,taboo},1,f);
    advance(f,1500);
    assert.equal(f.tired,taboo?0:24);
    assert.equal(f.outcome,taboo?'lost':null);
  }
});

test('金钟罩时间可续，脱毛仪逐级缩短锁枪，飞踢免疫期间仍能因可可果失败',()=>{
  const s=isolated();
  pick(s,'dodge');
  advance(s,1000);
  pick(s,'dodge');
  assert.equal(s.boss.dodgeUntil,14000);
  pick(s,'trim');
  wave(s,'毛');
  assert.equal(s.boss.lock-s.time,2500);
  for(let i=2;i<=5;i++) pick(s,'trim');
  assert.equal(s.boss.lock-s.time,500);
  s.tired=80;
  wave(s,'可可果','飞踢');
  assert.deepEqual([s.outcome,s.reason,s.lastTrap],['lost','boss','可可果']);
});

test('每级水柱威力增加 20%，与首次满兴趣的双倍伤害相乘，连续命中可精确清零',()=>{
  const s=isolated();
  pick(s,'pressure');
  fire(s,true);
  advance(s,901);
  assert.equal(s.boss.hp,888);
  s.like=s.goal;
  settle(s);
  advance(s,100);
  assert.equal(s.boss.hp,885.6);
  for(let i=2;i<=5;i++) pick(s,'pressure');
  advance(s,100);
  assert.equal(s.boss.hp,881.6);
  s.boss.hp=4;
  advance(s,100);
  assert.deepEqual([s.outcome,s.boss.hp],['won',0]);
});
