/* 第三关。工资、技能和抽牌只存在于这一局，全部计时使用跑道的游戏时间。 */
(function () {
  'use strict';
  const maxRank=5;
  const gates=[75,150,225];
  const names=['日常趣事','拼豆','吉他弹唱','星露谷'];
  const replies=[
    ['昨晚说好只玩一天的！','咱俩怎么又聊到这个点了','我在等末班车呢','你还没睡呀？'],
    ['拼豆农场得有个招牌','蓝色小狗的耳朵又掉了','下次给你拼个书签','我还拼了个小耳机'],
    ['这首我单曲循环过！','前奏一响就认出来了','你也听摇滚吗？','正好配我手里这本书'],
    ['我们的草莓熟啦','今天我帮你浇过水了','农场里又多了一只鸡','今天早点下线吧']
  ];
  const bookTalk=['等我看完这一页！','最近在追一部漫画','跟音乐有点关系','画面里有好多绿色','你想看吗？','我把名字发你吧'];
  function start(seed) {
    return {seed:seed>>>0,coins:0,need:10,level:0,bonus:0,owned:{},gate:0,shieldAt:0};
  }
  function roll(b) {
    b.seed=(Math.imul(1664525,b.seed)+1013904223)>>>0;
    return b.seed/4294967296;
  }
  function wall(s) {
    const b=s.build;
    const topic=Math.floor(roll(b)*names.length);
    const lane=Math.floor(roll(b)*3)-1;
    const r=roll(b),level=r<.3?-1:r<.65?1:0;
    const wide=(level===-1 && r>=.1) || roll(b)<.2*(b.owned.green||0);
    const reply=s.like>=s.goal-45
      ? bookTalk[Math.min(5,Math.floor((s.like-s.goal+45)/8))]
      : replies[topic][Math.floor(roll(b)*4)];
    return {lane,level,wide,reply,name:names[topic],value:[4,5,6,5][topic],
      taboo:s.index>=3 && roll(b)<(s.fullSpeed ? .45 : .25)};
  }

  const cards={
    calm:['贤者时间','静',n=>'每次「流水啦！」有 '+20*n+'% 概率跳过'],
    green:['通人性','绿',n=>'窄绿屏有 '+20*n+'% 概率拓宽到相邻道'],
    shield:['好印象','盾',n=>'每 '+(23-3*n)+' 秒免疫一次厌烦增加'],
    vip:['VIP协助','减',n=>'厌烦增幅降低 '+10*n+'%'],
    read:['阅读txt','阅',n=>'每次发出兴趣话题额外加 '+n+' 点兴趣'],
    duo:['跟你玩','双',n=>'兴趣话题额外 +'+n+'，厌烦增幅降低 '+8*n+'%'],
    spark:['灵光一闪','心',n=>'立即增加 '+(15+5*n)+' 点兴趣'],
    cool:['撤回消息','撤',n=>'立即降低 '+(20+6*n)+' 点厌烦'],
    raise:['涨薪','薪',n=>'工资收入增加 '+25*n+'%，零头自动累计'],
    save:['破解','留',n=>'升级花费的金币返还 '+10*n+'%，本次生效'],
    limit:['跟你没玩','耐',n=>'本局厌烦上限提高到 '+(100+20*n)]
  };
  function describe(b,id) {
    const [name,icon,detail]=cards[id];
    const rank=(b.owned[id]||0)+1;
    return {id,name,rank,icon,detail:detail(rank)};
  }
  function draft(s) {
    const b=s.build;
    const pool=Object.keys(cards).filter(id=> (b.owned[id]||0)<maxRank &&
      (id!=='cool'||s.tired>0) && (id!=='calm'||b.gate<gates.length) &&
      (id!=='duo'||roll(b)<.16));
    const picks=[];
    while (pool.length && picks.length<3) {
      // 已拥有的普通技能更容易再次出现。稀有牌仍须先通过入池抽签。
      const bag=pool.concat(pool.filter(id=>b.owned[id]));
      const id=bag[Math.floor(roll(b)*bag.length)];
      pool.splice(pool.indexOf(id),1);
      picks.push(describe(b,id));
    }
    if (picks.length) s.choices=picks;
  }
  function choose(s,id) {
    const card=s.choices?.find(c=>c.id===id);
    if (!card) return false;
    const b=s.build,n=card.rank;
    b.owned[id]=n;
    b.coins-=b.need-Math.floor(b.need*(b.owned.save||0)/10);
    b.need+=2;
    b.level++;
    if (id==='limit') s.tiredMax+=20;
    if (id==='spark') s.like=Math.min(s.goal,s.like+15+5*n);
    if (id==='cool') s.tired=Math.max(0,s.tired-20-6*n);
    if (id==='shield' && n>1) b.shieldAt=Math.max(s.time,b.shieldAt-3000);
    s.choices=null;
    return true;
  }
  function collect(b) {
    b.bonus+=b.owned.raise||0;
    const amount=1+Math.floor(b.bonus/4);
    b.bonus%=4;
    b.coins+=amount;
    return amount;
  }
  function penalty(s,base) {
    const b=s.build;
    if (!b) return base;
    const {shield,vip=0,duo=0}=b.owned;
    if (shield && s.time>=b.shieldAt) {
      b.shieldAt=s.time+(23-shield*3)*1000;
      return 0;
    }
    return Math.max(1,Math.round(base*(100-10*vip-8*duo)/100));
  }
  function challenge(s) {
    const b=s.build;
    if (b.gate>=gates.length || s.like<gates[b.gate]) return false;
    b.gate++;
    if (roll(b)<(b.owned.calm||0)/5) {
      b.skippedAt=s.time;
      return false;
    }
    return true;
  }
  LSL.runnerSkills={start,wall,draft,choose,collect,penalty,challenge,cards};
})();
