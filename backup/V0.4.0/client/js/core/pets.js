/* 囧哥管理弹窗：隆昌厂房（仓库，最多 40 只）与统领C16（背包，最多 6 只）。
 * 支持查看等级/体力、升级（1–4 级）、带进背包 / 放回仓库、装配首发、放生、学习技能与携带技能。
 * 数据接口：GET /api/pets、GET /api/pets/detail、POST /api/pets/{move,assemble,release,learn,equip,level-up}。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var $ = LSL.util.$;
  var $$ = LSL.util.$$;
  var esc = LSL.util.escHtml;
  var ui = {};
  var state = {
    data: null,
    tab: 'backpack',
    selectedId: '',
    detail: null,
    detailTab: 'learned',
    loading: false,
    detailLoading: false,
    busy: false
  };

  function init() {
    ui.modal = $('#petModal');
    if (!ui.modal) return;
    ui.list = $('#petList');
    ui.detail = $('#petDetail');
    ui.msg = $('#petMsg');
    ui.points = $('#petPoints');
    ui.backpackCount = $('#petBackpackCount');
    ui.warehouseCount = $('#petWarehouseCount');
    ui.tabs = $$('.pet-tab');
    ui.btnClose = $('#btnPetClose');
    ui.btnRefresh = $('#btnPetRefresh');

    ui.btnClose.addEventListener('click', function () { LSL.sfx.click(); close(); });
    ui.btnRefresh.addEventListener('click', function () { LSL.sfx.click(); setMsg('', ''); loadOverview(); });
    ui.modal.addEventListener('click', function (e) { if (e.target === ui.modal) close(); });
    ui.tabs.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var tab = btn.getAttribute('data-pet-tab');
        if (tab === state.tab) return;
        LSL.sfx.ensureContext();
        LSL.sfx.click();
        state.tab = tab;
        setMsg('', '');
        render();
      });
    });
    ui.list.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-pet-action]') : null;
      if (!btn || btn.disabled) return;
      var action = btn.getAttribute('data-pet-action');
      var petId = btn.getAttribute('data-pet-id');
      LSL.sfx.ensureContext();
      LSL.sfx.click();
      if (action === 'view') selectPet(petId);
      else if (action === 'learn-open') { state.detailTab = 'unlearned'; selectPet(petId, 'unlearned'); }
      else if (action === 'assemble') assemblePet(petId);
      else if (action === 'store') movePet(petId, 'warehouse');
      else if (action === 'take') movePet(petId, 'backpack');
      else if (action === 'release') releasePet(petId);
    });
    ui.detail.addEventListener('click', function (e) {
      var tabBtn = e.target && e.target.closest ? e.target.closest('[data-pet-detail-tab]') : null;
      if (tabBtn) {
        var tab = tabBtn.getAttribute('data-pet-detail-tab');
        if (tab !== state.detailTab) {
          LSL.sfx.ensureContext();
          LSL.sfx.click();
          state.detailTab = tab;
          renderDetail();
        }
        return;
      }
      var levelBtn = e.target && e.target.closest ? e.target.closest('[data-pet-level-action]') : null;
      if (levelBtn) {
        if (levelBtn.disabled) return;
        LSL.sfx.ensureContext();
        LSL.sfx.click();
        if (levelBtn.getAttribute('data-pet-level-action') === 'upgrade') upgradePetLevel();
        return;
      }
      var btn = e.target && e.target.closest ? e.target.closest('[data-pet-skill-action]') : null;
      if (!btn || btn.disabled) return;
      var action = btn.getAttribute('data-pet-skill-action');
      var skillId = btn.getAttribute('data-skill-id');
      LSL.sfx.ensureContext();
      LSL.sfx.click();
      if (action === 'equip') changePetEquip(skillId, true);
      else if (action === 'unequip') changePetEquip(skillId, false);
      else if (action === 'learn') learnPetSkill(skillId);
    });
    document.addEventListener('lsl:auth-change', function (e) {
      if (!(e.detail && e.detail.loggedIn)) close();
    });
    document.addEventListener('lsl:version-blocked', close);
  }

  function isOpen() {
    return !!(ui.modal && !ui.modal.classList.contains('hidden'));
  }

  function open(tab) {
    if (!ui.modal) return;
    if (LSL.router.current() !== 'lobby' || LSL.version.isBlocked() || !LSL.auth.isLoggedIn()) return;
    LSL.sfx.ensureContext();
    LSL.sfx.click();
    state.tab = tab === 'warehouse' ? 'warehouse' : 'backpack';
    state.selectedId = '';
    state.detail = null;
    state.detailTab = 'learned';
    state.busy = false;
    state.data = null;
    setMsg('', '');
    ui.modal.classList.remove('hidden');
    ui.list.innerHTML = '<div class="pet-empty">正在加载囧哥列表…</div>';
    ui.detail.innerHTML = '<div class="pet-detail-empty">选择一只囧哥查看基本信息</div>';
    loadOverview();
  }

  function openBackpack() { open('backpack'); }
  function openWarehouse() { open('warehouse'); }

  function close() {
    if (ui.modal) ui.modal.classList.add('hidden');
    state.busy = false;
    state.loading = false;
    state.detailLoading = false;
  }

  function setMsg(text, kind) {
    if (!ui.msg) return;
    ui.msg.textContent = text || '';
    ui.msg.className = 'pet-msg' + (kind ? ' ' + kind : '');
  }

  function handleAuthError(err) {
    if (LSL.version.isBlocked() || (err && err.code === 'VERSION_OUTDATED')) {
      close();
      return true;
    }
    if (err && err.status === 401) {
      close();
      var user = LSL.auth.getUser();
      LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
      return true;
    }
    return false;
  }

  function applyData(data) {
    if (!data) return;
    state.data = data;
    if (data.user) LSL.auth.updateUser(data.user);
    if (data.pet) {
      state.selectedId = data.pet.id;
      state.detail = data.pet;
    } else if (data.releasedPetId && data.releasedPetId === state.selectedId) {
      state.selectedId = '';
      state.detail = null;
    } else if (state.selectedId) {
      var all = data.pets || [];
      var exists = all.some(function (pet) { return pet.id === state.selectedId; });
      if (!exists) {
        state.selectedId = '';
        state.detail = null;
      }
    }
    render();
  }

  async function loadOverview() {
    if (state.loading) return;
    state.loading = true;
    try {
      var data = await LSL.api.get('/api/pets', { token: LSL.auth.getToken() });
      if (!isOpen()) return;
      applyData(data);
      if (state.selectedId && !state.detail) loadDetail(state.selectedId);
    } catch (err) {
      if (handleAuthError(err)) return;
      if (!isOpen()) return;
      ui.list.innerHTML = '<div class="pet-empty">' + esc(err.message || '加载失败，请稍后重试') + '</div>';
    } finally {
      state.loading = false;
    }
  }

  async function loadDetail(petId) {
    if (!petId) return;
    state.detailLoading = true;
    renderDetail();
    try {
      var data = await LSL.api.get('/api/pets/detail?petId=' + encodeURIComponent(petId), { token: LSL.auth.getToken() });
      if (!isOpen() || state.selectedId !== petId) return;
      if (data.user) LSL.auth.updateUser(data.user);
      state.detail = data.pet;
      renderDetail();
    } catch (err) {
      if (handleAuthError(err)) return;
      if (!isOpen()) return;
      setMsg(err.message || '囧哥详情加载失败', 'error');
      renderDetail();
    } finally {
      state.detailLoading = false;
    }
  }

  function selectPet(petId, detailTab) {
    if (!petId) return;
    state.selectedId = petId;
    state.detail = null;
    state.detailTab = detailTab === 'unlearned' ? 'unlearned' : 'learned';
    setMsg('', '');
    render();
    loadDetail(petId);
  }

  async function runAction(path, body, confirmText) {
    if (state.busy) return;
    if (confirmText && !window.confirm(confirmText)) return;
    state.busy = true;
    setMsg('', '');
    render();
    try {
      var data = await LSL.api.post(path, body, { token: LSL.auth.getToken() });
      state.busy = false;
      if (!isOpen()) return;
      applyData(data);
      if (data.message && !LSL.version.isBlocked()) setMsg(data.message, 'success');
    } catch (err) {
      state.busy = false;
      if (handleAuthError(err)) return;
      if (!isOpen()) return;
      setMsg(err.message || '操作失败，请稍后重试', 'error');
      render();
    }
  }

  function movePet(petId, to) {
    runAction('/api/pets/move', { petId: petId, to: to }, null);
  }

  function assemblePet(petId) {
    runAction('/api/pets/assemble', { petId: petId }, null);
  }

  function releasePet(petId) {
    var pet = findPet(petId);
    var name = pet ? (pet.fullName + ' #' + pet.id) : petId;
    runAction('/api/pets/release', { petId: petId }, '确定要放生【' + name + '】吗？放生后无法恢复！');
  }

  function changePetEquip(skillId, equip) {
    var detail = state.detail;
    if (!detail) return;
    var equipped = (detail.equippedSkills || []).slice();
    if (equip) {
      if (equipped.indexOf(skillId) >= 0) return;
      if (equipped.length >= 4) {
        setMsg('最多只能携带 4 个技能', 'error');
        return;
      }
      equipped.push(skillId);
    } else {
      if (equipped.length <= 1) {
        setMsg('至少需要携带 1 个技能', 'error');
        return;
      }
      equipped = equipped.filter(function (id) { return id !== skillId; });
    }
    runAction('/api/pets/equip', { petId: detail.id, skills: equipped }, null);
  }

  function learnPetSkill(skillId) {
    var detail = state.detail;
    if (!detail) return;
    var skill = findDetailSkill(skillId);
    if (!skill) return;
    var cost = Number(skill.cost) || 0;
    var points = Number(state.data && state.data.user ? state.data.user.totalPoints : 0) || 0;
    if (points < cost) {
      setMsg('积分不足，学习【' + skill.name + '】需要 ' + cost + ' 积分', 'error');
      return;
    }
    runAction(
      '/api/pets/learn',
      { petId: detail.id, skillId: skillId },
      cost > 0
        ? '确定花费 ' + cost + ' 积分让这只囧哥学习【' + skill.name + '】吗？'
        : '确定让这只囧哥免费学习【' + skill.name + '】吗？'
    );
  }

  function upgradePetLevel() {
    var detail = state.detail;
    if (!detail) return;
    var level = Number(detail.level) || 1;
    var cost = Number(detail.levelUpCost) || 0;
    if (!detail.canLevelUp) {
      setMsg('这只囧哥已经是最高等级', 'error');
      return;
    }
    var points = Number(state.data && state.data.user ? state.data.user.totalPoints : 0) || 0;
    if (points < cost) {
      setMsg('积分不足，升级需要 ' + cost + ' 积分', 'error');
      return;
    }
    var nextLevel = Number(detail.nextLevel) || (level + 1);
    var nextHp = Number(detail.nextLevelHp) || 0;
    runAction(
      '/api/pets/level-up',
      { petId: detail.id },
      '确定花费 ' + cost + ' 积分把这只囧哥升到 ' + nextLevel + ' 级（体力 ' + nextHp + '）吗？'
    );
  }

  function findPet(petId) {
    var data = state.data;
    if (!data) return null;
    var all = data.pets || [];
    for (var i = 0; i < all.length; i++) {
      if (all[i].id === petId) return all[i];
    }
    return null;
  }

  function findDetailSkill(skillId) {
    var skills = (state.detail && state.detail.skills) || [];
    for (var i = 0; i < skills.length; i++) {
      if (skills[i].id === skillId) return skills[i];
    }
    return null;
  }

  function elementMeta(elementId) {
    var elements = (state.data && state.data.elements) || [];
    for (var i = 0; i < elements.length; i++) {
      if (elements[i].id === elementId) return elements[i];
    }
    return null;
  }

  function renderHeader() {
    var data = state.data;
    if (!data) return;
    ui.points.textContent = String(Number(data.user ? data.user.totalPoints : 0) || 0);
    ui.backpackCount.textContent = (data.backpackCount || 0) + '/' + (data.backpackCapacity || 6);
    ui.warehouseCount.textContent = (data.warehouseCount || 0) + '/' + (data.warehouseCapacity || 40);
    ui.tabs.forEach(function (btn) {
      var active = btn.getAttribute('data-pet-tab') === state.tab;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
  }

  function renderSkillChips(pet) {
    var catalog = (state.data && state.data.skillCatalog) || {};
    var equipped = pet.equippedSkills || [];
    if (!equipped.length) return '<span class="pet-skill-chip">未携带技能</span>';
    return equipped.map(function (skillId) {
      var meta = catalog[skillId] || {};
      return '<span class="pet-skill-chip">' + esc(meta.emoji || '✨') + ' ' + esc(meta.name || skillId) + '</span>';
    }).join('');
  }

  function renderList() {
    var data = state.data;
    if (!data) return;
    var list = data[state.tab] || [];
    var capacity = state.tab === 'backpack' ? Number(data.backpackCapacity || 6) : Number(data.warehouseCapacity || 40);
    if (!list.length) {
      ui.list.innerHTML = '<div class="pet-empty">' +
        (state.tab === 'backpack'
          ? '统领C16里还没有囧哥，可从隆昌厂房带进背包'
          : '隆昌厂房里还没有囧哥，可把背包里的囧哥放回仓库') +
        '</div>';
      return;
    }
    var busy = state.busy ? ' disabled' : '';
    var totalSkills = Object.keys(data.skillCatalog || {}).length || 24;
    var bpFull = Number(data.backpackCount || 0) >= Number(data.backpackCapacity || 6);
    var html = list.map(function (pet) {
      var selected = pet.id === state.selectedId;
      var elem = elementMeta(pet.element);
      var elemCls = 'elem-' + (pet.element || 'none');
      var level = Number(pet.level) || 1;
      var maxHp = Number(pet.maxHp) || 0;
      var actions = '<button type="button" class="pet-action-btn" data-pet-action="view" data-pet-id="' + esc(pet.id) + '">查看信息</button>';
      if (state.tab === 'backpack') {
        actions += '<button type="button" class="pet-action-btn assemble' + (pet.assembled ? ' active' : '') +
          '" data-pet-action="assemble" data-pet-id="' + esc(pet.id) + '"' + (busy || pet.assembled ? ' disabled' : '') + '>' +
          (pet.assembled ? '已装配首发' : '装配') + '</button>';
        actions += '<button type="button" class="pet-action-btn learn" data-pet-action="learn-open" data-pet-id="' + esc(pet.id) + '"' + busy + '>学习技能</button>';
        actions += '<button type="button" class="pet-action-btn" data-pet-action="store" data-pet-id="' + esc(pet.id) + '"' + busy + '>放回仓库</button>';
      } else {
        actions += '<button type="button" class="pet-action-btn take" data-pet-action="take" data-pet-id="' + esc(pet.id) + '"' +
          (busy || bpFull ? ' disabled' : '') + '>' + (bpFull ? '背包已满' : '带进背包') + '</button>';
        actions += '<button type="button" class="pet-action-btn danger" data-pet-action="release" data-pet-id="' + esc(pet.id) + '"' + busy + '>放生</button>';
      }
      return '<div class="pet-card' + (selected ? ' selected' : '') + (pet.assembled ? ' is-assembled' : '') + ' ' + elemCls + '" data-pet-id="' + esc(pet.id) + '">' +
        '<div class="pet-card-ico">' + esc(pet.elementEmoji || '❓') + '</div>' +
        '<div class="pet-card-main">' +
          '<div class="pet-card-title"><b>' + esc(pet.fullName || '囧哥') + '</b>' +
            '<span class="pet-level-badge lv-' + level + '">' + level + '级</span>' +
            '<span class="pet-id">#' + esc(pet.id) + '</span>' +
            (pet.assembled ? '<span class="pet-badge assembled">装配首发</span>' : '') +
          '</div>' +
          '<div class="pet-card-sub">' + esc(pet.elementLabel || '') + ' · 体力 ' + maxHp +
            (elem && elem.counters && elem.counters.length ? ' · 克制 ' + esc((elem.counterLabels || []).join('、')) : '') +
            ' · 已学 ' + Number(pet.learnedCount || 0) + '/' + totalSkills + ' · 携带 ' + Number(pet.equippedCount || 0) + '/4</div>' +
          '<div class="pet-card-skills">' + renderSkillChips(pet) + '</div>' +
        '</div>' +
        '<div class="pet-card-actions">' + actions + '</div>' +
      '</div>';
    }).join('');
    ui.list.innerHTML = html;
    if (state.tab === 'warehouse' && list.length && state.data.warehouseCount >= capacity) {
      // 满仓提示由容量数字与按钮状态体现
    }
  }

  function renderDetail() {
    var detail = state.detail;
    if (!state.selectedId) {
      ui.detail.innerHTML = '<div class="pet-detail-empty">选择一只囧哥查看基本信息与技能</div>';
      return;
    }
    if (!detail) {
      ui.detail.innerHTML = '<div class="pet-detail-empty">' + (state.detailLoading ? '正在加载囧哥信息…' : '正在加载…') + '</div>';
      return;
    }
    var skills = detail.skills || [];
    var totalSkills = skills.length || Object.keys((state.data && state.data.skillCatalog) || {}).length || 24;
    var learned = skills.filter(function (s) { return s.learned; });
    var unlearned = skills.filter(function (s) { return !s.learned; });
    var equipped = detail.equippedSkills || [];
    var inBackpack = detail.location === 'backpack';
    var elem = elementMeta(detail.element);
    var points = Number(state.data && state.data.user ? state.data.user.totalPoints : 0) || 0;
    var busy = state.busy;
    var limit = 4;
    var level = Number(detail.level) || 1;
    var maxHp = Number(detail.maxHp) || 0;
    var canLevelUp = !!detail.canLevelUp && detail.nextLevel != null;
    var nextLevel = Number(detail.nextLevel) || 0;
    var nextLevelHp = Number(detail.nextLevelHp) || 0;
    var levelUpCost = Number(detail.levelUpCost) || 0;
    var levelBtnLabel = canLevelUp ? ('花费 ' + levelUpCost + ' 积分升级') : '已达最高等级';
    var levelDisabled = busy || !canLevelUp || points < levelUpCost;
    if (canLevelUp && points < levelUpCost) levelBtnLabel = '积分不足（需 ' + levelUpCost + '）';

    var skillHtml = '';
    if (state.detailTab === 'learned') {
      if (!learned.length) {
        skillHtml = '<div class="pet-empty">这只囧哥还没有已学习的技能</div>';
      } else {
        skillHtml = learned.map(function (skill) {
          var isEquipped = equipped.indexOf(skill.id) >= 0;
          var action = isEquipped ? 'unequip' : 'equip';
          var label = isEquipped ? '取消携带' : '携带';
          var disabled = busy || !inBackpack;
          if (isEquipped && equipped.length <= 1) disabled = true;
          if (!isEquipped && equipped.length >= limit) disabled = true;
          if (!inBackpack) label = '需在背包';
          else if (isEquipped && equipped.length <= 1) label = '至少携带 1 个';
          else if (!isEquipped && equipped.length >= limit) label = '已携满 4/4';
          return '<div class="pet-skill-row' + (isEquipped ? ' equipped' : '') + '">' +
            '<span class="pet-skill-ico">' + esc(skill.emoji || '✨') + '</span>' +
            '<div class="pet-skill-info"><div class="pet-skill-head"><b>' + esc(skill.name) + '</b>' +
              '<span class="pet-skill-tag ' + esc(skill.type || 'status') + '">' + esc(skill.typeLabel || '') + '</span>' +
              (isEquipped ? '<span class="pet-skill-tag equipped">已携带</span>' : '') +
            '</div><div class="pet-skill-desc">' + esc(skill.description || skill.short || '') +
              (skill.pp ? ' · PP ' + skill.pp : '') + '</div></div>' +
            '<button type="button" class="pet-action-btn' + (isEquipped ? '' : ' learn') +
              '" data-pet-skill-action="' + action + '" data-skill-id="' + esc(skill.id) + '"' +
              (disabled ? ' disabled' : '') + '>' + esc(label) + '</button>' +
            '</div>';
        }).join('');
      }
    } else {
      if (!unlearned.length) {
        skillHtml = '<div class="pet-empty">这只囧哥已经学会全部 ' + totalSkills + ' 个技能</div>';
      } else {
        skillHtml = unlearned.map(function (skill) {
          var locked = skill.unlockable === false;
          var cost = Number(skill.cost) || 0;
          var label = cost > 0 ? ('花费 ' + cost + ' 积分学习') : '免费学习';
          var disabled = busy || !inBackpack || locked || (cost > 0 && points < cost);
          if (!inBackpack) label = '需在背包';
          else if (locked) label = skill.unlockHint || ('需先学【' + (skill.previousName || '前置技能') + '】');
          else if (cost > 0 && points < cost) label = '积分不足';
          return '<div class="pet-skill-row">' +
            '<span class="pet-skill-ico">' + esc(skill.emoji || '✨') + '</span>' +
            '<div class="pet-skill-info"><div class="pet-skill-head"><b>' + esc(skill.name) + '</b>' +
              '<span class="pet-skill-tag ' + esc(skill.type || 'status') + '">' + esc(skill.typeLabel || '') + '</span>' +
              (locked ? '<span class="pet-skill-tag locked">未解锁</span>' :
                '<span class="pet-skill-tag cost">' + (cost > 0 ? ('花费 ' + cost + ' 积分') : '免费') + '</span>') +
            '</div><div class="pet-skill-desc">' + esc(skill.description || skill.short || '') +
              (skill.pp ? ' · PP ' + skill.pp : '') + '</div></div>' +
            '<button type="button" class="pet-action-btn learn" data-pet-skill-action="learn" data-skill-id="' + esc(skill.id) + '"' +
              (disabled ? ' disabled' : '') + '>' + esc(label) + '</button>' +
            '</div>';
        }).join('');
      }
    }

    ui.detail.innerHTML =
      '<div class="pet-detail-head ' + esc('elem-' + (detail.element || 'none')) + '">' +
        '<div class="pet-detail-ico">' + esc(detail.elementEmoji || '❓') + '</div>' +
        '<div class="pet-detail-title-wrap">' +
          '<div class="pet-detail-title"><b>' + esc(detail.fullName || '囧哥') + '</b>' +
            '<span class="pet-level-badge lv-' + level + '">' + level + '级</span>' +
            '<span class="pet-id">#' + esc(detail.id) + '</span>' +
            (detail.assembled ? '<span class="pet-badge assembled">装配首发</span>' : '') + '</div>' +
          '<div class="pet-detail-sub">' + esc(detail.locationLabel || '') + ' · 体力 ' + maxHp +
            ' · 已学 ' + learned.length + '/' + totalSkills + ' · 携带 ' + equipped.length + '/4</div>' +
          (elem ? '<div class="pet-detail-elem">' + esc(elem.emoji + ' ' + elem.label) + '：' + esc(elem.description || '') +
            '（克制伤害 ×' + esc(elem.multiplier || (state.data && state.data.counterMultiplier) || 1.4) + '）</div>' : '') +
        '</div>' +
      '</div>' +
      '<div class="pet-level-panel">' +
        '<div class="pet-level-panel-info">' +
          '<span class="pet-level-badge lv-' + level + '">' + level + '级</span>' +
          '<span class="pet-level-hp">❤️ 体力 <b>' + maxHp + '</b></span>' +
          (canLevelUp
            ? '<span class="pet-level-next">下一级：' + nextLevel + '级 · 体力 ' + nextLevelHp + '</span>'
            : '<span class="pet-level-next">已是最高等级</span>') +
        '</div>' +
        '<button type="button" class="pet-action-btn level-up" data-pet-level-action="upgrade"' +
          (levelDisabled ? ' disabled' : '') + '>' + esc(levelBtnLabel) + '</button>' +
      '</div>' +
      (inBackpack ? '' : '<div class="pet-detail-note">这只囧哥在隆昌厂房中，请先「带进背包」再学习技能或调整携带技能（等级可随时升级）。</div>') +
      '<div class="pet-detail-tabs">' +
        '<button type="button" class="pet-detail-tab' + (state.detailTab === 'learned' ? ' active' : '') + '" data-pet-detail-tab="learned" role="tab">已学习 <span>' + learned.length + '</span></button>' +
        '<button type="button" class="pet-detail-tab' + (state.detailTab === 'unlearned' ? ' active' : '') + '" data-pet-detail-tab="unlearned" role="tab">未学习 <span>' + unlearned.length + '</span></button>' +
      '</div>' +
      '<div class="pet-skill-list">' + skillHtml + '</div>';
  }

  function render() {
    renderHeader();
    renderList();
    renderDetail();
  }

  LSL.pets = {
    init: init,
    open: open,
    openBackpack: openBackpack,
    openWarehouse: openWarehouse,
    close: close,
    refresh: loadOverview,
    isOpen: isOpen
  };
})();
