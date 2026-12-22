/* 灵跑 · 第一关和练习共用输入与画面。 */
(function () {
  'use strict';
  const {clamp}=LSL.util;
  const {course}=LSL.runnerWalls;
  const level=LSL.runnerLevel;
  function control(dir) {
    if (state.mode==='run') level.control(state,dir);
  }

  let screen,scene,ui,state,raf,last,gesture;
  let sound=true;
  const keys = {
    ArrowLeft:'left', KeyA:'left', ArrowRight:'right', KeyD:'right',
    ArrowUp:'up', KeyW:'up', Space:'up', ArrowDown:'down', KeyS:'down'
  };
  function keydown(e) {
    if (LSL.version.isBlocked() || e.altKey || e.metaKey || e.ctrlKey) return;
    if (e.code==='Escape' && !e.repeat) {
      if (state.mode==='run') pause();
      else if (state.mode==='paused') resume();
      else back();
    } else if (state.mode==='run' && keys[e.code]) {
      e.preventDefault();
      if (!e.repeat) control(keys[e.code]);
    }
  }

  function mount() {
    screen=document.createElement('section');
    screen.id='screenLingPao';
    screen.className='screen hidden lr';
    screen.innerHTML=`
      <canvas class="lr-wallpaper" aria-hidden="true"></canvas>
      <div class="lr-chat"><div class="lr-log" role="log" aria-label="与兰州姐的聊天记录"></div></div>
      <canvas class="lr-world" aria-label="三道三层光屏，整个身位穿过绿色话题"></canvas>
      <header class="lr-head">
        <button class="lr-back" type="button">‹ <span>大厅</span></button>
        <div class="lr-contact">兰州姐</div>
        <div class="lr-meters">
          <div class="lr-like"><span>♥ 兴趣</span><output>12</output><i><b></b></i></div>
          <div class="lr-tired"><span>✹ 厌烦</span><output>0</output><i><b></b></i></div>
        </div>
        <button class="lr-practice" type="button">20 秒练习</button>
        <time>1.70×</time>
        <button type="button" class="lr-sound" aria-label="音效" aria-pressed="true">
          <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 9h4l5-5v16l-5-5H3z"/><path class="lr-waves" d="M16 8q4 4 0 8M19 5q7 7 0 14"/>
            <path class="lr-mute" d="m16 9 6 6m0-6-6 6"/>
          </svg>
        </button>
        <button class="lr-pause" type="button" aria-label="暂停">Ⅱ</button>
      </header>
      <section class="lr-map" aria-label="灵跑选关">
        <h1>灵跑 <small>选择关卡</small></h1>
        <button type="button" class="lr-chapter">
          <span class="lr-chapter-id">01　第一关 <em hidden>已通关</em></span>
          <strong>中午一起吃吗？</strong>
          <span class="lr-mission">和兰州姐聊到兴趣满格，约她去食堂。</span>
          <span class="lr-enter">进入第一关　▶</span>
        </button>
        <div class="lr-rules">
          <div><strong>通关 1000 分</strong><span>厌烦每少 1 点加 5 分，最高 1500 分</span></div>
          <div><strong>20% 掉落囧哥</strong><span>掉落中水、火、草各 30%，可可 10%</span></div>
        </div>
        <div class="lr-more"><span>02　下一关 · 敬请期待</span><button class="lr-train" type="button">20 秒练习　›</button></div>
      </section>
      <div class="lr-splash">
        <h1>灵跑</h1><strong>第一关 · 中午一起吃吗？</strong>
        <div class="lr-collection" hidden>已发现 · 拼豆</div>
        <div class="lr-legend"><span>穿绿屏</span><span>避红屏</span></div>
      </div>
      <div class="lr-notice"></div>
      <div class="lr-prompt"><span></span><i></i></div>
      <div class="lr-progress"></div>
      <div class="lr-goal"></div>
      <div class="lr-warning">
        <b>流水啦！</b><strong></strong><span>先往右跑 →　3.2 秒撞 4 块白屏就发板砖</span>
      </div>
      <div class="lr-counter">
        <strong>流水啦！</strong><span>碎句</span><i></i><i></i><i></i><i></i><b></b>
      </div>
      <div class="lr-cold"></div>
      <div class="lr-dialog">
        <h2></h2><div class="lr-score"></div><p></p><div class="lr-reason"></div>
      </div>
      <div class="lr-supper">
        <span class="lr-table"><img src="img/chat_runner/canteen.svg" alt="兰州姐坐在食堂靠窗的位置，桌上摆着两份午餐和一个蓝色小狗拼豆挂件"></span>
        <div>
          <small>第一关通过　·　公司食堂二楼</small>
          <h2>给你占了个位。</h2>
          <p>囧哥指了指兰州姐工牌上的蓝色小狗。</p>
          <q>这个哪买的？</q>
          <q>我自己拼的呀。你那个头像，耳朵还挺费豆子的。</q>
          <strong></strong>
        </div>
      </div>
      <div class="lr-payout" role="status"><span></span><button type="button" hidden>重试</button></div>
      <button class="lr-start" type="button">打个招呼</button>
      <footer class="lr-keys">
        <span class="lr-pc"><kbd>A</kbd><kbd>D</kbd> 换道　<kbd>W</kbd> 跳跃　<kbd>S</kbd> 滑铲　·　方向键同样可用</span>
        <span class="lr-phone">← → 左右滑换道　 ↑ 上滑跳跃　 ↓ 下滑滑铲</span>
      </footer>`;
    document.getElementById('stage').appendChild(screen);
    const $ = s=>screen.querySelector(s);
    ui={start:$('.lr-start'), sound:$('.lr-sound'), time:$('time'), log:$('.lr-log'),
      back:$('.lr-back span'),cleared:$('.lr-chapter em'),payout:$('.lr-payout span'),retry:$('.lr-payout button'),
      notice:$('.lr-notice'), progress:$('.lr-progress'), prompt:$('.lr-prompt'),
      title:$('h2'), score:$('.lr-score'), detail:$('.lr-dialog p'),
      goal:$('.lr-goal'),warning:$('.lr-warning strong'),cold:$('.lr-cold'),
      count:$('.lr-counter b'),boxes:screen.querySelectorAll('.lr-counter i'),
      reason:$('.lr-reason'),collection:$('.lr-collection'),reward:$('.lr-supper strong'),
      bars:screen.querySelectorAll('.lr-meters b'), values:screen.querySelectorAll('output')};
    scene=LSL.createRunnerScene($('.lr-world'),$('.lr-wallpaper'));
    $('.lr-back').onclick=back;
    $('.lr-chapter').onclick=()=>reset('ready');
    $('.lr-train').onclick=()=>reset('run',true);
    ui.retry.onclick=()=>submitWin(state);
    $('.lr-pause').onclick=pause;
    $('.lr-practice').onclick=()=>{
      if (sound) LSL.sfx.click();
      reset('run',state.mode==='ready');
    };
    ui.sound.onclick=()=>{
      sound=!sound;
      ui.sound.setAttribute('aria-pressed',String(sound));
      if(sound) LSL.sfx.click();
    };
    ui.start.onclick=()=>{
      ui.start.blur();
      if(sound) LSL.sfx.click();
      if (state.mode==='paused') resume();
      else if (state.mode==='invite') {
        screen.dataset.mode=state.mode='won';
        ui.start.textContent='再聊一次';
      } else reset('run',state.practice);
    };
    screen.addEventListener('pointerdown',e=>{
      if (state.mode!=='run' || !e.isPrimary || e.target.closest('button')) return;
      gesture={id:e.pointerId,x:e.clientX,y:e.clientY};
      screen.setPointerCapture(e.pointerId);
    });
    function swipe(e) {
      if (!gesture || e.pointerId!==gesture.id) return;
      const dx=e.clientX-gesture.x, dy=e.clientY-gesture.y;
      const threshold=clamp(Math.min(innerWidth,innerHeight)*.055,16,38);
      if (Math.max(Math.abs(dx),Math.abs(dy))<threshold) return;
      gesture=null;
      control(Math.abs(dx)>Math.abs(dy) ? (dx>0?'right':'left') : (dy>0?'down':'up'));
    }
    screen.addEventListener('pointermove',swipe);
    screen.addEventListener('pointerup',swipe);
    screen.addEventListener('lostpointercapture',e=>{
      if (gesture && gesture.id===e.pointerId) gesture=null;
    });

    LSL.router.register('chat-runner',screen,{
      onShow() {
        LSL.presence.setGame('chat_runner');
        reset('select');
        resize();
        window.addEventListener('resize',resize);
        window.addEventListener('keydown',keydown);
        window.addEventListener('blur',pause);
        document.addEventListener('visibilitychange',visibility);
        document.addEventListener('lsl:version-blocked',pause);
      },
      onHide() {
        cancelAnimationFrame(raf);
        gesture=null;
        window.removeEventListener('resize',resize);
        window.removeEventListener('keydown',keydown);
        window.removeEventListener('blur',pause);
        document.removeEventListener('visibilitychange',visibility);
        document.removeEventListener('lsl:version-blocked',pause);
        LSL.presence.setGame('');
      }
    });
  }

  function resize() {
    const vertical=innerHeight>innerWidth;
    const stage=screen.parentElement;
    stage.style.setProperty('--lr-scale',Math.min(innerWidth/720,innerHeight/1200));
    scene.resize(vertical);
    render();
  }
  function back() {
    if (state.mode==='select') LSL.router.go('lobby');
    else reset('select');
  }
  function visibility() { if (document.hidden) pause(); }
  function pause() {
    if (state.mode!=='run') return;
    gesture=null;
    cancelAnimationFrame(raf);
    screen.dataset.mode=state.mode='paused';
    render();
    ui.title.textContent='暂停中';
    ui.detail.textContent=state.phase==='normal'?'平跑占中下，跳跃占上中。绿屏贴地只有一层时，滑铲钻过去。':'留意白色碎句。3.2 秒内发满 4 句，拼成一大块板砖。';
    ui.reason.textContent='';
    ui.start.textContent='继续跑';
  }
  function resume() {
    screen.dataset.mode=state.mode='run';
    last=performance.now();
    raf=requestAnimationFrame(frame);
  }
  function reset(mode,practice=false) {
    cancelAnimationFrame(raf);
    gesture=null;
    state=level.create(practice,Math.random()<.5?'诶对了':'hello');
    screen.querySelector('.lr-practice').textContent=practice?'第一关':'20 秒练习';
    state.mode=mode;
    ui.back.textContent=mode==='select'?'大厅':'选关';
    ui.payout.textContent='';
    ui.retry.hidden=true;
    state.saveKey='lsl_lingpao_1_'+LSL.auth.getUser().username;
    try { state.known=localStorage.getItem(state.saveKey)==='pindou'; }
    catch { state.known=false; }
    ui.collection.hidden=!state.known;
    ui.cleared.hidden=!state.known;
    screen.dataset.practice=String(practice);
    screen.dataset.phase='normal';
    ui.reason.textContent=ui.goal.textContent=ui.cold.textContent='';
    screen.dataset.mode=mode;
    ui.notice.textContent=ui.score.textContent=ui.log.textContent='';
    ui.start.textContent='打个招呼';
    ui.log.getAnimations().forEach(a=>a.cancel());
    if (practice) message('听说你还会弹吉他？');
    meters();
    last=performance.now();
    raf=requestAnimationFrame(frame);
  }

  function message(text,item) {
    const bubble=document.createElement('div');
    bubble.className=item?'lr-sent':'lr-reply';
    if (item) {
      bubble.setAttribute('aria-label','已发送'+item.name);
      if (item.greeting) bubble.textContent=item.name;
      else if (item.brick) {
        for (const el of ui.log.querySelectorAll('[data-fragment]')) {
          if (item.parts.includes(Number(el.dataset.fragment))) el.remove();
        }
        bubble.classList.add('lr-brick');
        bubble.innerHTML='<i></i>'.repeat(10);
      }
      else if (item.fragment) {
        bubble.dataset.fragment=item.at;
        bubble.innerHTML='<i></i>';
      }
      else if (item.cow) bubble.appendChild(scene.cowSticker());
      else if (item.value===12) bubble.textContent='▶  0:15';
      else bubble.innerHTML='<i></i><i></i>';
    } else bubble.textContent=text;
    // 整条会话固定在底部。插入后从上一帧的位置移到新位置，顶部由聊天视口裁切。
    const before=ui.log.offsetHeight;
    ui.log.appendChild(bubble);
    if (state.time>0) {
      const shift=ui.log.offsetHeight-before;
      ui.log.animate([{transform:'translateY('+shift+'px)'},{transform:'translateY(0)'}],
        {duration:320,easing:'cubic-bezier(.2,.7,.25,1)'});
    }
  }
  function meters() {
    [state.like,state.tired].forEach((v,i)=>{
      if (ui.values[i].textContent===String(v) && ui.bars[i].style.width) return;
      ui.values[i].textContent=v;
      ui.bars[i].style.width=v+'%';
    });
  }
  function sent(item) {
    message('',item);
    ui.notice.className='lr-notice';
    if (item.greeting) {
      ui.notice.textContent='已发送「'+item.name+'」';
      if (sound) LSL.sfx.tone(480,720,.12,.07);
      return;
    }
    if (item.fragment) {
      ui.notice.textContent='';
      if (sound) LSL.sfx.tone(360,540,.08,.05);
      return;
    }
    ui.notice.classList.add(item.good?'lr-plus':'lr-minus');
    const delta=item.good?'兴趣 +'+item.value:item.brick?'兴趣 −20　厌烦 +36':'兴趣 −12　厌烦 +24';
    ui.notice.textContent=item.name+'　'+delta;
    if (sound) LSL.sfx.tone(item.good?510:230,item.good?890:85,item.brick ? .46 : .18,.09);
  }

  async function submitWin(round) {
    const token=LSL.auth.getToken();
    const points=level.points(round);
    ui.retry.hidden=true;
    ui.payout.textContent='本局 '+points+' 分 · 同步中…';
    try {
      const data=await LSL.api.post('/api/score',{
        gameId:'chat_runner',roundId:round.roundId,success:true,points
      },{token});
      if (token!==LSL.auth.getToken()) return;
      LSL.auth.updateUser(data.user);
      if (round!==state) return;
      const gift=data.droppedPet;
      const result=data.duplicate?'已结算':gift?gift.fullName+' 已入隆昌厂房':'本次未获得囧哥';
      ui.payout.textContent='本局 +'+points+' 分 · '+result;
    } catch (error) {
      if (round!==state) return;
      ui.payout.textContent=points+' 分待同步 · '+error.message;
      ui.retry.hidden=false;
    }
  }

  function finish() {
    gesture=null;
    screen.dataset.mode=state.mode=state.outcome==='won'?'invite':state.outcome;
    ui.start.textContent='再聊一次';
    if (state.outcome==='practice') {
      ui.title.textContent=state.hits===course.length?'全接住了！':'练习结束';
      ui.score.textContent='穿过绿屏 '+state.hits+' / '+course.length+'　　误发 '+state.mistakes;
      ui.detail.textContent='点右上角的「第一关」和兰州姐约饭。';
      ui.start.textContent='再练一次';
      return;
    }
    if (state.outcome==='won') {
      state.roundId='lr-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,10);
      submitWin(state);
      const invitation='食堂二楼，靠窗。我给你占了个位。';
      message(invitation);
      ui.title.textContent='兰州姐';
      ui.score.textContent=invitation;
      ui.detail.textContent='中午 11:58　·　消息刚刚送达';
      ui.start.textContent='去食堂';
      ui.reward.textContent=state.known?'已发现话题 · 拼豆':'发现新话题 · 拼豆';
      try { localStorage.setItem(state.saveKey,'pindou'); }
      catch { ui.reward.textContent='发现拼豆 · 浏览器未能保存'; }
      if(sound) LSL.sfx.tone(660,1320,.55,.1);
      return;
    }
    const cold=state.reason==='cold', brick=state.reason==='brick';
    ui.title.textContent=cold?'聊天冷场了':brick?'好大一块板砖！':'这话没接住…';
    ui.score.textContent=cold?'消息停在了刚才。':brick?'兰州姐　“我去洗澡了”':'误发了「'+state.lastTrap+'」';
    ui.detail.textContent=cold?'太久没聊到她感兴趣的话题了。接住绿屏可以打破冷场。':
      brick?'3.2 秒连发了 4 句。亮到第三格时，先躲开白色碎句。':
      '身位只要碰到一格红屏就会误发。记得看囧哥两边的括号。';
    ui.reason.textContent='聊对 '+state.hits+' 次　·　误发 '+state.mistakes+' 次　·　板砖 '+state.bricks+' 块';
    if (brick) message('我去洗澡了');
    if (sound) LSL.sfx.tone(320,85,.55,.09);
  }

  function render() {
    const daydream=state.mode==='run' && !state.practice && state.like>=68;
    screen.toggleAttribute('data-daydream',daydream);
    const pose=level.poseAt(state);
    const cue=level.cue(state);
    scene.draw(state,pose,state.mode==='ready'?performance.now()/1000:state.distance,cue,daydream);
    ui.time.textContent=state.practice?Math.ceil((20000-state.time)/1000)+' s':level.speed(state).toFixed(2)+'×';
    ui.progress.style.width=(state.practice?state.time/200:state.like)+'%';
    const row=state.next;
    const special=state.phase!=='normal';
    const silent=state.time-state.coldSince;
    ui.cold.textContent=state.practice||special||silent<8000?'':silent<10000?'要冷场了…':'冷场中 · 厌烦每秒 +2';
    const greeting=row?.green?.greeting;
    ui.prompt.hidden=!row || special || greeting || state.time<row.cueAt;
    const feedback=state.result && state.time-state.result.at<620 && state.phase!=='warning';
    // 快速连续过墙时，上一条得分放在底部，给下一次动作提示让位。
    ui.notice.hidden=!feedback || !ui.prompt.hidden;
    const goal=feedback && !ui.prompt.hidden?ui.notice.textContent:
      state.practice?'':greeting?'穿过光屏，和兰州姐打个招呼':
      state.rushStart===null?'让她有兴趣听下去　♥ '+state.like+' / 45':
      state.time<state.rushRows.at(-1).at+2000?'缓口气，接着聊':'约她去食堂　♥ '+state.like+' / 100';
    if (goal!==ui.goal.textContent) ui.goal.textContent=goal;
    if (special) {
      ui.warning.textContent=state.tired>=70?'我好像找到话题了！':'那可太有了！';
      const count=state.fragments.length;
      ui.boxes.forEach((box,i)=>box.classList.toggle('on',i<count));
      ui.count.textContent=count===3?'再发就变板砖！':'躲开白色光屏';
      ui.count.classList.toggle('hot',count===3);
    }
    if (!ui.prompt.hidden) {
      const left=row.at-state.time;
      const lanes=row.green.lanes;
      const dist=lanes.includes(pose.lane) ? 0 : lanes[0]-pose.lane;
      const move=dist<0?'← 向左换道':'向右换道 →';
      const verb=row.level===1?'↑ 跳跃':'↓ 滑铲';
      const now=!dist && cue?.now;
      let text='保持直跑';
      if (dist) text=move;
      else if (row.level) text=cue.covered?'保持住':(now?'现在 ':'准备 ')+verb;
      const label=ui.prompt.firstChild;
      if(label.textContent!==text) label.textContent=text;
      ui.prompt.classList.toggle('lr-now',!!now);
      ui.prompt.lastChild.style.width=(100*clamp(left/(row.at-row.cueAt),0,1))+'%';
    }
  }

  function frame(ts) {
    if (state.mode==='run') {
      const phase=state.phase, oldCount=state.fragments.length;
      const events=level.advance(state,Math.max(0,ts-last));
      for (const e of events) {
        if (e.type==='sent') sent(e.item);
        else {
          message(e.text);
          if (sound) LSL.sfx.tone(1080,1520,.13,.055,'sine');
        }
      }
      if (phase!==state.phase) {
        screen.dataset.phase=state.phase;
        if (sound) LSL.sfx.tone(260,state.phase==='normal'?145:1020,.44,.1);
      }
      if (sound && state.phase==='rush') {
        const beat=Math.floor((state.time-state.rushStart)/(level.rushGap/2));
        if (beat!==state.beat) {
          state.beat=beat;
          LSL.sfx.tone([196,294,392,330,220,330,440,392][beat%8],0,.13,.04);
        }
        if (state.fragments.length===3 && oldCount!==3) LSL.sfx.tone(850,1300,.16,.11);
      }
      meters();
      if (state.outcome) {
        finish();
        render();
        return;
      }
    }
    last=ts;
    render();
    if (state.mode!=='select') raf=requestAnimationFrame(frame);
  }

  LSL.games.register({id:'chat_runner',screen:'chat-runner',enter(){
    if (!screen) mount();
    return LSL.router.go('chat-runner');
  }});
})();
