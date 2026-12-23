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
  assert.equal(points({...s,outcome:'won'}),37500);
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
function run(seed,priority) {
  const s=fresh(seed);
  const to=t=>advance(s,t-s.time);
  const input=(t,k)=>{to(t);control(s,k);};
  let peak=0,rushes=0;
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
      const lane=row.green.lanes.reduce((a,b)=>Math.abs(a-from)<Math.abs(b-from)?a:b);
      if(s.fullSpeed) {
        assert.equal(t-s.time,960);
        assert.ok(Math.abs(lane-from)<=1);
        peak++;
      }
      for(let i=0;i<Math.abs(lane-from);i++) input(t-650+190*i,lane<from?'left':'right');
      if(row.level) input(t-390,row.level===1?'up':'down');
      to(t);
    }
  }
  assert.deepEqual([s.outcome,s.mistakes,s.tired,s.like,points(s)],['won',0,0,420,30000],'seed '+seed);
  assert.ok(s.time>52500 && peak>=20 && s.build.level>=4);
  return {time:s.time,peak,rushes,level:s.build.level,owned:s.build.owned};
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
