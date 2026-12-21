/* 子游戏模块：流水之殇（类似赛尔号 SPT BOSS 挑战的关卡制玩法）
 *
 * 当前流程：
 *   关卡选择页（8 个关卡按顺序排列） → 选择关卡加载详情并播放背景对话 →
 *   对话结束/跳过后交互选择「进入战斗」或「暂不挑战」 → 进入预留战斗界面。
 *
 * 服务端接口（app/games/liushui_zhishang.py）：
 *   GET  /api/liushui_zhishang/stages
 *   GET  /api/liushui_zhishang/stage?stageId=...
 *   POST /api/liushui_zhishang/battle/start  {"stageId": "..."}  预留战斗入口
 *
 * 预留后续开发：
 *   - 战斗规则/接口继续写入 app/games/liushui_zhishang_battle.py 与
 *     app/games/liushui_zhishang.py 的 /api/liushui_zhishang/battle/* 路由；
 *   - 客户端在 enterBattle()/showBattleView() 中把当前占位界面替换为真实 BOSS 战 UI，
 *     其余关卡选择与背景对话流程无需改动。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var escHtml = LSL.util.escHtml;
  var rootEl = null;
  var ui = {};
  var toastTimer = null;
  var $ = function (s) { return rootEl.querySelector(s); };

  var state = {
    active: false,
    view: 'stages',
    stages: [],
    stage: null,
    phase: 'intro',
    lines: [],
    lineIndex: 0,
    choiceShown: false,
    busy: false,
    requestSeq: 0,
    battle: null
  };

  var TEMPLATE = `
    <section id="screenLiushuiZhishang" class="screen hidden">
      <div class="lszs-shell">
        <div class="lszs-top">
          <button type="button" id="btnLszsBack" class="lszs-back">← 返回大厅</button>
          <div class="lszs-heading">
            <span class="lszs-head-ico">🌊</span>
            <div>
              <h2>流水之殇</h2>
              <p>SPT BOSS 挑战 · 8 个关卡 · 先读背景对话，再决定是否进入战斗</p>
            </div>
          </div>
          <div class="lszs-me">挑战者 <b id="lszsMeName">—</b></div>
        </div>
        <div id="lszsToast" class="lszs-toast hidden"></div>

        <!-- 关卡选择 -->
        <div id="lszsStagesView" class="lszs-view lszs-stages-view">
          <div class="lszs-stages-head">
            <div class="lszs-stages-title">
              <b>🗺️ 关卡选择</b>
              <span>按顺序排列的 8 个关卡，点击关卡查看背景对话</span>
            </div>
            <div class="lszs-total-chip" id="lszsStageTotal">共 8 关</div>
          </div>
          <div id="lszsStageList" class="lszs-stage-grid">
            <div class="lszs-empty">正在加载关卡…</div>
          </div>
        </div>

        <!-- 背景对话 -->
        <div id="lszsDialogueView" class="lszs-view lszs-dialogue-view hidden">
          <div class="lszs-dialogue-card">
            <div class="lszs-dialogue-head">
              <button type="button" id="btnLszsDialogueBack" class="lszs-ghost-btn">← 返回关卡选择</button>
              <div class="lszs-dialogue-stage">
                <span id="lszsDialogueNo">第 1 关</span>
                <b id="lszsDialogueName">—</b>
              </div>
              <button type="button" id="btnLszsSkipDialogue" class="lszs-ghost-btn">跳过对话 ⏭</button>
            </div>
            <div class="lszs-dialogue-banner" id="lszsDialogueBanner"></div>
            <div class="lszs-dialogue-box" id="lszsDialogueBox">
              <div class="lszs-speaker" id="lszsSpeaker">
                <span class="lszs-speaker-emoji" id="lszsSpeakerEmoji">🌙</span>
                <b id="lszsSpeakerName">旁白</b>
              </div>
              <div class="lszs-dialogue-text" id="lszsDialogueText"></div>
              <div class="lszs-dialogue-footer">
                <span class="lszs-dialogue-progress" id="lszsDialogueProgress">1 / 3</span>
                <button type="button" id="btnLszsNextLine" class="lszs-next-btn">继续 ▶</button>
              </div>
            </div>
            <div class="lszs-choice hidden" id="lszsChoiceBox">
              <div class="lszs-choice-title">⚔️ 是否进入战斗？</div>
              <p class="lszs-choice-sub" id="lszsChoiceSub">确认后进入关卡战斗准备。</p>
              <div class="lszs-choice-actions">
                <button type="button" id="btnLszsEnterBattle" class="btn btn-amber btn-sm">⚔️ 进入战斗</button>
                <button type="button" id="btnLszsDeclineBattle" class="btn btn-ghost btn-sm">暂不挑战，返回关卡选择</button>
              </div>
            </div>
          </div>
        </div>

        <!-- 战斗预留界面 -->
        <div id="lszsBattleView" class="lszs-view lszs-battle-view hidden">
          <div class="lszs-battle-card">
            <div class="lszs-battle-emoji" id="lszsBattleEmoji">⚔️</div>
            <div class="lszs-battle-stage" id="lszsBattleStage">第 1 关</div>
            <h3 id="lszsBattleTitle">—</h3>
            <p class="lszs-battle-sub" id="lszsBattleSub">正在准备战斗…</p>
            <div class="lszs-boss-panel hidden" id="lszsBossPanel"></div>
            <div class="lszs-battle-note" id="lszsBattleNote">战斗系统预留接口已就绪</div>
            <div class="lszs-battle-actions">
              <button type="button" id="btnLszsReplayDialogue" class="btn btn-ghost btn-sm">↻ 重看背景对话</button>
              <button type="button" id="btnLszsBattleBack" class="btn btn-primary btn-sm">返回关卡选择</button>
            </div>
          </div>
        </div>
      </div>
    </section>
  `;

  function playClick() {
    LSL.sfx.ensureContext();
    LSL.sfx.click();
  }

  function showToast(text, isError) {
    if (!ui.toast) return;
    ui.toast.textContent = text || '';
    ui.toast.classList.toggle('err', !!isError);
    ui.toast.classList.remove('hidden');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { ui.toast.classList.add('hidden'); }, 2800);
  }

  function hideToast() {
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = null;
    if (ui.toast) ui.toast.classList.add('hidden');
  }

  function handleAuthError(err) {
    if (LSL.version.isBlocked() || (err && err.code === 'VERSION_OUTDATED')) return true;
    if (err && err.status === 401) {
      var user = LSL.auth.getUser();
      LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
      return true;
    }
    return false;
  }

  function setView(view) {
    state.view = view;
    ui.stagesView.classList.toggle('hidden', view !== 'stages');
    ui.dialogueView.classList.toggle('hidden', view !== 'dialogue');
    ui.battleView.classList.toggle('hidden', view !== 'battle');
  }

  function starsText(difficulty) {
    var n = Math.max(1, Math.min(8, Number(difficulty) || 1));
    var out = '';
    for (var i = 0; i < n; i++) out += '◆';
    return out;
  }

  function renderStages() {
    var list = state.stages || [];
    ui.stageTotal.textContent = '共 ' + list.length + ' 关';
    if (!list.length) {
      ui.stageList.innerHTML = '<div class="lszs-empty">暂时没有可用关卡</div>';
      return;
    }
    ui.stageList.innerHTML = list.map(function (stage) {
      var order = Number(stage.order) || 0;
      var num = ('0' + order).slice(-2);
      var bossLabel = (stage.bossNames || []).join('、');
      return '<button type="button" class="lszs-stage-card" data-stage-id="' + escHtml(stage.id) + '">' +
        '<span class="lszs-stage-index">' + escHtml(num) + '</span>' +
        '<span class="lszs-stage-emoji">' + escHtml(stage.emoji || '🌊') + '</span>' +
        '<span class="lszs-stage-info">' +
          '<b>' + escHtml(stage.name || '') + '</b>' +
          '<small>' + escHtml(stage.subtitle || '') + '</small>' +
          '<em>' + escHtml(stage.description || '') + '</em>' +
        '</span>' +
        '<span class="lszs-stage-side">' +
          (bossLabel ? '<span class="lszs-stage-boss" title="守关 BOSS">👹 ' + escHtml(bossLabel) + '</span>' : '') +
          '<span class="lszs-stage-stars" title="难度">' + escHtml(starsText(stage.difficulty)) + '</span>' +
          '<span class="lszs-stage-go">查看背景 ▶</span>' +
        '</span>' +
        '</button>';
    }).join('');
  }

  async function loadStages() {
    var seq = ++state.requestSeq;
    state.busy = false;
    ui.stageList.innerHTML = '<div class="lszs-empty">正在加载关卡…</div>';
    try {
      var data = await LSL.api.get('/api/liushui_zhishang/stages', { token: LSL.auth.getToken() });
      if (seq !== state.requestSeq || !state.active) return;
      state.stages = data.stages || [];
      renderStages();
    } catch (err) {
      if (seq !== state.requestSeq || !state.active) return;
      if (handleAuthError(err)) return;
      ui.stageList.innerHTML = '<div class="lszs-empty">' + escHtml(err.message || '关卡加载失败，请稍后重试') + '</div>';
      showToast(err.message || '关卡加载失败', true);
    }
  }

  async function selectStage(stageId) {
    if (!stageId || state.busy) return;
    state.busy = true;
    var seq = ++state.requestSeq;
    try {
      var data = await LSL.api.get('/api/liushui_zhishang/stage?stageId=' + encodeURIComponent(stageId), {
        token: LSL.auth.getToken()
      });
      if (seq !== state.requestSeq || !state.active) return;
      state.busy = false;
      openDialogue(data.stage);
    } catch (err) {
      if (seq !== state.requestSeq || !state.active) return;
      state.busy = false;
      if (handleAuthError(err)) return;
      showToast(err.message || '关卡详情加载失败', true);
    }
  }

  function buildIntroLines(stage) {
    var lines = [];
    var background = stage && stage.background;
    if (typeof background === 'string' && background.trim()) {
      background.split(/\n+/).forEach(function (part, index) {
        var text = part.trim();
        if (!text) return;
        lines.push({
          speaker: '旁白',
          emoji: index === 0 ? '📖' : '🌙',
          role: 'narrator',
          text: text
        });
      });
    }
    (stage && stage.dialogues || []).forEach(function (line) {
      lines.push(line);
    });
    return lines;
  }

  function stageChoices(stage) {
    var choices = (stage && stage.choices) || {};
    var enter = choices.enter || {};
    var decline = choices.decline || {};
    return {
      enter: {
        label: enter.label || '⚔️ 进入战斗',
        dialogues: enter.dialogues || [],
        next: enter.next || 'battle'
      },
      decline: {
        label: decline.label || '暂不挑战，返回关卡选择',
        dialogues: decline.dialogues || [],
        next: decline.next || 'return'
      }
    };
  }

  function openDialogue(stage) {
    if (!stage) return;
    state.stage = stage;
    state.phase = 'intro';
    state.lines = buildIntroLines(stage);
    state.lineIndex = 0;
    state.battle = null;
    state.busy = false;
    state.choiceShown = !state.lines.length;
    ui.dialogueNo.textContent = '第 ' + (stage.order || '?') + ' 关';
    ui.dialogueName.textContent = stage.name || '';
    var bannerBosses = (stage.bossNames || []).join('、');
    ui.dialogueBanner.innerHTML =
      '<span class="lszs-banner-emoji">' + escHtml(stage.emoji || '🌊') + '</span>' +
      '<div class="lszs-banner-main"><b>' + escHtml(stage.name || '') + '</b>' +
        '<small>' + escHtml(stage.subtitle || '') + '</small></div>' +
      (bannerBosses ? '<span class="lszs-banner-boss" title="守关 BOSS">👹 ' + escHtml(bannerBosses) + '</span>' : '') +
      '<span class="lszs-banner-tip">📖 背景对话</span>';
    hideToast();
    setView('dialogue');
    renderDialogue();
  }

  function roleClass(role) {
    var safe = String(role || 'narrator').replace(/[^a-z]/gi, '');
    return safe === 'ally' || safe === 'boss' ? safe : 'narrator';
  }

  function renderDialogue() {
    var stage = state.stage;
    if (!stage) return;
    var lines = state.lines || [];
    var total = lines.length;
    var line = total ? lines[Math.min(state.lineIndex, total - 1)] : null;
    if (!line && state.phase === 'intro') {
      state.choiceShown = true;
    }
    if (line) {
      ui.dialogueBox.className = 'lszs-dialogue-box role-' + roleClass(line.role);
      ui.speakerEmoji.textContent = line.emoji || '🌙';
      ui.speakerName.textContent = line.speaker || '旁白';
      ui.dialogueText.textContent = line.text || '';
      ui.dialogueProgress.textContent = (Math.min(state.lineIndex + 1, total)) + ' / ' + total;
      var isLast = state.lineIndex >= total - 1;
      if (state.phase === 'branch_enter') {
        ui.nextBtn.textContent = isLast ? '进入战斗 ⚔️' : '继续 ▶';
      } else if (state.phase === 'branch_decline') {
        ui.nextBtn.textContent = isLast ? '返回关卡选择' : '继续 ▶';
      } else {
        ui.nextBtn.textContent = isLast ? '做出选择 ▶' : '继续 ▶';
      }
    }
    var showChoice = state.phase === 'intro' && state.choiceShown;
    if (showChoice) {
      var choices = stageChoices(stage);
      ui.nextBtn.classList.add('hidden');
      ui.skipBtn.classList.add('hidden');
      ui.choiceBox.classList.remove('hidden');
      ui.enterBattleBtn.textContent = choices.enter.label;
      ui.declineBattleBtn.textContent = choices.decline.label;
      ui.enterBattleBtn.disabled = !!state.busy;
      ui.declineBattleBtn.disabled = !!state.busy;
      ui.choiceSub.textContent = '「' + (stage.name || '') + '」的背景对话已结束，请选择是否进入战斗。';
    } else {
      ui.nextBtn.classList.remove('hidden');
      ui.skipBtn.classList.toggle('hidden', state.phase !== 'intro');
      ui.choiceBox.classList.add('hidden');
    }
  }

  function startBranch(which) {
    if (!state.stage || state.busy) return;
    var choice = stageChoices(state.stage)[which];
    var lines = choice.dialogues || [];
    if (lines.length) {
      state.phase = which === 'enter' ? 'branch_enter' : 'branch_decline';
      state.lines = lines;
      state.lineIndex = 0;
      state.choiceShown = false;
      renderDialogue();
      return;
    }
    if (which === 'enter') enterBattle();
    else backToStages();
  }

  function advanceDialogue() {
    if (state.view !== 'dialogue' || !state.stage || state.choiceShown || state.busy) return;
    var total = (state.lines || []).length;
    if (state.lineIndex < total - 1) {
      state.lineIndex++;
      renderDialogue();
      return;
    }
    if (state.phase === 'intro') {
      state.choiceShown = true;
      renderDialogue();
    } else if (state.phase === 'branch_enter') {
      enterBattle();
    } else if (state.phase === 'branch_decline') {
      backToStages();
    }
  }

  function skipDialogue() {
    if (state.view !== 'dialogue' || !state.stage || state.phase !== 'intro') return;
    state.lineIndex = Math.max(0, (state.lines || []).length - 1);
    state.choiceShown = true;
    renderDialogue();
  }

  function backToStages() {
    state.stage = null;
    state.battle = null;
    state.phase = 'intro';
    state.lines = [];
    state.lineIndex = 0;
    state.choiceShown = false;
    state.busy = false;
    hideToast();
    setView('stages');
  }

  function renderBossPanel(stage) {
    var bosses = (stage && stage.bosses) || [];
    if (!bosses.length) {
      ui.bossPanel.classList.add('hidden');
      ui.bossPanel.innerHTML = '';
      return;
    }
    var statKeys = [
      ['hp', '❤️ 血量'], ['atk', '⚔️ 攻击'], ['def', '🛡️ 防御'],
      ['spa', '✨ 特攻'], ['spd', '🔮 特防'], ['spe', '💨 速度']
    ];
    ui.bossPanel.innerHTML = bosses.map(function (boss) {
      var stats = boss.stats || {};
      var statHtml = statKeys.map(function (item) {
        var value = stats[item[0]];
        return '<span class="lszs-boss-stat"><small>' + escHtml(item[1]) + '</small>' +
          '<b>' + escHtml(value == null ? '待定' : String(value)) + '</b></span>';
      }).join('');
      var skills = boss.skills || [];
      var skillHtml = skills.map(function (skill) {
        var powerText = skill.power == null ? (skill.type === 'status' ? '—' : '待定') : String(skill.power);
        var ppText = skill.ppInfinite ? '无限' : (skill.pp == null ? '待定' : String(skill.pp));
        return '<div class="lszs-boss-skill">' +
          '<div class="lszs-boss-skill-head"><span>' + escHtml(skill.emoji || '✨') + '</span>' +
            '<b>' + escHtml(skill.name || '') + '</b>' +
            '<em class="lszs-skill-type">' + escHtml(skill.typeLabel || '') + '</em></div>' +
          '<div class="lszs-boss-skill-desc">' + escHtml(skill.description || '') + '</div>' +
          '<div class="lszs-boss-skill-meta">威力 ' + escHtml(powerText) + ' · PP ' + escHtml(ppText) + '</div>' +
          '</div>';
      }).join('');
      var elementText = boss.elementLabel
        ? ('<span class="lszs-boss-element">' + escHtml((boss.elementEmoji || '') + ' ' + boss.elementLabel) + '</span>')
        : '';
      return '<div class="lszs-boss-item">' +
        '<div class="lszs-boss-head">' +
          '<span class="lszs-boss-emoji">' + escHtml(boss.emoji || '👹') + '</span>' +
          '<div class="lszs-boss-title"><b>' + escHtml(boss.name || '守关 BOSS') + '</b>' +
            (boss.subtitle ? '<small>' + escHtml(boss.subtitle) + '</small>' : '') + '</div>' +
          elementText +
          '<span class="lszs-boss-tag">守关 BOSS</span>' +
        '</div>' +
        (boss.description ? '<div class="lszs-boss-desc">' + escHtml(boss.description) + '</div>' : '') +
        '<div class="lszs-boss-stats">' + statHtml + '</div>' +
        '<div class="lszs-boss-skills-label">技能（' + skills.length + '）</div>' +
        '<div class="lszs-boss-skills">' + skillHtml + '</div>' +
        '</div>';
    }).join('');
    ui.bossPanel.classList.remove('hidden');
  }

  function showBattleView(data) {
    // 预留：真实战斗结束后可按 stage.battleDialogues.win / lose 播放战后对话
    var stage = (data && data.stage) || state.stage || {};
    var battle = (data && data.battle) || {};
    state.battle = battle;
    ui.battleEmoji.textContent = stage.emoji || '⚔️';
    ui.battleStage.textContent = '第 ' + (stage.order || '?') + ' 关 · ' + (stage.name || '');
    ui.battleTitle.textContent = battle.status === 'reserved'
      ? '战斗系统开发中'
      : (stage.name || '战斗准备');
    ui.battleSub.textContent = battle.message || (data && data.message) || '正在准备战斗…';
    ui.battleNote.textContent = battle.status === 'reserved'
      ? '预留接口：POST /api/liushui_zhishang/battle/start · 后续可在此接入 BOSS 战与奖励结算'
      : ('战斗状态：' + (battle.status || 'unknown'));
    renderBossPanel(stage);
    setView('battle');
  }

  async function enterBattle() {
    if (!state.stage || state.busy) return;
    state.busy = true;
    ui.enterBattleBtn.disabled = true;
    ui.nextBtn.disabled = true;
    try {
      var data = await LSL.api.post('/api/liushui_zhishang/battle/start', {
        stageId: state.stage.id
      }, { token: LSL.auth.getToken() });
      state.busy = false;
      ui.enterBattleBtn.disabled = false;
      ui.nextBtn.disabled = false;
      if (!state.active) return;
      showBattleView(data);
    } catch (err) {
      state.busy = false;
      ui.enterBattleBtn.disabled = false;
      ui.nextBtn.disabled = false;
      if (!state.active) return;
      if (handleAuthError(err)) return;
      showToast(err.message || '进入战斗失败，请稍后重试', true);
    }
  }

  function start() {
    var user = LSL.auth.getUser();
    if (!user || !LSL.auth.isLoggedIn()) return;
    state.active = true;
    state.busy = false;
    state.stage = null;
    state.battle = null;
    state.phase = 'intro';
    state.lines = [];
    state.lineIndex = 0;
    state.choiceShown = false;
    if (LSL.presence) LSL.presence.setGame('liushui_zhishang');
    ui.meName.textContent = user.username;
    hideToast();
    setView('stages');
    loadStages();
  }

  function stop() {
    state.active = false;
    state.requestSeq++;
    state.busy = false;
    hideToast();
    if (LSL.presence) LSL.presence.setGame('');
  }

  function cacheUi() {
    ui = {
      meName: $('#lszsMeName'),
      toast: $('#lszsToast'),
      stagesView: $('#lszsStagesView'),
      stageTotal: $('#lszsStageTotal'),
      stageList: $('#lszsStageList'),
      dialogueView: $('#lszsDialogueView'),
      dialogueNo: $('#lszsDialogueNo'),
      dialogueName: $('#lszsDialogueName'),
      dialogueBanner: $('#lszsDialogueBanner'),
      dialogueBox: $('#lszsDialogueBox'),
      speakerEmoji: $('#lszsSpeakerEmoji'),
      speakerName: $('#lszsSpeakerName'),
      dialogueText: $('#lszsDialogueText'),
      dialogueProgress: $('#lszsDialogueProgress'),
      nextBtn: $('#btnLszsNextLine'),
      skipBtn: $('#btnLszsSkipDialogue'),
      choiceBox: $('#lszsChoiceBox'),
      choiceSub: $('#lszsChoiceSub'),
      enterBattleBtn: $('#btnLszsEnterBattle'),
      declineBattleBtn: $('#btnLszsDeclineBattle'),
      battleView: $('#lszsBattleView'),
      battleEmoji: $('#lszsBattleEmoji'),
      battleStage: $('#lszsBattleStage'),
      battleTitle: $('#lszsBattleTitle'),
      battleSub: $('#lszsBattleSub'),
      bossPanel: $('#lszsBossPanel'),
      battleNote: $('#lszsBattleNote'),
      replayBtn: $('#btnLszsReplayDialogue'),
      battleBackBtn: $('#btnLszsBattleBack')
    };
  }

  function bindEvents() {
    $('#btnLszsBack').addEventListener('click', function () {
      playClick();
      LSL.router.go('lobby');
    });
    ui.stageList.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-stage-id]') : null;
      if (!btn) return;
      playClick();
      selectStage(btn.getAttribute('data-stage-id'));
    });
    $('#btnLszsDialogueBack').addEventListener('click', function () {
      playClick();
      backToStages();
    });
    ui.nextBtn.addEventListener('click', function () {
      playClick();
      advanceDialogue();
    });
    ui.skipBtn.addEventListener('click', function () {
      playClick();
      skipDialogue();
    });
    ui.enterBattleBtn.addEventListener('click', function () {
      playClick();
      startBranch('enter');
    });
    ui.declineBattleBtn.addEventListener('click', function () {
      playClick();
      startBranch('decline');
    });
    ui.replayBtn.addEventListener('click', function () {
      playClick();
      if (state.stage) openDialogue(state.stage);
    });
    ui.battleBackBtn.addEventListener('click', function () {
      playClick();
      backToStages();
    });
    window.addEventListener('keydown', function (e) {
      if (!state.active || LSL.router.current() !== 'liushui-zhishang' || e.repeat) return;
      var k = (e.key || '').toLowerCase();
      if (k === 'escape') {
        if (state.view === 'stages') LSL.router.go('lobby');
        else backToStages();
        return;
      }
      if (state.view === 'dialogue' && !state.choiceShown && (k === 'enter' || k === ' ')) {
        var tag = e.target && e.target.tagName ? e.target.tagName.toLowerCase() : '';
        if (tag === 'button') return;
        e.preventDefault();
        advanceDialogue();
      }
    });
    document.addEventListener('lsl:version-blocked', stop);
  }

  function mount() {
    if (rootEl) return;
    var holder = document.createElement('div');
    holder.innerHTML = TEMPLATE;
    rootEl = holder.firstElementChild;
    document.getElementById('stage').appendChild(rootEl);
    cacheUi();
    bindEvents();
    LSL.router.register('liushui-zhishang', rootEl, { onShow: start, onHide: stop });
  }

  LSL.games.register({
    id: 'liushui_zhishang',
    screen: 'liushui-zhishang',
    enter: function () {
      mount();
      return LSL.router.go('liushui-zhishang');
    }
  });
})();
