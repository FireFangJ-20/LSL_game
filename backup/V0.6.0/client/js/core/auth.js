/* 用户系统：登录 / 创建用户 / 修改密码 / 退出登录 / 会话恢复。
 *
 * 对外接口（LSL.auth）：
 *   init()                       绑定界面事件并注册 auth 屏幕
 *   getToken() / getUser()       当前登录凭证与用户信息 {username, totalPoints}
 *   isLoggedIn()                 是否已登录
 *   hasStoredSession()           本地是否存有登录凭证
 *   restore()                    用本地凭证请求 /api/me 恢复登录态
 *   updateUser(user)             更新当前用户信息（积分变化时调用）
 *   refresh()                    从 /api/me 拉取最新积分并通知界面刷新
 *   expire(username, message)    登录失效：清理会话、回到登录界面并提示
 *   logout()                     主动退出登录
 *   openChangePassword(username) 打开修改密码页签
 *   setMessage(text, kind)       设置登录界面提示（kind: info/success/error）
 *   prepareLogin()               清空登录提示，准备登录
 *
 * 用户信息变化时会广播事件 "lsl:auth-change"（detail: { user, loggedIn }）。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var $ = LSL.util.$;
  var $$ = LSL.util.$$;
  var cfg = LSL.config;

  var session = { token: '', user: null };
  var currentTab = 'login';
  var ui = {};

  // ============================================================
  // 会话状态
  // ============================================================
  function emitChange() {
    try {
      document.dispatchEvent(new CustomEvent('lsl:auth-change', {
        detail: { user: session.user, loggedIn: !!session.user }
      }));
    } catch (e) {}
  }

  function load() {
    try {
      var raw = JSON.parse(localStorage.getItem(cfg.AUTH_KEY) || 'null');
      if (raw && typeof raw.token === 'string' && raw.token && raw.user &&
          typeof raw.user.username === 'string' && raw.user.username) {
        session.token = raw.token;
        session.user = {
          username: raw.user.username,
          totalPoints: Number(raw.user.totalPoints) || 0
        };
      }
    } catch (e) {
      session.token = '';
      session.user = null;
    }
  }

  function save() {
    try {
      if (session.token && session.user) {
        localStorage.setItem(cfg.AUTH_KEY, JSON.stringify({ token: session.token, user: session.user }));
      } else {
        localStorage.removeItem(cfg.AUTH_KEY);
      }
    } catch (e) {}
  }

  function setSession(token, user) {
    session.token = token || '';
    session.user = user ? { username: user.username, totalPoints: Number(user.totalPoints) || 0 } : null;
    save();
    emitChange();
  }

  function updateUser(user) {
    if (!user || !session.user || user.username !== session.user.username) return;
    session.user = { username: user.username, totalPoints: Number(user.totalPoints) || 0 };
    save();
    emitChange();
  }

  function clearSession() {
    session.token = '';
    session.user = null;
    save();
    emitChange();
  }

  function getToken() { return session.token; }
  function getUser() { return session.user; }
  function isLoggedIn() { return !!(session.token && session.user); }
  function hasStoredSession() { return !!session.token; }

  // ============================================================
  // 登录界面 UI 工具
  // ============================================================
  function setMessage(text, kind) {
    if (!ui.authMsg) return;
    ui.authMsg.textContent = text || '';
    ui.authMsg.className = 'auth-msg' + (kind ? ' ' + kind : '');
  }

  function clearInvalid(form) {
    if (!form) return;
    $$('.auth-input.invalid', form).forEach(function (el) { el.classList.remove('invalid'); });
  }

  function markInvalid(input) {
    if (!input) return;
    input.classList.add('invalid');
    try { input.focus(); } catch (e) {}
  }

  function setPwdToggle(btn, show) {
    var input = document.getElementById(btn.getAttribute('data-pwd'));
    if (!input) return;
    input.type = show ? 'text' : 'password';
    btn.textContent = show ? '🙈' : '👁';
    btn.setAttribute('aria-label', show ? '隐藏密码' : '显示密码');
    btn.setAttribute('title', show ? '隐藏密码' : '显示密码');
  }

  function resetPasswords(form) {
    if (!form) return;
    $$('.pwd-toggle', form).forEach(function (btn) {
      var input = document.getElementById(btn.getAttribute('data-pwd'));
      if (input) { input.type = 'password'; input.value = ''; }
      btn.textContent = '👁';
      btn.setAttribute('aria-label', '显示或隐藏密码');
      btn.setAttribute('title', '显示 / 隐藏密码');
    });
  }

  function currentUsernameInput() {
    if (currentTab === 'login') return ui.loginUser;
    if (currentTab === 'register') return ui.regUser;
    return ui.chgUser;
  }

  function switchTab(tab, opts) {
    var o = opts || {};
    var prevNameInput = currentUsernameInput();
    var carriedName = prevNameInput ? prevNameInput.value : '';
    currentTab = tab;
    ui.authTabs.forEach(function (btn) {
      var active = btn.getAttribute('data-auth-tab') === tab;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    var forms = { login: ui.formLogin, register: ui.formRegister, change: ui.formChange };
    Object.keys(forms).forEach(function (key) {
      var form = forms[key];
      clearInvalid(form);
      form.classList.toggle('hidden', key !== tab);
      if (key !== tab) resetPasswords(form);
    });
    var nameInput = currentUsernameInput();
    if (o.username !== undefined) nameInput.value = o.username;
    else if (carriedName) nameInput.value = carriedName;
    else if (tab === 'change' && session.user && !nameInput.value) nameInput.value = session.user.username;
    setMessage(o.message || '', o.kind || '');
    if (o.focus) {
      var target = nameInput;
      if (tab === 'login') target = nameInput.value ? ui.loginPass : ui.loginUser;
      else if (tab === 'change') target = nameInput.value ? ui.chgOld : ui.chgUser;
      try { target.focus(); } catch (e) {}
    }
  }

  function setFormBusy(form, busy, busyText) {
    var btn = $('.auth-submit', form);
    if (!btn) return;
    if (busy) {
      if (form.dataset.busy === '1') return;
      form.dataset.busy = '1';
      btn.dataset.idleHtml = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '<span class="btn-ico">⏳</span> ' + (busyText || '请稍候…');
    } else {
      delete form.dataset.busy;
      btn.disabled = false;
      if (btn.dataset.idleHtml) { btn.innerHTML = btn.dataset.idleHtml; delete btn.dataset.idleHtml; }
    }
  }

  function validateUsername(value, input) {
    if (!value) { setMessage('请输入用户名', 'error'); markInvalid(input); return false; }
    if (!cfg.USERNAME_RE.test(value)) {
      setMessage('用户名需为 2–20 位中文、字母、数字、下划线或短横线', 'error');
      markInvalid(input);
      return false;
    }
    return true;
  }

  function validateNewPassword(value, input, label) {
    if (!value) { setMessage('请输入' + label, 'error'); markInvalid(input); return false; }
    if (value.length < cfg.PASSWORD_MIN || value.length > cfg.PASSWORD_MAX) {
      setMessage(label + '长度需为 ' + cfg.PASSWORD_MIN + '–' + cfg.PASSWORD_MAX + ' 位', 'error');
      markInvalid(input);
      return false;
    }
    if (!value.trim()) { setMessage(label + '不能全是空格', 'error'); markInvalid(input); return false; }
    return true;
  }

  function enterLobby() {
    LSL.router.blurActive();
    LSL.router.go('lobby');
  }

  // ============================================================
  // 表单提交
  // ============================================================
  async function handleLoginSubmit(e) {
    e.preventDefault();
    var form = ui.formLogin;
    if (form.dataset.busy === '1') return;
    clearInvalid(form);
    setMessage('', '');
    var username = ui.loginUser.value.trim();
    var password = ui.loginPass.value;
    if (!username) { setMessage('请输入用户名', 'error'); markInvalid(ui.loginUser); return; }
    if (!password) { setMessage('请输入密码', 'error'); markInvalid(ui.loginPass); return; }
    LSL.sfx.ensureContext(); LSL.sfx.click();
    setFormBusy(form, true, '登录中…');
    setMessage('正在连接服务器…', 'info');
    try {
      var data = await LSL.api.post('/api/login', { username: username, password: password });
      setSession(data.token, data.user);
      resetPasswords(form);
      setMessage('', '');
      enterLobby();
    } catch (err) {
      if (LSL.version.isBlocked()) return;
      if (err.code === 'INVALID_CREDENTIALS') markInvalid(ui.loginPass);
      setMessage(err.message || '登录失败，请稍后重试', 'error');
    } finally {
      setFormBusy(form, false);
    }
  }

  async function handleRegisterSubmit(e) {
    e.preventDefault();
    var form = ui.formRegister;
    if (form.dataset.busy === '1') return;
    clearInvalid(form);
    setMessage('', '');
    var username = ui.regUser.value.trim();
    var password = ui.regPass.value;
    var confirm = ui.regPass2.value;
    if (!validateUsername(username, ui.regUser)) return;
    if (!validateNewPassword(password, ui.regPass, '密码')) return;
    if (!confirm) { setMessage('请再次输入密码', 'error'); markInvalid(ui.regPass2); return; }
    if (password !== confirm) { setMessage('两次输入的密码不一致，请重新确认', 'error'); markInvalid(ui.regPass2); return; }
    LSL.sfx.ensureContext(); LSL.sfx.click();
    setFormBusy(form, true, '创建中…');
    setMessage('正在创建用户…', 'info');
    try {
      var data = await LSL.api.post('/api/register', { username: username, password: password, confirmPassword: confirm });
      setSession(data.token, data.user);
      resetPasswords(form);
      ui.regUser.value = '';
      setMessage('', '');
      enterLobby();
    } catch (err) {
      if (LSL.version.isBlocked()) return;
      if (err.code === 'USERNAME_TAKEN' || err.code === 'INVALID_USERNAME') markInvalid(ui.regUser);
      setMessage(err.message || '创建用户失败，请稍后重试', 'error');
    } finally {
      setFormBusy(form, false);
    }
  }

  async function handleChangeSubmit(e) {
    e.preventDefault();
    var form = ui.formChange;
    if (form.dataset.busy === '1') return;
    clearInvalid(form);
    setMessage('', '');
    var username = ui.chgUser.value.trim();
    var oldPassword = ui.chgOld.value;
    var newPassword = ui.chgNew.value;
    var confirm = ui.chgNew2.value;
    if (!validateUsername(username, ui.chgUser)) return;
    if (!oldPassword) { setMessage('请输入旧密码', 'error'); markInvalid(ui.chgOld); return; }
    if (!validateNewPassword(newPassword, ui.chgNew, '新密码')) return;
    if (!confirm) { setMessage('请再次输入新密码', 'error'); markInvalid(ui.chgNew2); return; }
    if (newPassword !== confirm) { setMessage('两次输入的新密码不一致，请重新确认', 'error'); markInvalid(ui.chgNew2); return; }
    LSL.sfx.ensureContext(); LSL.sfx.click();
    setFormBusy(form, true, '提交中…');
    setMessage('正在修改密码…', 'info');
    var wasSameUser = !!(session.user && session.token && session.user.username === username);
    try {
      await LSL.api.post('/api/change-password', {
        username: username, oldPassword: oldPassword, newPassword: newPassword, confirmPassword: confirm
      });
      if (wasSameUser) {
        clearSession();
        try {
          setMessage('密码修改成功，正在恢复登录…', 'success');
          var loginData = await LSL.api.post('/api/login', { username: username, password: newPassword });
          setSession(loginData.token, loginData.user);
          resetPasswords(form);
          setMessage('', '');
          enterLobby();
        } catch (loginErr) {
          if (LSL.version.isBlocked()) return;
          resetPasswords(form);
          switchTab('login', { username: username, message: '密码修改成功，请使用新密码登录', kind: 'success', focus: true });
        }
      } else {
        clearSession();
        resetPasswords(form);
        switchTab('login', { username: username, message: '密码修改成功，请使用新密码登录', kind: 'success', focus: true });
      }
    } catch (err) {
      if (LSL.version.isBlocked()) return;
      if (err.code === 'INVALID_OLD_PASSWORD') markInvalid(ui.chgOld);
      else if (err.code === 'PASSWORD_MISMATCH' || err.code === 'CONFIRM_REQUIRED') markInvalid(ui.chgNew2);
      else if (err.code === 'INVALID_PASSWORD' || err.code === 'NEW_PASSWORD_REQUIRED') markInvalid(ui.chgNew);
      setMessage(err.message || '修改密码失败，请稍后重试', 'error');
    } finally {
      setFormBusy(form, false);
    }
  }

  // ============================================================
  // 会话生命周期
  // ============================================================
  async function restore() {
    if (!session.token) return false;
    var tokenAtStart = session.token;
    setMessage('正在恢复登录状态…', 'info');
    try {
      var data = await LSL.api.get('/api/me', { token: tokenAtStart });
      if (session.token !== tokenAtStart) return false;
      updateUser(data.user);
      setMessage('', '');
      enterLobby();
      return true;
    } catch (err) {
      if (LSL.version.isBlocked() || err.code === 'VERSION_OUTDATED') return false;
      if (session.token !== tokenAtStart) return false;
      if (err.status === 401) {
        clearSession();
        setMessage('登录已过期，请重新登录', 'error');
      } else {
        setMessage(err.message || '无法连接服务器，请稍后重试', 'error');
      }
      return false;
    }
  }

  async function refresh() {
    if (!session.token || !session.user) return false;
    var tokenAtStart = session.token;
    try {
      var data = await LSL.api.get('/api/me', { token: tokenAtStart });
      if (session.token !== tokenAtStart) return false;
      updateUser(data.user);
      return true;
    } catch (err) {
      if (err.status === 401) {
        var name = session.user ? session.user.username : '';
        expire(name, '登录已过期，请重新登录');
      }
      return false;
    }
  }

  function expire(username, message) {
    var name = username || (session.user ? session.user.username : '');
    clearSession();
    LSL.router.go('auth');
    switchTab('login', {
      username: name,
      message: message || '登录已过期，请重新登录',
      kind: 'error',
      focus: true
    });
  }

  function logout() {
    var username = session.user ? session.user.username : '';
    var token = session.token;
    if (token) {
      try {
        LSL.api.post('/api/logout', {}, { token: token }).catch(function () {});
      } catch (e) {}
    }
    if (LSL.presence && LSL.presence.reset) LSL.presence.reset();
    LSL.sfx.click();
    clearSession();
    LSL.router.go('auth');
    switchTab('login', {
      username: username,
      message: '已退出登录，可以换个账号或重新登录',
      kind: 'info',
      focus: false
    });
  }

  function openChangePassword(username) {
    LSL.router.go('auth');
    switchTab('change', { username: username || '', message: '', kind: '', focus: false });
  }

  function prepareLogin() {
    setMessage('', '');
    switchTab('login', { focus: false });
  }

  // ============================================================
  // 初始化
  // ============================================================
  function init() {
    ui.screenAuth = $('#screenAuth');
    ui.authTabs = $$('.auth-tab');
    ui.authMsg = $('#authMsg');
    ui.authServer = $('#authServer');
    ui.formLogin = $('#formLogin');
    ui.formRegister = $('#formRegister');
    ui.formChange = $('#formChange');
    ui.loginUser = $('#loginUser');
    ui.loginPass = $('#loginPass');
    ui.regUser = $('#regUser');
    ui.regPass = $('#regPass');
    ui.regPass2 = $('#regPass2');
    ui.chgUser = $('#chgUser');
    ui.chgOld = $('#chgOld');
    ui.chgNew = $('#chgNew');
    ui.chgNew2 = $('#chgNew2');

    load();
    if (ui.authServer) ui.authServer.textContent = cfg.API_BASE.replace(/^https?:\/\//, '').replace(/\/$/, '');

    ui.authTabs.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var tab = btn.getAttribute('data-auth-tab');
        if (tab === currentTab) return;
        LSL.sfx.ensureContext(); LSL.sfx.click();
        switchTab(tab, { focus: false });
      });
    });
    ui.formLogin.addEventListener('submit', handleLoginSubmit);
    ui.formRegister.addEventListener('submit', handleRegisterSubmit);
    ui.formChange.addEventListener('submit', handleChangeSubmit);
    [ui.formLogin, ui.formRegister, ui.formChange].forEach(function (form) {
      form.addEventListener('input', function (e) {
        var t = e.target;
        if (t && t.classList && t.classList.contains('invalid')) t.classList.remove('invalid');
      });
    });
    $$('.pwd-toggle').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var input = document.getElementById(btn.getAttribute('data-pwd'));
        if (!input) return;
        setPwdToggle(btn, input.type === 'password');
      });
    });

    LSL.router.register('auth', ui.screenAuth);
    switchTab('login', { focus: false });
  }

  LSL.auth = {
    init: init,
    getToken: getToken,
    getUser: getUser,
    isLoggedIn: isLoggedIn,
    hasStoredSession: hasStoredSession,
    updateUser: updateUser,
    restore: restore,
    refresh: refresh,
    expire: expire,
    logout: logout,
    openChangePassword: openChangePassword,
    setMessage: setMessage,
    prepareLogin: prepareLogin
  };
})();
