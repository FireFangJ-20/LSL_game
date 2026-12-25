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
  var VICTORY_AUDIO = '/audio/chat_runner_guitar.mp3';
  function startVictoryAudio(){
    if(LSL.sfx && LSL.sfx.startLoop) LSL.sfx.startLoop(VICTORY_AUDIO, 0.55);
  }
  function stopVictoryAudio(){
    if(LSL.sfx && LSL.sfx.stopLoop) LSL.sfx.stopLoop();
  }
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
    displayData: null,
    animating: false,
    pendingData: null,
    lastAnimSeq: 0,
    battlePanel: 'skills',
    currentSkillId: '',
    itemLoading: false,
    figureLeftKey: '',
    figureRightKey: ''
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
    market.animating = false;
    market.pendingData = null;
    if (LSL.battleUI && LSL.battleUI.music) LSL.battleUI.music.stop();
    stopVictoryAudio();
    hideMarketToast();
  }

  function startMarket(){
    const user = LSL.auth.getUser();
    if(LSL.version.isBlocked() || !LSL.auth.isLoggedIn() || !user) return;
    stopVictoryAudio();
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
    market.displayData = null;
    market.animating = false;
    market.pendingData = null;
    market.lastAnimSeq = 0;
    market.battlePanel = 'skills';
    market.currentSkillId = '';
    market.itemLoading = false;
    market.figureLeftKey = '';
    market.figureRightKey = '';
    if (LSL.items && LSL.items.refresh) LSL.items.refresh();
    rootEl.classList.remove('market-battle-mode');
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
    if(!market.active || market.polling || market.acting) return;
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
    stopVictoryAudio();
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
    stopVictoryAudio();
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
    if(!st || market.acting || market.animating) return;
    const match = st.market.match;
    const me = LSL.auth.getUser() ? LSL.auth.getUser().username : '';
    const awaiting = !!(match && (match.awaitingSwitch || []).indexOf(me) !== -1);
    if(!match || match.phase !== 'battle' || !st.inMarket || match.turn !== me || awaiting) return;
    market.currentSkillId = skill;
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
    if(!st || market.acting || market.animating) return;
    const match = st.market.match;
    const me = LSL.auth.getUser() ? LSL.auth.getUser().username : '';
    const awaiting = !!(match && (match.awaitingSwitch || []).indexOf(me) !== -1);
    if(!match || match.phase !== 'battle' || !st.inMarket || (match.turn !== me && !awaiting)) return;
    market.battlePanel = 'skills';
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

  async function useMarketItem(itemId){
    const st = market.state;
    if(!st || market.acting || market.animating) return;
    const match = st.market.match;
    const me = LSL.auth.getUser() ? LSL.auth.getUser().username : '';
    const awaiting = !!(match && (match.awaitingSwitch || []).indexOf(me) !== -1);
    if(!match || match.phase !== 'battle' || !st.inMarket || match.turn !== me || awaiting) return;
    if(LSL.items && LSL.items.getCount && LSL.items.getCount(itemId) <= 0){
      showMarketToast('道具仓库中没有这个道具', true);
      return;
    }
    market.battlePanel = 'item';
    market.acting = true;
    updateBattleControls();
    try {
      const data = await LSL.api.post('/api/market/action', { action: 'item', itemId: itemId }, { token: LSL.auth.getToken() });
      market.acting = false;
      if(data && data.items && LSL.items && LSL.items.applyItemsPayload) LSL.items.applyItemsPayload(data);
      if(market.active) renderMarket(data);
    } catch(err){
      market.acting = false;
      if(handleMarketAuthError(err)) return;
      showMarketToast(err.message || '使用道具失败，请稍后重试', true);
      updateBattleControls();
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

  function marketSideNames(match, me, inMarket) {
    const order = (match && match.order) || [];
    const isParticipant = !!(inMarket && me && order.indexOf(me) >= 0);
    if (isParticipant) {
      const opp = order.find(function (n) { return n !== me; }) || '';
      return { left: me, right: opp, isParticipant: true };
    }
    return {
      left: order[0] || '',
      right: order[1] || order[0] || '',
      isParticipant: false
    };
  }

  function marketSideLabel(sideNames, side) {
    return side === 'left' ? sideNames.left : sideNames.right;
  }

  function cloneMarketMatchForDisplay(match, log) {
    return Object.assign({}, match, {
      log: (log || (match && match.log) || []).slice(),
      animations: []
    });
  }

  function makeMarketDisplayData(data) {
    const copy = Object.assign({}, data);
    copy.market = Object.assign({}, data.market);
    copy.market.match = cloneMarketMatchForDisplay(
      data.market.match,
      data.market.match && data.market.match.log
    );
    return copy;
  }

  function mergeLogList(base, extra) {
    const out = (base || []).slice();
    const seen = {};
    out.forEach(function (item) { if (item && item.id != null) seen[item.id] = true; });
    (extra || []).forEach(function (item) {
      if (!item) return;
      if (item.id != null && seen[item.id]) return;
      if (item.id != null) seen[item.id] = true;
      out.push(item);
    });
    if (out.length > 80) out.splice(0, out.length - 80);
    return out;
  }

  function renderMarketBattleLog(match) {
    if (!ui.battleLog) return;
    const log = (match && match.log) || [];
    if (!log.length) {
      ui.battleLog.innerHTML = '<div class="btl-log-empty">等待对战消息…</div>';
      return;
    }
    ui.battleLog.innerHTML = log.map(function (item) {
      const kind = String(item.kind || 'system').replace(/[^a-z]/g, '');
      return '<div class="btl-log-line kind-' + kind + '">' + escHtml(item.text || '') + '</div>';
    }).join('');
    ui.battleLog.scrollTop = ui.battleLog.scrollHeight;
  }

  function updateMarketSkillPreview(meta, pp, maxPp) {
    if (!ui.currentName) return;
    if (!meta) {
      ui.currentIco.textContent = '✨';
      ui.currentName.textContent = '选择技能';
      ui.currentMeta.textContent = '—';
      return;
    }
    ui.currentIco.textContent = meta.emoji || '✨';
    ui.currentName.textContent = meta.name || '';
    const parts = [];
    if (meta.power != null) parts.push('威力 ' + meta.power);
    if (maxPp) parts.push('PP ' + (pp == null ? maxPp : pp) + '/' + maxPp);
    if (meta.typeLabel) parts.push(meta.typeLabel);
    ui.currentMeta.textContent = parts.join(' · ') || '—';
  }

  function renderMarketSkillPreview(skillIds, ppMap, skillMeta) {
    const list = skillIds || [];
    if (!list.length) { updateMarketSkillPreview(null); return; }
    let sid = market.currentSkillId;
    if (list.indexOf(sid) < 0) {
      sid = list[0];
      market.currentSkillId = sid;
    }
    const meta = (skillMeta || {})[sid] || { name: sid, emoji: '✨', type: 'status', typeLabel: '' };
    const maxPp = Number(meta.pp) || 0;
    const pp = ppMap && ppMap[sid] != null ? Number(ppMap[sid]) : 0;
    updateMarketSkillPreview(meta, pp, maxPp);
  }

  function marketAwaitingMe() {
    const data = market.displayData || market.state;
    const match = data && data.market ? data.market.match : null;
    const me = (data && data.me) || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    return !!(match && match.phase === 'battle' &&
      (match.awaitingSwitch || []).indexOf(me) !== -1);
  }

  function syncMarketPanelUI() {
    if (!ui.skillPanel) return;
    const awaitingMe = marketAwaitingMe();
    const panel = awaitingMe ? 'pets' : (market.battlePanel || 'skills');
    ui.skillPanel.classList.toggle('hidden', panel !== 'skills');
    ui.itemPanel.classList.toggle('hidden', panel !== 'item');
    ui.petPanel.classList.toggle('hidden', panel !== 'pets');
    (ui.cmdButtons || []).forEach(function (btn) {
      const cmd = btn.getAttribute('data-market-command');
      const activeCmd = panel === 'pets' ? 'pet' : panel;
      btn.classList.toggle('active', cmd === activeCmd);
      if (cmd === 'fight' || cmd === 'item') btn.disabled = awaitingMe;
    });
    if (awaitingMe) {
      ui.panelTitle.textContent = '🐣 请选择下一只囧哥登场';
      ui.panelHint.textContent = '当前囧哥已经倒下，选择一只存活的囧哥继续战斗';
    } else if (panel === 'skills') {
      ui.panelTitle.textContent = '⚔️ 选择技能';
      ui.panelHint.textContent = '点击技能立即释放 · 超时自动随机释放';
    } else if (panel === 'item') {
      ui.panelTitle.textContent = '🎒 道具';
      ui.panelHint.textContent = '使用道具消耗本回合行动，本回合无法使用技能';
    } else {
      ui.panelTitle.textContent = '🐣 精灵 · 切换囧哥';
      ui.panelHint.textContent = '主动切换消耗本回合行动';
    }
  }

  function setMarketPanel(panel) {
    if (marketAwaitingMe() && panel !== 'pets') return;
    market.battlePanel = panel;
    syncMarketPanelUI();
    if (panel === 'item' && LSL.items && LSL.items.refresh) {
      LSL.items.refresh().then(function () {
        if (market.active && market.battlePanel === 'item') {
          renderMarketBattle(market.displayData || market.state);
        }
      });
    }
    if (panel === 'pets' || panel === 'item') renderMarketBattle(market.displayData || market.state);
  }

  function renderBattleSkills(skillIds, ppMap, skillMeta, options) {
    options = options || {};
    const list = (skillIds || []).slice();
    const pp = ppMap || {};
    const metaMap = skillMeta || {};
    const canAct = !!options.canAct;
    const finished = !!options.finished;
    if (!ui.battleSkills) return;
    if (!list.length) {
      ui.battleSkills.style.setProperty('--skill-cols', '1');
      ui.battleSkills.innerHTML = '<div class="btl-empty-panel" style="grid-column:1/-1"><b>' +
        (options.emptyTitle || '没有可用技能') + '</b><small>' +
        escHtml(options.emptySub || '') + '</small></div>';
      updateMarketSkillPreview(null);
      return;
    }
    if (market.currentSkillId && list.indexOf(market.currentSkillId) < 0) {
      market.currentSkillId = '';
    }
    if (!market.currentSkillId) market.currentSkillId = list[0];
    ui.battleSkills.style.setProperty('--skill-cols', String(Math.min(4, Math.max(1, list.length))));
    ui.battleSkills.innerHTML = list.map(function (id) {
      const meta = metaMap[id] || { name: id, emoji: '✨', short: '', pp: 0, type: 'status', typeLabel: '', power: null, description: '' };
      const left = Number(pp[id]) || 0;
      const typeCls = ['physical', 'special', 'status'].indexOf(meta.type) >= 0 ? meta.type : 'status';
      const disabled = !canAct || left <= 0 || finished;
      const powerText = meta.power != null ? String(meta.power) : '—';
      return '<button type="button" class="btl-skill-card ' + typeCls +
        (market.currentSkillId === id ? ' current' : '') + '"' +
        ' data-skill="' + escHtml(id) + '" data-pp="' + left + '"' +
        ' title="' + escHtml(meta.description || meta.short || '') + '"' +
        (disabled ? ' disabled' : '') + '>' +
        '<div class="btl-skill-top">' +
          '<span class="btl-skill-ico">' + escHtml(meta.emoji || '✨') + '</span>' +
          '<span class="btl-skill-name">' + escHtml(meta.name || id) + '</span>' +
          '<span class="btl-skill-type">' + escHtml(meta.typeLabel || '') + '</span>' +
        '</div>' +
        '<div class="btl-skill-stats"><span>PP <b>' + left + '/' + (Number(meta.pp) || 0) + '</b></span>' +
          '<span>威力 <b>' + escHtml(powerText) + '</b></span></div>' +
        '<div class="btl-skill-desc">' + escHtml(meta.short || meta.description || '') + '</div>' +
        '</button>';
    }).join('');
    renderMarketSkillPreview(list, pp, metaMap);
  }

  function renderMarketItems(isParticipant, canAct, finished) {
    if (!ui.battleItems) return;
    if (!isParticipant) {
      ui.battleItems.innerHTML = '<div class="btl-item-empty"><b>👀 观战中</b><small>观战视角不能使用道具</small></div>';
      return;
    }
    const items = (LSL.items && LSL.items.getItems) ? LSL.items.getItems().filter(item => item.usage === "battle") : [];
    if (!items.length) {
      ui.battleItems.innerHTML = '<div class="btl-item-empty"><b>🎒 正在加载道具…</b><small>请稍候，或前往大厅「道具商店」购买</small></div>';
      if (!market.itemLoading && LSL.items && LSL.items.refresh && !LSL.items.isLoaded()) {
        market.itemLoading = true;
        LSL.items.refresh().then(function () {
          market.itemLoading = false;
          if (market.active) renderMarketBattle(market.displayData || market.state);
        });
      }
      return;
    }
    ui.battleItems.innerHTML = items.map(function (item) {
      const count = Number(item.count) || 0;
      const disabled = !canAct || count <= 0 || finished;
      const label = count > 0 ? '使用' : '无库存';
      return '<div class="btl-item-card">' +
        '<span class="btl-item-ico">' + escHtml(item.emoji || '🧪') + '</span>' +
        '<span class="btl-item-info"><b>' + escHtml(item.name || '') + ' ×' + count + '</b>' +
          '<small>' + escHtml(item.short || item.description || '') + '（消耗本回合行动）</small></span>' +
        '<button type="button" class="btl-item-use" data-use-item="' + escHtml(item.id) + '"' +
          ' data-count="' + count + '"' + (disabled ? ' disabled' : '') + '>' + label + '</button>' +
      '</div>';
    }).join('');
  }

  function renderBattleTeam(match, me, isParticipant, data, canSwitch, finished) {
    if (!ui.battleSwitch) return;
    const team = (isParticipant && match.team && match.team[me]) ? match.team[me] : [];
    if (!isParticipant) {
      ui.battleSwitch.innerHTML = '<div class="btl-empty-panel" style="grid-column:1/-1"><b>👀 观战中</b><small>只能在观战视角查看对局</small></div>';
      return;
    }
    if (!team.length) {
      ui.battleSwitch.innerHTML = '<div class="btl-empty-panel" style="grid-column:1/-1"><b>没有可出战的囧哥</b></div>';
      return;
    }
    const elems = elementMetaMap(data);
    ui.battleSwitch.innerHTML = team.map(function (pet) {
      const el = elementOf(elems, pet.element);
      const active = !!(match.activePet && match.activePet[me] === pet.id);
      const alive = pet.alive !== false && Number(pet.hp) > 0;
      const disabled = !canSwitch || finished || active || !alive;
      const hpMax = Number(pet.maxHp) || 1;
      const hpPct = Math.max(0, Math.min(100, Number(pet.hp) / hpMax * 100));
      return '<button type="button" class="btl-pet-card' + (active ? ' active' : '') + (alive ? '' : ' dead') + '"' +
        ' data-pet-switch="' + escHtml(pet.id) + '"' +
        ' data-active="' + (active ? '1' : '0') + '" data-alive="' + (alive ? '1' : '0') + '"' +
        (disabled ? ' disabled' : '') + '>' +
        '<span class="btl-pet-ico">' + escHtml(el.emoji || '❓') + '</span>' +
        '<span class="btl-pet-info"><b>' + escHtml(pet.name || '囧哥') + '</b>' +
          '<small>' + (Number(pet.level) || 1) + '级 · ' + (active ? '当前出战' : (alive ? ('HP ' + pet.hp + '/' + pet.maxHp) : '已倒下')) + '</small>' +
          '<span class="btl-pet-hp"><i style="width:' + hpPct.toFixed(1) + '%"></i></span></span>' +
        '</button>';
    }).join('');
  }

  function renderMarket(data) {
    market.state = data;
    syncMarketGamePresence(data);
    const m = data.market;
    const me = data.me || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    ui.marketMeName.textContent = me;
    const match = m.match;
    const showBattle = !!(match && (data.inMarket || m.isFull));
    rootEl.classList.toggle('market-battle-mode', showBattle);
    ui.marketRoom.classList.toggle('hidden', showBattle);
    ui.marketBattle.classList.toggle('hidden', !showBattle);
    if (showBattle && match && match.phase === 'battle') {
      if (LSL.battleUI && LSL.battleUI.music) LSL.battleUI.music.start();
    } else if (LSL.battleUI && LSL.battleUI.music) {
      LSL.battleUI.music.stop();
    }
    if (showBattle) {
      handleMarketBattleData(data);
    } else {
      stopVictoryAudio();
      market.displayData = null;
      market.animating = false;
      market.pendingData = null;
      market.lastAnimSeq = 0;
      market.battlePanel = 'skills';
      market.currentSkillId = '';
      market.figureLeftKey = '';
      market.figureRightKey = '';
      ui.battleResult.classList.add('hidden');
      renderMarketRoomView(data);
    }
  }

  function renderMarketRoomView(data){
    const m = data.market;
    const me = data.me || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    const players = m.players || [];
    stopVictoryAudio();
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

  function elementMetaMap(data) {
    const map = {};
    const list = (data && data.elementMeta && data.elementMeta.elements) || [];
    list.forEach(function (item) { if (item && item.id) map[item.id] = item; });
    return map;
  }

  function elementOf(map, elementId) {
    return map[elementId] || { id: elementId || '', label: '', emoji: '❓', counters: [] };
  }

  function isMarketParticipant(data) {
    const match = data && data.market ? data.market.match : null;
    const me = data && data.me;
    return !!(data && data.inMarket && match && match.order && match.order.indexOf(me) >= 0);
  }

  function renderMarketBattle(data) {
    data = data || market.displayData || market.state;
    if (!data || !data.market || !data.market.match) return;
    const match = data.market.match;
    const me = data.me || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    const inMarket = !!data.inMarket;
    const isParticipant = inMarket && (match.order || []).indexOf(me) >= 0;
    const isSpectator = !isParticipant;
    const finished = match.phase === 'finished';
    const sideNames = marketSideNames(match, me, inMarket);
    const elems = elementMetaMap(data);
    const matchTitles = match.titles || {};
    const awaitingList = match.awaitingSwitch || [];
    const awaitingMe = !!(isParticipant && awaitingList.indexOf(me) !== -1);
    const awaitingName = awaitingList.length ? awaitingList[0] : '';
    const awaitingOther = !!(isParticipant && awaitingName && awaitingName !== me);
    const canAct = !!(isParticipant && !finished && !market.acting && !market.animating &&
      !awaitingList.length && match.turn === me);
    const canSwitch = !!(isParticipant && !finished && !market.acting && !market.animating &&
      (awaitingMe || (!awaitingList.length && match.turn === me)));

    function fillSideHud(side, name) {
      const stat = (match.stats && match.stats[name]) || {
        hp: 0, maxHp: 150, level: 1, atk: 80, def: 80, spa: 100, spd: 90, spe: 100,
        stages: {}, effects: {}, petName: '囧哥', element: '', alive: false
      };
      const isLeft = side === 'left';
      const el = elementOf(elems, stat.element);
      const prefix = isLeft ? 'left' : 'right';
      const uiStart = isLeft ? ui.left : ui.right;
      uiStart.avatar.textContent = stat.element ? (el.emoji || '❓') : firstChar(name || '?');
      uiStart.lv.textContent = 'Lv.' + (Number(stat.level) || 1);
      const nameText = name || '—';
      const thin = (stat.petName || '囧哥') + (el.label ? ' · ' + el.label : '') + (name === me ? ' · 你' : '');
      uiStart.name.innerHTML = escHtml(nameText) + '<span class="btl-thin">' + escHtml(thin) + '</span>';
      uiStart.title.innerHTML = LSL.util.titleBadge ? LSL.util.titleBadge(matchTitles[name]) : '';
      const hp = Math.max(0, Number(stat.hp) || 0);
      const maxHp = Number(stat.maxHp) || 1;
      const pct = Math.max(0, Math.min(100, hp / maxHp * 100));
      uiStart.hpFill.style.width = pct.toFixed(1) + '%';
      uiStart.hpFill.classList.toggle('low', pct <= 35);
      uiStart.hpText.textContent = hp + ' / ' + maxHp;
      uiStart.stats.innerHTML = LSL.battleUI.statChipsHtml(stat, stat.stages || {});
      const chips = [];
      const eff = stat.effects || {};
      if (eff.guaranteedCrit) chips.push(LSL.battleUI.statusChip('💥 必定暴击', 'red'));
      if (Number(eff.specialHalfTurns) > 0) chips.push(LSL.battleUI.statusChip('✨ 特攻减半 ' + eff.specialHalfTurns, 'blue'));
      if (Number(eff.physicalHalfTurns) > 0) chips.push(LSL.battleUI.statusChip('⚔️ 物攻减半 ' + eff.physicalHalfTurns, 'blue'));
      if (Number(eff.regenTurns) > 0) chips.push(LSL.battleUI.statusChip('💚 喘息回复 ' + eff.regenTurns, 'green'));
      if (Number(eff.dotTurns) > 0) chips.push(LSL.battleUI.statusChip('🌬️ 逆风尿 ' + eff.dotTurns, 'purple'));
      if (Number(eff.buffBlockTurns) > 0) chips.push(LSL.battleUI.statusChip('🚫 无法强化 ' + eff.buffBlockTurns + ' 回合', 'purple'));
      if (finished && match.winner === name) chips.push(LSL.battleUI.statusChip('🏆 本局获胜', 'green'));
      if (hp <= 0) chips.push(LSL.battleUI.statusChip('💀 已倒下', 'red'));
      uiStart.status.innerHTML = chips.join('');
      const figKey = [name, stat.petId || stat.petName || '', stat.element || '', stat.level || 1].join('|');
      if (market['figure' + (isLeft ? 'Left' : 'Right') + 'Key'] !== figKey) {
        market['figure' + (isLeft ? 'Left' : 'Right') + 'Key'] = figKey;
        uiStart.figure.innerHTML = LSL.battleUI.spriteHtml({
          element: stat.element,
          name: stat.petName || name || '囧哥',
          kind: 'pet',
          side: side
        });
      }
      const spriteEl = uiStart.figure.querySelector('.btl-sprite');
      if (spriteEl) spriteEl.classList.toggle('is-fainted', hp <= 0);
    }

    fillSideHud('left', sideNames.left);
    fillSideHud('right', sideNames.right);

    ui.battleRound.textContent = finished ? '对局结束' : ('第 ' + match.round + ' 回合');
    ui.battleLogRound.textContent = finished ? '对局结束' : ('第 ' + match.round + ' 回合');
    if (finished) {
      ui.battleTurn.textContent = match.winner ? (match.winner + ' 获胜！') : '对局结束';
      ui.battleTurn.className = 'btl-turn-text';
    } else if (market.animating || market.acting) {
      ui.battleTurn.textContent = '⏳ 行动结算中…';
      ui.battleTurn.className = 'btl-turn-text';
    } else if (awaitingMe) {
      ui.battleTurn.textContent = '🐣 请选择下一只囧哥登场';
      ui.battleTurn.className = 'btl-turn-text mine';
    } else if (awaitingOther) {
      ui.battleTurn.textContent = '等待 ' + awaitingName + ' 选择下一只囧哥…';
      ui.battleTurn.className = 'btl-turn-text enemy';
    } else if (isSpectator) {
      ui.battleTurn.textContent = awaitingName
        ? ('👀 观战中 · ' + awaitingName + ' 正在选择下一只囧哥')
        : ('👀 观战中 · 轮到 ' + (match.turn || '选手'));
      ui.battleTurn.className = 'btl-turn-text';
    } else if (match.turn === me) {
      ui.battleTurn.textContent = '⚡ 轮到你出手！';
      ui.battleTurn.className = 'btl-turn-text mine';
    } else {
      ui.battleTurn.textContent = '等待 ' + (match.turn || '对手') + ' 出手…';
      ui.battleTurn.className = 'btl-turn-text enemy';
    }
    const subParts = [];
    if (sideNames.left) subParts.push(sideNames.left);
    if (sideNames.right) subParts.push(sideNames.right);
    ui.battleSub.textContent = (isSpectator ? '观战席 · ' : '') + subParts.join(' vs ') +
      (match.phase === 'battle' ? '' : ' · 对局结束');

    ui.battleTimerBox.classList.toggle('hidden', finished);
    if (!finished) {
      const turnKey = (match.turn || '') + ':' + match.round;
      if (market.turnKey !== turnKey) {
        market.turnKey = turnKey;
        market.timeoutPolled = false;
      }
      market.anchorAt = performance.now();
      market.anchorLeft = Number(match.turnLeft != null ? match.turnLeft : match.turnTimeLeft) || 0;
    }

    renderMarketBattleLog(match);

    const mySkills = (isParticipant && match.skills && match.skills[me]) ? match.skills[me] : [];
    const myState = (isParticipant && match.stats && match.stats[me]) ? match.stats[me] : {};
    if (isSpectator) {
      renderBattleSkills([], {}, data.skillMeta || {}, {
        canAct: false,
        finished: finished,
        emptyTitle: '👀 观战中',
        emptySub: '人满了，你只能看着'
      });
    } else {
      renderBattleSkills(mySkills, myState.pp || {}, data.skillMeta || {}, {
        canAct: canAct,
        finished: finished,
        emptyTitle: '没有可用技能',
        emptySub: '请检查这只囧哥的携带技能'
      });
    }
    renderBattleTeam(match, me, isParticipant, data, canSwitch, finished);
    renderMarketItems(isParticipant, canAct, finished);

    ui.battleControls.classList.toggle('hidden', finished);
    if (finished) {
      ui.battleTimerBox.classList.add('hidden');
    }
    syncMarketPanelUI();
    if (!finished) {
      ui.battleResult.classList.add('hidden');
      stopVictoryAudio();
    }
  }

  function captureMarketSides() {
    const data = market.displayData;
    if (!data || !data.market || !data.market.match) return null;
    const match = data.market.match;
    const me = data.me || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    const sideNames = marketSideNames(match, me, data.inMarket);
    const sideInfo = function (name) {
      const stat = (match.stats && match.stats[name]) || {};
      const roster = {};
      const rows = (match.team && match.team[name]) || [];
      rows.forEach(function (pet) {
        if (pet && pet.id != null) roster[String(pet.id)] = Number(pet.hp) || 0;
      });
      return {
        hp: Number(stat.hp) || 0,
        maxHp: Number(stat.maxHp) || 0,
        stages: stat.stages || {},
        petKey: String(stat.petId || stat.petName || name || ''),
        roster: roster
      };
    };
    return { left: sideInfo(sideNames.left), right: sideInfo(sideNames.right) };
  }

  function mergeMarketFrameState(frameState) {
    if (!market.displayData || !frameState) return;
    const current = market.displayData.market.match;
    market.displayData.market.match = Object.assign({}, current, frameState, {
      log: (current.log || []).slice(),
      animations: [],
      titles: current.titles || {}
    });
  }

  function appendMarketDisplayLogs(logs) {
    if (!market.displayData || !logs || !logs.length) return;
    const current = market.displayData.market.match;
    current.log = mergeLogList(current.log, logs);
  }

  function resetMarketBattleDisplay(data) {
    market.displayData = makeMarketDisplayData(data);
    const match = data.market.match;
    market.lastAnimSeq = Number(match.animSeq) || 0;
    market.battlePanel = 'skills';
    market.currentSkillId = '';
    market.figureLeftKey = '';
    market.figureRightKey = '';
    market.pendingData = null;
    market.animating = false;
    if (match.phase !== 'finished') stopVictoryAudio();
    ui.battleResult.classList.add('hidden');
    renderMarketBattle(market.displayData);
  }

  async function playMarketAnimations(data, frames) {
    stopVictoryAudio();
    market.animating = true;
    market.pendingData = null;
    const match = data.market.match;
    let maxSeq = market.lastAnimSeq;
    frames.forEach(function (f) { maxSeq = Math.max(maxSeq, Number(f.seq) || 0); });
    market.lastAnimSeq = maxSeq;
    market.currentSkillId = '';
    renderMarketBattle(market.displayData);
    const sideNames = marketSideNames(match, data.me, data.inMarket);
    await LSL.battleUI.playTimeline({
      frames: frames,
      root: ui.btlScene,
      leftFigure: ui.leftFigure,
      rightFigure: ui.rightFigure,
      bannerEl: ui.battleBanner,
      floatLayer: ui.floatLayer,
      speed: 1,
      isAlive: function () { return !!market.active; },
      sideOf: function (frame) {
        if (frame.actor === sideNames.left) return 'left';
        if (frame.actor === sideNames.right) return 'right';
        return 'system';
      },
      actorLabel: function (frame, side) {
        if (side === 'left') return sideNames.left || '选手';
        if (side === 'right') return sideNames.right || '对手';
        return frame.actor || '';
      },
      skillMetaOf: function (frame) {
        const meta = (data.skillMeta || {})[frame.skillId];
        if (meta) return meta;
        return {
          name: frame.skillName || frame.skillId || '',
          emoji: '✨',
          type: 'status',
          typeLabel: '',
          power: null,
          pp: 0,
          short: '',
          description: ''
        };
      },
      capture: captureMarketSides,
      applyState: function (frameState) {
        mergeMarketFrameState(frameState);
        renderMarketBattle(market.displayData);
      },
      appendLogs: function (logs) {
        appendMarketDisplayLogs(logs);
        renderMarketBattle(market.displayData);
      }
    });
    market.animating = false;
    if (!market.active) return;
    market.lastAnimSeq = Math.max(market.lastAnimSeq, Number(match.animSeq) || 0);
    market.displayData = makeMarketDisplayData(data);
    market.currentSkillId = '';
    renderMarketBattle(market.displayData);
    if (data.market.match.phase === 'finished') {
      renderBattleResult(data, isMarketParticipant(data));
    } else {
      ui.battleResult.classList.add('hidden');
      stopVictoryAudio();
    }
    if (market.pendingData) {
      const pending = market.pendingData;
      market.pendingData = null;
      handleMarketBattleData(pending);
    }
  }

  function handleMarketBattleData(data) {
    const match = data && data.market ? data.market.match : null;
    if (!match) return;
    if (market.animating) {
      market.pendingData = data;
      return;
    }
    const prevMatch = market.displayData && market.displayData.market
      ? market.displayData.market.match : null;
    const isNewBattle = !prevMatch || prevMatch.phase !== 'battle' ||
      (Number(match.animSeq) || 0) < market.lastAnimSeq;
    if (isNewBattle) {
      resetMarketBattleDisplay(data);
      if (match.phase === 'finished') {
        renderBattleResult(data, isMarketParticipant(data));
      }
      return;
    }
    const frames = (match.animations || []).filter(function (f) {
      return (Number(f.seq) || 0) > market.lastAnimSeq;
    });
    if (frames.length) {
      playMarketAnimations(data, frames);
      return;
    }
    market.displayData = makeMarketDisplayData(data);
    market.lastAnimSeq = Number(match.animSeq) || market.lastAnimSeq;
    renderMarketBattle(market.displayData);
    if (match.phase === 'finished') {
      renderBattleResult(data, isMarketParticipant(data));
    } else {
      ui.battleResult.classList.add('hidden');
      stopVictoryAudio();
    }
  }

  function updateBattleControls() {
    const st = market.displayData || market.state;
    const match = st && st.market ? st.market.match : null;
    if (!match) return;
    const me = LSL.auth.getUser() ? LSL.auth.getUser().username : '';
    const inMarket = !!st.inMarket;
    const awaitingList = match.awaitingSwitch || [];
    const awaitingMe = !!(inMarket && awaitingList.indexOf(me) !== -1);
    const myTurn = !!(inMarket && match.phase === 'battle' && match.turn === me);
    const canAct = myTurn && !market.acting && !market.animating && !awaitingList.length;
    const canSwitch = !market.acting && !market.animating &&
      (awaitingMe || (myTurn && !awaitingList.length));
    if (ui.battleSkills) {
      ui.battleSkills.querySelectorAll('.btl-skill-card').forEach(function (btn) {
        const pp = Number(btn.getAttribute('data-pp'));
        btn.disabled = !canAct || !(pp > 0);
      });
    }
    if (ui.battleSwitch) {
      ui.battleSwitch.querySelectorAll('.btl-pet-card').forEach(function (btn) {
        const isActive = btn.getAttribute('data-active') === '1';
        const alive = btn.getAttribute('data-alive') === '1';
        btn.disabled = !canSwitch || isActive || !alive;
      });
    }
    if (ui.battleItems) {
      ui.battleItems.querySelectorAll('[data-use-item]').forEach(function (btn) {
        const count = Number(btn.getAttribute('data-count')) || 0;
        btn.disabled = !canAct || count <= 0;
      });
    }
  }

  function updateBattleCountdown() {
    if (!market.active) return;
    const st = market.state;
    const match = st && st.market ? st.market.match : null;
    if (!match || match.phase !== 'battle') return;
    const total = Number(match.turnSeconds) || 15;
    const left = Math.max(0, (Number(market.anchorLeft) || 0) - (performance.now() - market.anchorAt) / 1000);
    const urgent = left <= 3.0;
    if (ui.battleTimerText) ui.battleTimerText.textContent = left.toFixed(1);
    if (ui.battleTimerFill) {
      ui.battleTimerFill.style.width = clamp(left / total * 100, 0, 100).toFixed(1) + '%';
      ui.battleTimerFill.classList.toggle('urgent', urgent);
    }
    if (ui.battleTimerTextBox) ui.battleTimerTextBox.classList.toggle('urgent', urgent);
    if (left <= 0 && !market.timeoutPolled) {
      market.timeoutPolled = true;
      pollMarket();
    }
  }

  function renderBattleResult(data, isParticipant) {
    const match = data.market.match;
    const me = data.me || (LSL.auth.getUser() ? LSL.auth.getUser().username : '');
    const won = match.winner === me;
    const card = ui.battleResultCard;
    if (isParticipant && won) startVictoryAudio();
    else stopVictoryAudio();
    ui.battleResult.classList.remove('hidden');
    card.classList.toggle('lose', isParticipant && !won);
    ui.btnBattleAgain.disabled = false;
    if (isParticipant) {
      ui.battleResultEmoji.textContent = won ? '🏆' : '💔';
      ui.battleResultTitle.textContent = won ? '胜利！' : '惜败…';
      if (won) {
        ui.battleResultSub.textContent = match.awarded ? ('获得 ' + match.reward + ' 积分，已计入累计积分！') : '本局获胜！';
        ui.battleResultReason.textContent = '获胜原因：' + (match.reason || '击败了对手');
      } else {
        ui.battleResultSub.textContent = match.winner + ' 获胜' + (match.awarded ? ('，获得 ' + match.reward + ' 积分') : '');
        ui.battleResultReason.textContent = '落败原因：' + (match.reason || '对手更胜一筹');
      }
      ui.battleResultActions.classList.remove('hidden');
      ui.btnBattleAgain.classList.remove('hidden');
      ui.btnBattleLeaveResult.textContent = '离开农贸市场';
      ui.battleResultWait.classList.add('hidden');
    } else {
      ui.battleResultEmoji.textContent = '👀';
      ui.battleResultTitle.textContent = match.winner ? (match.winner + ' 获胜') : '对局结束';
      ui.battleResultSub.textContent = '人满了，你只能看着 · 本局已结束';
      ui.battleResultReason.textContent = match.reason ? ('获胜原因：' + match.reason) : '';
      ui.battleResultActions.classList.remove('hidden');
      ui.btnBattleAgain.classList.add('hidden');
      ui.btnBattleLeaveResult.textContent = '返回大厅';
      ui.battleResultWait.textContent = '可以留在观战等待下一局开始，或点击下方按钮返回大厅。';
      ui.battleResultWait.classList.remove('hidden');
    }
    if (!market.accountRefreshed && match.phase === 'finished') {
      market.accountRefreshed = true;
      LSL.auth.refresh();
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

        <!-- 对战 / 结算 / 旁观（赛尔号风格重制） -->
        <div id="marketBattle" class="market-battle hidden">
          <div class="btl-scene" id="marketBtlScene">
            <div class="btl-topbar">
              <div class="btl-hud btl-hud-left">
                <div class="btl-avatar-frame">
                  <div class="btl-avatar" id="marketLeftAvatar">🐣</div>
                  <span class="btl-lv-badge" id="marketLeftLv">Lv.1</span>
                </div>
                <div class="btl-hud-main">
                  <div class="btl-hud-name-wrap">
                    <div class="btl-name" id="marketLeftName">—</div>
                    <div class="btl-hud-title" id="marketLeftTitle"></div>
                  </div>
                  <div class="btl-hpbar">
                    <div class="btl-hp-fill player" id="marketLeftHpFill"></div>
                    <span class="btl-hp-text" id="marketLeftHpText">0 / 0</span>
                  </div>
                  <div class="btl-stat-chips" id="marketLeftStats"></div>
                  <div class="btl-status-row" id="marketLeftStatus"></div>
                </div>
              </div>
              <div class="btl-topcenter">
                <div class="btl-round-badge" id="marketBattleRound">第 1 回合</div>
                <div class="btl-turn-text" id="marketBattleTurn">—</div>
                <div class="btl-turn-sub" id="marketBattleSub">—</div>
                <div class="btl-timer" id="marketTimerBox">
                  <div class="btl-timer-track"><div class="btl-timer-fill" id="marketTimerFill"></div></div>
                  <div class="btl-timer-text" id="marketTimerTextBox"><span id="marketTimerText">15.0</span><small>s</small></div>
                </div>
              </div>
              <div class="btl-hud btl-hud-right">
                <div class="btl-avatar-frame">
                  <div class="btl-avatar" id="marketRightAvatar">🐣</div>
                  <span class="btl-lv-badge" id="marketRightLv">Lv.1</span>
                </div>
                <div class="btl-hud-main">
                  <div class="btl-hud-name-wrap">
                    <div class="btl-name" id="marketRightName">—</div>
                    <div class="btl-hud-title" id="marketRightTitle"></div>
                  </div>
                  <div class="btl-hpbar">
                    <div class="btl-hp-fill" id="marketRightHpFill"></div>
                    <span class="btl-hp-text" id="marketRightHpText">0 / 0</span>
                  </div>
                  <div class="btl-stat-chips" id="marketRightStats"></div>
                  <div class="btl-status-row" id="marketRightStatus"></div>
                </div>
              </div>
            </div>

            <div class="btl-arena">
              <div class="btl-side left">
                <div class="btl-side-base"></div>
                <div class="btl-figure" id="marketLeftFigure"></div>
              </div>
              <div class="btl-log-wrap">
                <div class="btl-log-head"><span>⚔️ 战报</span><span id="marketLogRound">第 1 回合</span></div>
                <div class="btl-log" id="marketBattleLog"></div>
              </div>
              <div class="btl-side right">
                <div class="btl-side-base"></div>
                <div class="btl-figure" id="marketRightFigure"></div>
              </div>
            </div>

            <div class="btl-bottom" id="marketBattleControls">
              <div class="btl-command-main">
                <div class="btl-current-skill" id="marketCurrentSkill">
                  <span class="btl-current-ico" id="marketCurrentIco">✨</span>
                  <span class="btl-current-name" id="marketCurrentName">选择技能</span>
                  <span class="btl-current-meta" id="marketCurrentMeta">—</span>
                </div>
                <div class="btl-command-body">
                  <div class="btl-panel-head">
                    <span id="marketPanelTitle">⚔️ 选择技能</span>
                    <small id="marketPanelHint">点击技能立即释放</small>
                  </div>
                  <div class="btl-panel" id="marketSkillPanel">
                    <div class="btl-skill-grid" id="marketBattleSkills"></div>
                  </div>
                  <div class="btl-panel hidden" id="marketItemPanel">
                    <div class="btl-item-grid" id="marketBattleItems"></div>
                  </div>
                  <div class="btl-panel hidden" id="marketPetPanel">
                    <div class="btl-pet-grid" id="marketBattleSwitch"></div>
                  </div>
                </div>
              </div>
              <div class="btl-cmd-grid">
                <button type="button" class="btl-cmd-btn active" data-market-command="fight">⚔️ 战斗<small>选择技能</small></button>
                <button type="button" class="btl-cmd-btn item" data-market-command="item">🎒 道具<small>PP药水</small></button>
                <button type="button" class="btl-cmd-btn pet" data-market-command="pet">🐣 精灵<small>切换囧哥</small></button>
                <button type="button" class="btl-cmd-btn run" data-market-command="run">🏃 逃跑<small>离开农贸市场</small></button>
              </div>
            </div>

            <div class="btl-skill-banner" id="marketBattleBanner"></div>
            <div class="btl-float-layer" id="marketFloatLayer"></div>

            <div id="battleResult" class="battle-result btl-result-overlay hidden">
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
      btlScene: $('#marketBtlScene'),
      left: {
        avatar: $('#marketLeftAvatar'), lv: $('#marketLeftLv'), name: $('#marketLeftName'), title: $('#marketLeftTitle'),
        hpFill: $('#marketLeftHpFill'), hpText: $('#marketLeftHpText'), stats: $('#marketLeftStats'), status: $('#marketLeftStatus'),
        figure: $('#marketLeftFigure')
      },
      right: {
        avatar: $('#marketRightAvatar'), lv: $('#marketRightLv'), name: $('#marketRightName'), title: $('#marketRightTitle'),
        hpFill: $('#marketRightHpFill'), hpText: $('#marketRightHpText'), stats: $('#marketRightStats'), status: $('#marketRightStatus'),
        figure: $('#marketRightFigure')
      },
      leftFigure: $('#marketLeftFigure'), rightFigure: $('#marketRightFigure'),
      battleRound: $('#marketBattleRound'), battleTurn: $('#marketBattleTurn'), battleSub: $('#marketBattleSub'),
      battleTimerBox: $('#marketTimerBox'), battleTimerTextBox: $('#marketTimerTextBox'),
      battleTimerText: $('#marketTimerText'), battleTimerFill: $('#marketTimerFill'),
      battleLogRound: $('#marketLogRound'), battleLog: $('#marketBattleLog'),
      battleControls: $('#marketBattleControls'),
      currentIco: $('#marketCurrentIco'), currentName: $('#marketCurrentName'), currentMeta: $('#marketCurrentMeta'),
      panelTitle: $('#marketPanelTitle'), panelHint: $('#marketPanelHint'),
      skillPanel: $('#marketSkillPanel'), itemPanel: $('#marketItemPanel'), petPanel: $('#marketPetPanel'),
      battleSkills: $('#marketBattleSkills'), battleSwitch: $('#marketBattleSwitch'),
      battleItems: $('#marketBattleItems'),
      battleBanner: $('#marketBattleBanner'), floatLayer: $('#marketFloatLayer'),
      cmdButtons: Array.prototype.slice.call(rootEl.querySelectorAll('[data-market-command]')),
      battleResult: $('#battleResult'), battleResultCard: $('#battleResultCard'), battleResultEmoji: $('#battleResultEmoji'),
      battleResultTitle: $('#battleResultTitle'), battleResultSub: $('#battleResultSub'), battleResultReason: $('#battleResultReason'),
      battleResultActions: $('#battleResultActions'), btnBattleAgain: $('#btnBattleAgain'),
      btnBattleLeaveResult: $('#btnBattleLeaveResult'), battleResultWait: $('#battleResultWait'),
    };
  }

  function bindMarketEvents(){
    ui.btnMarketBack.addEventListener('click', () => { playClick(); leaveMarketAndGoLobby(); });
    ui.btnBattleLeaveResult.addEventListener('click', () => { playClick(); leaveMarketAndGoLobby(); });
    rootEl.querySelector('.btl-cmd-grid').addEventListener('click', (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('[data-market-command]') : null;
      if(!btn || btn.disabled) return;
      playClick();
      const cmd = btn.getAttribute('data-market-command');
      if(cmd === 'fight') setMarketPanel('skills');
      else if(cmd === 'item') setMarketPanel('item');
      else if(cmd === 'pet') setMarketPanel('pets');
      else if(cmd === 'run') leaveMarketAndGoLobby();
    });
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
    ui.battleSkills.addEventListener('mouseover', (e) => {
      const card = e.target && e.target.closest ? e.target.closest('[data-skill]') : null;
      if(!card || card.disabled) return;
      const data = market.displayData || market.state;
      const match = data && data.market ? data.market.match : null;
      const me = data ? data.me : '';
      if(!match || !data.skillMeta) return;
      const sid = card.getAttribute('data-skill');
      const stat = (match.stats && match.stats[me]) || {};
      const meta = data.skillMeta[sid];
      if(!meta) return;
      const pp = stat.pp && stat.pp[sid] != null ? Number(stat.pp[sid]) : 0;
      updateMarketSkillPreview(meta, pp, Number(meta.pp) || 0);
    });
    ui.battleSkills.addEventListener('click', (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('[data-skill]') : null;
      if(!btn || btn.disabled) return;
      playClick();
      useMarketSkill(btn.getAttribute('data-skill'));
    });
    ui.battleSwitch.addEventListener('click', (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('[data-pet-switch]') : null;
      if(!btn || btn.disabled) return;
      playClick();
      useMarketSwitch(btn.getAttribute('data-pet-switch'));
    });
    ui.battleItems.addEventListener('click', (e) => {
      const btn = e.target && e.target.closest ? e.target.closest('[data-use-item]') : null;
      if(!btn || btn.disabled) return;
      playClick();
      useMarketItem(btn.getAttribute('data-use-item'));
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
