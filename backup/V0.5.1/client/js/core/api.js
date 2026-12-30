/* 统一 API 请求层。
 * 所有请求自动附带版本校验头：
 *   X-LSL-Version: 客户端版本名
 *   X-LSL-Code:    16 位版本校验码
 * 需要登录的接口在 options.token 中传入登录 token（Authorization: Bearer ...）。
 *
 * 用法：
 *   await LSL.api.get('/api/games', { token: LSL.auth.getToken() })
 *   await LSL.api.post('/api/market/action', { skill: 'water' }, { token: LSL.auth.getToken() })
 * 失败时抛出 Error 对象，带有 status / code / requiredVersion / network 字段；
 * 遇到版本失效（426）会自动弹出更新提示覆盖层。
 */
(function () {
  'use strict';
  var LSL = window.LSL;
  var cfg = LSL.config;

  async function request(path, options) {
    var opt = options || {};
    var headers = {};
    if (opt.body !== undefined) headers['Content-Type'] = 'application/json';
    if (opt.token) headers['Authorization'] = 'Bearer ' + opt.token;
    headers['X-LSL-Version'] = cfg.CLIENT_VERSION;
    headers['X-LSL-Code'] = cfg.VERSION_CODE;

    var ctrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () { try { ctrl.abort(); } catch (e) {} }, opt.timeout || 9000) : null;
    var res, data;
    try {
      res = await fetch(cfg.API_BASE + path, {
        method: opt.method || 'GET',
        headers: headers,
        body: opt.body !== undefined ? JSON.stringify(opt.body) : undefined,
        mode: 'cors',
        cache: 'no-store',
        signal: ctrl ? ctrl.signal : undefined
      });
      data = await res.json().catch(function () { return null; });
    } catch (e) {
      var netErr = new Error('无法连接服务器，请确认服务已在 ' + cfg.API_BASE.replace(/^https?:\/\//, '') + ' 运行');
      netErr.network = true;
      throw netErr;
    } finally {
      if (timer) clearTimeout(timer);
    }

    if (!res.ok || !data || data.ok === false) {
      var err = new Error((data && data.message) || ('服务器开小差了（HTTP ' + res.status + '）'));
      err.status = res.status;
      err.code = data && data.code;
      err.requiredVersion = data && data.requiredVersion;
      if (err.status === 426 || err.code === 'VERSION_OUTDATED') {
        LSL.version.showBlocked(err.message, err.requiredVersion);
      }
      throw err;
    }
    return data;
  }

  function get(path, options) {
    var opt = Object.assign({}, options || {}, { method: 'GET' });
    return request(path, opt);
  }

  function post(path, body, options) {
    var opt = Object.assign({}, options || {}, { method: 'POST', body: body === undefined ? {} : body });
    return request(path, opt);
  }

  LSL.api = { request: request, get: get, post: post };
})();
