const test=require('node:test');
const assert=require('node:assert/strict');
global.LSL={};
require('../client/js/games/chat_runner_walls.js');
require('../client/js/games/chat_runner_skills.js');
require('../client/js/games/chat_runner_level.js');
const {create,control,advance,settle,poseAt,cue,speed}=LSL.runnerLevel;

function play(s,inputs,end,fps=60) {
  const events=[];
  function to(t) {
    while (!s.outcome && s.time<t) events.push(...advance(s,Math.min(t-s.time,1000/fps)));
  }
  for (const [t,input] of inputs) {
    to(t);
    if (!s.outcome) control(s,input);
  }
  to(end);
  return events.filter(e=>e.type==='sent').map(e=>e.item.name);
}
const opening=[[6800,'left'],[10480,'up'],[13000,'down']];
const challenge=[[14500,'right'],[15100,'right'],[15700,'up'],[17100,'left'],
  [17900,'left'],[18900,'down'],[19900,'right'],[20700,'right'],[21500,'left'],[22300,'right']];
const ending=[[22900,'left'],[24100,'right'],[24530,'up'],[25530,'down'],
  [26280,'left'],[26680,'up']];

test('开场九格共用一句问候，任意道和动作都只发一次，随后才进入计分路线',()=>{
  for (const name of ['诶对了','hello']) {
    for (const side of ['left',null,'right']) for (const dir of ['up',null,'down']) {
      const s=create(false,name);
      assert.equal(s.next.items.length,1);
      assert.deepEqual(s.next.green.lanes,[-1,0,1]);
      assert.deepEqual(s.next.green.levels,[1,0,-1]);
      if (side) control(s,side);
      advance(s,1500);
      if (dir) control(s,dir);
      const events=advance(s,1400);
      assert.deepEqual(events.map(e=>e.type),['sent','reply']);
      assert.equal(events[0].item.name,name);
      assert.deepEqual([s.like,s.tired,s.hits,s.mistakes,s.index],[12,0,0,0,0]);
      assert.equal(s.next.green.name,'日常趣事');
    }
  }
});

test('提前 800 ms 操作能过墙，过早起手不会误报保持，收招时可再按',()=>{
  for (const [dir,at] of [['up',11280],['down',13800]]) {
    const inputs=opening.filter(([t])=>t<at-1200);
    const s=create();
    play(s,inputs,at-1200);
    control(s,dir);
    advance(s,400);
    assert.equal(cue(s).covered,false);
    assert.equal(cue(s).now,false);
    advance(s,460);
    assert.equal(cue(s).now,true);
    control(s,dir);
    assert.equal(cue(s).covered,true);
    advance(s,340);
    assert.equal(s.result.good,true);
    const early=create();
    play(early,inputs,at-800);
    assert.equal(cue(early).now,true);
    control(early,dir);
    assert.equal(cue(early).covered,true);
    advance(early,800);
    assert.equal(poseAt(early).level,dir==='up'?1:-1);
    assert.equal(early.result.good,true);
  }
});

test('四面墙引出一次流水啦，主动路线 68 / 0，兴奋时连续两次一秒一墙',()=>{
  const s=create();
  assert.equal(speed(s),1.7);
  play(s,opening,13800);
  assert.deepEqual([s.like,s.tired,s.phase],[48,0,'warning']);
  const items=s.rushRows.flatMap(row=>row.items);
  assert.deepEqual([s.rushRows.length,items.length,items.filter(i=>i.fragment).length,items.filter(i=>i.good).length],[18,38,32,2]);
  assert.deepEqual(play(s,challenge,22600),['吉他弹唱','日常趣事']);
  assert.deepEqual([s.like,s.tired,s.phase],[68,0,'normal']);
  for (const [at,like,gap] of [[22600,68,1380],[23980,76,1150],[25130,88,1000],[26130,96,1000]]) {
    assert.deepEqual([s.like,s.next.at-at],[like,gap]);
    const until=s.next.at;
    play(s,ending.filter(([t])=>t>=at && t<until),until);
  }
  assert.deepEqual([s.time,s.outcome,s.like,s.tired,s.replies.length],[27130,'won',100,0,0]);
});

test('连续过墙时误发会随兴趣下降放慢下一面墙，留出挽回时间',()=>{
  const s=create();
  play(s,[...opening,...challenge,...ending.slice(0,3)],25130);
  assert.equal(s.like,88);
  advance(s,999);
  const peak=speed(s);
  advance(s,1);
  assert.equal(s.like,76);
  assert.equal(s.tired,24);
  assert.equal(s.next.at-s.time,1150);
  assert.ok(Math.abs(speed(s)-peak)<.001);
  advance(s,550);
  assert.ok(speed(s)<peak);
});

test('中道不动先发板砖再发战争雷霆，跌破门槛后能挽回且不重进挑战',()=>{
  const s=create();
  play(s,opening,13800);
  const names=play(s,[[14800,'right']],22600);
  assert.deepEqual([s.like,s.tired,s.bricks],[0,96,2]);
  assert.ok(names.indexOf('板砖消息')<names.indexOf('战争雷霆'));
  while (!s.outcome && s.time<110000) {
    assert.equal(s.phase,'normal');
    const row=s.next, target=row.green.lanes[0], dist=target-s.move.to;
    const inputs=[];
    for (let i=0;i<Math.abs(dist);i++) inputs.push([row.at-1300+i*250,dist>0?'right':'left']);
    if (row.level) inputs.push([row.at-280,row.level>0?'up':'down']);
    play(s,inputs,row.at);
  }
  assert.equal(s.outcome,'won');
});

test('三句不罚，第一句过期后第四句不触发板砖',()=>{
  const s=create();
  play(s,[...opening,[14800,'right']],16600);
  assert.deepEqual([s.fragments.length,s.bricks,s.tired],[3,0,0]);
  play(s,[[16700,'right'],[17100,'left'],[17900,'left'],[19900,'right']],20400);
  assert.equal(s.fragments.length,0);
  play(s,[],21000);
  assert.equal(s.fragments.length,1);
  assert.deepEqual([s.bricks,s.tired],[0,0]);
});

test('流水啦预告和挑战不消耗冷场时间，空手通过也从恢复普通跑道起算 10 秒',()=>{
  const s=create();
  const dodge=challenge.filter(([,key])=>key==='left'||key==='right');
  play(s,[...opening,...dodge],22600);
  assert.deepEqual([s.phase,s.hits,s.tired],['normal',4,0]);
  // 留在右道平跑，连续三次误发后，验证冷场的独立扣分。
  advance(s,9999);
  assert.equal(s.tired,72);
  advance(s,1);
  assert.equal(s.tired,74);
  assert.equal(s.reason,'cold');
});

test('同刻优先命中兴趣，双满失败，冷场和撞墙失败各自终止',()=>{
  const s=create();
  advance(s,2000);
  s.coldAt=5200;
  advance(s,3200);
  assert.deepEqual([s.tired,s.coldAt],[0,15200]);
  s.like=s.tired=100;
  settle(s);
  assert.equal(s.outcome,'lost');
  const cold=create();
  advance(cold,2000);
  cold.tired=98;
  cold.coldAt=2600;
  advance(cold,1000);
  assert.deepEqual([cold.outcome,cold.reason,cold.time],['lost','cold',2600]);
  const bad=create();
  advance(bad,90000);
  assert.equal(bad.outcome,'lost');
  assert.equal(bad.next,null);
});

test('普通命中、预告、挑战起止都不瞬间变速，预告期间先缓后快再缓',()=>{
  for (const t of [5200,8330,11280,13800,15400,16200,22600,23980,25130]) {
    const s=create();
    const inputs=[...opening,...challenge,...ending].filter(([ms])=>ms<t);
    play(s,inputs,t-1);
    const before=speed(s);
    advance(s,2);
    assert.ok(Math.abs(speed(s)-before)<.001,'速度跳变 '+t);
  }
  const s=create();
  play(s,opening,13800);
  const gains=[];
  for (let i=0;i<4;i++) {
    const v=speed(s);
    advance(s,400);
    gains.push(speed(s)-v);
  }
  assert.ok(gains.every(delta=>delta>0));
  assert.ok(gains[0]<gains[1] && gains[2]>gains[3]);
});

test('相同输入在 30、60 帧及一次跨多排时位移及结算一致',()=>{
  const trace=fps=>{
    const s=create();
    const sent=play(s,[...opening,...challenge,...ending],60000,fps);
    return [sent,s.like,s.tired,s.outcome,s.time,s.distance];
  };
  assert.deepEqual(trace(30),trace(60));
  assert.deepEqual(trace(30),trace(.25));
});

test('20 秒练习独立结算，不触发第一关的挑战和解锁',()=>{
  const s=create(true);
  advance(s,25000);
  assert.deepEqual([s.outcome,s.index,s.rushStart],['practice',10,null]);
});

test('第一关只奖励通关，满分 2 万，撞红一次扣 2400，板砖扣 3600',()=>{
  const {points}=LSL.runnerLevel;
  const s=create();
  assert.equal(points(s),0);
  play(s,[...opening,...challenge,...ending],30000);
  assert.equal(points(s),20000);
  assert.equal(points({...s,tired:24}),17600);
  assert.equal(points({...s,tired:36}),16400);
  assert.equal(points({...s,practice:true}),0);
  assert.equal(points({...s,outcome:'lost'}),0);
});

// 从问候跑到第二关的第一面极速墙。挑战相对第一关晚 3260 ms 开始。
const lunchBreak=[[7560,'right'],[7910,'up'],[10610,'left'],[10960,'down'],
  [16260,'left'],[16610,'up'],...challenge.map(([t,k])=>[t+3260,k]),
  [26790,'left'],[28280,'right'],[28630,'down'],[29920,'up'],
  [30680,'left'],[31030,'down'],[31700,'left']];

test('第二关从食堂聊到联机，100 后连续 20 面墙都能按一秒节拍穿过',()=>{
  const s=create(false,'hello',2);
  const sent=play(s,lunchBreak,32500);
  assert.deepEqual(sent.slice(0,3),['hello','拼豆','星露谷']);
  assert.deepEqual([s.like,s.tired,s.goal,s.outcome],[100,0,200,null]);
  const moves=['right up','right','down','left up','left','down','right up','right',
    'down','left up','','right up','left down','','left up','right','right down',
    'up','left down','left'];
  for (const commands of moves) {
    assert.equal(s.next.at-s.time,1000);
    const t=s.time;
    const keys=commands.split(' ').filter(Boolean);
    play(s,keys.map(k=>[t+(['up','down'].includes(k)?550:300),k]),t+1000);
    assert.ok(s.result.good);
  }
  assert.deepEqual([s.outcome,s.time,s.like,s.tired,LSL.runnerLevel.points(s)],['won',52500,200,0,40000]);
  assert.equal(LSL.runnerLevel.points({...s,tired:24}),35200);
  assert.equal(LSL.runnerLevel.points({...s,tired:98}),20400);
});

test('第二关深色丝袜墙封整道，无论跑跳滑都在穿线瞬间失败，没回话也没奖励',()=>{
  for (const dir of [null,'up','down']) {
    const s=create(false,'hello',2);
    play(s,lunchBreak.slice(0,2),11000);
    assert.deepEqual(s.next.items.find(i=>i.taboo).levels,[1,0,-1]);
    if (dir) control(s,dir);
    advance(s,409);
    assert.equal(s.outcome,null);
    const events=advance(s,15000);
    assert.deepEqual(events.map(e=>e.item.name),['丝袜']);
    assert.deepEqual([s.time,s.reason,s.outcome,s.next,s.tired],[11410,'taboo','lost',null,0]);
    assert.equal(LSL.runnerLevel.points(s),0);
    assert.deepEqual(advance(s,2000),[]);
  }
});

test('第二关到过 100 后误发红屏仍维持一秒一墙，练习沿用原关卡',()=>{
  const s=create(false,'hello',2);
  play(s,lunchBreak,32500);
  control(s,'right'); // 中道上中绿，平跑会发下格的小牛。
  advance(s,1000);
  assert.deepEqual([s.like,s.tired,s.next.gap,s.outcome],[88,24,1000,null]);
  advance(s,800);
  assert.equal(speed(s),3.35);
  const practice=create(true,'hello',2);
  advance(practice,20000);
  assert.deepEqual([practice.outcome,practice.index,LSL.runnerLevel.points(practice)],['practice',10,0]);
});
