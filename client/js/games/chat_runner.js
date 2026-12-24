/* 灵跑 · 五关和练习共用输入与画面。 */
(function () {
  'use strict';
  const {clamp}=LSL.util;
  const {course}=LSL.runnerWalls;
  const level=LSL.runnerLevel;
  const chapters=[null,
    {label:'第一关',title:'中午一起吃吗？',save:'pindou',art:'canteen',alt:'食堂的午餐和拼豆挂件',goal:'约她去食堂',
      invitation:'食堂二楼，靠窗。我给你占了个位。',time:'中午 11:58',enter:'去食堂'},
    {label:'第二关',title:'下班一起联机吗？',save:'farm',art:'farm',alt:'月光下的拼豆农场',goal:'约她联机',
      invitation:'晚上八点，星露谷见！',time:'下午 17:58',enter:'加入农场'},
    {label:'第三关',title:'这么晚还在看什么？',save:'manga',art:'manga',alt:'耳机和摊开的漫画，书页上夹着一枚拼豆书签',goal:'问问她在看什么',
      invitation:'等一下，我把书名发给你。',time:'晚上 23:46',enter:'查看推书'},
    {label:'第四关',title:'刚刚那句是谁发的？',save:'shadow',art:'shadow',alt:'囧哥的影子从聊天窗口后面睁开了眼睛',goal:'把话说完',
      invitation:'我明明只收到一条语音，怎么有两个声音？',time:'凌晨 00:17',enter:'查看消息'},
    {label:'第五关',title:'性压抑心魔',save:'chapter1',art:'dawn',alt:'天亮了，黎明的光从城市上空洒下',goal:'击败心魔',
      invitation:'这次听清啦。是你自己的声音。',time:'第一大关 · 完成',enter:'查看结局'}
  ];
  function control(dir) {
    if (state.mode==='run') level.control(state,dir);
  }

  let screen,scene,ui,state,raf,last,gesture;
  let sound=true;
  // 使用开跑手势解锁的上下文。多次发弹唱时让同一段唱完，避免叠音和反复重播前奏。
  let guitarClip,voice,clipOffset=0,startedAt=0,waiting=false,held=false;
  function loadGuitar() {
    const ctx=LSL.sfx.ensureContext();
    if (!ctx || guitarClip) return;
    guitarClip=fetch('audio/chat_runner_guitar.mp3').then(res=>{
      if (!res.ok) throw new Error('HTTP '+res.status);
      return res.arrayBuffer();
    }).then(data=>ctx.decodeAudioData(data)).catch(error=>{
      guitarClip=null;
      console.warn('吉他弹唱加载失败',error);
      return null;
    });
  }
  async function playGuitar() {
    if (!sound || voice || waiting) return;
    loadGuitar();
    const round=state;
    waiting=true;
    const clip=await guitarClip;
    if (state!==round || !waiting) return;
    waiting=false;
    if (!clip || !sound || (state.mode!=='run' && state.mode!=='invite')) return;
    const ctx=LSL.sfx.ensureContext();
    const source=ctx.createBufferSource(), gain=ctx.createGain();
    source.buffer=clip;
    gain.gain.value=.55;
    source.connect(gain);
    gain.connect(ctx.destination);
    voice=source;
    source.onended=()=>{
      source.disconnect();
      gain.disconnect();
      if (source===voice) { voice=null; clipOffset=0; }
    };
    startedAt=ctx.currentTime-clipOffset;
    source.start(0,clipOffset);
  }
  function stopGuitar(pauseOnly=false) {
    held=pauseOnly && (waiting || !!voice);
    waiting=false;
    if (!pauseOnly) clipOffset=0;
    if (!voice) return;
    if (pauseOnly) clipOffset=Math.max(0,voice.context.currentTime-startedAt);
    const current=voice;
    voice=null;
    current.stop();
  }
  const keys = {
    ArrowLeft:'left', KeyA:'left', ArrowRight:'right', KeyD:'right',
    ArrowUp:'up', KeyW:'up', Space:'up', ArrowDown:'down', KeyS:'down'
  };
  const music=LSL.battleUI.music;
  let triggerId=null,space=false;
  function syncFire() {
    LSL.runnerBoss.fire(state,state.mode==='run' && (space || triggerId!==null));
  }
  function release() {
    triggerId=null;
    space=false;
    if (state.boss) state.boss.tap=false;
    syncFire();
  }
  function keyup(e) {
    if (e.code==='Space' && space) {space=false;syncFire();}
  }
  function keydown(e) {
    if (LSL.version.isBlocked() || e.altKey || e.metaKey || e.ctrlKey) return;
    if (state.boss && e.code==='Space' && (state.mode==='run'||state.mode==='upgrade')) {
      e.preventDefault();
      if (state.mode==='run') {space=true;syncFire();}
      return;
    }
    if (state.mode==='upgrade') {
      if (!e.repeat && /^Digit[123]$/.test(e.code)) selectSkill(+e.code.at(-1)-1);
      return;
    }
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
        <button type="button" class="lr-chapter" data-stage="1">
          <span class="lr-chapter-id">01　第一关 <em hidden>已通关</em></span>
          <strong>中午一起吃吗？</strong>
          <span class="lr-mission">兴趣 100　·　奖励 5000–1 万分</span>
          <span class="lr-enter">进入第一关　▶</span>
        </button>
        <button type="button" class="lr-chapter" data-stage="2">
          <span class="lr-chapter-id">02　第二关 <em hidden>已通关</em></span>
          <strong>下班一起联机吗？</strong>
          <span class="lr-mission">兴趣 200　·　奖励 1–2 万分</span>
          <span class="lr-enter">进入第二关　▶</span>
        </button>
        <button type="button" class="lr-chapter" data-stage="3">
          <span class="lr-chapter-id">03　第三关 <em hidden>已通关</em></span>
          <strong>这么晚还在看什么？</strong>
          <span class="lr-mission">兴趣 420　·　奖励 1.5–3 万分</span>
          <span class="lr-enter">领工资　▶</span>
        </button>
        <button type="button" class="lr-chapter" data-stage="4">
          <span class="lr-chapter-id">04　第四关 <em hidden>已通关</em></span>
          <strong>刚刚那句是谁发的？</strong>
          <span class="lr-mission">兴趣 560　·　奖励 2–4 万分</span>
          <span class="lr-enter">进入第四关　▶</span>
        </button>
        <button type="button" class="lr-chapter" data-stage="5">
          <span class="lr-chapter-id">05　第五关 · BOSS <em hidden>已通关</em></span>
          <strong>性压抑心魔</strong>
          <span class="lr-mission">击败心魔　·　奖励 2.5–5 万分</span>
          <span class="lr-enter">迎战心魔　▶</span>
        </button>
        <div class="lr-rules">
          <div><strong>通关奖励</strong><span>厌烦越低加分越多，零厌烦拿满分</span></div>
          <div><strong>20% 掉落囧哥</strong><span>掉落中水、火、草各 30%，可可 10%</span></div>
          <button class="lr-train" type="button">20 秒练习　›</button>
        </div>
      </section>
      <div class="lr-splash">
        <h1>灵跑</h1><strong>第一关 · 中午一起吃吗？</strong>
        <div class="lr-collection" hidden>已发现 · 拼豆</div>
        <div class="lr-legend"><span>穿绿屏</span><span>避红屏</span></div>
      </div>
      <svg width="0" height="0" style="position:absolute" aria-hidden="true">
        <defs>
          <g id="lr-sock" stroke-linejoin="round" stroke-width="3" stroke="var(--rim)">
            <path fill="var(--fabric)" d="M19 5h28v35l19 12v10l-8 7H25l-9-7v-9l3-8Z"/>
            <path fill="var(--rim)" stroke="none" d="M19 10h28v6H19zm0 9h28v3H19zM54 46l11 7v9l-7 5h-5l-5-7v-7zM18 49h8l6 6v12h-7l-8-6V53z"/>
            <path d="M26 26v14l-3 6" stroke="#fff" opacity=".6" fill="none"/>
          </g>
          <g id="lr-sole" stroke="#ffe5a9" stroke-width="2">
            <path fill="#ff976b" d="M14 29l9-7h26l9 8v9l-7 10v13l-7 8H30l-7-6V52l-9-13Z"/>
            <g fill="#ffc295">
              <circle cx="19" cy="17" r="7"/><circle cx="33" cy="12" r="5"/>
              <circle cx="45" cy="13" r="4"/><circle cx="55" cy="17" r="3.5"/><circle cx="63" cy="24" r="3"/>
            </g>
            <path fill="#f57263" stroke="none" d="M24 32h24v7H24zm5 23h15v8H29z"/>
          </g>
        </defs>
      </svg>
      <div class="lr-signs" hidden aria-hidden="true">
        ${['left','right'].map(side=>`<div class="lr-sign lr-sign-${side}"><svg viewBox="0 0 76 76"><use/></svg><b></b><span></span></div>`).join('')}
      </div>
      <div class="lr-boss" hidden>
        <div><b>心魔</b><span><svg viewBox="0 0 76 76" hidden><use/></svg><strong></strong></span><output></output></div><i><b></b></i>
      </div>
      <button class="lr-fire" type="button" hidden aria-label="长按发射水柱">
        <strong>水柱</strong><small></small><i></i>
      </button>
      <div class="lr-impact" hidden></div>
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
      <div class="lr-wallet" hidden><b>¥</b><span></span><i></i><small></small></div>
      <div class="lr-gear" hidden><span></span><span></span><span hidden></span></div>
      <div class="lr-upgrade" role="dialog" aria-label="工资升级" hidden>
        <small></small>
        <h2>发工资啦！</h2>
        <p>选一项加成继续跑　·　每项最高 5 级</p>
        <div class="lr-options"></div>
        <div class="lr-owned"></div>
      </div>
      <div class="lr-dialog">
        <h2></h2><div class="lr-score"></div><p></p><div class="lr-reason"></div>
      </div>
      <div class="lr-supper">
        <span class="lr-table"><img src="img/chat_runner/canteen.svg" alt="兰州姐坐在食堂靠窗的位置，桌上摆着两份午餐和一个蓝色小狗拼豆挂件"></span>
        <div class="lr-lunch">
          <small>第一关通过　·　公司食堂二楼</small>
          <h2>给你占了个位。</h2>
          <p>囧哥指了指兰州姐工牌上的蓝色小狗。</p>
          <q>这个哪买的？</q>
          <q>我自己拼的呀。你那个头像，耳朵还挺费豆子的。</q>
          <strong></strong>
        </div>
        <div class="lr-farm">
          <small>第二关通过　·　晚上 20:00</small>
          <h2>给你留了把喷壶。</h2>
          <p>囧哥刚进农场，兰州姐就发来一条语音。</p>
          <q>诶对了，咱俩的农场叫什么？</q>
          <q>拼豆农场呀。你负责浇水，我去钓鱼。先说好，今晚只玩一天！</q>
          <strong></strong>
        </div>
        <div class="lr-manga">
          <small>第三关通过　·　深夜推书</small>
          <h2>再看一话就睡。</h2>
          <p>消息发来时，拼豆农场已经下线两小时了。</p>
          <q>诶对了，什么漫画这么好看？</q>
          <q>《我喜欢的人不是男人》。看到唱片店那段，你就知道我为什么让你听那首歌了。</q>
          <strong></strong>
        </div>
        <div class="lr-shadow">
          <small>第四关通过　·　聊天记录异常</small>
          <h2>另一个我。</h2>
          <p>囧哥戴上耳机。弹唱结束后，耳边还有人说话。</p>
          <q>这句我没发过……</q>
          <q>“你不敢发的，下一次，我替你发。”</q>
          <strong></strong>
        </div>
        <div class="lr-dawn">
          <small>第一大关完成　·　清晨 06:12</small>
          <h2>轮到我自己说了。</h2>
          <p>囧哥删掉了整屏草稿，按住语音键。</p>
          <q>诶对了，今天下班一起走吗？</q>
          <q>好呀。你可算问出口了。</q>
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
      back:$('.lr-back span'),chapters:screen.querySelectorAll('.lr-chapter'),payout:$('.lr-payout span'),retry:$('.lr-payout button'),
      fire:$('.lr-fire'),ammo:$('.lr-fire i'),fireText:$('.lr-fire small'),gun:$('.lr-fire strong'),
      boss:$('.lr-boss'),form:$('.lr-boss strong'),signs:$('.lr-signs'),formIcon:$('.lr-boss svg'),hp:$('.lr-boss output'),health:$('.lr-boss i b'),impact:$('.lr-impact'),
      notice:$('.lr-notice'), progress:$('.lr-progress'), prompt:$('.lr-prompt'),
      gear:$('.lr-gear'),magnet:$('.lr-gear span:first-child'),shield:$('.lr-gear span:nth-child(2)'),guard:$('.lr-gear span:last-child'),
      wallet:$('.lr-wallet'),cash:$('.lr-wallet span'),paybar:$('.lr-wallet i'),buff:$('.lr-wallet small'),
      upgrade:$('.lr-upgrade'),options:$('.lr-options'),owned:$('.lr-owned'),
      title:$('.lr-dialog h2'), score:$('.lr-score'), detail:$('.lr-dialog p'),
      goal:$('.lr-goal'),warning:$('.lr-warning strong'),cold:$('.lr-cold'),
      count:$('.lr-counter b'),boxes:screen.querySelectorAll('.lr-counter i'),
      reason:$('.lr-reason'),collection:$('.lr-collection'),
      bars:screen.querySelectorAll('.lr-meters b'), values:screen.querySelectorAll('output')};
    scene=LSL.createRunnerScene($('.lr-world'),$('.lr-wallpaper'));
    $('.lr-back').onclick=back;
    ui.options.onclick=e=>{
      const button=e.target.closest('button');
      if (button) selectSkill(Number(button.dataset.index));
    };
    for (const button of ui.chapters) button.onclick=()=>reset('ready',false,Number(button.dataset.stage));
    $('.lr-train').onclick=()=>reset('run',true);
    ui.retry.onclick=()=>submitWin(state);
    $('.lr-pause').onclick=pause;
    $('.lr-practice').onclick=()=>{
      if (sound) LSL.sfx.click();
      reset('run',state.mode==='ready',state.stage);
    };
    ui.sound.onclick=()=>{
      sound=!sound;
      if (state.boss && state.mode==='run') sound?music.start():music.pause();
      if (!sound) stopGuitar();
      else loadGuitar();
      ui.sound.setAttribute('aria-pressed',String(sound));
      if(sound) LSL.sfx.click();
    };
    ui.start.onclick=()=>{
      ui.start.blur();
      if(sound) LSL.sfx.click();
      if (state.mode==='paused') resume();
      else if (state.mode==='invite') {
        screen.dataset.mode=state.mode='won';
        const next=chapters[state.stage+1];
        ui.start.textContent=state.boss?'返回选关':next?'进入'+next.label:'再聊一次';
      } else if (state.mode==='won' && state.boss) back();
      else if (state.mode==='won' && chapters[state.stage+1]) reset('ready',false,state.stage+1);
      else reset('run',state.practice,state.stage);
    };
    ui.fire.addEventListener('pointerdown',e=>{
      if (state.mode!=='run'||!state.boss||triggerId!==null||e.button!==0) return;
      e.preventDefault();
      triggerId=e.pointerId;
      ui.fire.setPointerCapture(triggerId);
      syncFire();
    });
    for(const name of ['pointerup','pointercancel','lostpointercapture']) {
      ui.fire.addEventListener(name,e=>{
        if(e.pointerId===triggerId) {triggerId=null;syncFire();}
      });
    }
    screen.addEventListener('pointerdown',e=>{
      if (state.mode!=='run' || gesture || e.target.closest('button')) return;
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
        window.addEventListener('keyup',keyup);
        window.addEventListener('blur',pause);
        document.addEventListener('visibilitychange',visibility);
        document.addEventListener('lsl:version-blocked',pause);
      },
      onHide() {
        if(state.boss) { release();music.stop(); }
        stopGuitar();
        cancelAnimationFrame(raf);
        gesture=null;
        window.removeEventListener('resize',resize);
        window.removeEventListener('keydown',keydown);
        window.removeEventListener('keyup',keyup);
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
  function visibility() {
    if (!document.hidden) return;
    if (state.mode==='run') pause();
    else if (state.mode!=='paused' && state.mode!=='upgrade') stopGuitar();
  }
  function pause() {
    if (state.mode!=='run') return;
    gesture=null;
    cancelAnimationFrame(raf);
    stopGuitar(true);
    if (state.boss) {release();music.pause();}
    screen.dataset.mode=state.mode='paused';
    render();
    ui.title.textContent='暂停中';
    ui.detail.textContent=state.boss?'空格或长按水柱，连射 5 秒后冷却 1 秒。躲开飞踢、可可果和地上的毛。兴趣满后无敌、双倍伤害 20 秒。':state.phase==='normal'?'平跑占中下，跳跃占上中。绿屏贴地只有一层时，滑铲钻过去。':'留意白色碎句。3.2 秒内发满 4 句，拼成一大块板砖。';
    ui.reason.textContent=state.build?ownedText():state.stage===2?'深色「丝袜」封整道，碰到就失败。':'';
    ui.start.textContent='继续跑';
  }
  function resume() {
    screen.dataset.mode=state.mode='run';
    if (state.boss) {syncFire();if (sound) music.start();}
    if (held) { held=false; playGuitar(); }
    last=performance.now();
    raf=requestAnimationFrame(frame);
  }
  function reset(mode,practice=false,stage=1) {
    cancelAnimationFrame(raf);
    gesture=null;
    stopGuitar();
    if (sound && mode==='run') loadGuitar();
    if (state?.boss) { release();music.stop(); }
    state=level.create(practice,Math.random()<.5?'诶对了':'hello',stage);
    if (state.boss && mode==='run' && sound) music.start();
    screen.dataset.stage=stage;
    const chapter=chapters[stage];
    ui.upgrade.hidden=true;
    ui.wallet.hidden=!state.build || mode!=='run';
    screen.querySelector('.lr-splash strong').textContent=chapter.label+' · '+chapter.title;
    screen.querySelector('.lr-legend span:first-child').textContent=['','穿绿屏','聊聊拼豆','跟着金币走','吸附 6 秒','空格 / 长按'][stage];
    screen.querySelector('.lr-legend span:last-child').textContent=['','避红屏','约她联机','三选一','挡一次误撞','满兴趣无敌 20s'][stage];
    const image=screen.querySelector('.lr-table img');
    image.src='img/chat_runner/'+chapter.art+'.svg';
    image.alt=chapter.alt;
    screen.querySelector('.lr-practice').textContent=practice?chapter.label:'20 秒练习';
    state.mode=mode;
    ui.back.textContent=mode==='select'?'大厅':'选关';
    ui.payout.textContent='';
    ui.retry.hidden=true;
    const user=LSL.auth.getUser().username;
    for (const button of ui.chapters) {
      const id=Number(button.dataset.stage);
      const key='lsl_lingpao_'+id+'_'+user;
      const value=chapters[id].save;
      let known=false;
      try { known=localStorage.getItem(key)===value; } catch {}
      button.querySelector('em').hidden=!known;
      if (stage===id) Object.assign(state,{saveKey:key,saveValue:value,known});
    }
    ui.collection.hidden=stage===1 && !state.known;
    ui.collection.textContent=stage===5?'飞踢 +48　可可果 +36　毛锁枪 3 秒':stage===4?'黑墙致命 · 护盾无法抵挡':stage===3?(state.known?'已发现 ·《我喜欢的人不是男人》':'10 枚首次升级 · 丝袜碰到即失败'):stage===2?'兴趣 100 起每秒一墙 · 丝袜碰到即失败':'已发现 · 拼豆';
    screen.dataset.practice=String(practice);
    screen.dataset.phase='normal';
    ui.reason.textContent=ui.goal.textContent=ui.cold.textContent='';
    screen.dataset.mode=mode;
    ui.notice.textContent=ui.score.textContent=ui.log.textContent='';
    ui.start.textContent=state.boss?'迎战心魔':'打个招呼';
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
      if (item.greeting || item.taboo) bubble.textContent=item.name;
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
      else if (item.name==='吉他弹唱') {
        bubble.textContent='▶  0:12';
        playGuitar();
      }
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
      const width=(100*v/(i===0?state.goal:state.tiredMax))+'%';
      const label=state.build?v+'/'+(i===0?state.goal:state.tiredMax):String(v);
      if (ui.values[i].textContent===label && ui.bars[i].style.width===width) return;
      ui.values[i].textContent=label;
      ui.bars[i].style.width=width;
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
    if (item.taboo) { ui.notice.textContent=''; return; }
    if (item.fragment) {
      ui.notice.textContent='';
      if (sound) LSL.sfx.tone(360,540,.08,.05);
      return;
    }
    ui.notice.classList.add(item.good?'lr-plus':'lr-minus');
    const delta=item.good?'兴趣 +'+item.value:'兴趣 '+item.value+(item.penalty?'　厌烦 +'+item.penalty:'　好印象免疫');
    ui.notice.textContent=item.name+'　'+delta;
    if (sound) LSL.sfx.tone(item.good?510:230,item.good?890:85,item.brick ? .46 : .18,.09);
  }

  async function submitWin(round) {
    const token=LSL.auth.getToken();
    const points=level.points(round);
    const reward=points>=10000 ? (points/10000)+' 万分' : points+' 积分';
    ui.retry.hidden=true;
    ui.payout.textContent='本局 '+reward+' · 同步中…';
    try {
      const data=await LSL.api.post('/api/score',{
        gameId:'chat_runner',roundId:round.roundId,success:true,points,stage:round.stage,tired:round.tired,tiredMax:round.tiredMax,bossHp:round.boss?.hp
      },{token});
      if (token!==LSL.auth.getToken()) return;
      LSL.auth.updateUser(data.user);
      if (round!==state) return;
      if (round.boss) screen.querySelector('.lr-dawn strong').textContent=
        data.unlockedTitles.some(t=>t.id==='shui_fei_zu_a')?'成就解锁 · 水肥足啊':'已获得成就 · 水肥足啊';
      const gift=data.droppedPet;
      const result=data.duplicate?'已结算':gift?gift.fullName+' 已入隆昌厂房':'本次未获得囧哥';
      ui.payout.textContent='本局 +'+reward+' · '+result;
    } catch (error) {
      if (round!==state) return;
      ui.payout.textContent=reward+'待同步 · '+error.message;
      ui.retry.hidden=false;
    }
  }

  function finish() {
    gesture=null;
    if (state.boss) {release();music.stop();stopGuitar();}
    screen.dataset.mode=state.mode=state.outcome==='won'?'invite':state.outcome;
    ui.start.textContent='再聊一次';
    const chapter=chapters[state.stage];
    if (state.outcome!=='won') stopGuitar();
    if (state.outcome==='practice') {
      ui.title.textContent=state.hits===course.length?'全接住了！':'练习结束';
      ui.score.textContent='穿过绿屏 '+state.hits+' / '+course.length+'　　误发 '+state.mistakes;
      ui.detail.textContent='点右上角的「'+chapter.label+'」开始正式挑战。';
      ui.start.textContent='再练一次';
      return;
    }
    if (state.outcome==='won') {
      state.roundId='lr-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,10);
      submitWin(state);
      message(chapter.invitation);
      ui.title.textContent=state.boss?'心魔已击败':'兰州姐';
      ui.score.textContent=chapter.invitation;
      ui.detail.textContent=state.boss?'第一大关完成　·　成就「水肥足啊」':chapter.time+'　·　消息刚刚送达';
      ui.start.textContent=chapter.enter;
      const reward=screen.querySelectorAll('.lr-supper strong')[state.stage-1];
      reward.textContent=state.boss?'成就 · 水肥足啊（待同步）':state.stage===4?'第五关 · 对战性压抑心魔':state.stage===3?'发现爱好 · 漫画':state.stage===2?'联机成功 · 拼豆农场':
        state.known?'已发现话题 · 拼豆':'发现新话题 · 拼豆';
      try { localStorage.setItem(state.saveKey,state.saveValue); }
      catch { reward.textContent+=' · 进度未保存'; }
      if(sound) LSL.sfx.tone(660,1320,.55,.1);
      return;
    }
    const key=state.reason==='cold'?'冷场':state.reason==='brick'?'板砖消息':state.lastTrap;
    const lines=taunts[key]||['她说她去洗澡了。','现在连热水器都比你会接话。'];
    ui.title.textContent=lines[0];
    ui.score.textContent=lines[1]||'';
    ui.detail.textContent=ui.reason.textContent='';
    if (state.reason==='brick') message('我去洗澡了');
    if (sound) LSL.sfx.tone(320,85,.55,.09);
  }

  // 每种结局只让兰州姐吐槽，选关、暂停和实战中的提示单独保留。
  const cocoa=['还忘不了她吗？'];
  const taunts={
    '可可果':cocoa,'可可豆':cocoa,
    '火车路径':['你问她想走哪条线？','哪个女生会想知道从隆昌到兰州有几条铁路能走？'],
    '火车历史':['蒸汽机都退休了。','你还在给她讲第一台是怎么造出来的。'],
    '中国古代史':['她只问了句「然后呢」。','你怎么真从夏商周讲到清朝了？'],
    '破解':['省了三块配送费。','赔了一个愿意陪你吃饭的人。'],
    '飞机知识':['她说她恐高。','你说巡航高度一般在一万米左右。'],
    '航班':['起飞时间你倒背如流。','她几点下班，你是一点儿没记住。'],
    '战争雷霆':['恭喜击毁目标！','目标是她对你仅存的好感。'],
    '跑步技巧':['配速讲得挺好。','她跑得比你还快。'],
    '无趣琐事':['她回了个「哦」。','你居然能从这个字里读出「展开讲讲」。'],
    '高中故事':['你高中同桌都结婚了。','她还在听你俩怎么逃的课。'],
    '小牛表情':['牛。','这是她今天对你最长的评价。'],
    '丝袜':['刚聊到穿搭。','你就把话题聊到了黑名单。'],
    '看看脚':['看到了吗？','那是她把你踢出好友列表的那一脚。'],
    '飞踢':['她终于主动了。','上来就是一脚。'],
    '冷场':['对方正在输入……','算了，她把那句「嗯」也删了。'],
    '板砖消息':['你这段话有目录吗？','她洗完澡回来了，第一段还没划完。']
  };

  function renderBoss() {
    const b=state.boss,t=state.time;
    ui.boss.hidden=ui.fire.hidden=!b || state.mode!=='run';
    ui.signs.hidden=ui.boss.hidden || !b.form;
    ui.guard.hidden=ui.boss.hidden || t>=b.dodgeUntil;
    ui.impact.hidden=ui.boss.hidden || t-b.hitAt>=920;
    if (ui.boss.hidden) return;
    const form=b.form;
    const seconds=ms=>(ms/1000).toFixed(1)+'s';
    if (screen.dataset.form!==(form?.icon||'')) {
      screen.dataset.form=form?.icon||'';
      ui.form.textContent=form?form.name+' · '+form.effect:'幻化中…';
      ui.formIcon.toggleAttribute('hidden',!form);
      if (form) {
        screen.style.setProperty('--form-ink',form.color);
        for(const icon of screen.querySelectorAll('.lr-signs use,.lr-boss use'))
          icon.setAttribute('href',form.icon==='bare'?'#lr-sole':'#lr-sock');
        for(const sign of ui.signs.children) {
          sign.querySelector('b').textContent=form.name;
          sign.querySelector('span').textContent=form.detail;
        }
      }
    }
    screen.classList.toggle('lr-shift',!!form && t-b.changedAt<1700);
    ui.hp.textContent=b.hp+' / '+b.max;
    if (!ui.guard.hidden) ui.guard.textContent='免踢 '+Math.ceil((b.dodgeUntil-t)/1000)+'s';
    ui.health.style.width=100*b.hp/b.max+'%';
    const locked=t<b.lock, cooling=t>=b.cool-1000 && t<b.cool;
    ui.fire.dataset.status=locked?'lock':cooling?'cool':b.held?'fire':'ready';
    const factor=LSL.runnerBoss.damageTenths(state)/10;
    ui.gun.textContent=locked?'锁':cooling?'冷却':factor>1?'水柱 ×'+factor:'水柱';
    ui.fireText.textContent=locked?seconds(b.lock-t):cooling?seconds(b.cool-t):b.held?seconds(b.cool>t?b.cool-1000-t:5000-b.used*100):'空格 / 长按';
    ui.ammo.style.width=(cooling?100-(b.cool-t)/10:t<b.cool?0:100-b.used*2)+'%';
    if (!ui.impact.hidden) ui.impact.textContent=b.feedback;
  }

  function render() {
    const daydream=!state.boss && state.mode==='run' && !state.practice && state.like>=68;
    screen.toggleAttribute('data-daydream',daydream);
    const pose=level.poseAt(state);
    const cue=level.cue(state);
    scene.draw(state,pose,state.mode==='ready'?performance.now()/1000:state.distance,cue,daydream);
    ui.time.textContent=state.practice?Math.ceil((20000-state.time)/1000)+' s':
      state.boss?(state.outcome?'终战':((state.next?.gap||2000)/1000)+' 秒/墙'):state.fullSpeed?(state.gear?'0.84 秒/墙':state.build?'0.96 秒/墙':'1 秒/墙'):level.speed(state).toFixed(2)+'×';
    ui.progress.style.width=(state.practice?state.time/200:100*state.like/state.goal)+'%';
    renderBoss();
    const b=state.build;
    ui.wallet.hidden=!b || state.mode!=='run';
    if (!ui.wallet.hidden) {
      const text='工资 '+b.coins+' / '+b.need+'　LV.'+b.level;
      if (ui.cash.textContent!==text) {
        ui.cash.textContent=text;
        ui.paybar.style.width=Math.min(100,100*b.coins/b.need)+'%';
      }
      const info=state.time-b.skippedAt<1800?'贤者时间 · 跳过流水啦！':
        b.owned.shield?(b.shieldAt>state.time?'好印象 '+Math.ceil((b.shieldAt-state.time)/1000)+'s':'好印象就绪'):'';
      if (ui.buff.textContent!==info) ui.buff.textContent=info;
    }
    const row=state.next;
    const special=state.phase!=='normal';
    const silent=state.time-state.coldSince;
    ui.gear.hidden=!state.gear || state.mode!=='run';
    if (!ui.gear.hidden) {
      const remaining=special?state.gear.frozen:state.gear.magnetUntil-state.time;
      const magnet=remaining>0?'磁铁 '+Math.ceil(remaining/1000)+'s':'';
      const shield=state.gear.shield?'护盾 ×1':'';
      if (ui.magnet.textContent!==magnet) ui.magnet.textContent=magnet;
      if (ui.shield.textContent!==shield) ui.shield.textContent=shield;
    }
    ui.cold.textContent=state.practice||special||silent<8000?'':silent<10000?'要冷场了…':state.coldPenalty?'冷场中 · 厌烦 +'+state.coldPenalty:'好印象 · 免疫冷场';
    const greeting=row?.green?.greeting;
    ui.prompt.hidden=!row || special || greeting || state.time<row.cueAt;
    const feedback=state.result && state.time-state.result.at<620 && state.phase!=='warning';
    // 快速连续过墙时，上一条得分放在底部，给下一次动作提示让位。
    ui.notice.hidden=!feedback || !ui.prompt.hidden;
    const goal=state.boss && state.boss.power>state.time?'无敌 · 伤害 ×2　'+Math.ceil((state.boss.power-state.time)/1000)+'s':
      state.boss && !feedback?(state.boss.power?'击败心魔':'兴趣满　无敌 + 双倍伤害 20s'):feedback && !ui.prompt.hidden?ui.notice.textContent:
      state.practice?'':greeting?'穿过光屏，和兰州姐打个招呼':
      b?chapters[state.stage].goal+'　♥ '+state.like+' / '+state.goal:
      state.rushStart===null?'让她有兴趣听下去　♥ '+state.like+' / 45':
      state.time<state.rushRows.at(-1).at+2000?'缓口气，接着聊':
      chapters[state.stage].goal+'　♥ '+state.like+' / '+state.goal;
    if (goal!==ui.goal.textContent) ui.goal.textContent=goal;
    if (special) {
      const hint=(state.mirror?'先往左跑 ←':'先往右跑 →')+'　3.2 秒撞 4 块白屏就发板砖';
      if (ui.warning.nextElementSibling.textContent!==hint) ui.warning.nextElementSibling.textContent=hint;
      ui.warning.textContent=state.tired>=state.tiredMax*.7?'我好像找到话题了！':'那可太有了！';
      const count=state.fragments.length;
      ui.boxes.forEach((box,i)=>box.classList.toggle('on',i<count));
      ui.count.textContent=count===3?'再发就变板砖！':'躲开白色光屏';
      ui.count.classList.toggle('hot',count===3);
    }
    if (!ui.prompt.hidden) {
      const left=row.at-state.time;
      const lanes=row.wave?[row.wave.safe]:row.green.lanes;
      const dist=lanes.includes(pose.lane) ? 0 : lanes[0]-pose.lane;
      const move=dist<0?'← 向左换道':'向右换道 →';
      const verb=row.level===1?'↑ 跳跃':'↓ 滑铲';
      const now=!dist && cue?.now;
      let text='保持直跑';
      if (dist) text=move;
      else if (row.level) text=cue.covered?'保持住':(now?'现在 ':'准备 ')+verb;
      if (row.wave) text=dist?'避开 · '+move:'保持 · 躲避攻击';
      const label=ui.prompt.firstChild;
      if(label.textContent!==text) label.textContent=text;
      ui.prompt.classList.toggle('lr-now',row.wave?!!dist:!!now);
      ui.prompt.lastChild.style.width=(100*clamp(left/(row.at-row.cueAt),0,1))+'%';
    }
  }

  function ownedText() {
    const entries=Object.entries(state.build.owned);
    return entries.length?entries.map(([id,n])=>LSL.runnerSkills.cards[id][0]+' ×'+n).join('　'):'本局技能将在重试时重置';
  }
  function showSkills() {
    gesture=null;
    stopGuitar(true);
    if (state.boss) {music.pause();triggerId=null;}
    screen.dataset.mode=state.mode='upgrade';
    render();
    const b=state.build;
    ui.upgrade.hidden=false;
    ui.upgrade.querySelector('small').textContent='第 '+(b.level+1)+' 次升级　·　已收集 '+b.coins+' / '+b.need+' 枚';
    ui.upgrade.querySelector('p').textContent=state.boss?'基础牌升 2 级　·　专属牌升 1 级　·　最高 5 级':'选一项加成继续跑　·　每项最高 5 级';
    ui.owned.textContent=ownedText();
    ui.options.replaceChildren();
    state.choices.forEach((card,index)=>{
      const button=document.createElement('button');
      button.type='button';
      button.dataset.index=index;
      button.dataset.id=card.id;
      const type=card.special?'心魔战专属':card.id==='duo'?'稀有':card.id==='spark'||card.id==='cool'?'立即生效':card.previous===0?'本局生效':'升级';
      const rank=state.boss?card.previous+' → '+card.rank:card.rank;
      button.innerHTML='<b>'+card.icon+'</b><span>'+type+'　Lv.'+rank+
        '</span><strong>'+card.name+'</strong><p>'+card.detail+'</p><kbd>'+(index+1)+'</kbd>';
      ui.options.appendChild(button);
    });
    if (sound) LSL.sfx.tone(630,1280,.35,.09);
  }
  function selectSkill(index) {
    const id=state.choices?.[index]?.id;
    if (state.mode!=='upgrade' || !id || !level.choose(state,id)) return;
    ui.notice.textContent=LSL.runnerSkills.cards[id][0]+'　Lv.'+state.build.owned[id];
    ui.notice.className='lr-notice lr-plus';
    ui.upgrade.hidden=true;
    meters();
    if (sound) LSL.sfx.click();
    if (state.outcome) finish();
    else resume();
    render();
  }

  function frame(ts) {
    if (state.mode==='run') {
      const phase=state.phase, oldCount=state.fragments.length;
      const events=level.advance(state,Math.max(0,ts-last));
      for (const e of events) {
        if (e.type==='coin') {
          if (sound) LSL.sfx.tone(980,1560,.09,.045);
          ui.wallet.animate([{scale:'1.09'},{scale:'1'}],{duration:160});
        } else if (e.type==='pickup') {
          ui.gear.animate([{scale:'1.16'},{scale:'1'}],{duration:240});
        } else if (e.type==='blocked') {
          ui.notice.className='lr-notice lr-plus';
          ui.notice.textContent=(e.immune?'无敌挡住「':'护盾挡住「')+e.item.name+'」';
        } else if (e.type==='sent') sent(e.item);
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
      if (state.choices) {
        showSkills();
        return;
      }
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
