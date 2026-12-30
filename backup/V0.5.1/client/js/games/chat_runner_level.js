/* 灵跑。碰撞、冷场、回话和动作都使用同一个可暂停的毫秒时钟。 */
(function () {
  'use strict';
  const {course,makeWall,hitFor,moveMs,timing,body}=LSL.runnerWalls;
  const skills=LSL.runnerSkills;
  const boss=LSL.runnerBoss;
  const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
  const bufferMs=120;
  const rushGap=400;
  const smooth=u=>u*u*(3-2*u);
  const excitement=s=>s.fullSpeed?1:smooth(clamp((s.like-12)/(s.stage>=2?88:76),0,1));

  // 按墙的通过顺序循环。中间的碎句段不占普通墙的序号。
  const route=[0,1,2,3,4,7,6,2,5,8];
  // 第二关先铺垫 10 面，再循环 20 面。拼豆从食堂聊起，后半段用更多短句把约联机的时间敲定。
  const beads={name:'拼豆',value:7,fast:5}, farm={name:'星露谷',value:7,fast:5};
  const fun={name:'日常趣事',value:5,fast:4}, guitar={name:'吉他弹唱',value:8,fast:6};
  const afterWork=[
    [0,0,beads,'小狗挂上了吗？'], [1,1,farm,'你也玩星露谷？！'],
    [0,-1,fun,'你们组也这样啊',true], [0,0,guitar,'这是你弹的？'],
    [-1,1,beads,'那我下次拼个小鸡！'], [0,0,farm,'我的鸡全用同事的名字命名了'],
    [1,-1,beads,'黄色的豆子刚好够用'], [1,1,guitar,'这首好耳熟！'],
    [0,-1,farm,'你喜欢钓鱼还是下矿？',true], [-1,0,fun,'你们下午也开会啊？'],
    [0,1,farm,'我一般负责种地'], [1,0,beads,'我还拼过一颗草莓'],
    [1,-1,fun,'今天准点下班！',true], [0,1,guitar,'晚上还弹吗？'],
    [-1,0,farm,'我正好缺个人浇水'], [-1,-1,beads,'给你留了个小喷壶'],
    [0,1,fun,'我已经在收包了'], [1,0,farm,'你养猫还是养狗？'],
    [1,-1,beads,'要不拼只你家的狗？',true], [0,1,farm,'我上次把鱼竿卖了……'],
    [0,0,beads,'再给小狗拼个鱼竿'], [1,1,guitar,'这段好适合下班路上听'],
    [0,-1,farm,'你今天晚上有空吗？',true], [0,0,fun,'那你先回家吃饭！'],
    [-1,1,farm,'咱俩可以开个新档呀'], [0,0,beads,'小狗挂件就当入场券了'],
    [1,-1,guitar,'下次教我弹这首！'], [1,1,farm,'我把联机码发你'],
    [0,-1,beads,'记得带上我的小喷壶',true], [-1,0,farm,'你几点能上线？']
  ];
  function secondWall(s) {
    const i=s.index<10?s.index:10+(s.index-10)%(afterWork.length-10);
    const [lane,level,topic,reply,wide]=afterWork[i];
    return {lane,level,name:topic.name,reply,wide,value:s.fullSpeed?topic.fast:topic.value,
      taboo:s.index===2 || (s.index>2 && s.index%(s.fullSpeed?2:4)===0)};
  }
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

  function create(practice=false,greeting='诶对了',stage=1,seed=Math.random()*4294967296) {
    const s={practice,stage,goal:practice?100:[0,100,200,420,560,320][stage],tiredMax:100,fullSpeed:false,time:0,distance:0,index:0,like:12,tired:0,hits:0,mistakes:0,
      ramp:{at:0,origin:0,from:practice?1.45:1.7,to:practice?1.45:1.8,ms:5200},
      move:{from:0,to:0,start:0},action:{dir:0,start:0,end:0},buffer:0,
      phase:'normal',rushStart:null,rushRows:[],fragments:[],bricks:0,
      coldAt:10000,coldSince:0,replies:[],outcome:null};
    if (stage>=3 && !practice) s.build=skills.start(seed);
    if (stage===5 && !practice) s.boss=boss.create();
    if (stage>=4 && !practice) {
      s.gear={shield:false,magnetUntil:0};
      s.ramp.from=2.08;
      s.ramp.to=2.15;
    }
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
    if (s.phase==='rush') {
      resetCold(s);
      if (s.gear && s.gear.frozen>0) {
        s.gear.magnetUntil=s.time+s.gear.frozen;
        s.gear.frozen=0;
      }
    }
    const template=s.practice?course[s.index]:s.build?skills.wall(s):s.stage===2?secondWall(s):course[route[s.index%route.length]];
    // 一面墙生成后锁定穿线时间，分数只改变下一面。间隔以 10 ms 为单位。
    const gap=s.boss?boss.change(s):s.gear?1850-10*Math.round(101*excitement(s)):s.build?2200-10*Math.round(124*excitement(s)):
      Math.max(s.stage===2 && !s.fullSpeed?1010:1000,3200-10*Math.round(220*excitement(s)));
    const at=s.practice?template.at:s.time+gap;
    s.next=makeWall({...template,at},s.index,s);
    if (s.build) {
      // 金币在话题前抵达。宽绿屏的两条道都能领到同一份工资。
      const row=s.next;
      if (s.boss) boss.hazards(s,row);
      row.coins=s.gear?[row.at-210,row.at-70]:[row.at-340,row.at-130];
      // 第 3 面前给磁铁，接着每八面轮换。已有护盾时改给磁铁。
      if (s.gear && s.index%8===2) {
        const kind=s.index%16===10 && !s.gear.shield?'shield':'magnet';
        row.pickup={kind,at:row.at-330};
      }
    }
    s.phase='normal';
  }

  function poseAt(s,t=s.time) {
    const {move,action}=s;
    const p=clamp((t-move.start)/moveMs,0,1);
    const x=move.from+(move.to-move.from)*p*p*(3-2*p);
    const lane=Math.abs(x)===.5 ? move.to : Math.round(x);
    const elapsed=t-action.start, motion=timing(action.dir,s);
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
    const motion=timing(row.level,s);
    const buffered=s.buffer===row.level;
    const start=buffered?s.action.end:s.action.start;
    const covered=(buffered || (!s.buffer && s.action.dir===row.level)) &&
      row.at-start>=motion.first && row.at-start<=motion.last;
    const delay=Math.max(0,s.action.end-s.time);
    const now=!covered && delay<=bufferMs && left-delay>=motion.first && left<=motion.last;
    return {covered,now,lead:motion.last};
  }

  function startAction(s,dir) {
    s.action={dir,start:s.time,end:s.time+timing(dir,s).duration};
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
    const to=s.boss?(s.boss.form.gap===1000?4.4:2.8):(s.gear?2.15+1.85*excitement(s):1.8+(s.build?1.7:1.55)*excitement(s))*(s.phase==='normal'?1:1.35);
    if (to===s.ramp.to) return;
    const ms=s.boss?320:s.phase==='warning'?1600:s.phase==='rush'?rushGap:Math.min(1500,s.next.gap);
    s.ramp={at:s.time,origin:s.distance,from:speed(s),to,ms};
  }

  function respond(s,item,reply,trigger) {
    if (item.fragment) return;
    let lines;
    if (item.greeting) {
      lines=[reply];
    } else if (s.tired>=s.tiredMax*.7) {
      lines=(s.hits+s.mistakes)%4===0 ? ['嗯嗯'] : [];
    } else if (!item.good) {
      lines=item.brick?['……']:s.mistakes%2?['嗯嗯']:['哈哈'];
    } else if (trigger) {
      lines=['哈哈哈哈哈哈哈','还有吗？'];
    } else if (s.stage>=2 && !s.practice) {
      lines=s.like>=60 && s.hits%3===0 ? ['哈哈哈哈哈',reply] : [reply];
    } else if (s.like<30) {
      lines=[s.hits%2?'哈哈':'嗯嗯'];
    } else if (s.like<60) {
      lines=[reply];
    } else {
      lines=['哈哈哈哈哈哈哈',item.name==='吉他弹唱'?'这首也好听！':reply];
      if (s.like>=85) lines.push('你中午有空吗？');
    }
    const quick=!s.practice && s.like>=85;
    s.replies=lines.map((text,i)=>({at:s.time+(quick?320+i*250:520+i*370),text,enthusiastic:item.good && s.tired<s.tiredMax*.7}));
  }

  function settle(s) {
    if (s.practice) return;
    if (s.reason==='taboo' || s.tired>=s.tiredMax) s.outcome='lost';
    else if (s.boss) {
      if (s.boss.hp===0) s.outcome='won';
      else if (s.like>=s.goal && !s.boss.power) {
        s.boss.power=s.time+20000;
        s.boss.lock=0;
        s.boss.nextShot=Math.max(s.time,s.boss.nextShot);
      }
    } else if (s.like>=s.goal) s.outcome='won';
    if (s.outcome) {
      s.next=null;
      s.choices=null;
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
      }
    }
    // 护盾拦下整条误发，黑墙、普通碎句和冷场不消耗护盾。
    if (s.boss && boss.immune(s) && !item.good) {
      s.result={at:s.time,...poseAt(s),blocked:true,name:item.name};
      events.push({type:'blocked',immune:true,item:s.result});
      return;
    }
    if (s.gear?.shield && !item.good && !item.taboo && !item.fragment) {
      s.gear.shield=false;
      s.result={at:s.time,...poseAt(s),blocked:true,name:item.name};
      events.push({type:'blocked',item:s.result});
      return;
    }
    let trigger=false;
    if (item.greeting) {
      resetCold(s);
    } else if (item.good) {
      s.hits++;
      if (s.build) {
        const {read=0,duo=0}=s.build.owned;
        item={...item,value:item.value+read+duo};
      }
      s.like=Math.min(s.goal,s.like+item.value);
      if (s.stage>=2 && !s.practice && s.like>=100) s.fullSpeed=true;
      trigger=!s.practice && s.phase==='normal' && (s.build?skills.challenge(s):s.rushStart===null && s.like>=45);
      if (trigger) s.coldAt=Infinity;
      else if (s.phase==='normal') resetCold(s);
    } else if (item.taboo) {
      s.reason='taboo';
      s.lastTrap=item.name;
      s.mistakes++;
    } else if (!item.fragment) {
      s.like=Math.max(0,s.like+item.value);
      if (item.brick) s.bricks++;
      const penalty=skills.penalty(s,item.brick?36:24);
      item={...item,penalty};
      s.tired=Math.min(s.tiredMax,s.tired+penalty);
      s.mistakes++;
      s.reason=item.brick?'brick':'topic';
      s.lastTrap=item.name;
    }
    const {lane,level}=poseAt(s);
    s.result={at:s.time,lane,level,...item};
    events.push({type:'sent',item:s.result});
    if (!item.taboo) respond(s,item,reply,trigger);
    if (trigger) {
      s.phase='warning';
      s.rushStart=s.time+1600;
      if (s.gear) s.gear.frozen=Math.max(0,s.gear.magnetUntil-s.time);
      s.mirror=s.build?.gate%2===0;
      s.rushRows=rush.map((items,i)=>({
        items:s.mirror?items.map(it=>({...it,lane:-it.lane})):items,
        at:s.rushStart+rushGap*(i+1)
      }));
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
      if (s.reason==='taboo') return;
      if (s.build && s.build.coins>=s.build.need) {
        skills.draft(s);
        if (s.choices) {
          s.next=null;
          return;
        }
      }
      if (s.practice && s.index===course.length) s.next=null;
      else if (s.phase==='normal') normal(s);
    }
    retarget(s);
  }

  function choose(s,id) {
    if (!skills.choose(s,id)) return false;
    if (s.like>=100) s.fullSpeed=true;
    settle(s);
    if (!s.outcome) {
      if (s.phase==='normal') normal(s);
      retarget(s);
    }
    return true;
  }

  // 穿线和冷场同刻时先处理穿线，避免低帧率时重复罚分或跳过一排。
  function advance(s,delta) {
    const until=s.time+delta;
    const events=[];
    while (!s.outcome && !s.choices && s.time<until) {
      const shot=s.boss?boss.shotAt(s.boss):Infinity;
      const next=Math.min(until,shot,s.next?.wave?.at??Infinity,s.next?.pickup?.at??Infinity,s.next?.coins?.[0]??Infinity,s.next?.at??Infinity,s.replies[0]?.at??Infinity,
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
      if (s.next?.wave?.at===s.time) boss.impact(s,poseAt(s));
      if (s.next?.pickup?.at===s.time) {
        const {kind}=s.next.pickup;
        s.next.pickup=null;
        if (s.next.green.lanes.includes(poseAt(s).lane)) {
          if (kind==='shield') s.gear.shield=true;
          else s.gear.magnetUntil=s.time+6000;
          events.push({type:'pickup',kind});
        }
      }
      if (s.next?.coins?.[0]===s.time) {
        s.next.coins.shift();
        const magnet=s.gear?.magnetUntil>s.time;
        if (magnet || s.next.green.lanes.includes(poseAt(s).lane)) {
          // 磁铁每面墙再吸一枚路肩金币。两枚都享受涨薪，普通宽屏仍只发一份。
          const amount=skills.collect(s.build)+(magnet && !s.next.coins.length?skills.collect(s.build):0);
          events.push({type:'coin',amount});
        }
      }
      if (s.next && s.time>=s.next.at) cross(s,events);
      if (!s.practice && s.reason!=='taboo' && s.time>=s.coldAt) {
        if (s.tired<s.tiredMax && !(s.boss && boss.immune(s))) {
          const penalty=skills.penalty(s,2);
          s.tired=Math.min(s.tiredMax,s.tired+penalty);
          if (penalty) s.reason='cold';
          s.coldPenalty=penalty;
        }
        s.coldAt+=1000;
      }
      if (shot===s.time && s.boss.lock<=s.time) boss.shoot(s);
      settle(s);
      if (s.practice && s.time>=20000) s.outcome='practice';
      while (s.replies.length && s.time>=s.replies[0].at) {
        const reply=s.replies.shift();
        if (!reply.enthusiastic || s.tired<s.tiredMax*.7) events.push({type:'reply',text:reply.text});
      }
    }
    return events;
  }
  function points(s) {
    if (s.practice || s.outcome!=='won') return 0;
    const base=s.stage*5000;
    const remaining=Math.floor(100*(s.tiredMax-s.tired)/s.tiredMax);
    return base+remaining*(base/100);
  }
  LSL.runnerLevel={create,choose,advance,poseAt,control,speed,distanceAt,settle,cue,rushGap,points};
})();
