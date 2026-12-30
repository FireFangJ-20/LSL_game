/* 子游戏模块：流水之殇（类似赛尔号 SPT BOSS 挑战的关卡制玩法）
 *
 * 流程：
 *   关卡选择页（8 个关卡按顺序排列，依次解锁） → 选择已解锁且已开放关卡加载详情并播放背景对话 →
 *   对话结束/跳过后交互选择「进入战斗」或「暂不挑战」 → 进入 BOSS 战（前四关已开放，
 *   后续关卡点开显示「敬请期待」）→ 胜利后记录通关进度、解锁下一关并结算关卡奖励。
 *
 * 服务端接口（app/games/liushui_zhishang.py）：
 *   GET  /api/liushui_zhishang/stages
 *   GET  /api/liushui_zhishang/stage?stageId=...
 *   POST /api/liushui_zhishang/battle/start   {"stageId": "..."}
 *   POST /api/liushui_zhishang/battle/action  {"skill": "..."} / {"action": "switch", "petId": "..."} / {"action": "item", "itemId": "pp_potion"}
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
    displayBattle: null,
    animating: false,
    battlePanel: 'skills',
    currentSkillId: '',
    itemLoading: false,
    figureLeftKey: '',
    figureRightKey: '',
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
              <p>SPT BOSS 挑战 · 8 个主线关卡依次解锁 · 外传关卡独立开放</p>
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
              <span>主线 8 关依次解锁 · 前四关与外传一已开放战斗</span>
            </div>
            <div class="lszs-total-chip" id="lszsStageTotal">共 9 关</div>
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
              <div class="lszs-choice-title" id="lszsChoiceTitle">⚔️ 是否进入战斗？</div>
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

        <!-- 战斗界面（赛尔号风格重制） -->
        <div id="lszsBattleView" class="lszs-view lszs-battle-view hidden">
          <div class="btl-scene" id="lszsBtlScene">
            <div class="btl-topbar">
              <div class="btl-hud btl-hud-left">
                <div class="btl-avatar-frame">
                  <div class="btl-avatar" id="lszsLeftAvatar">🐣</div>
                  <span class="btl-lv-badge" id="lszsLeftLv">Lv.1</span>
                </div>
                <div class="btl-hud-main">
                  <div class="btl-hud-name-wrap">
                    <div class="btl-name" id="lszsLeftName">—</div>
                  </div>
                  <div class="btl-hpbar">
                    <div class="btl-hp-fill player" id="lszsLeftHpFill"></div>
                    <span class="btl-hp-text" id="lszsLeftHpText">0 / 0</span>
                  </div>
                  <div class="btl-stat-chips" id="lszsLeftStats"></div>
                  <div class="btl-status-row" id="lszsLeftStatus"></div>
                </div>
              </div>
              <div class="btl-topcenter">
                <div class="btl-round-badge" id="lszsBattleRound">第 1 回合</div>
                <div class="btl-turn-text" id="lszsBattleTurn">—</div>
                <div class="btl-turn-sub" id="lszsBattleSub">—</div>
              </div>
              <div class="btl-hud btl-hud-right">
                <div class="btl-avatar-frame">
                  <div class="btl-avatar" id="lszsRightAvatar">👹</div>
                  <span class="btl-lv-badge" id="lszsRightLv">BOSS</span>
                </div>
                <div class="btl-hud-main">
                  <div class="btl-hud-name-wrap">
                    <div class="btl-name" id="lszsRightName">—</div>
                  </div>
                  <div class="btl-hpbar">
                    <div class="btl-hp-fill" id="lszsRightHpFill"></div>
                    <span class="btl-hp-text" id="lszsRightHpText">0 / 0</span>
                  </div>
                  <div class="btl-stat-chips" id="lszsRightStats"></div>
                  <div class="btl-status-row" id="lszsRightStatus"></div>
                </div>
              </div>
            </div>

            <div class="btl-arena">
              <div class="btl-side left">
                <div class="btl-side-base"></div>
                <div class="btl-figure" id="lszsLeftFigure"></div>
              </div>
              <div class="btl-log-wrap">
                <div class="btl-log-head"><span>⚔️ 战报</span><span id="lszsBattleLogRound">第 1 回合</span></div>
                <div class="btl-log" id="lszsBattleLog"></div>
              </div>
              <div class="btl-side right">
                <div class="btl-side-base"></div>
                <div class="btl-figure" id="lszsRightFigure"></div>
              </div>
            </div>

            <div class="btl-bottom">
              <div class="btl-command-main">
                <div class="btl-current-skill" id="lszsCurrentSkill">
                  <span class="btl-current-ico" id="lszsCurrentIco">✨</span>
                  <span class="btl-current-name" id="lszsCurrentName">选择技能</span>
                  <span class="btl-current-meta" id="lszsCurrentMeta">—</span>
                </div>
                <div class="btl-command-body">
                  <div class="btl-panel-head">
                    <span id="lszsPanelTitle">⚔️ 选择技能 · 本回合行动</span>
                    <small id="lszsPanelHint">点击技能立即释放</small>
                  </div>
                  <div class="btl-panel" id="lszsSkillPanel">
                    <div class="btl-skill-grid" id="lszsBattleSkills"></div>
                  </div>
                  <div class="btl-panel hidden" id="lszsItemPanel">
                    <div class="btl-item-grid" id="lszsBattleItems"></div>
                  </div>
                  <div class="btl-panel hidden" id="lszsPetPanel">
                    <div class="btl-pet-grid" id="lszsBattleTeam"></div>
                  </div>
                </div>
              </div>
              <div class="btl-cmd-grid">
                <button type="button" class="btl-cmd-btn active" data-lszs-command="fight">⚔️ 战斗<small>选择技能</small></button>
                <button type="button" class="btl-cmd-btn item" data-lszs-command="item">🎒 道具<small>战斗道具</small></button>
                <button type="button" class="btl-cmd-btn pet" data-lszs-command="pet">🐣 精灵<small>切换囧哥</small></button>
                <button type="button" class="btl-cmd-btn run" data-lszs-command="run">🏃 逃跑<small>放弃挑战</small></button>
              </div>
            </div>

            <div class="btl-skill-banner" id="lszsBattleBanner"></div>
            <div class="btl-float-layer" id="lszsFloatLayer"></div>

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

  var VICTORY_AUDIO = '/audio/chat_runner_guitar.mp3';
  function startVictoryAudio() {
    if (LSL.sfx && LSL.sfx.startLoop) LSL.sfx.startLoop(VICTORY_AUDIO, 0.55);
  }
  function stopVictoryAudio() {
    if (LSL.sfx && LSL.sfx.stopLoop) LSL.sfx.stopLoop();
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
      var isExtra = !!stage.extra;
      var num = isExtra ? (stage.extraLabel || '外传') : ('0' + order).slice(-2);
      var bossLabel = (stage.bossNames || []).join('、');
      var locked = !stage.unlocked;
      var cleared = !!stage.cleared;
      var coming = stage.status !== 'available';
      var cardCls = 'lszs-stage-card' + (isExtra ? ' extra' : '') + (locked ? ' locked' : '') +
        (cleared ? ' cleared' : '') + (coming && !locked ? ' coming' : '');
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
    state.displayBattle = null;
    state.animating = false;
    state.result = null;
    state.busy = false;
    state.choiceShown = !state.lines.length;
    ui.dialogueNo.textContent = stage.extra
      ? (stage.extraLabel || '外传')
      : ('第 ' + (stage.order || '?') + ' 关');
    ui.dialogueName.textContent = stage.name || '';
    var bannerBosses = (stage.bossNames || []).join('、');
    ui.dialogueBanner.innerHTML =
      '<span class="lszs-banner-emoji">' + escHtml(stage.emoji || '🌊') + '</span>' +
      '<div class="lszs-banner-main"><b>' + escHtml(stage.name || '') + '</b>' +
        '<small>' + escHtml(stage.subtitle || '') + '</small></div>' +
      (bannerBosses ? '<span class="lszs-banner-boss" title="守关 BOSS">👹 ' + escHtml(bannerBosses) + '</span>' : '') +
      (stage.cleared ? '<span class="lszs-banner-cleared">✅ 已通关</span>' : '') +
      (stage.titleGate
        ? '<span class="lszs-banner-tip">🏷️ ' + (stage.titleGate.passed === false
            ? '需要称号「' + escHtml(stage.titleGate.requiredTitleName || '') + '」'
            : '称号检测通过') + '</span>'
        : '<span class="lszs-banner-tip">📖 背景对话</span>');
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
      var gate = stage.titleGate || null;
      var titlePassed = !gate || gate.passed !== false;
      ui.nextBtn.classList.add('hidden');
      ui.skipBtn.classList.add('hidden');
      ui.choiceBox.classList.remove('hidden');
      ui.enterBattleBtn.textContent = choices.enter.label;
      ui.enterBattleBtn.classList.toggle('hidden', !titlePassed);
      ui.declineBattleBtn.textContent = titlePassed ? choices.decline.label : '返回关卡选择';
      ui.enterBattleBtn.disabled = !!state.busy;
      ui.declineBattleBtn.disabled = !!state.busy;
      if (!titlePassed) {
        var titleName = gate.requiredTitleName || '隆昌大叔';
        ui.choiceTitle.textContent = '📜 对话结束';
        ui.choiceSub.textContent = gate.titleOwned === false
          ? ('你感觉自己错过了什么。请先通关第二关获得并装配称号「' + titleName + '」后再来。')
          : ('你感觉自己错过了什么。请先在称号界面装配称号「' + titleName + '」后再来挑战本关。');
      } else {
        ui.choiceTitle.textContent = '⚔️ 是否进入战斗？';
        ui.choiceSub.textContent = '「' + (stage.name || '') + '」的背景对话已结束，请选择是否进入战斗。';
      }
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
    if (LSL.battleUI && LSL.battleUI.music) LSL.battleUI.music.stop();
    stopVictoryAudio();
    state.stage = null;
    state.battle = null;
    state.displayBattle = null;
    state.animating = false;
    state.battlePanel = 'skills';
    state.currentSkillId = '';
    state.figureLeftKey = '';
    state.figureRightKey = '';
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
     战斗界面（赛尔号风格重制）
     ============================================================ */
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

  function battleSkillMeta(frame) {
    if (!frame || !frame.skillId) return {};
    var sid = frame.skillId;
    var cat = state.skillCatalog || {};
    if (cat[sid]) return cat[sid];
    var bosses = (state.stage && state.stage.bosses) || [];
    for (var i = 0; i < bosses.length; i++) {
      var skills = bosses[i].skills || [];
      for (var j = 0; j < skills.length; j++) {
        if (skills[j].id === sid) return skills[j];
      }
    }
    if (frame.mimickedSkillId && cat[frame.mimickedSkillId]) return cat[frame.mimickedSkillId];
    return {
      name: frame.skillName || sid,
      emoji: '✨',
      type: frame.action === 'mimic' ? 'special' : 'status',
      typeLabel: '',
      power: null,
      pp: 0,
      description: ''
    };
  }

  function mergeLogList(base, extra) {
    var out = (base || []).slice();
    var seen = {};
    out.forEach(function (item) { if (item && item.id != null) seen[item.id] = true; });
    (extra || []).forEach(function (item) {
      if (!item) return;
      if (item.id != null && seen[item.id]) return;
      if (item.id != null) seen[item.id] = true;
      out.push(item);
    });
    if (out.length > 120) out = out.slice(-120);
    return out;
  }

  function captureBattleSides() {
    var b = state.displayBattle || state.battle;
    if (!b) return null;
    var active = activePetOf(b);
    var boss = b.boss || {};
    var teamRoster = {};
    (b.team || []).forEach(function (p) {
      if (p && p.id != null) teamRoster[String(p.id)] = Number(p.hp) || 0;
    });
    var bossRoster = {};
    (b.bosses || []).forEach(function (item, index) {
      if (item && item.id != null) bossRoster[String(item.id) + '#' + index] = Number(item.hp) || 0;
    });
    return {
      left: {
        hp: active ? Number(active.hp) || 0 : 0,
        maxHp: active ? Number(active.maxHp) || 0 : 0,
        stages: (active && active.stages) || {},
        petKey: active ? String(active.id || '') : '',
        roster: teamRoster
      },
      right: {
        hp: Number(boss.hp) || 0,
        maxHp: Number(boss.maxHp) || 0,
        stages: boss.stages || {},
        petKey: String((boss.id || '') + '#' + (Number(b.bossIndex) || 0)),
        roster: bossRoster
      }
    };
  }

  function renderBattleLog(battle) {
    var log = (battle && battle.log) || [];
    if (!log.length) {
      ui.battleLog.innerHTML = '<div class="btl-log-empty">战斗开始！选择技能展开行动。</div>';
      return;
    }
    ui.battleLog.innerHTML = log.map(function (item) {
      var actor = item.actor === 'boss' ? 'boss' : (item.actor === 'player' ? 'player' : 'system');
      var kind = String(item.kind || 'system').replace(/[^a-z]/g, '');
      return '<div class="btl-log-line actor-' + actor + ' kind-' + kind + '">' + escHtml(item.text || '') + '</div>';
    }).join('');
    ui.battleLog.scrollTop = ui.battleLog.scrollHeight;
  }

  function updateCurrentSkillPreview(meta, pp, maxPp) {
    if (!ui.currentSkill) return;
    if (!meta) {
      ui.currentIco.textContent = '✨';
      ui.currentName.textContent = '选择技能';
      ui.currentMeta.textContent = '—';
      return;
    }
    ui.currentIco.textContent = meta.emoji || '✨';
    ui.currentName.textContent = meta.name || '';
    var parts = [];
    if (meta.power != null) parts.push('威力 ' + meta.power);
    if (maxPp) parts.push('PP ' + (pp == null ? maxPp : pp) + '/' + maxPp);
    if (meta.typeLabel) parts.push(meta.typeLabel);
    ui.currentMeta.textContent = parts.join(' · ') || '—';
  }

  function renderSkillPreview(activePet) {
    var skills = (activePet && activePet.skills) || [];
    if (!skills.length) { updateCurrentSkillPreview(null); return; }
    var sid = state.currentSkillId;
    if (skills.indexOf(sid) < 0) {
      sid = skills[0];
      state.currentSkillId = sid;
    }
    var meta = (state.skillCatalog || {})[sid] || { name: sid, emoji: '✨', type: 'status', typeLabel: '' };
    var maxPp = Number(meta.pp) || 0;
    var pp = activePet.pp && activePet.pp[sid] != null ? Number(activePet.pp[sid]) : 0;
    updateCurrentSkillPreview(meta, pp, maxPp);
  }

  function syncBattlePanelUI() {
    if (!ui.skillPanel) return;
    var battle = state.displayBattle || state.battle || {};
    var awaitingSwitch = !!(battle.awaitingSwitch && !battle.finished);
    var panel = state.battlePanel || 'skills';
    if (awaitingSwitch) panel = 'pets';
    ui.skillPanel.classList.toggle('hidden', panel !== 'skills');
    ui.itemPanel.classList.toggle('hidden', panel !== 'item');
    ui.petPanel.classList.toggle('hidden', panel !== 'pets');
    if (ui.cmdButtons && ui.cmdButtons.length) {
      for (var i = 0; i < ui.cmdButtons.length; i++) {
        var btn = ui.cmdButtons[i];
        var cmd = btn.getAttribute('data-lszs-command');
        var activeCmd = panel === 'pets' ? 'pet' : panel;
        btn.classList.toggle('active', cmd === activeCmd);
        if (cmd === 'fight' || cmd === 'item') btn.disabled = awaitingSwitch;
      }
    }
    if (awaitingSwitch) {
      ui.panelTitle.textContent = '🐣 请选择下一只囧哥登场';
      ui.panelHint.textContent = '当前囧哥已经倒下，选择一只存活的囧哥继续战斗';
    } else if (panel === 'skills') {
      ui.panelTitle.textContent = '⚔️ 选择技能 · 本回合行动';
      ui.panelHint.textContent = '点击技能立即释放';
    } else if (panel === 'item') {
      ui.panelTitle.textContent = '🎒 道具';
      ui.panelHint.textContent = '使用道具消耗本回合行动，本回合无法使用技能';
    } else {
      ui.panelTitle.textContent = '🐣 精灵 · 切换囧哥';
      ui.panelHint.textContent = '主动切换消耗本回合行动';
    }
  }

  function setBattlePanel(panel) {
    var battle = state.displayBattle || state.battle || {};
    if (battle.awaitingSwitch && panel !== 'pets') return;
    state.battlePanel = panel;
    syncBattlePanelUI();
    if (panel === 'item' && LSL.items && LSL.items.refresh) {
      LSL.items.refresh().then(function () {
        if (state.active && state.view === 'battle' && state.battlePanel === 'item') renderBattle();
      });
    }
    if (panel === 'pets' || panel === 'item') renderBattle();
  }

  // 沿不规则裂纹切出证书碎片。每块保留原纸面上对应的校徽和字样。
  function shatterDiploma(figure) {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    var original = figure.querySelector('.lszs-diploma');
    var edges = ['0 0', '38% 0', '100% 0', '100% 55%', '100% 100%', '58% 100%', '0 100%', '0 34%'];
    edges.forEach(function (point, i) {
      var piece = original.cloneNode(true);
      piece.className = 'lszs-diploma lszs-shard';
      piece.style.clipPath = 'polygon(46% 48%,' + point + ',' + edges[(i + 1) % edges.length] + ')';
      figure.appendChild(piece);
      var angle = (i - 3) * Math.PI / 4;
      var dx = Math.cos(angle) * (68 + i * 5);
      var dy = Math.sin(angle) * 95;
      var spin = (i % 2 ? 1 : -1) * (65 + i * 17);
      var burst = piece.animate([
        { transform:'none', opacity:1, filter:'brightness(2)' },
        { transform:'translate(' + dx + 'px,' + dy + 'px) rotate(' + spin + 'deg)', opacity:1, offset:.48 },
        { transform:'translate(' + (dx * 1.5) + 'px,' + (dy + 160) + 'px) rotate(' + (spin * 2) + 'deg)', opacity:0 }
      ], { duration:860 + i * 36, easing:'ease-out', fill:'forwards' });
      burst.onfinish = function () { piece.remove(); };
    });
  }

  function renderGuardianEffects(figure, boss, finished) {
    var active = boss.id === 'xian_bei_guard' && !finished && boss.hp > 0;
    var shield = active && !!boss.disguised;
    if (figure.classList.contains('lszs-show-diploma') && !shield &&
        figure.querySelector('.lszs-diploma')) shatterDiploma(figure);
    figure.classList.toggle('lszs-show-diploma', shield);
    figure.classList.toggle('lszs-has-cash', active && boss.debt > 0);
    figure.classList.toggle('lszs-raging', active && boss.rageTurns > 0);
  }

  function renderBattle() {
    var battle = state.displayBattle || state.battle;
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
    var awaitingSwitch = !!(battle.awaitingSwitch && !finished);

    // 顶部回合与状态
    ui.battleRound.textContent = finished ? '对局结束' : ('第 ' + (battle.round || 1) + ' 回合');
    ui.battleLogRound.textContent = finished ? '对局结束' : ('第 ' + (battle.round || 1) + ' 回合');
    if (finished) {
      ui.battleTurn.textContent = battle.winner === 'player' ? '🏆 挑战胜利！' : '💔 挑战失败…';
      ui.battleTurn.className = 'btl-turn-text';
    } else if (state.animating) {
      ui.battleTurn.textContent = '⏳ 行动结算中…';
      ui.battleTurn.className = 'btl-turn-text';
    } else if (awaitingSwitch) {
      ui.battleTurn.textContent = '🐣 请选择下一只囧哥登场';
      ui.battleTurn.className = 'btl-turn-text mine';
    } else if (battle.pendingAction) {
      ui.battleTurn.textContent = '🌀 强制切换 · 本回合仍可行动';
      ui.battleTurn.className = 'btl-turn-text mine';
    } else if (state.busy) {
      ui.battleTurn.textContent = '⏳ 行动结算中…';
      ui.battleTurn.className = 'btl-turn-text';
    } else {
      ui.battleTurn.textContent = '⚡ 轮到你选择行动';
      ui.battleTurn.className = 'btl-turn-text mine';
    }
    var subParts = [];
    if (stage.extra) subParts.push(stage.extraLabel || '外传');
    else if (stage.order) subParts.push('第 ' + stage.order + ' 关');
    if (stage.name) subParts.push(stage.name);
    if (bossCount > 1) subParts.push('BOSS ' + (bossIndex + 1) + '/' + bossCount);
    ui.battleSub.textContent = subParts.join(' · ') || '守关挑战';

    // 左侧：玩家囧哥
    if (activePet) {
      var petElement = elementMeta(activePet.element);
      ui.leftAvatar.textContent = petElement.emoji || '🐣';
      ui.leftLv.textContent = 'Lv.' + (Number(activePet.level) || 1);
      ui.leftName.innerHTML = escHtml(activePet.name || '囧哥') +
        '<span class="btl-thin">' + escHtml((petElement.label || '') + ' · 囧哥') + '</span>';
      var petMax = Number(activePet.maxHp) || 1;
      var petHp = Math.max(0, Number(activePet.hp) || 0);
      var petPct = Math.max(0, Math.min(100, petHp / petMax * 100));
      ui.leftHpFill.style.width = petPct.toFixed(1) + '%';
      ui.leftHpFill.classList.toggle('low', petPct <= 35);
      ui.leftHpText.textContent = petHp + ' / ' + petMax;
      ui.leftStats.innerHTML = LSL.battleUI.statChipsHtml(
        activePet.stats || { atk: 80, def: 80, spa: 100, spd: 90, spe: 100 },
        activePet.stages || {}
      );
      var leftStatus = [];
      if (awaitingSwitch) leftStatus.push(LSL.battleUI.statusChip('🐣 请选择下一只囧哥登场', 'green'));
      if (battle.pendingAction && !awaitingSwitch) leftStatus.push(LSL.battleUI.statusChip('🌀 强制切换 · 仍可行动', 'blue'));
      var globalEffects = battle.playerEffects || {};
      if (Number(globalEffects.statusBlockTurns) > 0) {
        leftStatus.push(LSL.battleUI.statusChip('🪶 属性技能无效 ' + globalEffects.statusBlockTurns + ' 回合', 'purple'));
      }
      if (Number(globalEffects.damageHalfTurns) > 0) {
        leftStatus.push(LSL.battleUI.statusChip('🔒 伤害减半 ' + globalEffects.damageHalfTurns + ' 回合', 'blue'));
      }
      if (Number(activePet.attackHalveUses) > 0) leftStatus.push(LSL.battleUI.statusChip('🏖️ 休假减伤 ×' + activePet.attackHalveUses));
      var peff = activePet.effects || {};
      var roundNo = Number(battle.round) || 0;
      if (peff.critFromRound != null && peff.critUntilRound != null &&
          roundNo >= peff.critFromRound && roundNo <= peff.critUntilRound) {
        leftStatus.push(LSL.battleUI.statusChip('💥 必定暴击', 'red'));
      }
      if (Number(peff.specialHalfTurns) > 0) leftStatus.push(LSL.battleUI.statusChip('✨ 特攻减半 ' + peff.specialHalfTurns, 'blue'));
      if (Number(peff.physicalHalfTurns) > 0) leftStatus.push(LSL.battleUI.statusChip('⚔️ 物攻减半 ' + peff.physicalHalfTurns, 'blue'));
      if (Number(peff.regenTurns) > 0) leftStatus.push(LSL.battleUI.statusChip('💚 喘息回复 ' + peff.regenTurns, 'green'));
      if (Number(peff.dotTurns) > 0) leftStatus.push(LSL.battleUI.statusChip('🌬️ 逆风尿 ' + peff.dotTurns, 'purple'));
      if (Number(peff.selfDotTurns) > 0) leftStatus.push(LSL.battleUI.statusChip('🌬️ 持续伤害 ' + peff.selfDotTurns, 'red'));
      if (petHp <= 0) leftStatus.push(LSL.battleUI.statusChip('💀 已倒下', 'red'));
      ui.leftStatus.innerHTML = leftStatus.join('');

      var leftKey = [activePet.id, activePet.element, activePet.name, activePet.level, 'pet'].join('|');
      if (state.figureLeftKey !== leftKey) {
        state.figureLeftKey = leftKey;
        ui.leftFigure.innerHTML = LSL.battleUI.spriteHtml({
          element: activePet.element,
          name: activePet.name || '囧哥',
          kind: 'pet',
          side: 'left'
        });
      }
      var leftSprite = ui.leftFigure.querySelector('.btl-sprite');
      if (leftSprite) leftSprite.classList.toggle('is-fainted', petHp <= 0);
    } else {
      ui.leftName.textContent = '—';
      ui.leftStats.innerHTML = '';
      ui.leftStatus.innerHTML = '';
      ui.leftHpText.textContent = '0 / 0';
      ui.leftHpFill.style.width = '0%';
      if (state.figureLeftKey !== '') {
        state.figureLeftKey = '';
        ui.leftFigure.innerHTML = '';
      }
    }

    // 右侧：BOSS
    var bossElement = elementMeta(bossMeta.element || boss.element);
    var bossName = boss.name || bossMeta.name || '守关 BOSS';
    ui.rightAvatar.textContent = bossMeta.emoji || bossElement.emoji || '👹';
    ui.rightLv.textContent = 'BOSS';
    ui.rightName.innerHTML = escHtml(bossName) +
      '<span class="btl-thin">' + escHtml((bossElement.label || '') + ' · 守关 BOSS') + '</span>';
    var bossMax = Number(boss.maxHp) || 1;
    var bossHp = Math.max(0, Number(boss.hp) || 0);
    var bossPct = Math.max(0, Math.min(100, bossHp / bossMax * 100));
    ui.rightHpFill.style.width = bossPct.toFixed(1) + '%';
    ui.rightHpFill.classList.toggle('low', bossPct <= 30);
    ui.rightHpText.textContent = bossHp + ' / ' + bossMax;
    ui.rightStats.innerHTML = LSL.battleUI.statChipsHtml(boss.stats || {}, boss.stages || {});
    var rightStatus = [];
    if (boss.passive && boss.passive.name) {
      rightStatus.push(LSL.battleUI.statusChip('🌑 ' + boss.passive.name, 'purple'));
    }
    if (boss.silenceTurns > 0 && !finished) {
      rightStatus.push(LSL.battleUI.statusChip('🔇 沉默 · 剩余 ' + boss.silenceTurns + ' 回合', 'red'));
    }
    if (boss.stunned && !finished) {
      rightStatus.push(LSL.battleUI.statusChip('💫 眩晕 · 无法行动 1 回合', 'purple'));
    }
    if (boss.rageTurns > 0 && !finished) {
      rightStatus.push(LSL.battleUI.statusChip('🔥 狂暴 · 威严剩余 ' + boss.rageTurns + ' 次', 'red'));
    }
    if (boss.reflectActive) rightStatus.push(LSL.battleUI.statusChip('⚖️ 本回合反伤', 'red'));
    if (boss.disguised) {
      rightStatus.push(LSL.battleUI.statusChip('🎓 直攻至多 1 点', 'red'));
      rightStatus.push(LSL.battleUI.statusChip('属性技能追回 ' + boss.debt + ' HP', 'green'));
    } else if (boss.debt) {
      rightStatus.push(LSL.battleUI.statusChip('🧾 欠款 ' + boss.debt + ' HP', 'purple'));
    }
    var beff = boss.effects || {};
    if (beff.critUntilRound && beff.critUntilRound > battle.round) {
      rightStatus.push(LSL.battleUI.statusChip('💥 必定暴击', 'red'));
    }
    if (Number(beff.specialHalfTurns) > 0) rightStatus.push(LSL.battleUI.statusChip('✨ 特攻减伤 ' + beff.specialHalfTurns, 'blue'));
    if (Number(beff.physicalHalfTurns) > 0) rightStatus.push(LSL.battleUI.statusChip('⚔️ 物攻减伤 ' + beff.physicalHalfTurns, 'blue'));
    if (Number(beff.regenTurns) > 0) rightStatus.push(LSL.battleUI.statusChip('💚 喘息回复 ' + beff.regenTurns, 'green'));
    var bossGlobal = battle.bossEffects || {};
    if (Number(bossGlobal.buffBlockTurns) > 0) {
      rightStatus.push(LSL.battleUI.statusChip('🚫 无法强化 ' + bossGlobal.buffBlockTurns + ' 回合', 'purple'));
    }
    if (bossHp <= 0) rightStatus.push(LSL.battleUI.statusChip('💀 已击败', 'red'));
    ui.rightStatus.innerHTML = rightStatus.join('');

    var rightKey = [boss.id, bossIndex, boss.element, bossName, bossMeta.emoji || '', 'boss'].join('|');
    if (state.figureRightKey !== rightKey) {
      state.figureRightKey = rightKey;
      ui.rightFigure.innerHTML = LSL.battleUI.spriteHtml({
        element: bossMeta.element || boss.element,
        name: bossMeta.name || bossName,
        kind: 'boss',
        bossId: boss.id,
        accent: bossMeta.emoji || bossElement.emoji || '👹',
        side: 'right'
      });
      if (boss.id === 'xian_bei_guard') {
        // 独立于角色动作图层，换宠、播放日志和切换面板不会重播亮证动画。
        ui.rightFigure.querySelector('.btl-hero-body').insertAdjacentHTML('beforeend',
          '<img class="btl-hero-art lszs-rage-art" src="/img/hero/boss-xian-bei-rage.png" alt="狂暴怒熊" draggable="false">');
        ui.rightFigure.insertAdjacentHTML('beforeend',
          '<div class="lszs-rage-bonus">狂暴 · 伤害 +10%</div>' +
          '<div class="lszs-cash" aria-hidden="true"><b>¥</b></div>' +
          '<div class="lszs-shield" aria-hidden="true"></div>' +
          '<div class="lszs-diploma" aria-hidden="true">' +
            '<div class="lszs-diploma-paper">' +
              '<img src="/img/uestc-logo.png" alt="" draggable="false">' +
              '<strong>985</strong><span>🐾</span>' +
            '</div>' +
          '</div>');
      }
    }
    renderGuardianEffects(ui.rightFigure, boss, finished);

    // 技能面板
    var catalog = state.skillCatalog || {};
    var skills = activePet ? (activePet.skills || []) : [];
    var locked = !!(state.busy || state.animating || finished);
    var skillsLocked = locked || awaitingSwitch;
    if (!skills.length) {
      ui.battleSkills.style.setProperty('--skill-cols', '1');
      ui.battleSkills.innerHTML = '<div class="btl-empty-panel" style="grid-column:1/-1"><b>没有可用技能</b><small>请检查这只囧哥的携带技能</small></div>';
      updateCurrentSkillPreview(null);
    } else {
      ui.battleSkills.style.setProperty('--skill-cols', String(Math.min(4, Math.max(1, skills.length))));
      ui.battleSkills.innerHTML = skills.map(function (skillId) {
        var meta = catalog[skillId] || { name: skillId, emoji: '✨', type: 'status', typeLabel: '', pp: 0, power: null, description: '' };
        var maxPp = Number(meta.pp) || 0;
        var pp = activePet.pp && activePet.pp[skillId] != null ? Number(activePet.pp[skillId]) : 0;
        var typeCls = ['physical', 'special', 'status'].indexOf(meta.type) >= 0 ? meta.type : 'status';
        var disabled = skillsLocked || pp <= 0;
        var powerText = meta.power != null ? String(meta.power) : '—';
        return '<button type="button" class="btl-skill-card ' + typeCls + '"' +
          ' data-battle-skill="' + escHtml(skillId) + '" data-pp="' + pp + '"' +
          ' title="' + escHtml(meta.description || '') + '"' + (disabled ? ' disabled' : '') + '>' +
          '<div class="btl-skill-top">' +
            '<span class="btl-skill-ico">' + escHtml(meta.emoji || '✨') + '</span>' +
            '<span class="btl-skill-name">' + escHtml(meta.name || skillId) + '</span>' +
            '<span class="btl-skill-type">' + escHtml(meta.typeLabel || '') + '</span>' +
          '</div>' +
          '<div class="btl-skill-stats"><span>PP <b>' + pp + (maxPp ? '/' + maxPp : '') + '</b></span>' +
            '<span>威力 <b>' + escHtml(powerText) + '</b></span></div>' +
          '<div class="btl-skill-desc">' + escHtml(meta.description || meta.short || '') + '</div>' +
          '</button>';
      }).join('');
      renderSkillPreview(activePet);
    }

    // 队伍切换面板
    if (!team.length) {
      ui.battleTeam.innerHTML = '<div class="btl-empty-panel" style="grid-column:1/-1"><b>没有可出战的囧哥</b></div>';
    } else {
      ui.battleTeam.innerHTML = team.map(function (pet) {
        var pEl = elementMeta(pet.element);
        var isActive = pet.id === battle.activePetId;
        var alive = pet.hp > 0;
        var disabled = locked || isActive || !alive;
        var hpMax = Number(pet.maxHp) || 1;
        var hpPct = Math.max(0, Math.min(100, Number(pet.hp) / hpMax * 100));
        return '<button type="button" class="btl-pet-card' + (isActive ? ' active' : '') + (alive ? '' : ' dead') + '"' +
          ' data-battle-switch="' + escHtml(pet.id) + '"' +
          ' data-active="' + (isActive ? '1' : '0') + '" data-alive="' + (alive ? '1' : '0') + '"' +
          (disabled ? ' disabled' : '') + '>' +
          '<span class="btl-pet-ico">' + escHtml(pEl.emoji || '🐣') + '</span>' +
          '<span class="btl-pet-info"><b>' + escHtml(pet.name || '囧哥') + '</b>' +
            '<small>' + (Number(pet.level) || 1) + '级 · HP ' + Number(pet.hp) + '/' + Number(pet.maxHp) +
            (isActive ? ' · 当前出战' : '') + '</small>' +
            '<span class="btl-pet-hp"><i style="width:' + hpPct.toFixed(1) + '%"></i></span></span>' +
          '</button>';
      }).join('');
    }

    renderBattleLog(battle);
    renderBattleItems(skillsLocked, finished);
    syncBattlePanelUI();
    if (!state.result) {
      ui.battleResult.classList.add('hidden');
      stopVictoryAudio();
    }
  }

  function renderBattleItems(locked, finished) {
    if (!ui.battleItems) return;
    var battle = state.displayBattle || state.battle || {};
    var items = (LSL.items && LSL.items.getItems) ? LSL.items.getItems().filter(function(item) {
      return item.usage === 'battle' || (item.usage === 'stage_04' && state.stage && state.stage.id === 'stage_04' && item.count > 0);
    }) : [];
    if (!items.length) {
      ui.battleItems.innerHTML = '<div class="btl-item-empty"><b>🎒 正在加载道具…</b><small>请稍候，或前往大厅「道具商店」购买</small></div>';
      if (!state.itemLoading && LSL.items && LSL.items.refresh && !LSL.items.isLoaded()) {
        state.itemLoading = true;
        LSL.items.refresh().then(function () {
          state.itemLoading = false;
          if (state.active && state.view === 'battle') renderBattle();
        });
      }
      return;
    }
    ui.battleItems.innerHTML = items.map(function (item) {
      var count = Number(item.count) || 0;
      var disabled = !!locked || count <= 0 || !!finished;
      var special = item.id === 'dou_er_dun_file';
      var uses = Number(battle.douErDunUses) || 0;
      if (special && uses <= 0) disabled = true;
      var label = special ? (uses > 0 ? '使用' : '次数耗尽') : (count > 0 ? '使用' : '无库存');
      return '<div class="btl-item-card">' +
        '<span class="btl-item-ico">' + escHtml(item.emoji || '🧪') + '</span>' +
        '<span class="btl-item-info"><b>' + escHtml(item.name || '') + (special ? ' · 剩余 ' + uses + '/3 次' : ' ×' + count) + '</b>' +
          '<small>' + escHtml(item.short || item.description || '') + '（消耗本回合行动）</small></span>' +
        '<button type="button" class="btl-item-use" data-use-item="' + escHtml(item.id) + '"' +
          ' data-count="' + count + '"' + (disabled ? ' disabled' : '') + '>' + label + '</button>' +
      '</div>';
    }).join('');
  }

  async function battleAction(payload) {
    if (state.busy || state.animating || !state.battle || state.battle.finished) return;
    var display = state.displayBattle || state.battle;
    if (display && display.awaitingSwitch && !(payload && payload.action === 'switch')) return;
    if (payload && payload.skill) state.currentSkillId = payload.skill;
    if (payload && payload.action === 'switch') state.battlePanel = 'skills';
    state.busy = true;
    renderBattle();
    try {
      var data = await LSL.api.post('/api/liushui_zhishang/battle/action', payload, {
        token: LSL.auth.getToken()
      });
      if (!state.active) return;
      await applyBattleResponse(data);
    } catch (err) {
      state.busy = false;
      state.animating = false;
      if (!state.active) return;
      if (handleAuthError(err)) return;
      showToast(err.message || '行动失败，请稍后重试', true);
      renderBattle();
    }
  }

  async function applyBattleResponse(data) {
    if (data && data.skillCatalog) state.skillCatalog = data.skillCatalog;
    if (data && data.progress) state.progress = data.progress;
    if (data && data.user && LSL.auth.updateUser) LSL.auth.updateUser(data.user);
    if (data && data.items && LSL.items && LSL.items.applyItemsPayload) LSL.items.applyItemsPayload(data);
    var nextBattle = data && data.battle;
    if (!nextBattle) {
      state.busy = false;
      state.animating = false;
      renderBattle();
      return;
    }
    var prev = state.displayBattle;
    var frames = Array.isArray(nextBattle.timeline) ? nextBattle.timeline.slice() : [];
    var canAnimate = !!(prev && frames.length && !prev.finished && state.view === 'battle');
    if (canAnimate) {
      state.busy = true;
      state.animating = true;
      var baseLog = (prev.log || []).slice();
      state.battle = nextBattle;
      // 动画播放期间保持回合开始前的显示状态，由每个动作帧依次推进血量与状态
      state.displayBattle = Object.assign({}, prev, { log: baseLog, timeline: [] });
      state.currentSkillId = '';
      renderBattle();
      await LSL.battleUI.playTimeline({
        frames: frames,
        root: ui.btlScene,
        leftFigure: ui.leftFigure,
        rightFigure: ui.rightFigure,
        bannerEl: ui.battleBanner,
        floatLayer: ui.floatLayer,
        speed: 1,
        isAlive: function () {
          return !!(state.active && state.view === 'battle' && state.displayBattle);
        },
        sideOf: function (frame) {
          return frame.actor === 'player' ? 'left' : (frame.actor === 'boss' ? 'right' : 'system');
        },
        actorLabel: function (frame, side) {
          if (side === 'left') {
            var p = activePetOf(state.displayBattle);
            return p ? (p.name || '囧哥') : '囧哥';
          }
          var b = state.displayBattle && state.displayBattle.boss;
          return b ? (b.name || 'BOSS') : 'BOSS';
        },
        skillMetaOf: function (frame) { return battleSkillMeta(frame); },
        capture: captureBattleSides,
        applyState: function (frameState) {
          var log = (state.displayBattle && state.displayBattle.log) || [];
          state.displayBattle = Object.assign({}, state.displayBattle || {}, frameState, {
            log: log,
            timeline: []
          });
          renderBattle();
        },
        appendLogs: function (logs) {
          var current = (state.displayBattle && state.displayBattle.log) || [];
          state.displayBattle = Object.assign({}, state.displayBattle, {
            log: mergeLogList(current, logs)
          });
          renderBattle();
        }
      });
      if (!state.active) return;
      state.animating = false;
      state.busy = false;
      state.displayBattle = Object.assign({}, state.battle, {
        log: (state.battle.log || []).slice(),
        timeline: []
      });
      state.currentSkillId = '';
      if (state.battle.finished) {
        showBattleResult(data);
      } else {
        state.result = null;
        if (ui.battleResult) ui.battleResult.classList.add('hidden');
        renderBattle();
      }
    } else {
      state.busy = false;
      state.animating = false;
      state.battle = nextBattle;
      state.displayBattle = Object.assign({}, nextBattle, {
        log: (nextBattle.log || []).slice(),
        timeline: []
      });
      state.currentSkillId = '';
      if (nextBattle.finished) {
        showBattleResult(data);
      } else {
        state.result = null;
        if (ui.battleResult) ui.battleResult.classList.add('hidden');
        renderBattle();
      }
    }
  }

  function showBattleResult(data) {
    if (LSL.battleUI && LSL.battleUI.music) LSL.battleUI.music.stop();
    var battle = state.battle || {};
    var stage = state.stage || {};
    var won = battle.winner === 'player';
    if (won) startVictoryAudio();
    else stopVictoryAudio();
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

    if (stage.id === 'stage_04') {
      ui.resultTitle.textContent = won ? '胜利 · 夺回公章' : '败北 · 名单被扣';
      ui.resultSub.textContent = won
        ? '社长选举延期。等火锅集他们六人回来，全员投票。'
        : '大专军士长扣下了原始名单。明早的社长选举还差六票。';
    }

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
    if (state.stage.titleGate && state.stage.titleGate.passed === false) {
      showToast('请先装配称号「' + (state.stage.titleGate.requiredTitleName || '隆昌大叔') + '」', true);
      return;
    }
    state.busy = true;
    ui.enterBattleBtn.disabled = true;
    ui.nextBtn.disabled = true;
    stopVictoryAudio();
    if (LSL.battleUI && LSL.battleUI.music) LSL.battleUI.music.start();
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
      state.displayBattle = data.battle
        ? Object.assign({}, data.battle, { log: (data.battle.log || []).slice(), timeline: [] })
        : null;
      if (data && data.items && LSL.items && LSL.items.applyItemsPayload) LSL.items.applyItemsPayload(data);
      state.result = null;
      state.animating = false;
      state.battlePanel = 'skills';
      state.currentSkillId = '';
      state.itemLoading = false;
      state.figureLeftKey = '';
      state.figureRightKey = '';
      if (data.progress) state.progress = data.progress;
      if (ui.battleResult) ui.battleResult.classList.add('hidden');
      setView('battle');
      renderBattle();
    } catch (err) {
      state.busy = false;
      ui.enterBattleBtn.disabled = false;
      ui.nextBtn.disabled = false;
      if (LSL.battleUI && LSL.battleUI.music) LSL.battleUI.music.stop();
      if (!state.active) return;
      if (handleAuthError(err)) return;
      showToast(err.message || '进入战斗失败，请稍后重试', true);
      if (err.code === 'STAGE_LOCKED' || err.code === 'STAGE_COMING_SOON') backToStages();
    }
  }

  function leaveBattle() {
    if (state.animating) return;
    if (state.battle && !state.battle.finished) {
      if (!window.confirm('确定要放弃当前挑战并返回关卡选择吗？')) return;
    }
    backToStages();
  }

  function start() {
    var user = LSL.auth.getUser();
    if (!user || !LSL.auth.isLoggedIn()) return;
    stopVictoryAudio();
    state.active = true;
    state.busy = false;
    state.stage = null;
    state.battle = null;
    state.displayBattle = null;
    state.animating = false;
    state.battlePanel = 'skills';
    state.currentSkillId = '';
    state.itemLoading = false;
    state.figureLeftKey = '';
    state.figureRightKey = '';
    state.result = null;
    state.comingStage = null;
    state.phase = 'intro';
    if (LSL.items && LSL.items.refresh) LSL.items.refresh();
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
    state.animating = false;
    if (LSL.battleUI && LSL.battleUI.music) LSL.battleUI.music.stop();
    stopVictoryAudio();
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
      choiceTitle: $('#lszsChoiceTitle'),
      choiceSub: $('#lszsChoiceSub'),
      enterBattleBtn: $('#btnLszsEnterBattle'),
      declineBattleBtn: $('#btnLszsDeclineBattle'),
      comingView: $('#lszsComingView'),
      comingEmoji: $('#lszsComingEmoji'),
      comingStage: $('#lszsComingStage'),
      comingSub: $('#lszsComingSub'),
      battleView: $('#lszsBattleView'),
      btlScene: $('#lszsBtlScene'),
      leftAvatar: $('#lszsLeftAvatar'),
      leftLv: $('#lszsLeftLv'),
      leftName: $('#lszsLeftName'),
      leftHpFill: $('#lszsLeftHpFill'),
      leftHpText: $('#lszsLeftHpText'),
      leftStats: $('#lszsLeftStats'),
      leftStatus: $('#lszsLeftStatus'),
      leftFigure: $('#lszsLeftFigure'),
      rightAvatar: $('#lszsRightAvatar'),
      rightLv: $('#lszsRightLv'),
      rightName: $('#lszsRightName'),
      rightHpFill: $('#lszsRightHpFill'),
      rightHpText: $('#lszsRightHpText'),
      rightStats: $('#lszsRightStats'),
      rightStatus: $('#lszsRightStatus'),
      rightFigure: $('#lszsRightFigure'),
      battleRound: $('#lszsBattleRound'),
      battleTurn: $('#lszsBattleTurn'),
      battleSub: $('#lszsBattleSub'),
      battleLogRound: $('#lszsBattleLogRound'),
      battleLog: $('#lszsBattleLog'),
      currentSkill: $('#lszsCurrentSkill'),
      currentIco: $('#lszsCurrentIco'),
      currentName: $('#lszsCurrentName'),
      currentMeta: $('#lszsCurrentMeta'),
      panelTitle: $('#lszsPanelTitle'),
      panelHint: $('#lszsPanelHint'),
      skillPanel: $('#lszsSkillPanel'),
      itemPanel: $('#lszsItemPanel'),
      petPanel: $('#lszsPetPanel'),
      battleSkills: $('#lszsBattleSkills'),
      battleTeam: $('#lszsBattleTeam'),
      battleItems: $('#lszsBattleItems'),
      battleBanner: $('#lszsBattleBanner'),
      floatLayer: $('#lszsFloatLayer'),
      cmdButtons: Array.prototype.slice.call(rootEl.querySelectorAll('[data-lszs-command]')),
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
    rootEl.querySelector('.btl-cmd-grid').addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-lszs-command]') : null;
      if (!btn || btn.disabled) return;
      playClick();
      var cmd = btn.getAttribute('data-lszs-command');
      if (cmd === 'fight') setBattlePanel('skills');
      else if (cmd === 'item') setBattlePanel('item');
      else if (cmd === 'pet') setBattlePanel('pets');
      else if (cmd === 'run') leaveBattle();
    });
    ui.battleSkills.addEventListener('mouseover', function (e) {
      var card = e.target && e.target.closest ? e.target.closest('[data-battle-skill]') : null;
      if (!card || card.disabled) return;
      var battle = state.displayBattle || state.battle;
      var active = activePetOf(battle);
      if (!active) return;
      var sid = card.getAttribute('data-battle-skill');
      var meta = (state.skillCatalog || {})[sid];
      if (!meta) return;
      var pp = active.pp && active.pp[sid] != null ? Number(active.pp[sid]) : 0;
      updateCurrentSkillPreview(meta, pp, Number(meta.pp) || 0);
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
    ui.battleItems.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-use-item]') : null;
      if (!btn || btn.disabled) return;
      playClick();
      battleAction({ action: 'item', itemId: btn.getAttribute('data-use-item') });
    });
    ui.resultRetry.addEventListener('click', function () {
      playClick();
      stopVictoryAudio();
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
