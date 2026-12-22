/* 子游戏模块：流水之殇（类似赛尔号 SPT BOSS 挑战的关卡制玩法）
 *
 * 流程：
 *   关卡选择页（8 个关卡按顺序排列，依次解锁） → 选择已解锁且已开放关卡加载详情并播放背景对话 →
 *   对话结束/跳过后交互选择「进入战斗」或「暂不挑战」 → 进入 BOSS 战（当前前两关已开放，
 *   后续关卡点开显示「敬请期待」）→ 胜利后记录通关进度、解锁下一关并获得称号。
 *
 * 服务端接口（app/games/liushui_zhishang.py）：
 *   GET  /api/liushui_zhishang/stages
 *   GET  /api/liushui_zhishang/stage?stageId=...
 *   POST /api/liushui_zhishang/battle/start   {"stageId": "..."}
 *   POST /api/liushui_zhishang/battle/action  {"skill": "..."} / {"action": "switch", "petId": "..."}
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var escHtml = LSL.util.escHtml;
  var rootEl = null;
  var ui = {};
  var toastTimer = null;
  var $ = function (s) { return rootEl.querySelector(s); };

  var ELEMENT_META = {
    water: { emoji: '💧', label: '水系' },
    fire: { emoji: '🔥', label: '火系' },
    grass: { emoji: '🌿', label: '草系' },
    coco: { emoji: '🍫', label: '可可系' }
  };
  var STAGE_LABELS = {
    atk: '⚔️ 攻击', def: '🛡️ 防御', spa: '✨ 特攻', spd: '🔮 特防', spe: '💨 速度'
  };

  var state = {
    active: false,
    view: 'stages',
    stages: [],
    progress: null,
    stage: null,
    phase: 'intro',
    lines: [],
    lineIndex: 0,
    choiceShown: false,
    busy: false,
    requestSeq: 0,
    skillCatalog: null,
    battle: null,
    result: null,
    comingStage: null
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
              <p>SPT BOSS 挑战 · 8 个关卡依次解锁 · 通关上一关才能查看下一关</p>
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
              <span>按顺序排列的 8 个关卡，依次解锁；当前前两关开放战斗</span>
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

        <!-- 敬请期待（后续未开发关卡） -->
        <div id="lszsComingView" class="lszs-view lszs-coming-view hidden">
          <div class="lszs-coming-card">
            <div class="lszs-coming-emoji" id="lszsComingEmoji">⏳</div>
            <div class="lszs-coming-stage" id="lszsComingStage">第 2 关</div>
            <h3>敬请期待</h3>
            <p class="lszs-coming-sub" id="lszsComingSub">后续关卡尚未开发完成，敬请期待。</p>
            <div class="lszs-coming-actions">
              <button type="button" id="btnLszsComingBack" class="btn btn-primary btn-sm">返回关卡选择</button>
            </div>
          </div>
        </div>

        <!-- 战斗界面 -->
        <div id="lszsBattleView" class="lszs-view lszs-battle-view hidden">
          <div class="lszs-battle-shell">
            <div class="lszs-battle-top">
              <button type="button" id="btnLszsBattleLeave" class="lszs-ghost-btn">← 放弃挑战</button>
              <div class="lszs-battle-stage-title">
                <span id="lszsBattleStageNo">第 1 关</span>
                <b id="lszsBattleStageName">—</b>
              </div>
              <div class="lszs-battle-round" id="lszsBattleRound">第 1 回合</div>
            </div>
            <div class="lszs-battle-hud">
              <div class="lszs-fighter boss">
                <div class="lszs-fighter-head">
                  <span class="lszs-fighter-emoji" id="lszsBossBattleEmoji">🛡️</span>
                  <div class="lszs-fighter-title">
                    <b id="lszsBossBattleName">乐山哥</b>
                    <small id="lszsBossBattleElement">💧 水系 · 守关 BOSS</small>
                  </div>
                  <div class="lszs-stage-chips" id="lszsBossStages"></div>
                </div>
                <div class="lszs-hp-row">
                  <span>HP</span>
                  <div class="lszs-hp-track"><div class="lszs-hp-fill boss" id="lszsBossHpFill"></div></div>
                  <b id="lszsBossHpText">1800 / 1800</b>
                </div>
                <div class="lszs-boss-skill-chips" id="lszsBossSkillChips"></div>
              </div>
              <div class="lszs-battle-vs">VS</div>
              <div class="lszs-fighter player">
                <div class="lszs-fighter-head">
                  <span class="lszs-fighter-emoji" id="lszsPlayerPetEmoji">💧</span>
                  <div class="lszs-fighter-title">
                    <b id="lszsPlayerPetName">—</b>
                    <small id="lszsPlayerPetSub">—</small>
                  </div>
                  <div class="lszs-stage-chips" id="lszsPlayerStages"></div>
                </div>
                <div class="lszs-hp-row">
                  <span>HP</span>
                  <div class="lszs-hp-track"><div class="lszs-hp-fill player" id="lszsPlayerHpFill"></div></div>
                  <b id="lszsPlayerHpText">150 / 150</b>
                </div>
                <div class="lszs-player-status" id="lszsPlayerStatus"></div>
              </div>
            </div>
            <div class="lszs-battle-main">
              <div class="lszs-battle-log" id="lszsBattleLog"></div>
              <div class="lszs-battle-side">
                <div class="lszs-control-label">⚔️ 选择技能（本回合行动）</div>
                <div class="lszs-battle-skills" id="lszsBattleSkills"></div>
                <div class="lszs-control-label">🔄 切换囧哥 <small>消耗本回合行动</small></div>
                <div class="lszs-battle-team" id="lszsBattleTeam"></div>
              </div>
            </div>
            <div id="lszsBattleResult" class="lszs-battle-result hidden">
              <div class="lszs-battle-result-card" id="lszsBattleResultCard">
                <div class="lszs-result-emoji" id="lszsResultEmoji">🏆</div>
                <h3 id="lszsResultTitle">通关成功</h3>
                <p class="lszs-result-sub" id="lszsResultSub"></p>
                <div class="lszs-result-rewards hidden" id="lszsResultRewards"></div>
                <div class="lszs-result-dialogues" id="lszsResultDialogues"></div>
                <div class="lszs-result-actions">
                  <button type="button" id="btnLszsResultRetry" class="btn btn-amber btn-sm hidden">⚔️ 再次挑战</button>
                  <button type="button" id="btnLszsResultBack" class="btn btn-primary btn-sm">返回关卡选择</button>
                </div>
              </div>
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
    ui.comingView.classList.toggle('hidden', view !== 'coming');
    ui.battleView.classList.toggle('hidden', view !== 'battle');
  }

  function elementMeta(element) {
    return ELEMENT_META[element] || { emoji: '❓', label: '' };
  }

  function starsText(difficulty) {
    var n = Math.max(1, Math.min(8, Number(difficulty) || 1));
    var out = '';
    for (var i = 0; i < n; i++) out += '◆';
    return out;
  }

  function findStage(stageId) {
    var list = state.stages || [];
    for (var i = 0; i < list.length; i++) {
      if (list[i].id === stageId) return list[i];
    }
    return null;
  }

  function previousStage(stage) {
    if (!stage) return null;
    var list = state.stages || [];
    var targetOrder = Number(stage.order) - 1;
    for (var i = 0; i < list.length; i++) {
      if (Number(list[i].order) === targetOrder) return list[i];
    }
    return null;
  }

  function renderStages() {
    var list = state.stages || [];
    var clearedCount = list.filter(function (stage) { return !!stage.cleared; }).length;
    ui.stageTotal.textContent = '已通关 ' + clearedCount + ' / ' + list.length + ' 关';
    if (!list.length) {
      ui.stageList.innerHTML = '<div class="lszs-empty">暂时没有可用关卡</div>';
      return;
    }
    ui.stageList.innerHTML = list.map(function (stage) {
      var order = Number(stage.order) || 0;
      var num = ('0' + order).slice(-2);
      var bossLabel = (stage.bossNames || []).join('、');
      var locked = !stage.unlocked;
      var cleared = !!stage.cleared;
      var coming = stage.status !== 'available';
      var cardCls = 'lszs-stage-card' + (locked ? ' locked' : '') + (cleared ? ' cleared' : '') +
        (coming && !locked ? ' coming' : '');
      var statusHtml = '';
      var goLabel = '查看背景 ▶';
      if (locked) {
        statusHtml = '<span class="lszs-stage-lock">🔒 未解锁</span>';
        goLabel = '🔒 未解锁';
      } else if (cleared) {
        statusHtml = '<span class="lszs-stage-cleared">✅ 已通关</span>';
        goLabel = coming ? '敬请期待' : '重看剧情 ▶';
      } else if (coming) {
        statusHtml = '<span class="lszs-stage-coming">⏳ 敬请期待</span>';
        goLabel = '敬请期待';
      }
      return '<button type="button" class="' + cardCls + '" data-stage-id="' + escHtml(stage.id) + '">' +
        '<span class="lszs-stage-index">' + escHtml(num) + '</span>' +
        '<span class="lszs-stage-emoji">' + escHtml(locked ? '🔒' : (stage.emoji || '🌊')) + '</span>' +
        '<span class="lszs-stage-info">' +
          '<b>' + escHtml(stage.name || '') + '</b>' +
          '<small>' + escHtml(stage.subtitle || '') + '</small>' +
          '<em>' + escHtml(stage.description || '') + '</em>' +
        '</span>' +
        '<span class="lszs-stage-side">' +
          statusHtml +
          (bossLabel && !locked ? '<span class="lszs-stage-boss" title="守关 BOSS">👹 ' + escHtml(bossLabel) + '</span>' : '') +
          '<span class="lszs-stage-stars" title="难度">' + escHtml(starsText(stage.difficulty)) + '</span>' +
          '<span class="lszs-stage-go">' + escHtml(goLabel) + '</span>' +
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
      state.progress = data.progress || null;
      renderStages();
    } catch (err) {
      if (seq !== state.requestSeq || !state.active) return;
      if (handleAuthError(err)) return;
      ui.stageList.innerHTML = '<div class="lszs-empty">' + escHtml(err.message || '关卡加载失败，请稍后重试') + '</div>';
      showToast(err.message || '关卡加载失败', true);
    }
  }

  async function selectStage(stageId) {
    if (!stageId) return;
    var stage = findStage(stageId);
    if (!stage) return;
    if (!stage.unlocked) {
      var prev = previousStage(stage);
      showToast(prev ? ('请先通关上一关「' + prev.name + '」解锁本关') : '该关卡尚未解锁', true);
      return;
    }
    if (stage.status !== 'available') {
      openComingSoon(stage);
      return;
    }
    if (state.busy) return;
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
      if (err.code === 'STAGE_LOCKED') loadStages();
    }
  }

  function openComingSoon(stage) {
    state.comingStage = stage || {};
    ui.comingEmoji.textContent = state.comingStage.emoji || '⏳';
    ui.comingStage.textContent = '第 ' + (state.comingStage.order || '?') + ' 关 · ' + (state.comingStage.name || '');
    ui.comingSub.textContent = '「' + (state.comingStage.name || '') + '」尚未开发完成，敬请期待后续关卡开放。';
    hideToast();
    setView('coming');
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
    state.result = null;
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
      (stage.cleared ? '<span class="lszs-banner-cleared">✅ 已通关</span>' : '') +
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
    state.result = null;
    state.phase = 'intro';
    state.lines = [];
    state.lineIndex = 0;
    state.choiceShown = false;
    state.busy = false;
    hideToast();
    if (ui.battleResult) ui.battleResult.classList.add('hidden');
    setView('stages');
    if (state.active) loadStages();
  }

  /* ============================================================
     战斗界面
     ============================================================ */
  function formatStages(stages) {
    if (!stages) return '';
    var out = '';
    Object.keys(STAGE_LABELS).forEach(function (key) {
      var value = Number(stages[key]) || 0;
      if (!value) return;
      out += '<span class="lszs-stage-chip ' + (value > 0 ? 'up' : 'down') + '">' +
        escHtml(STAGE_LABELS[key] + ' ' + (value > 0 ? '+' : '') + value) + '</span>';
    });
    return out;
  }

  function activePetOf(battle) {
    var team = (battle && battle.team) || [];
    for (var i = 0; i < team.length; i++) {
      if (team[i].id === battle.activePetId) return team[i];
    }
    for (var j = 0; j < team.length; j++) {
      if (team[j].active) return team[j];
    }
    return null;
  }

  function renderBattleLog(battle) {
    var log = (battle && battle.log) || [];
    if (!log.length) {
      ui.battleLog.innerHTML = '<div class="lszs-log-empty">等待战斗开始…</div>';
      return;
    }
    ui.battleLog.innerHTML = log.map(function (item) {
      var actor = item.actor === 'boss' ? 'boss' : (item.actor === 'player' ? 'player' : 'system');
      var kind = String(item.kind || 'system').replace(/[^a-z]/g, '');
      return '<div class="lszs-log-line actor-' + actor + ' kind-' + kind + '">' + escHtml(item.text || '') + '</div>';
    }).join('');
    ui.battleLog.scrollTop = ui.battleLog.scrollHeight;
  }

  function renderBattle() {
    var battle = state.battle;
    if (!battle) return;
    var stage = state.stage || {};
    var bossList = stage.bosses || [];
    var boss = battle.boss || {};
    var bossIndex = Number(battle.bossIndex) || 0;
    var bossCount = Number(battle.bossCount) || bossList.length || 1;
    var bossMeta = null;
    for (var bi = 0; bi < bossList.length; bi++) {
      if (bossList[bi].id === boss.id) { bossMeta = bossList[bi]; break; }
    }
    if (!bossMeta) bossMeta = bossList[bossIndex] || {};
    var team = battle.team || [];
    var activePet = activePetOf(battle);
    var finished = !!battle.finished;

    ui.battleStageNo.textContent = '第 ' + (stage.order || '?') + ' 关';
    ui.battleStageName.textContent = stage.name || '';
    ui.battleRound.textContent = finished ? '对局结束' : ('第 ' + (battle.round || 1) + ' 回合');

    var bossElement = elementMeta(bossMeta.element || boss.element);
    ui.bossBattleEmoji.textContent = bossMeta.emoji || '🛡️';
    ui.bossBattleName.textContent = boss.name || bossMeta.name || '守关 BOSS';
    var bossSub = (bossElement.label || '') + ' · 守关 BOSS';
    if (bossCount > 1) bossSub += ' · ' + (bossIndex + 1) + '/' + bossCount;
    ui.bossBattleElement.textContent = (bossElement.emoji ? bossElement.emoji + ' ' : '') + bossSub;
    var bossMax = Number(boss.maxHp) || 1;
    var bossHp = Math.max(0, Number(boss.hp) || 0);
    var bossPct = Math.max(0, Math.min(100, bossHp / bossMax * 100));
    ui.bossHpFill.style.width = bossPct.toFixed(1) + '%';
    ui.bossHpFill.classList.toggle('low', bossPct <= 30);
    ui.bossHpText.textContent = bossHp + ' / ' + bossMax;
    var bossChips = formatStages(boss.stages);
    if (boss.reflectActive) {
      bossChips += '<span class="lszs-stage-chip reflect">⚖️ 本回合反伤</span>';
    }
    ui.bossStages.innerHTML = bossChips;
    ui.bossSkillChips.innerHTML = ((bossMeta.skills) || []).map(function (skill) {
      return '<span class="lszs-boss-skill-chip" title="' + escHtml(skill.description || '') + '">' +
        escHtml((skill.emoji ? skill.emoji + ' ' : '') + (skill.name || '')) + ' · PP∞</span>';
    }).join('');

    if (activePet) {
      var petElement = elementMeta(activePet.element);
      ui.playerPetEmoji.textContent = petElement.emoji || '🐣';
      ui.playerPetName.textContent = activePet.name || '囧哥';
      ui.playerPetSub.textContent = (Number(activePet.level) || 1) + '级 · ' +
        (petElement.label || '') + (activePet.hp > 0 ? '' : ' · 已倒下');
      var petMax = Number(activePet.maxHp) || 1;
      var petHp = Math.max(0, Number(activePet.hp) || 0);
      var petPct = Math.max(0, Math.min(100, petHp / petMax * 100));
      ui.playerHpFill.style.width = petPct.toFixed(1) + '%';
      ui.playerHpFill.classList.toggle('low', petPct <= 35);
      ui.playerHpText.textContent = petHp + ' / ' + petMax;
      ui.playerStages.innerHTML = formatStages(activePet.stages);
      var statusParts = [];
      if (Number(activePet.attackHalveUses) > 0) {
        statusParts.push('<span class="lszs-status-chip halve">🏖️ 休假减伤剩余 ' + activePet.attackHalveUses + ' 次</span>');
      }
      if (petHp <= 0) statusParts.push('<span class="lszs-status-chip dead">💀 已倒下</span>');
      ui.playerStatus.innerHTML = statusParts.join('');
    } else {
      ui.playerPetName.textContent = '—';
      ui.playerPetSub.textContent = '—';
      ui.playerStages.innerHTML = '';
      ui.playerStatus.innerHTML = '';
      ui.playerHpText.textContent = '0 / 0';
      ui.playerHpFill.style.width = '0%';
    }

    // 技能按钮
    var catalog = state.skillCatalog || {};
    var skills = activePet ? (activePet.skills || []) : [];
    if (!skills.length) {
      ui.battleSkills.innerHTML = '<div class="lszs-control-empty">没有可用技能</div>';
    } else {
      ui.battleSkills.innerHTML = skills.map(function (skillId) {
        var meta = catalog[skillId] || { name: skillId, emoji: '✨', type: 'status', typeLabel: '' };
        var maxPp = Number(meta.pp) || 0;
        var pp = activePet.pp && activePet.pp[skillId] != null ? Number(activePet.pp[skillId]) : 0;
        var disabled = state.busy || finished || pp <= 0;
        return '<button type="button" class="lszs-battle-skill ' + escHtml(meta.type || 'status') + '"' +
          ' data-battle-skill="' + escHtml(skillId) + '" title="' + escHtml(meta.description || '') + '"' +
          (disabled ? ' disabled' : '') + '>' +
          '<span class="lszs-skill-emoji">' + escHtml(meta.emoji || '✨') + '</span>' +
          '<span class="lszs-skill-info"><b>' + escHtml(meta.name || skillId) + '</b>' +
          '<small>' + escHtml(meta.typeLabel || '') + ' · PP ' + pp + (maxPp ? '/' + maxPp : '') + '</small></span>' +
          '</button>';
      }).join('');
    }

    // 队伍切换按钮
    ui.battleTeam.innerHTML = team.map(function (pet) {
      var petElement = elementMeta(pet.element);
      var active = pet.id === battle.activePetId;
      var alive = pet.hp > 0;
      var disabled = state.busy || finished || active || !alive;
      return '<button type="button" class="lszs-team-btn' + (active ? ' active' : '') + (alive ? '' : ' dead') + '"' +
        ' data-battle-switch="' + escHtml(pet.id) + '"' + (disabled ? ' disabled' : '') + '>' +
        '<span>' + escHtml(petElement.emoji || '🐣') + '</span>' +
        '<span class="lszs-team-name">' + escHtml(pet.name || '囧哥') + '</span>' +
        '<small>' + (Number(pet.level) || 1) + '级 · HP ' + Number(pet.hp) + '/' + Number(pet.maxHp) +
        (active ? ' · 当前出战' : '') + '</small>' +
        '</button>';
    }).join('');

    renderBattleLog(battle);
    if (!state.result) {
      ui.battleResult.classList.add('hidden');
    }
  }

  async function battleAction(payload) {
    if (state.busy || !state.battle || state.battle.finished) return;
    state.busy = true;
    renderBattle();
    try {
      var data = await LSL.api.post('/api/liushui_zhishang/battle/action', payload, {
        token: LSL.auth.getToken()
      });
      state.busy = false;
      if (!state.active) return;
      applyBattleResponse(data);
    } catch (err) {
      state.busy = false;
      if (!state.active) return;
      if (handleAuthError(err)) return;
      showToast(err.message || '行动失败，请稍后重试', true);
      renderBattle();
    }
  }

  function applyBattleResponse(data) {
    if (data && data.battle) state.battle = data.battle;
    if (data && data.skillCatalog) state.skillCatalog = data.skillCatalog;
    if (data && data.progress) state.progress = data.progress;
    if (data && data.user && LSL.auth.updateUser) LSL.auth.updateUser(data.user);
    if (state.battle && state.battle.finished) {
      showBattleResult(data || {});
    } else {
      state.result = null;
      if (ui.battleResult) ui.battleResult.classList.add('hidden');
      renderBattle();
    }
  }

  function showBattleResult(data) {
    var battle = state.battle || {};
    var stage = state.stage || {};
    var won = battle.winner === 'player';
    var lines = stage.battleDialogues
      ? (won ? (stage.battleDialogues.win || []) : (stage.battleDialogues.lose || []))
      : [];
    state.result = { won: won, lines: lines, data: data };

    ui.battleResultCard.classList.toggle('lose', !won);
    ui.resultEmoji.textContent = won ? '🏆' : '💔';
    ui.resultTitle.textContent = won ? '通关成功！' : '挑战失败…';
    var defeatedNames = (stage.bossNames && stage.bossNames.length)
      ? stage.bossNames.join('、')
      : ((battle.boss && battle.boss.name) || '守关 BOSS');
    ui.resultSub.textContent = won
      ? ('你击败了「' + defeatedNames + '」，成功通关「' + (stage.name || '') + '」！')
      : ('「' + (stage.name || '') + '」挑战失败，调整状态后再来挑战吧。');

    var rewards = [];
    if (won && data.stageCleared) {
      rewards.push('<span class="lszs-result-chip cleared">✅ 已通关「' + escHtml(stage.name || '') + '」</span>');
    }
    if (won && Number(data.pointsReward) > 0) {
      rewards.push('<span class="lszs-result-chip points">💰 获得 ' + Number(data.pointsReward) + ' 积分</span>');
    }
    (data.unlockedTitles || []).forEach(function (title) {
      rewards.push('<span class="lszs-result-chip title">🏷️ 获得新称号「' + escHtml(title.name || '') + '」</span>');
    });
    var progress = data.progress || state.progress;
    if (won && progress) {
      var nextStage = null;
      var nextOrder = (Number(stage.order) || 0) + 1;
      (state.stages || []).forEach(function (item) {
        if (Number(item.order) === nextOrder) nextStage = item;
      });
      if (nextStage && (progress.unlockedStages || []).indexOf(nextStage.id) >= 0) {
        rewards.push('<span class="lszs-result-chip unlock">🔓 下一关「' + escHtml(nextStage.name || '') +
          '」已解锁' + (nextStage.status !== 'available' ? '（敬请期待）' : '') + '</span>');
      }
    }
    ui.resultRewards.innerHTML = rewards.join('');
    ui.resultRewards.classList.toggle('hidden', !rewards.length);

    ui.resultDialogues.innerHTML = (lines || []).map(function (line) {
      return '<div class="lszs-result-line role-' + roleClass(line.role) + '">' +
        '<b>' + escHtml((line.emoji ? line.emoji + ' ' : '') + (line.speaker || '')) + '</b>' +
        '<span>' + escHtml(line.text || '') + '</span></div>';
    }).join('');
    ui.resultRetry.classList.toggle('hidden', won);
    renderBattle();
    ui.battleResult.classList.remove('hidden');
    if (won && LSL.titles) LSL.titles.sync();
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
      state.skillCatalog = data.skillCatalog || state.skillCatalog;
      if (data.stage) state.stage = data.stage;
      state.battle = data.battle || null;
      state.result = null;
      if (data.progress) state.progress = data.progress;
      if (ui.battleResult) ui.battleResult.classList.add('hidden');
      setView('battle');
      renderBattle();
    } catch (err) {
      state.busy = false;
      ui.enterBattleBtn.disabled = false;
      ui.nextBtn.disabled = false;
      if (!state.active) return;
      if (handleAuthError(err)) return;
      showToast(err.message || '进入战斗失败，请稍后重试', true);
      if (err.code === 'STAGE_LOCKED' || err.code === 'STAGE_COMING_SOON') backToStages();
    }
  }

  function leaveBattle() {
    if (state.battle && !state.battle.finished) {
      if (!window.confirm('确定要放弃当前挑战并返回关卡选择吗？')) return;
    }
    backToStages();
  }

  function start() {
    var user = LSL.auth.getUser();
    if (!user || !LSL.auth.isLoggedIn()) return;
    state.active = true;
    state.busy = false;
    state.stage = null;
    state.battle = null;
    state.result = null;
    state.comingStage = null;
    state.phase = 'intro';
    state.lines = [];
    state.lineIndex = 0;
    state.choiceShown = false;
    if (LSL.presence) LSL.presence.setGame('liushui_zhishang');
    ui.meName.textContent = user.username;
    hideToast();
    if (ui.battleResult) ui.battleResult.classList.add('hidden');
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
      comingView: $('#lszsComingView'),
      comingEmoji: $('#lszsComingEmoji'),
      comingStage: $('#lszsComingStage'),
      comingSub: $('#lszsComingSub'),
      battleView: $('#lszsBattleView'),
      battleStageNo: $('#lszsBattleStageNo'),
      battleStageName: $('#lszsBattleStageName'),
      battleRound: $('#lszsBattleRound'),
      bossBattleEmoji: $('#lszsBossBattleEmoji'),
      bossBattleName: $('#lszsBossBattleName'),
      bossBattleElement: $('#lszsBossBattleElement'),
      bossStages: $('#lszsBossStages'),
      bossHpFill: $('#lszsBossHpFill'),
      bossHpText: $('#lszsBossHpText'),
      bossSkillChips: $('#lszsBossSkillChips'),
      playerPetEmoji: $('#lszsPlayerPetEmoji'),
      playerPetName: $('#lszsPlayerPetName'),
      playerPetSub: $('#lszsPlayerPetSub'),
      playerStages: $('#lszsPlayerStages'),
      playerHpFill: $('#lszsPlayerHpFill'),
      playerHpText: $('#lszsPlayerHpText'),
      playerStatus: $('#lszsPlayerStatus'),
      battleLog: $('#lszsBattleLog'),
      battleSkills: $('#lszsBattleSkills'),
      battleTeam: $('#lszsBattleTeam'),
      battleResult: $('#lszsBattleResult'),
      battleResultCard: $('#lszsBattleResultCard'),
      resultEmoji: $('#lszsResultEmoji'),
      resultTitle: $('#lszsResultTitle'),
      resultSub: $('#lszsResultSub'),
      resultRewards: $('#lszsResultRewards'),
      resultDialogues: $('#lszsResultDialogues'),
      resultRetry: $('#btnLszsResultRetry'),
      resultBack: $('#btnLszsResultBack')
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
    $('#btnLszsComingBack').addEventListener('click', function () {
      playClick();
      backToStages();
    });
    $('#btnLszsBattleLeave').addEventListener('click', function () {
      playClick();
      leaveBattle();
    });
    ui.battleSkills.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-battle-skill]') : null;
      if (!btn || btn.disabled) return;
      playClick();
      battleAction({ skill: btn.getAttribute('data-battle-skill') });
    });
    ui.battleTeam.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-battle-switch]') : null;
      if (!btn || btn.disabled) return;
      playClick();
      battleAction({ action: 'switch', petId: btn.getAttribute('data-battle-switch') });
    });
    ui.resultRetry.addEventListener('click', function () {
      playClick();
      state.result = null;
      if (ui.battleResult) ui.battleResult.classList.add('hidden');
      enterBattle();
    });
    ui.resultBack.addEventListener('click', function () {
      playClick();
      backToStages();
    });
    window.addEventListener('keydown', function (e) {
      if (!state.active || LSL.router.current() !== 'liushui-zhishang' || e.repeat) return;
      var k = (e.key || '').toLowerCase();
      if (k === 'escape') {
        if (state.view === 'stages') LSL.router.go('lobby');
        else if (state.view === 'battle') leaveBattle();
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
