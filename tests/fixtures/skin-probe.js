/* node 侧的浏览器桩：只模拟 skin.js 用到的那一小块 DOM，
 * 让「默认 E / 记住选择 / 切回 E 摘掉属性」能在没有浏览器的地方被测到。
 * 用法：node tests/fixtures/skin-probe.js <scenario>，结果以 JSON 打到 stdout。
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SKIN_JS = path.join(__dirname, "..", "..", "site", "skin.js");

function makeStorage(initial) {
  const data = Object.assign({}, initial || {});
  return {
    getItem: (key) => (key in data ? data[key] : null),
    setItem: (key, value) => {
      data[key] = String(value);
    },
    data
  };
}

/* options.open：下拉是不是展开的（模拟读者刚点开菜单）。
 * options.storage："ok" 正常；"throws" 连 window.localStorage 这个属性都读不到
 * ——Safari 隐私模式与沙箱里就是这一步抛，而 notice.js 守的正是同一条。 */
function makeDom(initial, options) {
  const opts = Object.assign({ open: false, storage: "ok" }, options || {});
  const attributes = { "data-lang": "zh", lang: "zh-CN" };

  /* <details> 桩：skin.js 选完把菜单收起（不然会盖住正文），并把焦点交回
     触发条——收起时焦点若还停在按钮上，那个按钮随菜单一起消失，键盘读者
     的焦点会掉回 body。 */
  const details = { open: opts.open, focusCount: 0 };
  const summary = {
    focus() {
      details.focusCount += 1;
    }
  };
  details.querySelector = (selector) => (selector === "summary" ? summary : null);

  const controls = ["e", "b", "j", "m"].map((value) => ({
    attributes: { "data-skin-set": value, "aria-pressed": value === "e" ? "true" : "false" },
    handlers: [],
    getAttribute(name) {
      return name in this.attributes ? this.attributes[name] : null;
    },
    setAttribute(name, value) {
      this.attributes[name] = String(value);
    },
    addEventListener(type, handler) {
      if (type === "click") this.handlers.push(handler);
    },
    /* 按钮在 <details class="skin-switch"> 里：收起菜单靠它。 */
    closest(selector) {
      return selector === "details" ? details : null;
    },
    click() {
      this.handlers.forEach((handler) => handler.call(this));
    }
  }));

  const root = {
    attributes,
    ownerDocument: null,
    getAttribute(name) {
      return name in attributes ? attributes[name] : null;
    },
    setAttribute(name, value) {
      attributes[name] = String(value);
    },
    removeAttribute(name) {
      delete attributes[name];
    }
  };

  const document = {
    readyState: "complete",
    documentElement: root,
    addEventListener() {},
    querySelectorAll(selector) {
      return selector === "[data-skin-set]" ? controls : [];
    }
  };
  root.ownerDocument = document;

  const window = {};
  if (opts.storage === "throws") {
    Object.defineProperty(window, "localStorage", {
      get() {
        throw new Error("SecurityError: localStorage is disabled");
      }
    });
  } else {
    window.localStorage = makeStorage(initial);
  }

  return { window, document, controls, details };
}

function load(dom) {
  const context = { window: dom.window, document: dom.document };
  try {
    /* 与浏览器一致：读不到就没有，不能把桩本身弄挂。 */
    context.localStorage = dom.window.localStorage;
  } catch (error) {
    /* 故意留空：storage() 拿不到存储时应当自己回退。 */
  }
  vm.createContext(context);
  vm.runInContext(fs.readFileSync(SKIN_JS, "utf8"), context, { filename: SKIN_JS });
  return context;
}

function snapshot(dom) {
  const root = dom.document.documentElement;
  let storageData = {};
  try {
    storageData = dom.window.localStorage.data || {};
  } catch (error) {
    storageData = {};
  }
  return {
    /* 默认皮肤 E 是「没有属性」，所以这里回的是 null 而不是 "e"：
     * 若 skin.js 写成 data-skin="e"，CSS 的 :root 会被空块顶掉。 */
    skin: root.getAttribute("data-skin"),
    /* 切换只该动根元素上的属性，其余属性一个都不能多、不能少。 */
    attributeKeys: Object.keys(root.attributes).sort(),
    pressed: dom.controls.map((button) => button.getAttribute("aria-pressed")),
    stored: storageData["spec-atlas.skin"] || null,
    menuOpen: dom.details.open,
    focusReturns: dom.details.focusCount
  };
}

const scenarios = {
  /* 首次访问：什么都没存，落回默认 E（无属性）。 */
  "fresh": () => {
    const dom = makeDom({});
    load(dom);
    return snapshot(dom);
  },
  /* 上次选了 J：打开就是 J，且控件状态跟着变。 */
  "remembered-j": () => {
    const dom = makeDom({ "spec-atlas.skin": "j" });
    load(dom);
    return snapshot(dom);
  },
  /* 存了脏值：回默认 E，不抛错。 */
  "corrupt": () => {
    const dom = makeDom({ "spec-atlas.skin": "zzz" });
    load(dom);
    return snapshot(dom);
  },
  /* 点开菜单、选 M：写属性、写 localStorage、收起菜单（收起后菜单不再盖住正文）。 */
  "switch-m": () => {
    const dom = makeDom({}, { open: true });
    load(dom);
    dom.controls[3].click();
    return snapshot(dom);
  },
  /* 从 M 切回默认 E：属性必须被摘掉，而不是写成 data-skin="e"。 */
  "switch-back-e": () => {
    const dom = makeDom({ "spec-atlas.skin": "m" }, { open: true });
    load(dom);
    dom.controls[0].click();
    return snapshot(dom);
  },
  /* localStorage 禁写（隐私模式）：选择当次生效，不炸。 */
  "storage-denied": () => {
    const dom = makeDom({});
    dom.window.localStorage.setItem = () => {
      throw new Error("denied");
    };
    load(dom);
    dom.controls[3].click();
    return snapshot(dom);
  },
  /* localStorage.getItem 调用时抛：不炸，回默认 E。 */
  "storage-get-denied": () => {
    const dom = makeDom({});
    dom.window.localStorage.getItem = () => {
      throw new Error("denied");
    };
    load(dom);
    return snapshot(dom);
  },
  /* 连读 localStorage 这个属性都抛（Safari 隐私模式 / 沙箱）：不炸，回默认 E。 */
  "storage-blocked": () => {
    const dom = makeDom({}, { storage: "throws" });
    load(dom);
    return snapshot(dom);
  },
  /* 同上去点 M：存不下来也要当次生效。 */
  "switch-when-blocked": () => {
    const dom = makeDom({}, { open: true, storage: "throws" });
    load(dom);
    dom.controls[3].click();
    return snapshot(dom);
  }
};

const name = process.argv[2];
if (!scenarios[name]) {
  console.error("unknown scenario: " + name);
  process.exit(2);
}
process.stdout.write(JSON.stringify(scenarios[name]()));
