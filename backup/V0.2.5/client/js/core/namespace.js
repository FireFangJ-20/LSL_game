/* 全局命名空间与通用工具：所有模块都挂载到 window.LSL 下，不污染其他全局变量。 */
(function () {
  'use strict';
  var LSL = window.LSL = window.LSL || {};

  LSL.util = {
    $: function (selector, root) { return (root || document).querySelector(selector); },
    $$: function (selector, root) { return Array.prototype.slice.call((root || document).querySelectorAll(selector)); },
    clamp: function (v, a, b) { return v < a ? a : (v > b ? b : v); },
    escHtml: function (value) {
      return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
        return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
      });
    },
    firstChar: function (name) {
      return Array.from(String(name || '?'))[0] || '?';
    },
    sleep: function (ms) { return new Promise(function (resolve) { setTimeout(resolve, ms); }); }
  };
})();
