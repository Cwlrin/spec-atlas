/* node 侧的浏览器桩：只模拟 figure-link.js 用到的那一小块 DOM。
 * 用法：node tests/fixtures/figure-link-probe.js <scenario>，结果以 JSON 打到 stdout。
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SCRIPT = path.join(__dirname, "..", "..", "site", "figure-link.js");
/* 折叠块的 id：与 tools/build.py 的 FIGURE_FOLD_ID 同一个值，改一处要改两处。 */
const FOLD_ID = "bus-map-fold";
const FOLD_HASH = "#" + FOLD_ID;

function makeDom(settings) {
  const fold = { id: FOLD_ID, open: false };
  const listeners = {};
  const link = {
    handlers: {},
    addEventListener(type, handler) {
      (this.handlers[type] = this.handlers[type] || []).push(handler);
    }
  };
  const document = {
    querySelector(selector) {
      return selector === 'a.figure-link[href="' + FOLD_HASH + '"]' ? link : null;
    },
    readyState: "complete",
    getElementById(id) {
      return id === fold.id ? fold : null;
    },
    addEventListener(type, handler) {
      (listeners[type] = listeners[type] || []).push(handler);
    }
  };
  const window = {
    document: document,
    handlers: {},
    location: { hash: (settings && settings.hash) || "" },
    addEventListener(type, handler) {
      (this.handlers[type] = this.handlers[type] || []).push(handler);
    }
  };
  return { window: window, document: document, fold: fold, link: link, listeners: listeners };
}

function load(dom) {
  const context = vm.createContext({
    window: dom.window,
    document: dom.document,
    location: dom.window.location,
    console: console
  });
  vm.runInContext(fs.readFileSync(SCRIPT, "utf8"), context, { filename: SCRIPT });
  (dom.listeners.DOMContentLoaded || []).forEach((handler) => handler({ type: "DOMContentLoaded" }));
  return context;
}

function fire(target, type, extra = {}) {
  (target.handlers[type] || []).forEach((handler) => handler({ type, ...extra }));
}

function snapshot(dom) {
  return { hash: dom.window.location.hash, open: dom.fold.open === true };
}

const scenarios = {
  /* 带着片段进来（从别页或书签）：折叠块必须已展开。 */
  "load-with-hash": () => {
    const dom = makeDom({ hash: FOLD_HASH });
    load(dom);
    return snapshot(dom);
  },
  /* 正常进来：没有片段，#29 的默认收起不能被改掉。 */
  "load-plain": () => {
    const dom = makeDom({});
    load(dom);
    return snapshot(dom);
  },
  /* 在本页点链接：地址栏片段变了，折叠块要跟着展开。 */
  "click-link": () => {
    const dom = makeDom({});
    load(dom);
    dom.window.location.hash = FOLD_HASH;
    fire(dom.window, "hashchange");
    return snapshot(dom);
  },
  /* 从首页带锚点进来，读者手动收起后再点 127 行：不会有 hashchange。 */
  "repeat-link": () => {
    const dom = makeDom({ hash: FOLD_HASH });
    load(dom);
    dom.fold.open = false;
    fire(dom.link, "click", { ctrlKey: true });
    const modifiedOpen = dom.fold.open;
    fire(dom.link, "click");
    return { modifiedOpen, ...snapshot(dom) };
  },
  /* 片段后来又被改走：读者展开的状态归读者，脚本不替他合上。 */
  "leave-hash": () => {
    const dom = makeDom({ hash: FOLD_HASH });
    load(dom);
    dom.window.location.hash = "#search-box";
    fire(dom.window, "hashchange");
    return snapshot(dom);
  }
};

const scenario = scenarios[process.argv[2]];
if (!scenario) {
  process.stderr.write("unknown scenario: " + process.argv[2]);
  process.exit(2);
}
process.stdout.write(JSON.stringify(scenario()) + "\n");
