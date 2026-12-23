/* 客户端核心配置：版本、服务器地址、本地存储键名、输入规则。
 * 发布新版本时，需要同步修改本文件与 client/LSL_V0.4.0.html 的 meta 标签，以及服务端 app/config.py。
 */
(function () {
  'use strict';
  var LSL = window.LSL;

  var SERVER_ORIGIN = 'http://47.108.193.109:888';
  var API_BASE = (/^https?:$/.test(location.protocol) && location.port === '888')
    ? location.origin
    : SERVER_ORIGIN;

  LSL.config = {
    CLIENT_VERSION: 'LSL_V0.4.0',
    VERSION_NAME: '童灵快跑',
    VERSION_CODE: 'V040TLKP8A2M7QX3',
    SERVER_ORIGIN: SERVER_ORIGIN,
    API_BASE: API_BASE,
    AUTH_KEY: 'liushuila_auth_v1',
    BEST_KEY: 'liushuila_best_v1',
    USERNAME_RE: /^[A-Za-z0-9_\u4e00-\u9fff-]{2,20}$/,
    PASSWORD_MIN: 6,
    PASSWORD_MAX: 64,
    STAGE_WIDTH: 1280,
    STAGE_HEIGHT: 720
  };
})();
