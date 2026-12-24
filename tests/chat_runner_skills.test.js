const test=require('node:test');
const assert=require('node:assert/strict');
global.LSL={};
for (const file of ['walls','skills','level']) require('../client/js/games/chat_runner_'+file+'.js');
const {create,advance,control,choose,points,settle}=LSL.runnerLevel;
const skills=LSL.runnerSkills;
const fresh=seed=>create(false,'hello',3,seed);

test('工资按穿线时的跑道领取，错过不补发。满十枚在下一面墙后暂停，重试清空',()=>{
  const s=fresh(23);
  advance(s,2000);
  assert.deepEqual(s.next.green.lanes,[0]);
  const [first,second]=s.next.coins;
  control(s,'left');
  advance(s,first-s.time);
  assert.equal(s.build.coins,0);
  control(s,'right');
  advance(s,second-s.time);
  assert.equal(s.build.coins,1);
  assert.equal(s.hits,0);
  const run=fresh(23);
  for (const [t,k] of [[3810,'up'],[5740,'left'],[7900,'right'],[8160,'down'],[10030,'left'],
    [12110,'right'],[12300,'right']]) {
    advance(run,t-run.time);
    control(run,k);
  }
  advance(run,5000);
  assert.deepEqual([run.time,run.build.coins,run.index,run.choices.length],[12760,10,5,3]);
  const before=structuredClone(run);
  advance(run,30000);
  assert.equal(choose(run,'not-offered'),false);
  assert.deepEqual(run,before);
  assert.equal(choose(run,'limit'),true);
  assert.equal(choose(run,'limit'),false);
  assert.deepEqual([run.tiredMax,run.build.need,run.build.coins],[120,12,0]);
  assert.equal(fresh(23).tiredMax,100);
  for(const n of [1,2,3]) assert.equal(create(true,'hello',n).build,undefined);
});

test('工资零头、升级返还、技能五级封顶，已满级和零厌烦的恢复牌不再出现',()=>{
  const s=fresh(1), b=s.build;
  b.owned.raise=1;
  for(let i=0;i<8;i++) skills.collect(b);
  assert.equal(b.coins,10);
  b.owned.read=5;
  for(let i=0;i<1000;i++) {
    skills.draft(s);
    const ids=s.choices.map(c=>c.id);
    assert.equal(new Set(ids).size,3);
    assert.ok(!ids.includes('read') && !ids.includes('cool'));
    if(ids.includes('save')) break;
  }
  assert.ok(choose(s,'save'));
  assert.equal(b.coins,1);
  assert.equal(b.need,12);
});

test('第三关满薪与挑战预告同刻时不漏排，选牌不消耗预告或冷场时间',()=>{
  const s=fresh(23);
  advance(s,2000);
  s.like=74;
  s.build.coins=8;
  advance(s,1800);
  control(s,'up');
  advance(s,5000);
  assert.deepEqual([s.time,s.phase,s.choices.length,s.coldAt],[4200,'warning',3,Infinity]);
  assert.ok(choose(s,s.choices[0].id));
  advance(s,1599);
  assert.equal(s.phase,'warning');
  advance(s,1);
  assert.equal(s.phase,'rush');
  assert.equal(s.next.at,s.time+400);
});

test('通人性拓宽实际安全区，满级贤者跳过三次挑战，好印象冷却后再次免疫',()=>{
  const s=fresh(23);
  s.build.owned={green:5,calm:5,shield:1,duo:1,vip:2,read:2};
  advance(s,2000);
  assert.equal(s.next.green.lanes.length,2);
  for (const lane of s.next.green.lanes) {
    assert.ok(LSL.runnerWalls.hitFor(s.next,lane,s.next.level).good);
  }
  const gain=s.next.green.value;
  advance(s,s.next.at-s.time-400);
  control(s,'up');
  advance(s,400);
  assert.equal(s.like,12+gain+3);
  for(const score of [75,150,225]) {
    s.like=score;
    assert.equal(skills.challenge(s),false);
  }
  assert.equal(s.build.gate,3);
  assert.equal(skills.penalty(s,24),0);
  s.time+=19999;
  assert.equal(skills.penalty(s,24),17);
  s.time++;
  assert.equal(skills.penalty(s,36),0);
});

test('一次性加兴趣可以直接通关，降厌烦独立生效。超出原厌烦上限可继续，丝袜始终致命',()=>{
  const s=fresh(5);
  s.tired=105;
  s.tiredMax=140;
  s.like=400;
  settle(s);
  assert.equal(s.outcome,null);
  assert.equal(points({...s,outcome:'won'}),18750);
  for (const name of ['cool','spark']) {
    s.build.coins=s.build.need;
    for(let i=0;i<50;i++) {
      skills.draft(s);
      if (s.choices.some(c=>c.id===name)) break;
    }
    assert.ok(s.choices.some(c=>c.id===name));
    choose(s,name);
    assert.equal(s.tired,79);
    assert.equal(s.like,name==='cool'?400:420);
  }
  assert.equal(s.outcome,'won');
  const fail=fresh(2);
  fail.build.owned={shield:5,vip:5,limit:5};
  fail.tiredMax=200;
  advance(fail,2000);
  fail.next=LSL.runnerWalls.makeWall({at:4000,lane:1,level:0,taboo:true},2,fail);
  advance(fail,3000);
  assert.deepEqual([fail.outcome,fail.reason,points(fail)],['lost','taboo',0]);
});

// 只从动作入口过墙，按游戏时间操作。中间一次挑战全程左右镜像。
function run(seed,priority,stage=3) {
  const s=create(false,'hello',stage,seed);
  const to=t=>{
    const events=advance(s,t-s.time);
    assert.ok(!events.some(e=>e.type==='blocked'),'无误发路线不能靠护盾过墙');
  };
  const input=(t,k)=>{to(t);control(s,k);};
  let peak=0,rushes=0,black=0;
  while(!s.outcome && s.time<150000) {
    if(s.choices) {
      const ids=s.choices.map(c=>c.id);
      assert.equal(new Set(ids).size,3);
      assert.ok(choose(s,priority.find(k=>ids.includes(k))||ids[0]));
    } else if(s.phase==='warning') {
      rushes++;
      const out=s.mirror?'left':'right',back=s.mirror?'right':'left';
      for(const [offset,k] of [[-900,out],[-300,out],[300,'up'],[1700,back],[2500,back],
        [3500,'down'],[4500,out],[5300,out],[6100,back],[6900,out]]) input(s.rushStart+offset,k);
      to(s.rushStart+7200);
    } else {
      const row=s.next,t=row.at,from=s.move.to;
      if (row.items.some(i=>i.taboo)) black++;
      const lane=row.green.lanes.reduce((a,b)=>Math.abs(a-from)<Math.abs(b-from)?a:b);
      if(s.fullSpeed) {
        assert.equal(t-s.time,stage===4?840:960);
        assert.ok(Math.abs(lane-from)<=1);
        peak++;
      }
      const lead=stage===3?650:Math.abs(lane-from)===2?780:540;
      for(let i=0;i<Math.abs(lane-from);i++) input(t-lead+190*i,lane<from?'left':'right');
      if(row.level) input(t-(stage===3?390:340),row.level===1?'up':'down');
      to(t);
    }
  }
  assert.deepEqual([s.outcome,s.mistakes,s.tired,s.like,points(s)],['won',0,0,stage===3?420:560,stage*10000],'seed '+seed);
  assert.ok(s.time>52500 && peak>=20 && s.build.level>=4);
  return {time:s.time,peak,rushes,black:black/s.index,level:s.build.level,owned:s.build.owned};
}
test('100 个种子 × 四种选牌顺序均有零误发路线，工资流能多次升级，稀有牌能抽到',()=>{
  const results=[];
  for(const priority of [[],['read','duo','spark'],['raise','save','calm','green'],['vip','limit','shield','green']]){
    for(let seed=1;seed<=100;seed++) results.push(run(seed,priority));
  }
  assert.ok(results.some(r=>r.rushes===3));
  assert.ok(results.some(r=>r.rushes<3));
  assert.ok(results.some(r=>r.level>=10));
  assert.ok(results.some(r=>r.owned.duo));
  assert.deepEqual(run(23,[]),results[22]);
});

test('第四关速度更快、黑墙更密，100 个种子的四种选牌顺序都有无伤路线',()=>{
  for (const priority of [[],['read','duo','spark'],['raise','save','calm','green'],['vip','limit','shield','green']]) {
    const fourth=Array.from({length:100},(_,i)=>run(i+1,priority,4));
    const middle=key=>fourth.map(x=>x[key]).sort((a,b)=>a-b)[50];
    assert.ok(middle('black')>.60);
    assert.ok(middle('peak')>35);
    assert.ok(fourth.some(x=>x.rushes===4));
    if (!priority.length) {
      const third=Array.from({length:100},(_,i)=>run(i+1,priority).time).sort((a,b)=>a-b);
      assert.ok(middle('time')>third[50] && middle('time')<third[50]*1.25);
    }
  }
});

test('第四关磁铁要换到对应道才能捡，激活后能跨道吸金币并获得额外工资',()=>{
  for (const collect of [true,false]) {
    const s=create(false,'hello',4,23);
    advance(s,3510);
    control(s,'up');
    advance(s,1840);
    control(s,'down');
    advance(s,1620);
    if (collect) control(s,'left');
    const at=s.next.pickup.at;
    const events=advance(s,at-s.time);
    assert.equal(events.some(e=>e.type==='pickup' && e.kind==='magnet'),collect);
    if (collect) control(s,'right');
    assert.equal(s.gear.magnetUntil,collect?at+6000:0);
    const coins=s.build.coins;
    advance(s,s.next.at-s.time-1);
    assert.equal(s.build.coins-coins,collect?3:0);
  }
});

test('流水啦期间保留磁铁剩余时间，恰好过期的跨道金币不再自动入账',()=>{
  const s=create(false,'hello',4,23);
  advance(s,2000);
  s.like=84;
  s.gear.magnetUntil=s.next.at+500;
  advance(s,s.next.at-s.time-340);
  control(s,'up');
  advance(s,340);
  assert.equal(s.phase,'warning');
  for (const [offset,k] of [[-900,'right'],[300,'up'],[1700,'left'],[2500,'left'],
    [3500,'down'],[4500,'right'],[5300,'right'],[6100,'left'],[6900,'right']]) {
    advance(s,s.rushStart+offset-s.time);
    control(s,k);
  }
  advance(s,s.rushStart+7200-s.time);
  assert.equal(s.phase,'normal');
  assert.equal(s.gear.magnetUntil-s.time,500);
  const lane=[-1,0,1].find(l=>!s.next.green.lanes.includes(l));
  s.next.coins=[s.time+499,s.time+500];
  for(let pos=s.move.to;pos>lane;pos--) {
    control(s,'left');
    advance(s,190);
  }
  const before=s.build.coins;
  advance(s,s.gear.magnetUntil-s.time);
  assert.equal(s.build.coins-before,1);
});

test('护盾只挡一次红屏，不发送话题，不扣兴趣，不消耗好印象。两种黑墙都能穿盾',()=>{
  const s=create(false,'hello',4,23);
  advance(s,2000);
  s.gear.shield=true;
  s.build.owned.shield=1;
  const trap=()=>LSL.runnerWalls.makeWall({at:s.time+1000,lane:1,level:0},1,s);
  s.next=trap();
  const events=advance(s,1000);
  assert.ok(events.some(e=>e.type==='blocked'));
  assert.ok(!events.some(e=>e.type==='sent'));
  assert.deepEqual([s.gear.shield,s.like,s.tired,s.mistakes,s.build.shieldAt],[false,12,0,0,0]);
  s.next=trap();
  advance(s,1000);
  assert.deepEqual([s.like,s.mistakes,s.tired],[0,1,0]);
  assert.ok(s.build.shieldAt>s.time);
  for (const name of ['丝袜','看看脚']) {
    const fail=create(false,'hello',4,23);
    advance(fail,2000);
    fail.gear.shield=true;
    fail.next=LSL.runnerWalls.makeWall({at:3000,lane:1,level:1,taboo:true,tabooName:name,doubleTrap:true},1,fail);
    assert.equal(new Set(fail.next.items.filter(i=>i.taboo).map(i=>i.name)).size,2);
    advance(fail,2000);
    assert.deepEqual([fail.time,fail.outcome,fail.lastTrap,points(fail)],[3000,'lost',name,0]);
  }
});
