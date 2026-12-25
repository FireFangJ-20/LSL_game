/* 共享战斗界面工具：角色构造、状态芯片与回合动画播放器
 * 供「八圣农贸市场大战」与「流水之殇」战斗界面共用。
 */
(function () {
  'use strict';
  var LSL = window.LSL;

  var ELEMENT_THEME = {
    water: { emoji: '💧', label: '水系' },
    fire: { emoji: '🔥', label: '火系' },
    grass: { emoji: '🌿', label: '草系' },
    coco: { emoji: '🍫', label: '可可系' }
  };
  var BOSS_ART = {
    xian_bei_guard: 'boss-xian-bei',
    leshan_ge: 'boss-leshan-ge',
    zeng_yong: 'boss-zeng-yong',
    zhou_chang_zhang: 'boss-zhou-chang-zhang',
    lao_shi_fu_wo_ai_wo_jia: 'boss-wo-ai-wo-jia',
    ke_ke_ying_zi: 'boss-ke-ke-ying-zi'
  };
  var STAT_LABELS = {
    atk: '攻击', def: '防御', spa: '特攻', spd: '特防', spe: '速度'
  };
  var STAT_ICONS = {
    atk: '⚔️', def: '🛡️', spa: '✨', spd: '🔮', spe: '💨'
  };
  var STAT_ORDER = ['atk', 'def', 'spa', 'spd', 'spe'];

  function esc(text) {
    return LSL.util && LSL.util.escHtml ? LSL.util.escHtml(text) : String(text == null ? '' : text);
  }

  function wait(ms) {
    return new Promise(function (resolve) { setTimeout(resolve, ms); });
  }

  function themeOf(element, kind) {
    if (element && ELEMENT_THEME[element]) return element;
    return kind === 'boss' ? 'fire' : 'water';
  }

  /**
   * 构造囧哥角色 HTML：使用人物立绘资源，火/水/草/可可四系通过换色区分。
   * opts: { element, name, kind: 'pet'|'boss', bossId, accent, side: 'left'|'right' }
   */
  function spriteHtml(opts) {
    opts = opts || {};
    var kind = opts.kind === 'boss' ? 'boss' : 'pet';
    var theme = themeOf(opts.element, kind);
    var art = kind === 'boss' && BOSS_ART[opts.bossId]
      ? BOSS_ART[opts.bossId] : 'hero-' + theme;
    var meta = ELEMENT_THEME[opts.element] || ELEMENT_THEME[theme] || { emoji: '❓', label: '' };
    var accent = opts.accent || meta.emoji || '✨';
    var name = opts.name || (kind === 'boss' ? 'BOSS' : '囧哥');
    return '' +
      '<div class="btl-sprite theme-' + theme + '">' +
        '<div class="btl-hero theme-' + theme + (kind === 'boss' ? ' is-boss' : '') + '">' +
          '<i class="btl-hero-aura"></i>' +
          '<i class="btl-hero-shadow"></i>' +
          '<div class="btl-hero-body">' +
            '<img class="btl-hero-art" src="/img/hero/' + art + '.png?v=040" alt="' + esc(name) + '" draggable="false">' +
          '</div>' +
          '<div class="btl-hero-tag">' + esc(name) + '</div>' +
        '</div>' +
      '</div>';
  }

  function statChipsHtml(stats, stages) {
    stats = stats || {};
    stages = stages || {};
    return STAT_ORDER.map(function (key) {
      var value = stats[key];
      if (value == null) return '';
      var stage = Number(stages[key]) || 0;
      var cls = stage > 0 ? ' up' : (stage < 0 ? ' down' : '');
      var stageText = stage ? '<em>' + (stage > 0 ? '+' : '') + stage + '</em>' : '';
      return '<span class="btl-stat-chip' + cls + '" title="' + STAT_LABELS[key] + '">' +
        STAT_ICONS[key] + ' ' + STAT_LABELS[key] + ' <b>' + esc(value) + '</b>' + stageText + '</span>';
    }).join('');
  }

  function statusChip(text, cls) {
    return '<span class="btl-status-chip' + (cls ? ' ' + cls : '') + '">' + esc(text) + '</span>';
  }

  function clearClassLater(el, cls, ms) {
    if (!el) return;
    setTimeout(function () { el.classList.remove(cls); }, ms);
  }

  function addFxClass(el, cls, ms) {
    if (!el) return;
    el.classList.remove(cls);
    // 强制重排以便重复触发同一动画
    void el.offsetWidth;
    el.classList.add(cls);
    clearClassLater(el, cls, ms);
  }

  function floatLayerOf(root, provided) {
    return provided || root.querySelector('.btl-float-layer');
  }

  function rosterHp(sideCap, key) {
    if (!sideCap || !sideCap.roster || !key) return null;
    if (!Object.prototype.hasOwnProperty.call(sideCap.roster, key)) return null;
    return Number(sideCap.roster[key]);
  }

  function pointOf(root, el, ratioY) {
    if (!root || !el) return null;
    var rr = root.getBoundingClientRect();
    var er = el.getBoundingClientRect();
    return {
      x: er.left - rr.left + er.width / 2,
      y: er.top - rr.top + er.height * (ratioY == null ? 0.45 : ratioY)
    };
  }

  function floatText(root, layer, el, text, cls) {
    if (!root || !layer || !el) return;
    var p = pointOf(root, el, 0.4);
    if (!p) return;
    var span = document.createElement('span');
    span.className = 'btl-float' + (cls ? ' ' + cls : '');
    span.textContent = text;
    span.style.left = p.x + 'px';
    span.style.top = p.y + 'px';
    layer.appendChild(span);
    setTimeout(function () {
      if (span.parentNode) span.parentNode.removeChild(span);
    }, 1500);
  }

  function ringAt(root, layer, el) {
    if (!root || !layer || !el) return;
    var p = pointOf(root, el, 0.5);
    if (!p) return;
    var ring = document.createElement('div');
    ring.className = 'btl-hit-ring';
    ring.style.left = p.x + 'px';
    ring.style.top = p.y + 'px';
    ring.style.transform = 'translate(-50%,-50%)';
    layer.appendChild(ring);
    setTimeout(function () {
      if (ring.parentNode) ring.parentNode.removeChild(ring);
    }, 1000);
  }

  function launchProjectile(root, layer, fromEl, toEl, color) {
    if (!root || !layer || !fromEl || !toEl) return;
    var from = pointOf(root, fromEl, 0.42);
    var to = pointOf(root, toEl, 0.45);
    if (!from || !to) return;
    var orb = document.createElement('div');
    orb.className = 'btl-projectile';
    if (color) {
      orb.style.setProperty('--p-color', color);
      orb.style.setProperty('--p-glow', color);
    }
    orb.style.left = (from.x - 13) + 'px';
    orb.style.top = (from.y - 13) + 'px';
    layer.appendChild(orb);
    var dx = to.x - from.x;
    var dy = to.y - from.y;
    if (orb.animate) {
      var anim = orb.animate([
        { transform: 'translate(0,0) scale(.7)', opacity: 0.75 },
        { transform: 'translate(' + (dx * 0.55) + 'px,' + (dy * 0.45 - 26) + 'px) scale(1.15)', opacity: 1, offset: 0.6 },
        { transform: 'translate(' + dx + 'px,' + dy + 'px) scale(.85)', opacity: 1 }
      ], { duration: 1800, easing: 'ease-in', fill: 'forwards' });
      anim.onfinish = function () {
        if (orb.parentNode) orb.parentNode.removeChild(orb);
      };
    } else {
      setTimeout(function () {
        if (orb.parentNode) orb.parentNode.removeChild(orb);
      }, 1800);
    }
  }

  function showBanner(bannerEl, text, cls, ms) {
    if (!bannerEl) return;
    bannerEl.textContent = text;
    bannerEl.className = 'btl-skill-banner show' + (cls ? ' ' + cls : '');
    if (bannerEl._hideTimer) clearTimeout(bannerEl._hideTimer);
    bannerEl._hideTimer = setTimeout(function () {
      bannerEl.classList.remove('show');
    }, ms || 1250);
  }

  /**
   * 按顺序播放战斗时间线：
   * 1) 播放当前行动方动画（突进 / 施法 / 模仿 / 切换）
   * 2) 应用该帧后的状态（调用方更新血条、能力等级、精灵与战报）
   * 3) 根据前后状态差异触发受击、扣血/回血飘字、能力变化、倒下与换宠动画
   * 4) 等待后进入下一帧
   */
  async function playTimeline(options) {
    options = options || {};
    var frames = options.frames || [];
    if (!frames.length) return;
    var speed = Number(options.speed) > 0 ? Number(options.speed) : 1;
    var root = options.root;
    var leftFigure = options.leftFigure;
    var rightFigure = options.rightFigure;
    var bannerEl = options.bannerEl;
    var layer = floatLayerOf(root, options.floatLayer);
    var isAlive = options.isAlive || function () { return true; };
    var w = function (ms) { return wait(Math.max(10, Math.round(ms / speed))); };

    function figureOf(side) {
      return side === 'left' ? leftFigure : (side === 'right' ? rightFigure : null);
    }
    function spriteOf(side) {
      var fig = figureOf(side);
      return fig ? (fig.querySelector('.btl-sprite') || fig) : null;
    }

    for (var i = 0; i < frames.length; i++) {
      if (!isAlive()) return;
      var frame = frames[i] || {};
      var side = options.sideOf ? options.sideOf(frame) : (frame.actor === 'player' ? 'left' : (frame.actor === 'boss' ? 'right' : 'system'));
      var isSystem = side !== 'left' && side !== 'right';
      var actorSprite = spriteOf(side);
      var targetSide = side === 'left' ? 'right' : (side === 'right' ? 'left' : '');
      var targetSprite = spriteOf(targetSide);
      var actorFigure = figureOf(side);
      var targetFigure = figureOf(targetSide);
      var meta = options.skillMetaOf ? (options.skillMetaOf(frame) || {}) : {};
      var action = frame.action || 'skill';
      var skillType = meta.type || 'status';
      var before = options.capture ? options.capture() : null;

      if (bannerEl) {
        if (isSystem) {
          var sysLog = (frame.logs || [])[0];
          if (sysLog) showBanner(bannerEl, '◆ ' + (frame.skillName || '回合结算'), 'system', 1400 / speed);
        } else {
          var actorLabel = options.actorLabel ? options.actorLabel(frame, side) : (frame.actor || '');
          var skillName = frame.skillName || meta.name || '行动';
          var cls = side === 'right' ? 'enemy' : '';
          if (action === 'mimic') cls = 'mimic';
          if (action === 'switch') {
            showBanner(bannerEl, actorLabel + (frame.afterFaint ? ' 选择新囧哥登场' : ' 切换了囧哥'), cls, 2200 / speed);
          } else if (action === 'skip') {
            showBanner(bannerEl, actorLabel + (frame.reason ? ' 因' + frame.reason + '无法行动' : ' 跳过行动'), 'system', 1400 / speed);
          } else if (action === 'item') {
            showBanner(bannerEl, actorLabel + ' 使用了【' + skillName + '】（消耗本回合行动）', cls, 2600 / speed);
          } else if (action === 'mimic') {
            var mimicOf = frame.mimickedSkillName ? ('【' + frame.mimickedSkillName + '】') : '';
            showBanner(bannerEl, actorLabel + ' 使用【' + skillName + '】模仿了' + mimicOf + '！', 'mimic', 3600 / speed);
          } else {
            showBanner(bannerEl, actorLabel + ' 使用了【' + skillName + '】！', cls, 3400 / speed);
          }
        }
      }

      if (options.onFrameStart) options.onFrameStart(frame, side);

      // 1) 行动方前置动画（单次技能播放约 4-5 秒；特殊攻击等弹道命中后再进行状态更迭）
      var tailWait = isSystem ? 1200 : 430;
      if (!isSystem) {
        if (action === 'switch') {
          await w(800);
          tailWait = 1600;
        } else if (action === 'skip') {
          await w(900);
          tailWait = 600;
        } else if (action === 'item') {
          addFxClass(actorSprite, 'anim-heal', 1800 / speed);
          await w(1100);
          tailWait = 1500;
        } else if (action === 'mimic') {
          addFxClass(actorSprite, 'anim-mimic', 3600 / speed);
          await w(1600);
          launchProjectile(root, layer, actorFigure, targetFigure, '#c39bff');
          await w(1800);
          tailWait = 1400;
        } else if (skillType === 'physical') {
          addFxClass(actorSprite, 'anim-lunge-' + side, 3800 / speed);
          await w(2000);
          tailWait = 2400;
        } else if (skillType === 'special') {
          addFxClass(actorSprite, 'anim-cast', 3400 / speed);
          await w(1000);
          launchProjectile(root, layer, actorFigure, targetFigure, options.projectileColor || '#7de6ff');
          await w(1800);
          tailWait = 1800;
        } else {
          addFxClass(actorSprite, 'anim-cast', 3400 / speed);
          await w(2000);
          tailWait = 2400;
        }
      }

      // 2) 状态更迭（调用方渲染最新帧状态；此处不直接改数值）
      if (options.applyState) options.applyState(frame.state, frame);

      // 3) 战报追加
      if (options.appendLogs && frame.logs && frame.logs.length) {
        options.appendLogs(frame.logs, frame);
      }

      // 4) 前后状态差异动画（受击 / 回血 / 能力变化 / 换宠 / 倒下）
      var after = options.capture ? options.capture() : null;
      if (action === 'item' && actorFigure && Number(frame.restoredPp) > 0) {
        floatText(root, layer, actorFigure, '+' + Number(frame.restoredPp) + ' PP', 'buff');
      }
      if (!isSystem && targetSprite && action !== 'switch' && action !== 'skip' && action !== 'item') {
        ringAt(root, layer, targetFigure);
      }
      if (before && after) {
        ['left', 'right'].forEach(function (s) {
          var b = before[s] || {};
          var a = after[s] || {};
          var fig = figureOf(s);
          var spr = spriteOf(s);
          if (!fig || !spr) return;
          var hpBefore = Number(b.hp) || 0;
          var hpAfter = Number(a.hp) || 0;
          var keyChanged = !!(a.petKey && b.petKey && a.petKey !== b.petKey);
          if (keyChanged) {
            // 换宠 / 换 BOSS：旧角色可能倒下并由新角色满血接替，不能误判为回血
            var oldAfterHp = rosterHp(a, b.petKey);
            if (oldAfterHp != null && hpBefore > 0 && oldAfterHp <= 0) {
              floatText(root, layer, fig, '击倒！', 'faint');
            }
            addFxClass(spr, 'anim-switch-in', 1400 / speed);
            return;
          }
          if (hpAfter < hpBefore) {
            addFxClass(spr, 'anim-hit', 1200 / speed);
            floatText(root, layer, fig, '-' + (hpBefore - hpAfter), 'dmg');
          } else if (hpAfter > hpBefore) {
            addFxClass(spr, 'anim-heal', 1400 / speed);
            floatText(root, layer, fig, '+' + (hpAfter - hpBefore), 'heal');
          }
          // 能力等级变化
          var bStages = b.stages || {};
          var aStages = a.stages || {};
          var changed = [];
          STAT_ORDER.forEach(function (key) {
            var diff = (Number(aStages[key]) || 0) - (Number(bStages[key]) || 0);
            if (diff) {
              changed.push({ key: key, diff: diff });
            }
          });
          if (changed.length) {
            var hasUp = changed.some(function (c) { return c.diff > 0; });
            addFxClass(spr, 'anim-buff', 1400 / speed);
            var item = changed[0];
            floatText(root, layer, fig,
              STAT_LABELS[item.key] + (item.diff > 0 ? ' +' : ' ') + item.diff,
              hasUp ? 'buff' : 'debuff');
          }
          // 倒下
          if (hpAfter <= 0 && hpBefore > 0) {
            addFxClass(spr, 'anim-faint', 1400 / speed);
          }
        });
      }

      await w(tailWait);
      if (options.onFrameEnd) options.onFrameEnd(frame, side);
    }
  }

  // 战斗背景音乐：战斗期间循环播放 /audio/seer.mp3，离开战斗或结算时停止。
  // 浏览器自动播放受限时，会在下一次点击 / 按键时自动恢复播放。
  var battleMusic = (function () {
    var SRC = '/audio/seer.mp3';
    var audio = null;
    var desired = false;
    var unlockBound = false;
    var unlockHandler = null;

    function ensureAudio() {
      if (audio) return audio;
      if (typeof Audio === 'undefined') return null;
      audio = new Audio(SRC);
      audio.loop = true;
      audio.preload = 'auto';
      audio.volume = 0.55;
      audio.addEventListener('ended', function () {
        if (desired) {
          try { audio.currentTime = 0; } catch (err) { /* ignore */ }
          var p = audio.play();
          if (p && p.catch) p.catch(function () {});
        }
      });
      return audio;
    }

    function removeUnlockListeners() {
      if (!unlockBound || !unlockHandler) return;
      document.removeEventListener('pointerdown', unlockHandler, true);
      document.removeEventListener('keydown', unlockHandler, true);
      document.removeEventListener('touchstart', unlockHandler, true);
      unlockBound = false;
      unlockHandler = null;
    }

    function bindUnlockListeners() {
      if (unlockBound) return;
      unlockBound = true;
      unlockHandler = function () {
        if (!desired) return;
        var a = ensureAudio();
        if (!a) return;
        var p = a.play();
        if (p && p.then) {
          p.then(function () {
            if (!desired) { try { a.pause(); } catch (err) {} }
            removeUnlockListeners();
          }).catch(function () { /* 继续保持监听，等待下一次用户手势 */ });
        } else {
          removeUnlockListeners();
        }
      };
      document.addEventListener('pointerdown', unlockHandler, true);
      document.addEventListener('keydown', unlockHandler, true);
      document.addEventListener('touchstart', unlockHandler, true);
    }

    function playNow() {
      if (!desired) return;
      var a = ensureAudio();
      if (!a) return;
      if (!a.paused) {
        removeUnlockListeners();
        return;
      }
      var p;
      try {
        p = a.play();
      } catch (err) {
        bindUnlockListeners();
        return;
      }
      if (p && p.then) {
        p.then(function () {
          if (!desired) { try { a.pause(); } catch (err) {} }
          else removeUnlockListeners();
        }).catch(function () {
          bindUnlockListeners();
        });
      } else {
        removeUnlockListeners();
      }
    }

    function start() {
      desired = true;
      playNow();
    }

    function pause() {
      desired = false;
      removeUnlockListeners();
      if (audio) audio.pause();
    }

    function stop() {
      pause();
      if (audio) {
        try { audio.currentTime = 0; } catch (err) { /* ignore */ }
      }
    }

    function isPlaying() {
      return !!(desired && audio && !audio.paused && !audio.ended);
    }

    function isDesired() {
      return desired;
    }

    return {
      src: SRC,
      start: start,
      pause: pause,
      stop: stop,
      isPlaying: isPlaying,
      isDesired: isDesired
    };
  })();

  // 道具库存读取入口：实际购买与库存状态由核心模块 LSL.items 管理
  var itemApi = {
    list: function () {
      return (LSL.items && LSL.items.getItems) ? LSL.items.getItems() : [];
    },
    count: function (itemId) {
      return (LSL.items && LSL.items.getCount) ? LSL.items.getCount(itemId) : 0;
    }
  };

  LSL.battleUI = {
    music: battleMusic,
    items: itemApi,
    ELEMENT_THEME: ELEMENT_THEME,
    STAT_LABELS: STAT_LABELS,
    STAT_ICONS: STAT_ICONS,
    STAT_ORDER: STAT_ORDER,
    spriteHtml: spriteHtml,
    statChipsHtml: statChipsHtml,
    statusChip: statusChip,
    floatText: floatText,
    showBanner: showBanner,
    playTimeline: playTimeline
  };
})();
