/* 子游戏模块：八圣农贸市场大战（在线 1V1 回合制）
 *
 * 模块契约（LSL.games.register）：
 *   id       "market"
 *   screen   "market"
 *   enter()  首次调用时挂载 DOM + 注册路由屏幕
 *
 * 本模块自包含：市场大厅/对战/结算 DOM 模板、轮询心跳、倒计时、渲染与交互都在此文件内。
 * 服务端规则在同名模块 app/games/market.py + market_engine.py，接口前缀 /api/market/*。
 * 技能按钮根据对局快照里的 match.skills 动态渲染（来自技能库携带的技能，最多 4 个）。
 * 仅依赖核心服务：LSL.api / LSL.auth / LSL.version / LSL.router / LSL.sfx / LSL.presence。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var escHtml = LSL.util.escHtml;
  var firstChar = LSL.util.firstChar;
  var clamp = LSL.util.clamp;
  var rootEl = null;
  var ui = {};
  var countdownTimer = null;
  var $ = function (s) { return rootEl.querySelector(s); };
  function playClick(){ LSL.sfx.ensureContext(); LSL.sfx.click(); }
  var MARKET_POLL_MS = 1000;   // 状态轮询间隔（毫秒）

  const market = {
    active: false,
    pollTimer: null,
    polling: false,
    acting: false,
    state: null,
    anchorAt: 0,
    anchorLeft: 0,
    turnKey: '',
    timeoutPolled: false,
    toastTimer: null,
    lastLogId: 0,
    accountRefreshed: false,
    renderedSkillsKey: null,
    renderedTeamKey: null,
    renderedTeamTurn: '',
  };

  function showMarketToast(text, isError){
    if(!ui.marketToast) return;
    ui.marketToast.textContent = text || '';
    ui.marketToast.classList.toggle('err', !!isError);
    ui.marketToast.classList.remove('hidden');
    if(market.toastTimer) clearTimeout(market.toastTimer);
    market.toastTimer = setTimeout(() => { ui.marketToast.classList.add('hidden'); }, 2800);
  }
  function hideMarketToast(){
    if(market.toastTimer) clearTimeout(market.toastTimer);
    market.toastTimer = null;
    if(ui.marketToast) ui.marketToast.classList.add('hidden');
  }

  function stopMarketPolling(){
    if(LSL.presence) LSL.presence.setGame('');
    market.active = false;
    if(market.pollTimer){ clearInterval(market.pollTimer); market.pollTimer = null; }
    if(countdownTimer){ clearInterval(countdownTimer); countdownTimer = null; }
    market.polling = false;
    market.acting = false;
    hideMarketToast();
  }

  function startMarket(){
    const user = LSL.auth.getUser();
    if(LSL.version.isBlocked() || !LSL.auth.isLoggedIn() || !user) return;
    if(market.pollTimer){ clearInterval(market.pollTimer); market.pollTimer = null; }
    if(countdownTimer){ clearInterval(countdownTimer); countdownTimer = null; }
    market.active = true;
    market.polling = false;
    market.acting = false;
    market.state = null;
    market.turnKey = '';
    market.timeoutPolled = false;
    market.lastLogId = 0;
    market.accountRefreshed = false;
    market.renderedSkillsKey = null;
    market.renderedTeamKey = null;
    market.renderedTeamTurn = '';
    ui.marketMeName.textContent = user.username;
    hideMarketToast();
    ui.marketBattle.classList.add('hidden');
    ui.marketRoom.classList.remove('hidden');
    ui.marketCount.textContent = '0';
    ui.marketRoomSub.textContent = '正在查看农贸市场里的玩家……';
    ui.marketRoomActions.innerHTML = '';
    for(let i = 0; i < 2; i++){
      ui.marketSlots[i].className = 'market-slot empty';
      ui.marketSlots[i].innerHTML = '<div class="slot-empty-ico">🏪</div><div class="slot-empty-title">加载中…</div>';
    }
    pollMarket();
    market.pollTimer = setInterval(() => pollMarket(), MARKET_POLL_MS);
    countdownTimer = setInterval(updateBattleCountdown, 100);
  }

  function handleMarketAuthError(err){
    if(LSL.version.isBlocked() || (err && err.code === 'VERSION_OUTDATED')) return true;
    if(err && err.status === 401){
      const user = LSL.auth.getUser();
      LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
      return true;
    }
    return false;
  }

  async function pollMarket(){
    if(!market.active || market.polling) return;
    market.polling = true;
    try {
      const data = await LSL.api.get('/api/market/state', { token: LSL.auth.getToken() });
      if(!market.active) return;
      renderMarket(data);
    } catch(err){
      if(!market.active) return;
      if(handleMarketAuthError(err)) return;
      showMarketToast(err.message || '连接服务器失败，正在重试…', true);
    } finally {
      market.polling = false;
    }
  }

  function setMarketActionButtonsDisabled(disabled){
    if(!ui.marketRoomActions) return;
    ui.marketRoomActions.querySelectorAll('button').forEach(btn => { btn.disabled = !!disabled; });
  }

  async function enterMarket(){
    if(market.acting) return;
    market.acting = true;
    setMarketActionButtonsDisabled(true);
    try {
      const data = await LSL.api.post('/api/market/enter', {}, { token: LSL.auth.getToken() });
      market.acting = false;
      if(market.active) renderMarket(data);
    } catch(err){
      market.acting = false;
      setMarketActionButtonsDisabled(false);
      if(handleMarketAuthError(err)) return;
      if(err.code === 'MARKET_FULL'){
        showMarketToast(err.message || '人满了，你只能看着', true);
        await pollMarket();
      } else {
        showMarketToast(err.message || '进入农贸市场失败，请稍后重试', true);
      }
    }
  }

  async function setMarketReady(ready){
    if(market.acting) return;
    market.acting = true;
    setMarketActionButtonsDisabled(true);
    try {
      const data = await LSL.api.post('/api/market/ready', { ready: !!ready }, { token: LSL.auth.getToken() });
      market.acting = false;
      if(market.active) renderMarket(data);
    } catch(err){
      market.acting = false;
      setMarketActionButtonsDisabled(false);
      if(handleMarketAuthError(err)) return;
      showMarketToast(err.message || '操作失败，请稍后重试', true);
      pollMarket();
    }
  }

  async function rematchMarket(){
    if(market.acting) return;
    market.acting = true;
    ui.btnBattleAgain.disabled = true;
    try {
      const data = await LSL.api.post('/api/market/ready', { ready: true }, { token: LSL.auth.getToken() });
      market.acting = false;
      if(market.active) renderMarket(data);
    } catch(err){
      market.acting = false;
      if(handleMarketAuthError(err)) return;
      showMarketToast(err.message || '操作失败，请稍后重试', true);
      pollMarket();
    } finally {
      ui.btnBattleAgain.disabled = false;
    }
  }

  async function leaveMarketAndGoLobby(){
    if(!market.active) return;
    const st = market.state;
    const match = st && st.market ? st.market.match : null;
    const inBattle = !!(st && st.inMarket && match && match.phase === 'battle');
    if(inBattle){
      if(!window.confirm('对局正在进行中，现在离开会被判负，确定要离开吗？')) return;
    }
    if(market.acting) return;
    try {
      if(st && st.inMarket){
        market.acting = true;
        await LSL.api.post('/api/market/leave', {}, { token: LSL.auth.getToken() });
      }
    } catch(err){
      if(handleMarketAuthError(err)) return;
      // 网络异常也允许返回大厅；服务器会在 30 秒无心跳后自动移出该玩家
    } finally {
      market.acting = false;
    }
    LSL.router.go('lobby');
    LSL.auth.refresh();
  }

  async function useMarketSkill(skill){
    const st = market.state;
    if(!st || market.acting) return;
    const match = st.market.match;
    const me = LSL.auth.getUser() ? LSL.auth.getUser().username : '';
    if(!match || match.phase !== 'battle' || !st.inMarket || match.turn !== me) return;
    market.acting = true;
    updateBattleControls();
    try {
      const data = await LSL.api.post('/api/market/action', { skill: skill }, { token: LSL.auth.getToken() });
      market.acting = false;
      if(market.active) renderMarket(data);
    } catch(err){
      market.acting = false;
      if(handleMarketAuthError(err)) return;
      showMarketToast(err.message || '释放技能失败，请稍后重试', true);
      updateBattleControls();
      pollMarket();
    }
  }

  async function useMarketSwitch(petId){
    const st = market.state;
    if(!st || market.acting) return;
    const match = st.market.match;
    const me = LSL.auth.getUser() ? LSL.auth.getUser().username : '';
    if(!match || match.phase !== 'battle' || !st.inMarket || match.turn !== me) return;
    market.acting = true;
    updateBattleControls();
    try {
      const data = await LSL.api.post('/api/market/action', { action: 'switch', petId: petId }, { token: LSL.auth.getToken() });
      market.acting = false;
      if(market.active) renderMarket(data);
    } catch(err){
      market.acting = false;
      if(handleMarketAuthError(err)) return;
      showMarketToast(err.message || '切换囧哥失败，请稍后重试', true);
      updateBattleControls();
      pollMarket();
    }
  }

  function updateBattleControls(){
    const st = market.state;
    const match = st && st.market ? st.market.match : null;
    if(!match) return;
    const me = LSL.auth.getUser() ? LSL.auth.getUser().username : '';
    const inMarket = !!st.inMarket;
    const myTurn = !!(inMarket && match.phase === 'battle' && match.turn === me);
    const canAct = myTurn && !market.acting;
    ui.battleSkills.querySelectorAll('.skill-btn').forEach(btn => {
      const pp = Number(btn.getAttribute('data-pp'));
      btn.disabled = !canAct || !(pp > 0);
    });
    if(ui.battleSwitch){
      ui.battleSwitch.querySelectorAll('.pet-switch-btn').forEach(btn => {
        const isActive = btn.getAttribute('data-active') === '1';
        const alive = btn.getAttribute('data-alive') === '1';
        btn.disabled = !canAct || isActive || !alive;
      });
    }
    if(match.phase !== 'battle'){ ui.battleControlHint.textContent = ''; return; }
    if(!inMarket){
      ui.battleControlHint.textContent = '👀 观战中：人满了，你只能看着';
    } else if(market.acting){
      ui.battleControlHint.textContent = '⏳ 行动处理中…';
    } else if(myTurn){
      ui.battleControlHint.textContent = '⚡ 轮到你出手！选择技能，或切换囧哥（主动切换消耗本回合行动）';
    } else {
      ui.battleControlHint.textContent = '等待 ' + (match.turn || '对手') + ' 行动…（超时将自动随机释放技能）';
    }
  }

  function updateBattleCountdown(){
    if(!market.active) return;
    const st = market.state;
    const match = st && st.market ? st.market.match : null;
    if(!match || match.phase !== 'battle') return;
    const total = Number(match.turnSeconds) || 15;
    const left = Math.max(0, (Number(market.anchorLeft) || 0) - (performance.now() - market.anchorAt) / 1000);
    const urgent = left <= 3.0;
    ui.battleTimerText.textContent = left.toFixed(1);
    ui.battleTimerFill.style.width = clamp(left / total * 100, 0, 100).toFixed(1) + '%';
    ui.battleTimerFill.classList.toggle('urgent', urgent);
    ui.battleTimerTextBox.classList.toggle('urgent', urgent);
    if(left <= 0 && !market.timeoutPolled){
      market.timeoutPolled = true;
      pollMarket();
    }
  }

  function syncMarketGamePresence(data){
    if(!LSL.presence) return;
    const match = data && data.market ? data.market.match : null;
    const me = data.me || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    const playing = !!(data && data.inMarket && match && match.phase === 'battle' &&
      (match.order || []).indexOf(me) !== -1);
    LSL.presence.setGame(playing ? 'market' : '');
  }

  function formatBattleStat(value, stage){
    const s = Number(stage) || 0;
    return String(value) + (s ? ' (' + (s > 0 ? '+' : '') + s + ')' : '');
  }

  function renderBattleSkills(skillIds, ppMap, skillMeta){
    const list = (skillIds || []).slice();
    const pp = ppMap || {};
    const metaMap = skillMeta || {};
    const key = list.map(function(id){
      const m = metaMap[id] || {};
      return id + ':' + (Number(pp[id]) || 0) + ':' + (m.name || '') + ':' + (m.short || '');
    }).join(',');
    if(market.renderedSkillsKey === key) return;
    market.renderedSkillsKey = key;
    ui.battleSkills.innerHTML = list.map(function(id){
      const meta = metaMap[id] || { name: id, emoji: '✨', short: '', pp: 0, type: 'status' };
      const left = Number(pp[id]) || 0;
      const typeCls = ['physical', 'special', 'status'].indexOf(meta.type) >= 0 ? meta.type : 'status';
      return '<button type="button" class="skill-btn skill-' + typeCls + '" data-skill="' + escHtml(id) +
        '" data-pp="' + left + '">' +
        '<span class="skill-ico">' + escHtml(meta.emoji || '✨') + '</span>' +
        '<span class="skill-info"><b>' + escHtml(meta.name || id) + '</b><small>PP ' + left + '/' +
        (Number(meta.pp) || 0) + ' · ' + escHtml(meta.short || meta.description || '') + '</small></span></button>';
    }).join('');
    ui.battleSkills.style.gridTemplateColumns = 'repeat(' + Math.max(1, list.length) + ',minmax(0,1fr))';
  }

  function renderMarket(data){
    market.state = data;
    syncMarketGamePresence(data);
    const m = data.market;
    const me = data.me || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    ui.marketMeName.textContent = me;
    const match = m.match;
    // 参与者始终进入对战/结算视图；旁观者只有场内满员时才能观战
    const showBattle = !!(match && (data.inMarket || m.isFull));
    ui.marketRoom.classList.toggle('hidden', showBattle);
    ui.marketBattle.classList.toggle('hidden', !showBattle);
    if(showBattle) renderMarketBattle(data);
    else renderMarketRoomView(data);
  }

  function renderMarketRoomView(data){
    const m = data.market;
    const me = data.me || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    const players = m.players || [];
    ui.battleResult.classList.add('hidden');
    ui.marketRoom.classList.remove('hidden');
    ui.marketBattle.classList.add('hidden');
    ui.marketCount.textContent = String(m.count);
    for(let i = 0; i < 2; i++){
      const slot = ui.marketSlots[i];
      const p = players[i];
      if(p){
        const isMe = p.username === me;
        const slotTitle = LSL.util.titleBadge(p.title);
        slot.className = 'market-slot filled';
        slot.innerHTML = '<div class="slot-avatar">' + escHtml(firstChar(p.username)) + '</div>' +
          '<div class="slot-name">' + escHtml(p.username) + (isMe ? '<em>我</em>' : '') + '</div>' +
          (slotTitle ? '<div class="slot-title">' + slotTitle + '</div>' : '') +
          '<div class="slot-status' + (p.ready ? ' ready' : '') + '">' + (p.ready ? '✅ 已准备' : '⏳ 未准备') + '</div>';
      } else {
        slot.className = 'market-slot empty';
        slot.innerHTML = '<div class="slot-empty-ico">🪑</div><div class="slot-empty-title">空位</div><div class="slot-empty-sub">等待玩家进入农贸市场</div>';
      }
    }
    let sub = '';
    let actions = '';
    if(!data.inMarket){
      if(m.isFull){
        sub = '农贸市场已经满员（2 / 2），暂时无法进入';
        actions = '<div class="market-full-banner"><span>🚫</span><div><b>人满了，你只能看着</b><small>等场内有人离开后，你才能进入农贸市场</small></div></div>';
      } else {
        sub = m.count === 0 ? '农贸市场现在还没有人，你可以直接进入' : '农贸市场现在有 1 人，还有空位，可以进入';
        actions = '<button type="button" class="btn btn-amber market-enter-btn" data-market-action="enter"><span>⚔️</span> 进入农贸市场</button>' +
          '<span class="room-action-tip">进入后点击准备，双方同时准备好即可开战</span>';
      }
    } else {
      const mine = players.find(p => p.username === me);
      const iReady = !!(mine && mine.ready);
      const opp = players.find(p => p.username !== me);
      if(m.count < 2){
        sub = '你已进入农贸市场，等待另一位玩家加入……';
      } else if(opp && opp.ready && !iReady){
        sub = '双方都在场了，对方已经准备好，就等你了！';
      } else if(iReady && opp && !opp.ready){
        sub = '你已准备好，等待对方准备……';
      } else if(iReady && opp && opp.ready){
        sub = '双方都已准备，正在进入对战……';
      } else {
        sub = '双方都在场了，两人同时准备好后自动进入对战';
      }
      actions = (iReady
        ? '<button type="button" class="btn btn-ghost btn-sm" data-market-action="unready">✋ 已准备 · 点击取消</button>'
        : '<button type="button" class="btn btn-amber btn-sm" data-market-action="ready">✅ 我准备好了</button>') +
        '<button type="button" class="account-btn room-leave-btn" data-market-action="leave">离开农贸市场</button>';
      if(m.count === 1 && iReady) actions += '<span class="room-action-tip">已准备，等待新对手进入</span>';
    }
    ui.marketRoomSub.textContent = sub;
    ui.marketRoomActions.innerHTML = actions;
    if(market.acting) setMarketActionButtonsDisabled(true);
  }

  function elementMetaMap(data){
    const map = {};
    const list = (data && data.elementMeta && data.elementMeta.elements) || [];
    list.forEach(function(item){ if(item && item.id) map[item.id] = item; });
    return map;
  }

  function elementOf(map, elementId){
    return map[elementId] || { id: elementId || '', label: '', emoji: '❓', counters: [] };
  }

  function renderBattleTeam(match, me, isParticipant, data){
    if(!ui.battleSwitchBox || !ui.battleSwitch) return;
    const team = (isParticipant && match.team && match.team[me]) ? match.team[me] : [];
    const show = isParticipant && match.phase === 'battle' && team.length > 1;
    ui.battleSwitchBox.classList.toggle('hidden', !show);
    if(!show){
      ui.battleSwitch.innerHTML = '';
      market.renderedTeamKey = '';
      return;
    }
    const myTurn = match.turn === me;
    const key = team.map(function(p){
      return [p.id, p.name, p.element || '', p.level || 1, p.hp, p.alive ? 1 : 0,
        (match.activePet && match.activePet[me] === p.id) ? 1 : 0].join(':');
    }).join(',') + '|' + (myTurn ? '1' : '0') + '|' + (market.acting ? '1' : '0');
    if(market.renderedTeamKey === key) return;
    market.renderedTeamKey = key;
    const elems = elementMetaMap(data);
    ui.battleSwitch.innerHTML = team.map(function(pet){
      const el = elementOf(elems, pet.element);
      const active = !!(match.activePet && match.activePet[me] === pet.id);
      const alive = pet.alive !== false && Number(pet.hp) > 0;
      const disabled = !myTurn || market.acting || active || !alive;
      const stateText = (Number(pet.level) || 1) + '级 · ' + (active ? '当前出战' : (alive ? ('HP ' + pet.hp + '/' + pet.maxHp) : '已倒下'));
      return '<button type="button" class="pet-switch-btn' + (active ? ' active' : '') + (alive ? '' : ' dead') + '"' +
        ' data-pet-switch="' + escHtml(pet.id) + '" data-active="' + (active ? '1' : '0') + '" data-alive="' + (alive ? '1' : '0') + '"' +
        (disabled ? ' disabled' : '') + '>' +
        '<span class="pst-ico">' + escHtml(el.emoji || '❓') + '</span>' +
        '<span class="pst-info"><b>' + escHtml(pet.name || '囧哥') + '</b><small>' + escHtml(stateText) + '</small></span>' +
        '</button>';
    }).join('');
  }

  function renderMarketBattle(data){
    const m = data.market;
    const match = m.match;
    const me = data.me || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    const inMarket = !!data.inMarket;
    const isParticipant = inMarket && (match.order || []).indexOf(me) !== -1;
    const isSpectator = !isParticipant;
    const finished = match.phase === 'finished';
    const order = match.order || [];
    const matchTitles = match.titles || {};
    const mySkills = (isParticipant && match.skills && match.skills[me]) ? match.skills[me] : [];
    const myState = (isParticipant && match.stats && match.stats[me]) ? match.stats[me] : {};
    const elems = elementMetaMap(data);
    renderBattleSkills(mySkills, myState.pp || {}, data.skillMeta || {});
    renderBattleTeam(match, me, isParticipant, data);

    for(let i = 0; i < 2; i++){
      const name = order[i] || '';
      const stat = (match.stats && match.stats[name]) || {
        hp: 0, maxHp: 150, level: 1, atk: 0, def: 0, spa: 0, spd: 0, spe: 0, stages: {}, alive: false
      };
      const stages = stat.stages || {};
      const f = ui.fighters[i];
      const isWinner = finished && match.winner === name;
      const isTurn = !finished && match.turn === name;
      const el = elementOf(elems, stat.element);
      const teamRows = (match.team && match.team[name]) || [];
      const aliveCount = teamRows.filter(function(p){ return p.alive !== false && Number(p.hp) > 0; }).length;
      const teamText = teamRows.length > 1 ? (' · 队伍 ' + aliveCount + '/' + teamRows.length) : '';
      f.name.textContent = name || '—';
      f.title.innerHTML = LSL.util.titleBadge(matchTitles[name]);
      f.avatar.textContent = stat.element ? (el.emoji || '❓') : firstChar(name || '?');
      f.sub.textContent = (name === me ? '你' : (isParticipant ? '对手' : '选手')) + ' · ' +
        (Number(stat.level) || 1) + '级 · ' + (stat.petName || '囧哥') + teamText;
      f.turn.classList.toggle('hidden', !isTurn);
      f.root.classList.toggle('turn-active', isTurn);
      f.root.classList.toggle('winner', isWinner);
      f.root.classList.toggle('dead', stat.hp <= 0);
      const pct = stat.maxHp > 0 ? clamp(stat.hp / stat.maxHp * 100, 0, 100) : 0;
      f.hpFill.style.width = pct.toFixed(1) + '%';
      f.hpFill.classList.toggle('low', pct <= 35);
      f.hpText.textContent = stat.hp + ' / ' + stat.maxHp;
      f.atk.textContent = formatBattleStat(stat.atk, stages.atk);
      f.def.textContent = formatBattleStat(stat.def, stages.def);
      f.spa.textContent = formatBattleStat(stat.spa, stages.spa);
      f.spd.textContent = formatBattleStat(stat.spd, stages.spd);
      f.spe.textContent = formatBattleStat(stat.spe, stages.spe);
    }

    ui.battleRound.textContent = finished ? '对局结束' : ('第 ' + match.round + ' 回合');
    ui.battleTurnText.classList.remove('mine');
    if(finished){
      ui.battleTurnText.textContent = match.winner ? (match.winner + ' 获胜！') : '对局结束';
    } else if(isSpectator){
      ui.battleTurnText.textContent = '👀 观战中 · 轮到 ' + match.turn;
    } else if(match.turn === me){
      ui.battleTurnText.textContent = '⚡ 轮到你出手！';
      ui.battleTurnText.classList.add('mine');
    } else {
      ui.battleTurnText.textContent = '等待 ' + match.turn + ' 出手…';
    }

    ui.battleTimerBox.classList.toggle('hidden', finished);
    if(!finished){
      const turnKey = (match.turn || '') + ':' + match.round;
      if(market.turnKey !== turnKey){
        market.turnKey = turnKey;
        market.timeoutPolled = false;
      }
      market.anchorAt = performance.now();
      market.anchorLeft = Number(match.turnTimeLeft) || 0;
    }

    const log = match.log || [];
    const lastId = log.length ? log[log.length - 1].id : 0;
    let logHtml = '';
    if(!log.length){
      logHtml = '<div class="log-empty">等待对战消息…</div>';
    } else {
      log.forEach(item => {
        const kind = String(item.kind || 'system').replace(/[^a-z]/g, '');
        logHtml += '<div class="log-line kind-' + kind + '">' + escHtml(item.text) + '</div>';
      });
    }
    ui.battleLog.innerHTML = logHtml;
    if(lastId !== market.lastLogId){
      market.lastLogId = lastId;
      ui.battleLog.scrollTop = ui.battleLog.scrollHeight;
    }

    if(!finished){
      market.accountRefreshed = false;
      ui.battleResult.classList.add('hidden');
      ui.battleControls.classList.remove('hidden');
      ui.btnBattleLeave.classList.toggle('hidden', !inMarket);
      updateBattleControls();
      updateBattleCountdown();
    } else {
      ui.battleControls.classList.add('hidden');
      renderBattleResult(data, isParticipant);
      if(!market.accountRefreshed){
        market.accountRefreshed = true;
        LSL.auth.refresh();
      }
    }
  }

  function renderBattleResult(data, isParticipant){
    const match = data.market.match;
    const me = data.me || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    const won = match.winner === me;
    const card = ui.battleResultCard;
    ui.battleResult.classList.remove('hidden');
    card.classList.toggle('lose', isParticipant && !won);
    ui.btnBattleAgain.disabled = false;
    if(isParticipant){
      ui.battleResultEmoji.textContent = won ? '🏆' : '💔';
      ui.battleResultTitle.textContent = won ? '胜利！' : '惜败…';
      if(won){
        ui.battleResultSub.textContent = match.awarded ? ('获得 ' + match.reward + ' 积分，已计入累计积分！') : '本局获胜！';
        ui.battleResultReason.textContent = '获胜原因：' + (match.reason || '击败了对手');
      } else {
        ui.battleResultSub.textContent = match.winner + ' 获胜' + (match.awarded ? ('，获得 ' + match.reward + ' 积分') : '');
        ui.battleResultReason.textContent = '落败原因：' + (match.reason || '对手更胜一筹');
      }
      ui.battleResultActions.classList.remove('hidden');
      ui.battleResultWait.classList.add('hidden');
    } else {
      ui.battleResultEmoji.textContent = '👀';
      ui.battleResultTitle.textContent = match.winner ? (match.winner + ' 获胜') : '对局结束';
      ui.battleResultSub.textContent = '人满了，你只能看着 · 本局已结束';
      ui.battleResultReason.textContent = match.reason ? ('获胜原因：' + match.reason) : '';
      ui.battleResultActions.classList.add('hidden');
      ui.battleResultWait.textContent = '可以留在观战等待下一局开始，或点击左上角返回大厅。';
      ui.battleResultWait.classList.remove('hidden');
    }
  }

  /* ============================================================
     模块挂载、生命周期与事件绑定
     ============================================================ */
  const TEMPLATE = `
    <section id="screenMarket" class="screen hidden">
      <div class="market-shell">
        <div class="market-top">
          <button type="button" id="btnMarketBack" class="market-back">← 返回大厅</button>
          <div class="market-heading">
            <span class="market-head-ico">⚔️</span>
            <div>
              <h2>八圣农贸市场大战</h2>
              <p>在线 1V1 回合制 · 全服同时仅一场对局</p>
            </div>
          </div>
          <div class="market-me">玩家 <b id="marketMeName">—</b></div>
        </div>
        <div id="marketToast" class="market-toast hidden"></div>

        <!-- 农贸市场：等待 / 满员 -->
        <div id="marketRoom" class="market-room">
          <div class="room-card">
            <div class="room-top">
              <div>
                <div class="room-title">🏪 农贸市场</div>
                <div class="room-sub" id="marketRoomSub">正在查看农贸市场里的玩家……</div>
              </div>
              <div class="room-count"><b id="marketCount">0</b><span>/ 2 人</span></div>
            </div>
            <div class="market-slots" id="marketSlots">
              <div class="market-slot empty" id="marketSlot0"></div>
              <div class="market-slot empty" id="marketSlot1"></div>
            </div>
            <div class="market-room-actions" id="marketRoomActions"></div>
          </div>
          <aside class="market-guide">
            <div class="market-guide-title">⚔️ 对战规则</div>
            <ul>
              <li><span>❤️</span><div><b>六项属性</b><small>体力按囧哥等级 150/200/300/500（1~4 级）· 攻击 80 · 防御 80 · 特攻 100 · 特防 90 · 速度 100</small></div></li>
              <li><span>⚔️</span><div><b>伤害公式</b><small>物攻：威力 × 攻击 − 防御；特攻：威力 × 特攻 − 特防</small></div></li>
              <li><span>💥</span><div><b>致命一击</b><small>10% 概率触发，伤害 ×1.8；擦汗可使接下来 2 回合必定致命</small></div></li>
              <li><span>📈</span><div><b>能力等级</b><small>每 +1 级按初始值 +20%，最高 +6 级（-1 级对应 -20%）</small></div></li>
              <li><span>💨</span><div><b>出手顺序</b><small>每回合速度高者先出手，速度相同按入场顺序</small></div></li>
              <li><span>🎒</span><div><b>技能与次数</b><small>每只囧哥独立学习技能，最多携带 4 个技能，每个技能有独立使用次数</small></div></li>
              <li><span>🧪</span><div><b>系别克制</b><small>水克火、火克草、草克水；可可系克制其他所有系别，克制伤害 ×1.4</small></div></li>
              <li><span>🔄</span><div><b>切换囧哥</b><small>出战队伍来自统领C16；主动切换消耗本回合行动，倒下被动切换不消耗回合</small></div></li>
            </ul>
            <div class="market-guide-foot">🏆 胜者获得 10000 积分 · 超时自动随机释放已携带技能</div>
          </aside>
        </div>

        <!-- 对战 / 结算 / 旁观 -->
        <div id="marketBattle" class="market-battle hidden">
          <div class="battle-arena">
            <div class="battle-fighters">
              <div class="fighter-card" id="fighter0">
                <div class="fighter-head">
                  <span class="fighter-avatar" id="fighterAvatar0">囧</span>
                  <div>
                    <div class="fighter-name-row"><div class="fighter-name" id="fighterName0">—</div><span class="fighter-title" id="fighterTitle0"></span></div>
                    <div class="fighter-sub" id="fighterSub0">—</div>
                  </div>
                  <span class="turn-badge hidden" id="fighterTurn0">出手</span>
                </div>
                <div class="hp-row"><span>HP</span><div class="hp-track"><div class="hp-fill" id="fighterHpFill0"></div></div><b id="fighterHpText0">150 / 150</b></div>
                <div class="fighter-stats"><span>⚔️ 攻击 <b id="fighterAtk0">80</b></span><span>🛡️ 防御 <b id="fighterDef0">80</b></span><span>✨ 特攻 <b id="fighterSpa0">100</b></span><span>🔮 特防 <b id="fighterSpd0">90</b></span><span>💨 速度 <b id="fighterSpe0">100</b></span></div>
              </div>
              <div class="battle-vs">VS</div>
              <div class="fighter-card" id="fighter1">
                <div class="fighter-head">
                  <span class="fighter-avatar" id="fighterAvatar1">囧</span>
                  <div>
                    <div class="fighter-name-row"><div class="fighter-name" id="fighterName1">—</div><span class="fighter-title" id="fighterTitle1"></span></div>
                    <div class="fighter-sub" id="fighterSub1">—</div>
                  </div>
                  <span class="turn-badge hidden" id="fighterTurn1">出手</span>
                </div>
                <div class="hp-row"><span>HP</span><div class="hp-track"><div class="hp-fill" id="fighterHpFill1"></div></div><b id="fighterHpText1">150 / 150</b></div>
                <div class="fighter-stats"><span>⚔️ 攻击 <b id="fighterAtk1">80</b></span><span>🛡️ 防御 <b id="fighterDef1">80</b></span><span>✨ 特攻 <b id="fighterSpa1">100</b></span><span>🔮 特防 <b id="fighterSpd1">90</b></span><span>💨 速度 <b id="fighterSpe1">100</b></span></div>
              </div>
            </div>

            <div class="battle-center">
              <div class="battle-status">
                <div class="battle-round" id="battleRound">第 1 回合</div>
                <div class="battle-turn" id="battleTurnText">等待开始…</div>
                <div class="battle-timer-box" id="battleTimerBox">
                  <div class="battle-timer"><div class="battle-timer-fill" id="battleTimerFill"></div></div>
                  <div class="battle-timer-text" id="battleTimerTextBox"><span id="battleTimerText">15.0</span><small>s</small></div>
                </div>
              </div>
              <div class="battle-log" id="battleLog"></div>
            </div>

            <div class="battle-controls" id="battleControls">
              <div id="battleSwitchBox" class="battle-switch-box hidden">
                <div class="battle-switch-head"><span>🔄 切换囧哥</span><small>主动切换消耗本回合行动 · 倒下时自动被动切换（不消耗回合）</small></div>
                <div class="battle-switch" id="battleSwitch"></div>
              </div>
              <div class="battle-skills" id="battleSkills"></div>
              <div class="battle-controls-foot">
                <span id="battleControlHint">等待对手选择技能…</span>
                <button type="button" id="btnBattleLeave" class="account-btn battle-leave-btn">离开农贸市场</button>
              </div>
            </div>

            <div id="battleResult" class="battle-result hidden">
              <div class="battle-result-card" id="battleResultCard">
                <div class="battle-result-emoji" id="battleResultEmoji">🏆</div>
                <h3 id="battleResultTitle">胜利！</h3>
                <p id="battleResultSub">获得 10000 积分</p>
                <p class="battle-result-reason" id="battleResultReason"></p>
                <div class="battle-result-actions" id="battleResultActions">
                  <button type="button" id="btnBattleAgain" class="btn btn-primary btn-sm"><span class="btn-ico">↻</span> 再来一局</button>
                  <button type="button" id="btnBattleLeaveResult" class="btn btn-ghost btn-sm">离开农贸市场</button>
                </div>
                <div class="battle-result-wait hidden" id="battleResultWait"></div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
`;

  function cacheUi(){
    ui = {
      btnMarketBack: $('#btnMarketBack'), marketMeName: $('#marketMeName'), marketToast: $('#marketToast'),
      marketRoom: $('#marketRoom'), marketRoomSub: $('#marketRoomSub'), marketCount: $('#marketCount'),
      marketSlots: [$('#marketSlot0'), $('#marketSlot1')], marketRoomActions: $('#marketRoomActions'),
      marketBattle: $('#marketBattle'),
      fighters: [
        { root: $('#fighter0'), avatar: $('#fighterAvatar0'), name: $('#fighterName0'), title: $('#fighterTitle0'), sub: $('#fighterSub0'), turn: $('#fighterTurn0'), hpFill: $('#fighterHpFill0'), hpText: $('#fighterHpText0'), atk: $('#fighterAtk0'), def: $('#fighterDef0'), spa: $('#fighterSpa0'), spd: $('#fighterSpd0'), spe: $('#fighterSpe0') },
        { root: $('#fighter1'), avatar: $('#fighterAvatar1'), name: $('#fighterName1'), title: $('#fighterTitle1'), sub: $('#fighterSub1'), turn: $('#fighterTurn1'), hpFill: $('#fighterHpFill1'), hpText: $('#fighterHpText1'), atk: $('#fighterAtk1'), def: $('#fighterDef1'), spa: $('#fighterSpa1'), spd: $('#fighterSpd1'), spe: $('#fighterSpe1') },
      ],
      battleRound: $('#battleRound'), battleTurnText: $('#battleTurnText'), battleTimerBox: $('#battleTimerBox'),
      battleTimerTextBox: $('#battleTimerTextBox'), battleTimerText: $('#battleTimerText'), battleTimerFill: $('#battleTimerFill'),
      battleLog: $('#battleLog'), battleControls: $('#battleControls'), battleSkills: $('#battleSkills'),
      battleSwitchBox: $('#battleSwitchBox'), battleSwitch: $('#battleSwitch'),
      battleControlHint: $('#battleControlHint'), btnBattleLeave: $('#btnBattleLeave'),
      battleResult: $('#battleResult'), battleResultCard: $('#battleResultCard'), battleResultEmoji: $('#battleResultEmoji'),
      battleResultTitle: $('#battleResultTitle'), battleResultSub: $('#battleResultSub'), battleResultReason: $('#battleResultReason'),
      battleResultActions: $('#battleResultActions'), btnBattleAgain: $('#btnBattleAgain'),
      btnBattleLeaveResult: $('#btnBattleLeaveResult'), battleResultWait: $('#battleResultWait'),
    };
  }

  function bindMarketEvents(){
    ui.btnMarketBack.addEventListener('click', () => { playClick(); leaveMarketAndGoLobby(); });
    ui.btnBattleLeave.addEventListener('click', () => { playClick(); leaveMarketAndGoLobby(); });
    ui.btnBattleLeaveResult.addEventListener('click', () => { playClick(); leaveMarketAndGoLobby(); });
    ui.btnBattleAgain.addEventListener('click', () => { playClick(); rematchMarket(); });
    ui.marketRoomActions.addEventListener('click', (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('[data-market-action]') : null;
      if(!btn) return;
      const action = btn.getAttribute('data-market-action');
      playClick();
      if(action === 'enter') enterMarket();
      else if(action === 'ready') setMarketReady(true);
      else if(action === 'unready') setMarketReady(false);
      else if(action === 'leave') leaveMarketAndGoLobby();
    });
    ui.battleSkills.addEventListener('click', (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('.skill-btn') : null;
      if(!btn || btn.disabled) return;
      playClick();
      useMarketSkill(btn.getAttribute('data-skill'));
    });
    ui.battleSwitch.addEventListener('click', (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('.pet-switch-btn') : null;
      if(!btn || btn.disabled) return;
      playClick();
      useMarketSwitch(btn.getAttribute('data-pet-switch'));
    });
    document.addEventListener('lsl:version-blocked', stopMarketPolling);
    window.addEventListener('keydown', function(e){
      if(e.repeat || LSL.router.current() !== 'market') return;
      if((e.key || '').toLowerCase() === 'escape') leaveMarketAndGoLobby();
    });
  }

  function mount(){
    if(rootEl) return;
    const holder = document.createElement('div');
    holder.innerHTML = TEMPLATE;
    rootEl = holder.firstElementChild;
    document.getElementById('stage').appendChild(rootEl);
    cacheUi();
    bindMarketEvents();
    LSL.router.register('market', rootEl, { onShow: startMarket, onHide: stopMarketPolling });
  }

  LSL.games.register({
    id: 'market',
    screen: 'market',
    enter: function(){
      if(!LSL.auth.isLoggedIn()){
        LSL.auth.expire('', '请先登录后再进入农贸市场');
        return false;
      }
      mount();
      return LSL.router.go('market');
    }
  });
})();
