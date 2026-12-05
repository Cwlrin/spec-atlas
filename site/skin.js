/*
 * 皮肤四态：e | b | j | m。
 *
 * 规则集中在这一个文件里，页面只声明状态：「<html data-skin>」决定用哪一套 token，
 * CSS 负责按属性换掉 :root 那一层颜色与圆角。切换只改属性、不跳转也不刷新，
 * 所以换肤改的永远是配色，改不动结构——四套皮肤的结构规则是同一份。
 *
 * 不写 data-skin 就是默认皮肤 E：默认态是「没有属性」，不是「属性等于 e」，
 * 因此选 E 时必须把属性摘掉，否则 :root 的默认值会被 [data-skin="e"] 之外的空洞覆盖。
 *
 * 选择记在 localStorage；读不到（首次访问、被隐私模式禁写）就回默认 E。
 */
(function (global) {
  "use strict";

  var STORAGE_KEY = "spec-atlas.skin";
  var DEFAULT_SKIN = "e";
  var SKINS = ["e", "b", "j", "m"];

  function normalize(value) {
    return SKINS.indexOf(value) === -1 ? DEFAULT_SKIN : value;
  }

  /* 取存储本身也可能抛：Safari 的隐私模式与沙箱里，抛的是「读 window.localStorage
     这个属性」这一步，而不是后面调 getItem。只守 getItem 挡不住它——脚本会从
     第一行崩在 head 里，页头都来不及出现。所以入口统一在这里把属性访问也包住。 */
  function storage() {
    try {
      return window.localStorage;
    } catch (error) {
      return null;
    }
  }

  function stored(space) {
    try {
      return normalize(space ? space.getItem(STORAGE_KEY) : null);
    } catch (error) {
      return DEFAULT_SKIN;
    }
  }

  function save(storage, skin) {
    try {
      if (storage) {
        storage.setItem(STORAGE_KEY, normalize(skin));
      }
    } catch (error) {
      /* 禁写 localStorage 时保持本次选择即可，不该让页面挂掉。 */
    }
  }

  function apply(root, skin) {
    var next = normalize(skin);
    if (next === DEFAULT_SKIN) {
      /* 默认皮肤就是「没有属性」：摘掉它，:root 才会重新生效。 */
      root.removeAttribute("data-skin");
    } else {
      root.setAttribute("data-skin", next);
    }
    return next;
  }

  function paint(controls, skin) {
    for (var i = 0; i < controls.length; i += 1) {
      var active = controls[i].getAttribute("data-skin-set") === skin;
      controls[i].setAttribute("aria-pressed", active ? "true" : "false");
    }
  }

  /* space：调用方指定的存储。名字不叫 storage，是因为本文件里的 storage() 才是
   「取存储、取不到给 null」那一步；同名会让 save(space || storage(), ...) 看起来
   像在对着同一个东西做两次。 */
function set(skin, root, space) {
    var scope = root || document.documentElement;
    var next = apply(scope, skin);
    save(space || storage(), next);
    if (typeof document !== "undefined") {
      paint(document.querySelectorAll("[data-skin-set]"), next);
    }
    return next;
  }

  function close(control) {
    /* 选完就收起：下拉菜单开着会盖住下面的正文，而读者选完通常还要继续读。
       收起同时把焦点交回触发条——菜单一走，被点的那颗按钮跟着消失，焦点
       若留在它身上就掉回 body，键盘读者下次按 Tab 得从头数一遍。
       桩里没有 closest 时静默跳过——收起只是让页面更顺手，不该影响选择本身。 */
    if (typeof control.closest === "function") {
      var menu = control.closest("details");
      if (menu) {
        menu.open = false;
        var trigger = menu.querySelector("summary");
        if (trigger && typeof trigger.focus === "function") {
          trigger.focus();
        }
      }
    }
  }

  function wire() {
    var controls = document.querySelectorAll("[data-skin-set]");
    for (var i = 0; i < controls.length; i += 1) {
      controls[i].addEventListener("click", function () {
        set(this.getAttribute("data-skin-set"));
        close(this);
      });
    }
    return controls;
  }

  function boot() {
    var skin = apply(document.documentElement, stored(storage()));
    paint(wire(), skin);
  }

  global.SpecAtlasSkin = {
    STORAGE_KEY: STORAGE_KEY,
    DEFAULT_SKIN: DEFAULT_SKIN,
    SKINS: SKINS,
    normalize: normalize,
    stored: stored,
    storage: storage,
    save: save,
    apply: apply,
    set: set
  };

  if (typeof document !== "undefined") {
    /* 脚本放在 head：解析到这里就先把皮肤定下来，免得刷新后先闪一下默认皮肤。 */
    apply(document.documentElement, stored(storage()));
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", boot);
    } else {
      boot();
    }
  }
})(typeof window !== "undefined" ? window : this);
