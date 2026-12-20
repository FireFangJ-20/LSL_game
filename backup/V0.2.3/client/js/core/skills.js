/* 技能库弹窗：查看已学习 / 未学习技能、携带技能（最多 4 个）、花费积分学习技能。
 * 数据来自 GET /api/skills/library；携带调用 POST /api/skills/equip；
 * 学习调用 POST /api/skills/learn（成功后同步更新当前用户积分）。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var $ = LSL.util.$;
  var $$ = LSL.util.$$;
  var esc = LSL.util.escHtml;
  var ui = {};
  var state = { data: null, tab: 'learned', loading: false, busy: false };

  function init() {
    ui.modal = $('#skillModal');
    ui.list = $('#skillList');
    ui.msg = $('#skillMsg');
    ui.tabs = $$('.skill-tab');
    ui.limit = $('#skillLimit');
    ui.equippedCount = $('#skillEquippedCount');
    ui.points = $('#skillPoints');
    ui.learnedCount = $('#skillLearnedCount');
    ui.unlearnedCount = $('#skillUnlearnedCount');
    ui.btnClose = $('#btnSkillClose');
    ui.btnRefresh = $('#btnSkillRefresh');

    ui.btnClose.addEventListener('click', function () { LSL.sfx.click(); close(); });
    ui.btnRefresh.addEventListener('click', function () { LSL.sfx.click(); setMsg('', ''); load(); });
    ui.modal.addEventListener('click', function (e) { if (e.target === ui.modal) close(); });
    ui.tabs.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var tab = btn.getAttribute('data-skill-tab');
        if (tab === state.tab) return;
        LSL.sfx.ensureContext();
        LSL.sfx.click();
        state.tab = tab;
        setMsg('', '');
        updateTabs();
        render();
      });
    });
    ui.list.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-skill-action]') : null;
      if (!btn || btn.disabled) return;
      var action = btn.getAttribute('data-skill-action');
      var skillId = btn.getAttribute('data-skill-id');
      LSL.sfx.ensureContext();
      LSL.sfx.click();
      if (action === 'equip') toggleEquip(skillId, true);
      else if (action === 'unequip') toggleEquip(skillId, false);
      else if (action === 'learn') learnSkill(skillId);
    });
    document.addEventListener('lsl:auth-change', function (e) {
      if (!(e.detail && e.detail.loggedIn)) close();
    });
    document.addEventListener('lsl:version-blocked', close);
    updateTabs();
  }

  function isOpen() {
    return !!(ui.modal && !ui.modal.classList.contains('hidden'));
  }

  function open() {
    if (LSL.router.current() !== 'lobby' || LSL.version.isBlocked() || !LSL.auth.isLoggedIn()) return;
    LSL.sfx.ensureContext();
    LSL.sfx.click();
    state.data = null;
    state.tab = 'learned';
    state.busy = false;
    setMsg('', '');
    updateTabs();
    ui.modal.classList.remove('hidden');
    ui.list.innerHTML = '<div class="skill-empty">正在加载技能库…</div>';
    load();
  }

  function close() {
    if (ui.modal) ui.modal.classList.add('hidden');
    state.busy = false;
  }

  function setMsg(text, kind) {
    if (!ui.msg) return;
    ui.msg.textContent = text || '';
    ui.msg.className = 'skill-msg' + (kind ? ' ' + kind : '');
  }

  function updateTabs() {
    ui.tabs.forEach(function (btn) {
      var active = btn.getAttribute('data-skill-tab') === state.tab;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
  }

  function findSkill(skillId) {
    var list = (state.data && state.data.skills) || [];
    for (var i = 0; i < list.length; i++) {
      if (list[i].id === skillId) return list[i];
    }
    return null;
  }

  function applyData(data) {
    state.data = data;
    if (data.user) LSL.auth.updateUser(data.user);
    render();
  }

  async function load() {
    if (state.loading) return;
    state.loading = true;
    try {
      var data = await LSL.api.get('/api/skills/library', { token: LSL.auth.getToken() });
      if (!isOpen()) return;
      applyData(data);
    } catch (err) {
      if (LSL.version.isBlocked()) return;
      if (err.status === 401) {
        close();
        var user = LSL.auth.getUser();
        LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
        return;
      }
      if (!isOpen()) return;
      ui.list.innerHTML = '<div class="skill-empty">' + esc(err.message || '技能库加载失败，请稍后重试') + '</div>';
    } finally {
      state.loading = false;
    }
  }

  async function toggleEquip(skillId, equip) {
    if (state.busy || !state.data) return;
    var skill = findSkill(skillId);
    var equipped = (state.data.equipped || []).slice();
    var limit = Number(state.data.limit) || 4;
    var next;
    if (equip) {
      if (equipped.indexOf(skillId) >= 0) return;
      if (equipped.length >= limit) {
        setMsg('最多只能携带 ' + limit + ' 个技能', 'error');
        return;
      }
      next = equipped.concat([skillId]);
    } else {
      if (equipped.length <= 1) {
        setMsg('至少需要携带 1 个技能', 'error');
        return;
      }
      next = equipped.filter(function (id) { return id !== skillId; });
    }
    state.busy = true;
    render();
    setMsg('正在更新携带技能…', 'info');
    try {
      var data = await LSL.api.post('/api/skills/equip', { skills: next }, { token: LSL.auth.getToken() });
      state.busy = false;
      applyData(data);
      if (!LSL.version.isBlocked()) {
        setMsg((equip ? '已携带【' : '已取消携带【') + (skill ? skill.name : skillId) + '】', 'success');
      }
    } catch (err) {
      state.busy = false;
      if (LSL.version.isBlocked()) return;
      if (err.status === 401) {
        close();
        var user = LSL.auth.getUser();
        LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
        return;
      }
      setMsg(err.message || '操作失败，请稍后重试', 'error');
      render();
    }
  }

  async function learnSkill(skillId) {
    if (state.busy || !state.data) return;
    var skill = findSkill(skillId);
    if (!skill) return;
    var cost = Number(skill.cost) || 0;
    var points = Number(state.data.user ? state.data.user.totalPoints : 0) || 0;
    if (points < cost) {
      setMsg('积分不足，学习【' + skill.name + '】需要 ' + cost + ' 积分', 'error');
      return;
    }
    if (!window.confirm('确定花费 ' + cost + ' 积分学习【' + skill.name + '】吗？')) return;
    state.busy = true;
    render();
    setMsg('正在学习【' + skill.name + '】…', 'info');
    try {
      var data = await LSL.api.post('/api/skills/learn', { skillId: skillId }, { token: LSL.auth.getToken() });
      state.busy = false;
      state.tab = 'learned';
      applyData(data);
      if (!LSL.version.isBlocked()) {
        setMsg('学习成功！已学会【' + skill.name + '】，可在下方选择携带', 'success');
      }
    } catch (err) {
      state.busy = false;
      if (LSL.version.isBlocked()) return;
      if (err.status === 401) {
        close();
        var user = LSL.auth.getUser();
        LSL.auth.expire(user ? user.username : '', '登录已过期，请重新登录');
        return;
      }
      setMsg(err.message || '学习失败，请稍后重试', 'error');
      render();
    }
  }

  function render() {
    var data = state.data;
    if (!data) return;
    var limit = Number(data.limit) || 4;
    var equipped = data.equipped || [];
    var points = Number(data.user ? data.user.totalPoints : 0) || 0;
    ui.limit.textContent = String(limit);
    ui.equippedCount.textContent = String(equipped.length);
    ui.points.textContent = String(points);
    ui.learnedCount.textContent = String((data.learned || []).length);
    ui.unlearnedCount.textContent = String((data.unlearned || []).length);
    updateTabs();

    var list = state.tab === 'learned' ? (data.learned || []) : (data.unlearned || []);
    if (!list.length) {
      ui.list.innerHTML = '<div class="skill-empty">' +
        (state.tab === 'learned' ? '还没有已学习的技能' : '暂无可学习的技能') + '</div>';
      return;
    }
    var html = '';
    list.forEach(function (skill) {
      var isEquipped = !!skill.equipped;
      var action;
      var actionLabel;
      var actionClass;
      var disabled = state.busy ? ' disabled' : '';
      if (state.tab === 'learned') {
        if (isEquipped) {
          action = 'unequip';
          actionClass = 'skill-action unequip';
          if (equipped.length <= 1) { disabled = ' disabled'; actionLabel = '至少携带 1 个'; }
          else actionLabel = '取消携带';
        } else {
          action = 'equip';
          actionClass = 'skill-action equip';
          if (equipped.length >= limit) { disabled = ' disabled'; actionLabel = '已携满 ' + limit + '/' + limit; }
          else actionLabel = '携带';
        }
      } else {
        action = 'learn';
        actionClass = 'skill-action learn';
        var cost = Number(skill.cost) || 0;
        var locked = skill.unlockable === false;
        if (locked) { disabled = ' disabled'; actionLabel = '未解锁'; }
        else if (state.busy) { disabled = ' disabled'; actionLabel = '请稍候…'; }
        else if (points < cost) { disabled = ' disabled'; actionLabel = '积分不足'; }
        else actionLabel = '花费 ' + cost + ' 积分学习';
      }
      var tag = '';
      if (state.tab === 'learned') {
        tag = isEquipped
          ? '<span class="skill-tag equipped">已携带</span>'
          : '<span class="skill-tag">未携带</span>';
      } else if (skill.unlockable === false) {
        tag = '<span class="skill-tag locked">需先学习【' + esc(skill.previousName || '前置技能') + '】</span>';
      } else {
        tag = '<span class="skill-tag cost">学习花费 ' + (Number(skill.cost) || 0) + ' 积分</span>';
      }
      var desc = skill.description || skill.short || '';
      if (skill.pp) desc += ' · 使用次数 ' + skill.pp;
      html += '<div class="skill-row' + (isEquipped && state.tab === 'learned' ? ' equipped' : '') + '">' +
        '<span class="skill-row-ico">' + esc(skill.emoji || '✨') + '</span>' +
        '<div class="skill-row-info">' +
          '<div class="skill-row-head"><b class="skill-row-name">' + esc(skill.name) + '</b>' + tag + '</div>' +
          '<div class="skill-row-desc">' + esc(desc) + '</div>' +
        '</div>' +
        '<button type="button" class="' + actionClass + '" data-skill-action="' + action +
          '" data-skill-id="' + esc(skill.id) + '"' + disabled + '>' + esc(actionLabel) + '</button>' +
        '</div>';
    });
    ui.list.innerHTML = html;
  }

  LSL.skills = { init: init, open: open, close: close, refresh: load, isOpen: isOpen };
})();
