// 从仓库根目录运行 node --test tests/chat_runner_walls.test.js，无需安装依赖。
const test = require('node:test');
const assert = require('node:assert/strict');
global.LSL = {};
require('../client/js/games/chat_runner_walls.js');
const {course, makeWall, hitFor, timing} = LSL.runnerWalls;
function player(to=0) {
  return {time:0, move:{to,start:0}, action:{end:0}, buffer:0};
}
const walls = course.map((step,i) => makeWall(step,i,player()));

test('试跑十面墙无空格、无重叠。九面是连续两格绿，一面只亮下格', () => {
  let singles=0;
  for (const wall of walls) {
    const used = new Set();
    assert.equal(wall.items.filter(it=>it.good).length,1);
    for (const block of wall.items) {
      for (const lane of block.lanes) for (const level of block.levels) {
        assert.ok(Math.abs(lane)<=1 && Math.abs(level)<=1);
        const key=lane+','+level;
        assert.ok(!used.has(key),key);
        used.add(key);
      }
      const size=block.lanes.length*block.levels.length;
      if (!block.good) {
        assert.equal(block.cow,size===1);
        assert.ok(size<=3);
      } else if (size===1) {
        singles++;
        assert.deepEqual(block.levels,[-1]);
      } else {
        assert.equal(size,2);
        const pair=block.lanes.length===2 ? block.lanes : block.levels;
        assert.equal(Math.abs(pair[0]-pair[1]),1);
      }
    }
    assert.equal(used.size,9);
  }
  assert.equal(singles,1);
  assert.equal(walls.length,10);
});

test('身体每格都要绿。脚或头撞红时只命中红屏，横向两格共享同一个话题', () => {
  for (const wall of walls) {
    for (const lane of [-1,0,1]) {
      const inLane=wall.green.lanes.includes(lane);
      assert.equal(hitFor(wall,lane,0).good,inLane && wall.level===0);
      assert.equal(hitFor(wall,lane,1).good,inLane && wall.level===1);
      assert.equal(hitFor(wall,lane,-1).good,inLane && wall.level!==1);
      if (inLane && wall.level===1) assert.ok(hitFor(wall,lane,0).cow);
      if (inLane && wall.level===0) assert.ok(hitFor(wall,lane,1).cow);
    }
  }
  const wide=walls.find(wall=>wall.green.lanes.length===2);
  const [a,b]=wide.green.lanes;
  assert.equal(hitFor(wide,a,-1),hitFor(wide,b,-1));
});

test('最远换道、上次动作未结束、有预输入时也能留出可操作时间', () => {
  for (const from of [-1,0,1]) {
    for (const step of course) {
      const p=player(from);
      p.time=step.at-200;
      p.action.end=p.time+100;
      p.buffer=1;
      const wall=makeWall(step,1,p);
      const free=Math.max(wall.cueAt+300,p.action.end+timing(p.buffer).duration);
      const motion=timing(wall.level);
      const lead=(motion.first+motion.last)/2;
      assert.ok(wall.green.lanes.some(lane =>
        free+Math.abs(lane-from)*150+lead<=wall.at && hitFor(wall,lane,wall.level).good));
    }
  }
  const far=makeWall({at:2000,level:1,lane:1},0,player(-1));
  assert.ok(hitFor(far,1,1).good);
});

test('极速墙保持 1000 ms，跳跃刚起手或已缓存下一动作时也能通过',()=>{
  for (const from of [-1,0,1]) for (const buffer of [-1,0,1]) {
    const p=player(from);
    p.fullSpeed=true;
    p.action.end=buffer?120:940;
    p.buffer=buffer;
    for (const step of course) {
      const row=makeWall({...step,at:1000,taboo:true},2,p);
      assert.equal(row.at,1000);
      assert.equal(row.items.filter(item=>item.taboo).length,1);
      // 只横移一步，不再发动作。最晚缓存的跳跃在 880 ms 后也已结束判定。
      assert.ok(row.green.lanes.some(lane=>Math.abs(lane-from)<=1 && hitFor(row,lane,0).good));
    }
  }
});
