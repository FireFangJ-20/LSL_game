/* 灵跑第一关。碰撞、冷场、回话和动作都使用同一个可暂停的毫秒时钟。 */
(function () {
  'use strict';
  const {course,makeWall,hitFor,moveMs,timing,body}=LSL.runnerWalls;
  const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
  const bufferMs=120;
  const rushGap=400;
  const smooth=u=>u*u*(3-2*u);
  const excitement=s=>smooth(clamp((s.like-12)/76,0,1));

  // 按墙的通过顺序循环。中间的碎句段不占普通墙的序号。
  const route=[0,1,2,3,4,7,6,2,5,8];
  const fragment=(lane,level,name)=>({lane,level,name,fragment:true});
  const danger=(lane,name)=>({lane,name,value:-12});
  const rush=[
    [fragment(-1,0,'对了'),fragment(0,0,'其实吧')],
    [fragment(-1,0,'突然好奇'),fragment(0,0,'还有一点'),{lane:1,level:1,good:true,name:'吉他弹唱',value:12}],
    [fragment(-1,-1,'我再补充'),fragment(0,0,'对了')],
    [fragment(-1,0,'然后呢'),fragment(0,0,'顺便说下')],
    [fragment(-1,0,'其实吧'),danger(1,'火车路径')],
    [fragment(-1,-1,'我跟你说'),fragment(1,0,'还有啊')],
    [fragment(0,0,'说到这个'),fragment(1,0,'对了')],
    [fragment(0,1,'所以呢'),fragment(1,-1,'我再补充')],
    [fragment(0,-1,'突然好奇'),danger(1,'航班')],
    [{lane:-1,level:-1,good:true,name:'日常趣事',value:8},fragment(0,0,'我再补充'),fragment(1,0,'然后呢')],
    [danger(0,'战争雷霆'),fragment(1,0,'还有一点')],
    [fragment(-1,0,'对了'),fragment(1,-1,'顺便说下')],
    [danger(-1,'高中故事'),fragment(1,0,'其实吧')],
    [fragment(-1,-1,'还有啊'),fragment(0,0,'我跟你说')],
    [fragment(-1,0,'然后呢'),fragment(0,-1,'对了')],
    [fragment(-1,0,'说到这个'),fragment(1,0,'我再补充')],
    [fragment(-1,-1,'诶对了'),fragment(1,0,'突然好奇')],
    [fragment(-1,0,'其实吧'),fragment(0,0,'说到这个')]
  ];

  function create(practice=false,greeting='诶对了') {
    const s={practice,time:0,distance:0,index:0,like:12,tired:0,hits:0,mistakes:0,
      ramp:{at:0,origin:0,from:practice?1.45:1.7,to:practice?1.45:1.8,ms:5200},
      move:{from:0,to:0,start:0},action:{dir:0,start:0,end:0},buffer:0,
      phase:'normal',rushStart:null,rushRows:[],fragments:[],bricks:0,
      coldAt:10000,coldSince:0,replies:[],outcome:null};
    if (practice) normal(s);
    else {
      // 问候独占一面光屏，不占普通墙序号，也不计入兴趣命中。
      const green={name:greeting,greeting:true,good:true,lanes:[-1,0,1],levels:[1,0,-1]};
      s.next={at:2000,gap:2000,level:0,green,items:[green],reply:greeting==='hello'?'嗨，怎么啦？':'嗯？你说'};
      s.coldAt=Infinity;
    }
    return s;
  }

  function resetCold(s) {
    s.coldSince=s.time;
    s.coldAt=s.time+10000;
  }

  function normal(s) {
    // 触发预告的必定是一次兴趣命中，故恢复时总有完整的十秒。
    // 只在最后一排穿线时重启，避免逐帧累加暂停时长产生误差。
    if (s.phase==='rush') resetCold(s);
    const template=course[s.practice?s.index:route[s.index%route.length]];
    // 一面墙生成后锁定穿线时间，分数只改变下一面。间隔以 10 ms 为单位。
    const gap=3200-10*Math.round(220*excitement(s));
    const at=s.practice?template.at:s.time+gap;
    s.next=makeWall({...template,at},s.index,s);
    s.phase='normal';
  }

  function poseAt(s,t=s.time) {
    const {move,action}=s;
    const p=clamp((t-move.start)/moveMs,0,1);
    const x=move.from+(move.to-move.from)*p*p*(3-2*p);
    const lane=Math.abs(x)===.5 ? move.to : Math.round(x);
    const elapsed=t-action.start, motion=timing(action.dir);
    // 延长腾空和贴地的时间，起手和收招仍在判定边界到位。
    const extent=action.dir ? clamp(Math.min(elapsed/motion.first,
      (motion.duration-elapsed)/(motion.duration-motion.last)),0,1) : 0;
    const jump=action.dir===1 ? Math.sin(extent*Math.PI/2) : 0;
    const slide=action.dir===-1 ? extent : 0;
    const level=elapsed>=motion.first && elapsed<=motion.last ? action.dir : 0;
    return {x,lane,lean:move.to-x,jump,slide,level};
  }

  // 用穿线时的身位决定提示。提前起跳但过墙前就会落地时，不能提示保持。
  function cue(s) {
    const row=s.next;
    if (!row || s.phase!=='normal' || s.time<row.cueAt || !row.level) return null;
    const left=row.at-s.time;
    const motion=timing(row.level);
    const buffered=s.buffer===row.level;
    const start=buffered?s.action.end:s.action.start;
    const covered=(buffered || (!s.buffer && s.action.dir===row.level)) &&
      row.at-start>=motion.first && row.at-start<=motion.last;
    const delay=Math.max(0,s.action.end-s.time);
    const now=!covered && delay<=bufferMs && left-delay>=motion.first && left<=motion.last;
    return {covered,now,lead:motion.last};
  }

  function startAction(s,dir) {
    s.action={dir,start:s.time,end:s.time+timing(dir).duration};
    s.buffer=0;
  }
  function control(s,dir) {
    if (dir==='left' || dir==='right') {
      const to=clamp(s.move.to+(dir==='left'?-1:1),-1,1);
      if (to!==s.move.to) s.move={from:poseAt(s).x,to,start:s.time};
    } else {
      const sign=dir==='up'?1:-1;
      if (s.time>=s.action.end) startAction(s,sign);
      else if (s.action.end-s.time<=bufferMs) s.buffer=sign;
    }
  }

  function speed(s) {
    const {at,from,to,ms}=s.ramp;
    return from+(to-from)*smooth(clamp((s.time-at)/ms,0,1));
  }

  // 对 smoothstep 积分，过渡结束后匀速。跑道和光屏按相同的位移前进。
  function distanceAt(s,time) {
    const {at,origin,from,to,ms}=s.ramp;
    const elapsed=time-at, u=clamp(elapsed/ms,0,1);
    const area=ms*(from*u+(to-from)*u*u*u*(1-u/2));
    return origin+(area+to*Math.max(0,elapsed-ms))/1000;
  }

  function retarget(s) {
    if (s.practice) return;
    const to=(1.8+1.55*excitement(s))*(s.phase==='normal'?1:1.35);
    if (to===s.ramp.to) return;
    const ms=s.phase==='warning'?1600:s.phase==='rush'?rushGap:Math.min(1500,s.next.gap);
    s.ramp={at:s.time,origin:s.distance,from:speed(s),to,ms};
  }

  function respond(s,item,reply,trigger) {
    if (item.fragment) return;
    let lines;
    if (item.greeting) {
      lines=[reply];
    } else if (s.tired>=70) {
      lines=(s.hits+s.mistakes)%4===0 ? ['嗯嗯'] : [];
    } else if (!item.good) {
      lines=item.brick?['……']:s.mistakes%2?['嗯嗯']:['哈哈'];
    } else if (trigger) {
      lines=['哈哈哈哈哈哈哈','还有吗？'];
    } else if (s.like<30) {
      lines=[s.hits%2?'哈哈':'嗯嗯'];
    } else if (s.like<60) {
      lines=[reply];
    } else {
      lines=['哈哈哈哈哈哈哈',item.value===12?'这首也好听！':reply];
      if (s.like>=85) lines.push('你中午有空吗？');
    }
    const quick=!s.practice && s.like>=85;
    s.replies=lines.map((text,i)=>({at:s.time+(quick?320+i*250:520+i*370),text,enthusiastic:item.good && s.tired<70}));
  }

  function settle(s) {
    if (s.practice) return;
    if (s.tired>=100) s.outcome='lost';
    else if (s.like>=100) s.outcome='won';
    if (s.outcome) {
      s.next=null;
      s.replies=[];
    }
  }

  function record(s,item,reply,events) {
    if (!item) return;
    if (item.fragment) {
      s.fragments.push(s.time);
      if (s.fragments.length===4) {
        item={name:'板砖消息',brick:true,value:-20,parts:s.fragments};
        s.fragments=[];
        s.bricks++;
      }
    }
    let trigger=false;
    if (item.greeting) {
      resetCold(s);
    } else if (item.good) {
      s.hits++;
      s.like=Math.min(100,s.like+item.value);
      trigger=!s.practice && s.rushStart===null && s.like>=45;
      if (trigger) s.coldAt=Infinity;
      else if (s.phase==='normal') resetCold(s);
    } else if (!item.fragment) {
      s.like=Math.max(0,s.like+item.value);
      s.tired=Math.min(100,s.tired+(item.brick?36:24));
      s.mistakes++;
      s.reason=item.brick?'brick':'topic';
      s.lastTrap=item.name;
    }
    const {lane,level}=poseAt(s);
    s.result={at:s.time,lane,level,...item};
    events.push({type:'sent',item:s.result});
    respond(s,item,reply,trigger);
    if (trigger) {
      s.phase='warning';
      s.rushStart=s.time+1600;
      s.rushRows=rush.map((items,i)=>({items,at:s.rushStart+rushGap*(i+1)}));
      s.next=null;
    }
  }

  function cross(s,events) {
    const {lane,level}=poseAt(s);
    const row=s.next;
    if (s.phase==='rush') {
      // 碎句只要身体碰到就发，奖励必须执行对应动作，红话题封整道。
      const hit=row.items.find(i=>i.lane===lane &&
        (i.fragment ? body[level].includes(i.level) : !i.good || i.level===level));
      record(s,hit,'哈哈，你接着说',events);
      s.next=s.rushRows[++s.rushIndex];
      if (!s.next) normal(s);
    } else {
      if (!row.green.greeting) s.index++;
      record(s,hitFor(row,lane,level),row.reply,events);
      if (s.practice && s.index===course.length) s.next=null;
      else if (s.phase==='normal') normal(s);
    }
    retarget(s);
  }

  // 穿线和冷场同刻时先处理穿线，避免低帧率时重复罚分或跳过一排。
  function advance(s,delta) {
    const until=s.time+delta;
    const events=[];
    while (!s.outcome && s.time<until) {
      const next=Math.min(until,s.next?.at??Infinity,s.replies[0]?.at??Infinity,
        s.phase==='warning'?s.rushStart:Infinity,s.practice?20000:s.coldAt,
        s.buffer?s.action.end:Infinity);
      s.distance=distanceAt(s,next);
      s.time=next;
      if (s.buffer && s.time>=s.action.end) startAction(s,s.buffer);
      s.fragments=s.fragments.filter(t=>s.time-t<=3200);
      if (s.phase==='warning' && s.time>=s.rushStart) {
        s.phase='rush';
        s.rushIndex=0;
        s.next=s.rushRows[0];
      }
      if (s.next && s.time>=s.next.at) cross(s,events);
      if (!s.practice && s.time>=s.coldAt) {
        if (s.tired<100) {
          s.tired=Math.min(100,s.tired+2);
          s.reason='cold';
        }
        s.coldAt+=1000;
      }
      settle(s);
      if (s.practice && s.time>=20000) s.outcome='practice';
      while (s.replies.length && s.time>=s.replies[0].at) {
        const reply=s.replies.shift();
        if (!reply.enthusiastic || s.tired<70) events.push({type:'reply',text:reply.text});
      }
    }
    return events;
  }
  function points(s) {
    return !s.practice && s.outcome==='won' ? 1000+5*(100-s.tired) : 0;
  }
  LSL.runnerLevel={create,advance,poseAt,control,speed,distanceAt,settle,cue,rushGap,points};
})();
