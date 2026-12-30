/* 灵跑普通光屏。跑道 -1 / 0 / 1，层高 1 / 0 / -1，时间单位为毫秒。 */
(function () {
  'use strict';
  const moveMs=150;
  const jump={duration:960, first:90, last:870};
  const slide={duration:900, first:50, last:850};
  const run={duration:0, first:0, last:0};
  // 第四关极速间隔 840 ms，缩短收招，仍能提前约 3/4 秒做动作。
  const quickJump={duration:820,first:80,last:750};
  const quickSlide={duration:780,first:50,last:730};
  function timing(level,player) {
    if (!level) return run;
    if (player?.gear) return level===1?quickJump:quickSlide;
    return level===1?jump:slide;
  }
  const fun = {name:'日常趣事',value:8};
  const guitar = {name:'吉他弹唱',value:12};
  const course = [
    {at:2000, lane:0, level:0, ...fun, reply:'哈哈，有画面了'},
    {at:3900, lane:-1, level:0, ...fun, reply:'然后呢？'},
    {at:5800, lane:-1, level:1, ...guitar, reply:'你还会弹吉他！'},
    {at:7700, lane:-1, level:-1, wide:true, ...fun, reply:'哈哈哈哈哈哈哈'},
    {at:9600, lane:0, level:0, ...fun, reply:'真的假的？'},
    {at:11500, lane:1, level:0, ...fun, reply:'这么好玩！'},
    {at:13400, lane:1, level:-1, ...fun, reply:'我也遇到过！'},
    {at:15300, lane:1, level:1, ...guitar, reply:'还有吗？'},
    {at:17200, lane:1, level:-1, wide:true, ...fun, reply:'笑死我了哈哈哈'},
    {at:19100, lane:0, level:0, ...fun, reply:'再说一个！'}
  ];

  const topics=['中国古代史','破解','火车历史','火车路径','飞机知识',
    '航班','战争雷霆','跑步技巧','无趣琐事','高中故事'];
  const lanes=[-1,0,1];
  const levels=[1,0,-1];
  // level 表示动作。角色在一条道内，不能把相邻两条道的绿格拼成竖向身位。
  const body={1:[1,0], 0:[0,-1], '-1':[-1]};
  const covers=(block,lane,level)=>block.lanes.includes(lane) && block.levels.includes(level);

  function hitFor(row,lane,level) {
    // 脚碰绿、头碰红时只发红屏。整块话题无论重叠几格都只发送一次。
    const red=row.items.find(block=>!block.good && body[level].some(h=>covers(block,lane,h)));
    return red || row.green;
  }

  // 允许在上一动作收招时换道。高速墙以提前 240 ms 跳滑估算，留出读图时间。
  function makeWall(step,index,player) {
    const {move,action,buffer}=player;
    const cueAt=Math.max(player.time+(player.practice && index?620:0),step.at-1650);
    // 已经预输入了另一动作时，保留完整的恢复、换道和起跳时间。
    const free=action.end+timing(buffer,player).duration;
    // 极速段不能延后穿线。横移与跳滑独立，上一动作太晚时按已排队的身位留出口。
    const fixed=player.boss || player.fullSpeed || (player.gear && step.at-player.time<=1100);
    const ready=Math.max(cueAt+300,move.start+moveMs,buffer && !fixed?free:0);
    if (fixed && free+340>step.at) {
      const elapsed=step.at-action.end;
      const queued=timing(buffer,player);
      const jumping=buffer===1 && elapsed>=queued.first && elapsed<=queued.last;
      step={...step,level:jumping?1:0,wide:player.build && step.wide};
    }
    const motion=timing(step.level,player);
    const lead=!buffer && step.at-player.time<=1200 && step.level ? 240 : (motion.first+motion.last)/2;
    const earliest=lane=>Math.max(ready+Math.abs(lane-move.to)*(moveMs+80),free)+lead+100;
    // 先择可达道，再放整块绿屏。必要时改变道或推迟到达，保持形状和格数。
    const at=fixed?step.at:Math.max(step.at,earliest(move.to));
    const reachable=lanes.filter(lane=>fixed
      ? Math.abs(lane-move.to)<=1 && ready+Math.abs(lane-move.to)*(moveMs+80)+100<=at
      : earliest(lane)<=at);
    const preferred=reachable.reduce((a,b)=>Math.abs(a-step.lane)<=Math.abs(b-step.lane)?a:b);
    const columns=step.wide ? (preferred===1 ? [0,1] : [-1,0]) : [preferred];
    const green={
      good:true, lanes:columns, levels:body[step.level],
      name:step.name, value:step.value
    };
    const items=[green];
    let i=index*3+6;
    for (const lane of lanes) {
      const rest=levels.filter(level=>!covers(green,lane,level));
      const cow=rest.length===1;
      items.push({lanes:[lane],levels:rest,good:false,cow,
        name:cow?'小牛表情':topics[i++%topics.length],value:-12});
    }
    // 先保证安全通道，再把一整道红屏换成禁忌话题，绝不占用绿格或单格小牛。
    if (step.taboo) {
      const blocked=items.filter(item=>!item.good && item.levels.length===3);
      const trap=blocked.find(item=>item.lanes[0]===move.to) || blocked[index%blocked.length];
      for (const panel of step.doubleTrap?blocked:[trap]) {
        const first=step.tabooName||'丝袜';
        panel.name=panel===trap?first:first==='丝袜'?'看看脚':'丝袜';
        panel.taboo=true;
        delete panel.value;
      }
    }
    return {at,cueAt,gap:at-player.time,green,items,reply:step.reply,level:step.level};
  }

  LSL.runnerWalls={course,makeWall,hitFor,moveMs,timing,body};
})();
