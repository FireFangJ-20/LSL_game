/* 单人剧情谈判；服务端是唯一规则来源，客户端只使用公有快照。 */
(function () {
  'use strict';
  var LSL = window.LSL, ID = 'military_club_split', SCREEN = 'military-club-split';
  var BASE = '/api/' + ID, root, run = null, busy = false, epoch = 0, error = '';
  var clauseId = '', optionId = '', tone = 'formal';
  var lastRequest = 0;
  var tones = [{id:'formal',label:'正式提议'}, {id:'hard',label:'强硬要求'},
    {id:'empathy',label:'表达理解'}, {id:'exchange',label:'交换条件'}, {id:'tentative',label:'试探性提议'}];
  var stateLabels = {UNSET:'未定',NEGOTIATING:'协商中',AGREED:'已确认',DEFERRED:'暂缓'};
  var phases = {INTRO:'序章 · 隆昌街头',NEGOTIATING:'2023年夏天 · 第一烤场',VOTE:'最终表决',
    EMERGENCY:'紧急磋商',WIN:'回忆结束',LOSS:'回忆结束',ABANDONED:'回忆中止'};

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch];
    });
  }
  function button(action, label, data, cls, disabled) {
    return '<button type="button" class="mc-btn '+esc(cls || '')+'" data-action="'+esc(action)+'"'+
      (data ? ' data-value="'+esc(data)+'"' : '')+((disabled || busy) ? ' disabled':'')+'>'+esc(label)+'</button>';
  }
  function logMarkup() {
    var items = run.log || [];
    return items.map(function (m) {
      return '<div class="mc-log-item mc-channel-'+esc(m.channel)+'"><b>'+esc(m.speaker)+
        '</b><span>'+esc(m.text)+'</span></div>';
    }).join('');
  }
  function selectedClause() {
    return (run && run.clauses || []).find(function(c){return c.id === clauseId && c.available;}) || null;
  }
  function bars(name, val) {
    return '<div class="mc-meter"><div><span>'+esc(name)+'</span><strong>'+esc(val)+'</strong></div>'+
      '<progress max="100" value="'+Math.max(0,Math.min(100,Number(val)||0))+'">'+esc(val)+'</progress></div>';
  }
  function statusCard(who, description, data, own) {
    return '<section class="mc-card mc-status-card"><div class="mc-person"><span class="mc-avatar">'+
      (own?'囧':'K')+'</span><div><h2>'+esc(who)+'</h2><small>'+esc(description)+'</small></div></div>'+
      '<div class="mc-statusline"><span>派系状态</span><strong>'+esc(data.tolerance)+'</strong></div>'+
      '<div class="mc-statusline"><span>个人情绪</span><strong>'+esc(data.emotion)+'</strong></div>'+
      (own?bars('个人压力',data.pressure):'<p class="mc-note">对方真实压力和派系容忍度不可见。</p>')+'</section>';
  }
  function proposalPanel() {
    var c = selectedClause();
    if (!c) return '<section class="mc-card mc-decision"><h2>准备最终表决</h2>'+
      '<p>检查草案。最终表决不消耗操作；如有冲突，将获得仅一次紧急磋商机会。</p>'+
      button('vote','同意并表决','yes','mc-primary')+button('vote','暂不同意','no')+'</section>';
    var selected = (c.options||[]).find(function(o){return o.id===optionId;});
    var choices = (c.options||[]).map(function(o) {
      var klass = 'mc-option'+(o.id===optionId?' mc-selected':'');
      return '<button type="button" class="'+klass+'" data-action="option" data-value="'+esc(o.id)+'" '+
        (busy?'disabled ':'')+'aria-pressed="'+(o.id===optionId)+'"><span>'+esc(o.label)+'</span>'+
        (o.id===c.selected?'<small>当前共识</small>':'')+'</button>';
    }).join('');
    var toneButtons = tones.map(function(t) {
      var disabled = (t.id==='exchange'&&(!c.canExchange||optionId!=='A3.1')) ||
        (t.id==='tentative'&&!c.canProbe);
      return button('tone',t.label,t.id,'mc-tone'+(tone===t.id?' mc-selected':''),disabled);
    }).join('');
    var preview = selected ? '<p class="mc-preview">拟议：'+esc(selected.line)+
      (run.player.pressure>=80?' <strong>压力过高，实际话术可能升级；达到100将立即失败。</strong>':'')+'</p>' :
      '<p class="mc-preview">先选择方案，再选择话术。</p>';
    var disabled = !selected || (tone!=='tentative' && optionId===c.selected) ||
      (tone==='exchange'&&(!c.canExchange||optionId!=='A3.1')) || (tone==='tentative'&&!c.canProbe);
    return '<section class="mc-card mc-decision"><header><h2>'+esc(c.title)+'</h2>'+
      '<span class="mc-chip">'+esc(stateLabels[c.status])+'</span></header>'+
      (c.pending?'<div class="mc-counter"><span>Kevin 当前提议：'+esc(c.pending.label)+'</span>'+
        button('accept','接受提议',c.pending.id,'mc-primary')+'</div>':'')+
      '<div class="mc-options">'+choices+'</div><div class="mc-tones">'+toneButtons+'</div>'+
      preview+'<div class="mc-actions">'+button('submit',tone==='tentative'?'进行试探':'提出方案','','mc-primary',disabled)+
      (c.canReassure?button('reassure','安抚对方'):'')+(c.canDefer?button('defer','暂缓议题'):'')+
      (run.canCalm?button('calm','平复情绪'):'')+'</div></section>';
  }
  function agenda() {
    return '<section class="mc-card mc-agenda"><h2>协议草案</h2>'+run.clauses.map(function(c,i) {
      return '<button type="button" class="mc-agenda-item'+(c.id===clauseId?' mc-active':'')+
        '" data-action="clause" data-value="'+esc(c.id)+'" '+(!c.available||busy?'disabled':'')+
        '><span><small>'+String(i+1).padStart(2,'0')+'</small> '+esc(c.title)+
        '</span><span class="'+(c.status==='AGREED'?'mc-good':'')+'">'+esc(c.selectedLabel||stateLabels[c.status])+'</span></button>';
    }).join('')+'<div class="mc-six"><span>06 最终表决</span><span>'+esc(run.phase==='EMERGENCY'?'紧急补救':run.phase==='VOTE'?'待表决':'待定')+'</span></div></section>';
  }
  function privatePanel() {
    return run.privateChoices && run.privateChoices.length?
      '<section class="mc-card mc-private"><h2>朋友的私聊</h2><p>囧哥，这件事你得帮我说说话啊。</p>'+
      run.privateChoices.map(function(c){return button('private_reply',c.label,c.id);}).join('')+'</section>':'';
  }
  function clues() {
    return '<section class="mc-card mc-clues"><h2>已知立场</h2>'+
      (run.clues.length?run.clues.map(function(c){return '<p>'+esc(c.text)+'</p>';}).join(''):
        '<p class="mc-note">通过试探或对方的明确拒绝发现更多线索。</p>')+'</section>';
  }
  function reasonMarkup() {
    return run.reasons && run.reasons.length?'<div class="mc-warning"><b>需要解决的问题</b><ul>'+
      run.reasons.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul></div>':'';
  }
  function ending() {
    var o = run.outcome || {}, f = run.finalValues || {};
    var reward = Number(o.pointsReward) || 0;
    var rewardText = run.phase === 'ABANDONED' ? '主动放弃，不获得积分'
      : reward > 0 ? '获得账号积分：+' + esc(reward) : '本局暂不计积分';
    var titles = o.unlockedTitles || [];
    return '<div class="mc-end"><section class="mc-card mc-ending"><div class="mc-grade '+(o.won?'mc-good':'')+'">'+
      esc(o.grade || '—')+'</div><h1>'+esc(o.title)+'</h1><p>'+esc(o.text)+'</p>'+
      (o.score!==null && o.score!==undefined?'<h3>关卡评价 '+esc(o.score)+' 分</h3>':'')+
      '<h3>'+rewardText+'</h3>'+
      (titles.length?'<h3>获得称号：'+titles.map(function(t){return esc(t.name);}).join('、')+'</h3>':'')+
      (o.won&&o.ratingNotes&&o.ratingNotes.length?
        '<details class="mc-warning"><summary>S级复盘：未满足的条件</summary><ul>'+
        o.ratingNotes.map(function(x){return '<li>'+esc(x)+'</li>';}).join('')+'</ul></details>':'')+
      '<p class="mc-note">历史上军协并未分裂；失败为回忆中的反事实。</p>'+
      reasonMarkup()+'<div class="mc-summary">囧哥容忍度 '+esc(f.playerTolerance)+' · Kevin容忍度 '+esc(f.kevinTolerance)+
      '<br>囧哥压力 '+esc(f.playerPressure)+' · Kevin压力 '+esc(f.kevinPressure)+' · 信任 '+esc(f.trust)+'</div>'+
      '<div class="mc-actions">'+button('restart','再次回忆','','mc-primary')+button('back','返回大厅')+'</div></section>'+
      agenda()+'<section class="mc-card mc-log"><h2>本局对话记录</h2><div class="mc-log-scroll">'+logMarkup()+'</div></section></div>';
  }
  function intro() {
    return '<section class="mc-intro mc-card"><span class="mc-eyebrow">2023 年夏天</span><h1>回忆篇 · 军协的分裂</h1>'+
      (run?run.log.map(function(m){return '<p>'+esc(m.text)+'</p>';}).join(''):'<p>在第一烤场的那个下午，囧哥试着阻止军协走向分裂。</p>')+
      '<div class="mc-guide"><b>玩法</b><p>你扮演囧哥。为五个议题选择方案和话术，留意压力、信任及隐藏的派系立场。</p>'+
      '<p>普通操作18次；表决失败可以紧急磋商3次。囧哥压力达到100或任一派系容忍度降至零立即失败。无条件让步、反复触及对方底线都会增加风险。</p>'+
      '<p>S级需要双方高度信任、低压力、公平处理赔偿，并在普通磋商阶段解决分歧。离开大厅后可恢复未结束的对局（服务器重启除外）。</p>'+
      '<p>结算积分：S 50,000 · A 20,000 · B 10,000 · BE 1,000；S级首次通关解锁称号「🥺」；主动放弃无奖励。</p></div>'+
      button(run?'intro_continue':'start',run?'回到第一烤场':'开始回忆','','mc-primary')+'</section>';
  }
  function render() {
    if (!root) return;
    var oldLog = root.querySelector('.mc-log-scroll');
    var priorScroll = oldLog ? oldLog.scrollTop : 0;
    var nearBottom = !oldLog || oldLog.scrollHeight-oldLog.scrollTop-oldLog.clientHeight<65;
    var terminal = run && ['WIN','LOSS','ABANDONED'].indexOf(run.phase)>=0;
    var header = '<header class="mc-header"><div>'+button('back','← 大厅')+
      '<span class="mc-brand">军协的分裂</span><span class="mc-location">'+esc(run?phases[run.phase]:'回忆篇')+'</span></div>'+
      '<div class="mc-header-actions">'+(run&&!terminal&&run.phase!=='INTRO'?
        '<span class="mc-budget">'+(run.phase==='EMERGENCY'?'补救操作 '+run.emergencyRemaining+'/3':'剩余操作 '+run.normalRemaining+'/18')+'</span>':'')+
      button('refresh','同步')+(run&&!terminal?button('abandon','放弃'):'')+'</div></header>';
    var body;
    if (!run||run.phase==='INTRO') body=intro();
    else if (terminal) body=ending();
    else {
      body='<div class="mc-grid"><aside class="mc-left">'+statusCard('囧哥','中间派 · 在任社长',run.player,true)+
        '<section class="mc-card mc-trust">'+bars('双方信任度',run.trust.value)+'<small>'+esc(run.trust.label)+'</small></section>'+
        privatePanel()+clues()+'</aside>'+
        '<main class="mc-main">'+reasonMarkup()+
        '<section class="mc-card mc-log"><h2>谈判记录</h2><div class="mc-log-scroll" tabindex="0" aria-label="谈判记录">'+logMarkup()+'</div></section>'+
        proposalPanel()+(run.canVote&&run.phase==='EMERGENCY'?button('vote','重新表决','yes','mc-primary'):'')+'</main>'+
        '<aside class="mc-right">'+statusCard('Kevin','新派代表 · 受损者',run.kevin,false)+agenda()+
        '<p class="mc-note">以谈判记录、情绪和已发现线索推断对方立场。</p></aside></div>';
    }
    root.innerHTML=header+'<div class="mc-feedback" role="status" aria-live="polite">'+
      (error?'<span class="mc-error">'+esc(error)+'</span>':busy?'正在同步会谈…':'')+
      '</div>'+body;
    var logEl = root.querySelector('.mc-log-scroll');
    if (logEl) logEl.scrollTop=nearBottom?logEl.scrollHeight:priorScroll;
  }
  function update(data) {
    if(data.user) LSL.auth.updateUser(data.user);
    var previous = run;
    run = data.run || null;
    if (!run) {clauseId='';optionId='';tone='formal';return;}
    var changedRun=!previous||previous.runId!==run.runId;
    var changedPhase=!previous||previous.phase!==run.phase;
    if(changedRun||changedPhase||previous.activeClause!==run.activeClause) {
      clauseId=run.activeClause || '';
      optionId='';tone='formal';
    }
    if(!selectedClause()&&run.phase==='EMERGENCY'){
      var first=run.clauses.find(function(c){return c.available;});
      clauseId=first?first.id:'';
    }
    if(!selectedClause()&&run.phase!=='EMERGENCY') clauseId='';
    var c=selectedClause();
    if(c && !c.options.some(function(o){return o.id===optionId;})) optionId='';
    if(tone==='exchange' && (!c||!c.canExchange||optionId!=='A3.1')) tone='formal';
    if(tone==='tentative' && (!c||!c.canProbe)) tone='formal';
  }
  async function request(path, body) {
    if(busy) return;
    var mine=epoch, token=LSL.auth.getToken(), id=++lastRequest;
    if(!token) return;
    busy=true;error='';render();
    try {
      var data=body===undefined?await LSL.api.get(BASE+path,{token:token}):
        await LSL.api.post(BASE+path,body,{token:token});
      if(mine!==epoch||id!==lastRequest||LSL.router.current()!==SCREEN||token!==LSL.auth.getToken())return;
      update(data);
    } catch(err){
      if(mine!==epoch||id!==lastRequest||LSL.router.current()!==SCREEN||token!==LSL.auth.getToken())return;
      if(err.status===401){var u=LSL.auth.getUser();LSL.auth.expire(u?u.username:'','登录已过期，请重新登录');return;}
      if(LSL.version.isBlocked())return;
      error=err.message||'操作失败，请同步后重试';
      if(err.network||err.code==='NEGOTIATION_STALE_STATE'||err.code==='NEGOTIATION_NO_RUN'){
        try{var fresh=await LSL.api.get(BASE+'/state',{token:token});
          if(mine===epoch&&LSL.router.current()===SCREEN&&token===LSL.auth.getToken())update(fresh);
        }catch(ignore){}
      }
    } finally {if(mine===epoch&&id===lastRequest){busy=false;render();}}
  }
  function actionId(){
    return window.crypto&&typeof window.crypto.randomUUID==='function'?window.crypto.randomUUID():
      Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)+'-'+lastRequest;
  }
  function send(type, payload, endpoint) {
    if(!run||busy)return;
    var body=Object.assign({runId:run.runId,expectedRevision:run.revision,actionId:actionId(),type:type},payload||{});
    return request(endpoint||'/action',body);
  }
  function onClick(ev){
    var target=ev.target.closest('button[data-action]');
    if(!target||target.disabled)return;
    var act=target.dataset.action,val=target.dataset.value,c=selectedClause();
    if(act==='back') return LSL.router.go('lobby');
    if(busy)return;
    if(act==='refresh') return request('/state');
    if(act==='start'||act==='restart') return request('/start',{restart:act==='restart'});
    if(act==='intro_continue')return send('intro_continue');
    if(act==='clause'){clauseId=val;optionId='';tone='formal';render();return;}
    if(act==='option'){optionId=val;if(tone==='exchange'&&val!=='A3.1')tone='formal';render();return;}
    if(act==='tone'){tone=val;render();return;}
    if(act==='abandon'){
      if(window.confirm('确定放弃本次谈判？可以返回大厅保留进度。'))send('abandon',{confirm:true},'/abandon');
      return;
    }
    if(act==='private_reply')return send('private_reply',{choice:val});
    if(act==='calm')return send('calm');
    if(act==='vote')return send('vote',{approve:val==='yes'});
    if(!c)return;
    if(act==='accept')return send('accept_counter',{clauseId:c.id,optionId:val});
    if(act==='submit')return send(tone==='tentative'?'probe':'propose',{clauseId:c.id,optionId:optionId,
      tone:tone,commitmentId:tone==='exchange'?'A1_A2_PROCESS':null});
    if(act==='defer'||act==='reassure')return send(act,{clauseId:c.id});
  }
  function mount(){
    if(root)return;
    root=document.createElement('section');root.id='screenMilitaryClubSplit';root.className='screen hidden mc-screen';
    root.addEventListener('click',onClick);document.getElementById('stage').appendChild(root);
    LSL.router.register(SCREEN,root,{
      onShow:function(){epoch++;busy=false;run=null;clauseId='';optionId='';tone='formal';error='';
        LSL.presence.setGame(ID);render();request('/state');},
      onHide:function(){epoch++;busy=false;run=null;LSL.presence.setGame('');}
    });
  }
  LSL.games.register({id:ID,screen:SCREEN,enter:function(){mount();return LSL.router.go(SCREEN);}});
})();
