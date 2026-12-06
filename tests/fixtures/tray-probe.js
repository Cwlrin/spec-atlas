/*
 * node 侧的托盘桩：把 dist/index.html 里真实生成的托盘标记解析成一棵最小 DOM，
 * 让 site/tray.js 在没有浏览器的地方跑起来。
 *
 * 测的是规则本身（选中、浮层、键盘走位、片段解析、语言切换），不是模板里的
 * 字符串；标记层的东西由 tests/test_tray.py 直接对产物断言。
 * 用法：node tests/fixtures/tray-probe.js <scenario>，结果以 JSON 打到 stdout。
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..", "..");
const HOME = path.join(ROOT, "dist", "index.html");
const TRAY_JS = path.join(ROOT, "site", "tray.js");

/* ---------- 最小 DOM ---------- */

function TextNode(value, parent) {
  this.nodeValue = String(value);
  this.parent = parent || null;
  this.ownerDocument = null;
}

Object.defineProperty(TextNode.prototype, "textContent", {
  get() {
    return this.nodeValue;
  },
  set(value) {
    this.nodeValue = String(value);
  }
});

function Node(tag, attributes) {
  this.tagName = String(tag).toUpperCase();
  this.nodeName = String(tag);
  this.attributes = attributes || {};
  this.children = [];
  this.parent = null;
  this.handlers = {};
  this.style = {};
  this.ownerDocument = null;
}

Object.defineProperty(Node.prototype, "hidden", {
  get() {
    return "hidden" in this.attributes;
  },
  set(value) {
    if (value) {
      this.attributes.hidden = "";
    } else {
      delete this.attributes.hidden;
    }
  }
});

Object.defineProperty(Node.prototype, "className", {
  get() {
    return this.attributes["class"] || "";
  },
  set(value) {
    this.attributes["class"] = String(value);
  }
});

Object.defineProperty(Node.prototype, "id", {
  get() {
    return this.attributes.id || "";
  }
});

Object.defineProperty(Node.prototype, "offsetWidth", { get() { return 0; } });
Object.defineProperty(Node.prototype, "offsetHeight", { get() { return 0; } });

Object.defineProperty(Node.prototype, "firstChild", {
  get() {
    return this.children.length ? this.children[0] : null;
  }
});

Object.defineProperty(Node.prototype, "textContent", {
  get() {
    return this.children
      .map(function (child) {
        return child.textContent;
      })
      .join("");
  },
  set(value) {
    const text = String(value);
    this.children = [];
    const node = new TextNode(text, this);
    node.ownerDocument = this.ownerDocument;
    this.children.push(node);
  }
});

Node.prototype.getAttribute = function (name) {
  return name in this.attributes ? this.attributes[name] : null;
};

Node.prototype.setAttribute = function (name, value) {
  this.attributes[name] = String(value);
};

Node.prototype.removeAttribute = function (name) {
  delete this.attributes[name];
};

Node.prototype.hasAttribute = function (name) {
  return name in this.attributes;
};

Node.prototype.appendChild = function (child) {
  child.parent = this;
  child.ownerDocument = this.ownerDocument;
  this.children.push(child);
  return child;
};

Node.prototype.removeChild = function (child) {
  const index = this.children.indexOf(child);
  if (index !== -1) {
    this.children.splice(index, 1);
    child.parent = null;
  }
  return child;
};

Node.prototype.addEventListener = function (type, handler) {
  (this.handlers[type] = this.handlers[type] || []).push(handler);
};

Node.prototype.removeEventListener = function (type, handler) {
  const list = this.handlers[type] || [];
  const index = list.indexOf(handler);
  if (index !== -1) {
    list.splice(index, 1);
  }
};

/* 事件沿着 parent 链冒泡：tray.js 把 keydown 挂在盘上、把 click 挂在 document 上。 */
Node.prototype.dispatch = function (type, event, bubble) {
  const payload = event || {};
  payload.type = type;
  const chain = [];
  if (bubble === false) {
    chain.push(this);
  } else {
    let node = this;
    while (node) {
      chain.push(node);
      node = node.parent;
    }
  }
  chain.forEach(function (node) {
    payload.target = this;
    payload.currentTarget = node;
    (node.handlers[type] || []).slice().forEach(function (handler) {
      handler.call(node, payload);
    });
  }, this);
  if (bubble !== false) {
    const document = this.ownerDocument;
    if (document && chain.indexOf(document) === -1) {
      payload.target = this;
      payload.currentTarget = document;
      (document.handlers[type] || []).slice().forEach(function (handler) {
        handler.call(document, payload);
      });
    }
  }
  return payload;
};

Node.prototype.focus = function () {
  const document = this.ownerDocument;
  if (!document) {
    return;
  }
  if (document.activeElement === this) {
    return;
  }
  const previous = document.activeElement;
  document.activeElement = this;
  if (previous && previous.dispatch) {
    previous.dispatch("blur", {}, false);
  }
  this.dispatch("focus", {}, false);
};

Node.prototype.getBoundingClientRect = function () {
  return { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 };
};

Node.prototype.scrollIntoView = function () {
  if (this.ownerDocument) {
    this.ownerDocument.scrolled.push(this.attributes.id || "");
  }
};

Node.prototype.closest = function (selector) {
  let node = this;
  while (node) {
    if (matchesSelector(node, selector)) {
      return node;
    }
    node = node.parent;
  }
  return null;
};

Node.prototype.querySelectorAll = function (selector) {
  return querySelectorAll(this, selector);
};

Node.prototype.querySelector = function (selector) {
  return querySelectorAll(this, selector)[0] || null;
};

/* ---------- 选择器：只用得到 #id / .class / [attr] / .class[attr] ---------- */

const ID_PART = /#([A-Za-z0-9_-]+)/g;
const CLASS_PART = /\.([A-Za-z0-9_-]+)/g;
const ATTR_PART = /\[([A-Za-z0-9_-]+)(?:="([^"]*)")?\]/g;

function parts(selector) {
  return {
    ids: collect(ID_PART, selector),
    classes: collect(CLASS_PART, selector),
    attrs: attributes(selector)
  };
}

function collect(pattern, text) {
  const out = [];
  pattern.lastIndex = 0;
  let match;
  while ((match = pattern.exec(text)) !== null) {
    out.push(match[1]);
  }
  return out;
}

function attributes(text) {
  const out = [];
  ATTR_PART.lastIndex = 0;
  let match;
  while ((match = ATTR_PART.exec(text)) !== null) {
    out.push([match[1], match[2] === undefined ? null : match[2]]);
  }
  return out;
}

function matchesSelector(node, selector) {
  if (!node || !node.attributes) {
    return false;
  }
  const wanted = parts(selector);
  const ids = wanted.ids;
  for (let index = 0; index < ids.length; index += 1) {
    if (node.attributes.id !== ids[index]) {
      return false;
    }
  }
  const classes = (node.attributes["class"] || "").split(/\s+/);
  for (let index = 0; index < wanted.classes.length; index += 1) {
    if (classes.indexOf(wanted.classes[index]) === -1) {
      return false;
    }
  }
  for (let index = 0; index < wanted.attrs.length; index += 1) {
    const name = wanted.attrs[index][0];
    const value = wanted.attrs[index][1];
    if (!(name in node.attributes)) {
      return false;
    }
    if (value !== null && node.attributes[name] !== value) {
      return false;
    }
  }
  return true;
}

function walk(node, visit) {
  node.children.forEach(function (child) {
    if (child.attributes) {
      visit(child);
      walk(child, visit);
    }
  });
}

function querySelectorAll(root, selector) {
  const out = [];
  if (!root) {
    return out;
  }
  walk(root, function (node) {
    if (matchesSelector(node, selector)) {
      out.push(node);
    }
  });
  return out;
}

/* ---------- 解析真实产物里的托盘标记 ---------- */

const TAG_PATTERN = /<(\/?)([A-Za-z0-9]+)((?:"[^"]*"|[^>"])*?)(\/?)>/g;
const ATTR_PATTERN = /([^\s=\/]+)(?:="([^"]*)")?/g;

function parseAttributes(text) {
  const out = {};
  ATTR_PATTERN.lastIndex = 0;
  let match;
  while ((match = ATTR_PATTERN.exec(text)) !== null) {
    out[match[1]] = match[2] === undefined ? "" : match[2];
  }
  return out;
}

function appendText(parent, value) {
  if (!value) {
    return;
  }
  const node = new TextNode(value, parent);
  node.ownerDocument = parent.ownerDocument;
  parent.children.push(node);
}

function parse(markup) {
  const fragment = new Node("#fragment", {});
  const stack = [fragment];
  TAG_PATTERN.lastIndex = 0;
  let cursor = 0;
  let match;
  while ((match = TAG_PATTERN.exec(markup)) !== null) {
    if (match.index > cursor) {
      appendText(stack[stack.length - 1], markup.slice(cursor, match.index));
    }
    cursor = TAG_PATTERN.lastIndex;
    if (match[1] === "/") {
      if (stack.length > 1) {
        stack.pop();
      }
      continue;
    }
    const node = new Node(match[2], parseAttributes(match[3] || ""));
    const parent = stack[stack.length - 1];
    node.parent = parent;
    parent.children.push(node);
    if (!match[4]) {
      stack.push(node);
    }
  }
  if (cursor < markup.length) {
    appendText(stack[stack.length - 1], markup.slice(cursor));
  }
  return fragment;
}

function trayMarkup() {
  const source = fs.readFileSync(HOME, "utf8");
  const start = source.indexOf('<section class="tray"');
  if (start === -1) {
    throw new Error("dist/index.html 里没有 <section class=\"tray\">");
  }
  const end = source.indexOf("</section>", start);
  if (end === -1) {
    throw new Error("托盘没有闭合的 </section>");
  }
  return source.slice(start, end + "</section>".length);
}

/* ---------- 文档与窗口 ---------- */

function makeWindow(document) {
  const window = {
    document: document,
    location: { hash: "" },
    handlers: {},
    observers: [],
    addEventListener(type, handler) {
      (this.handlers[type] = this.handlers[type] || []).push(handler);
    },
    setTimeout(handler) {
      /* 托盘只用一个 120ms 的收起定时器：这里立即结算，让「移开就收起」可断言。 */
      handler();
      return 1;
    },
    clearTimeout() {}
  };
  window.history = {
    calls: [],
    replaceState(state, title, url) {
      this.calls.push(url);
      window.location.hash = String(url);
    }
  };
  function MutationObserver(callback) {
    this.callback = callback;
  }
  MutationObserver.prototype.observe = function () {
    window.observers.push(this);
  };
  window.MutationObserver = MutationObserver;
  return window;
}

function makeDom(options) {
  const settings = options || {};
  const document = {
    readyState: "complete",
    title: "首页",
    handlers: {},
    activeElement: null,
    scrolled: [],
    byId: {},
    addEventListener(type, handler) {
      (this.handlers[type] = this.handlers[type] || []).push(handler);
    },
    createElement(tag) {
      const node = new Node(tag, {});
      node.ownerDocument = this;
      return node;
    },
    createTextNode(value) {
      const node = new TextNode(value, null);
      node.ownerDocument = this;
      return node;
    },
    getElementById(id) {
      return this.byId[id] || null;
    },
    querySelectorAll(selector) {
      return querySelectorAll(this.documentElement, selector);
    }
  };

  const fragment = parse(trayMarkup());
  const tray = fragment.children[0];
  const html = new Node("html", { "data-lang": "zh", lang: "zh-CN" });
  html.ownerDocument = document;
  html.appendChild(tray);
  document.documentElement = html;

  function index(node) {
    node.ownerDocument = document;
    if (node.attributes && node.attributes.id) {
      document.byId[node.attributes.id] = node;
    }
    (node.children || []).forEach(index);
  }
  index(html);

  const window = makeWindow(document);
  window.location.hash = settings.hash || "";
  return { document: document, window: window };
}

function load(dom) {
  const context = vm.createContext({
    window: dom.window,
    document: dom.document,
    location: dom.window.location,
    history: dom.window.history,
    MutationObserver: dom.window.MutationObserver,
    setTimeout: dom.window.setTimeout.bind(dom.window),
    clearTimeout: dom.window.clearTimeout.bind(dom.window),
    console: console
  });
  vm.runInContext(fs.readFileSync(TRAY_JS, "utf8"), context, { filename: TRAY_JS });
  return context;
}

/* ---------- 断言用的读数 ---------- */

function byId(dom, id) {
  return dom.document.getElementById(id);
}

function cellOf(dom, block, address) {
  return byId(dom, "cell-" + block + "-" + address);
}

function selected(dom) {
  const out = [];
  ["a0", "a2"].forEach(function (block) {
    for (let address = 0; address < 128; address += 1) {
      const cell = cellOf(dom, block, address);
      if (cell && cell.getAttribute("data-selected") === "true") {
        out.push(cell.getAttribute("id"));
      }
    }
  });
  return out;
}

function ruler(dom) {
  return querySelectorAll(byId(dom, "tray-detail-bits"), ".tray-bit").map(function (node) {
    return {
      bit: Number(node.getAttribute("data-bit")),
      className: node.getAttribute("class"),
      hidden: node.hidden
    };
  });
}

function detailState(dom) {
  return {
    idleHidden: byId(dom, "tray-detail-idle").hidden,
    bodyHidden: byId(dom, "tray-detail-body").hidden,
    toggleHidden: byId(dom, "tray-detail-toggle").hidden,
    expanded: byId(dom, "tray-detail-toggle").getAttribute("aria-expanded"),
    name: byId(dom, "tray-detail-name").textContent,
    meta: byId(dom, "tray-detail-meta").textContent,
    desc: byId(dom, "tray-detail-desc").textContent,
    tables: byId(dom, "tray-detail-tables").textContent,
    link: byId(dom, "tray-detail-link").getAttribute("href"),
    note: byId(dom, "tray-detail-note").textContent,
    noteHidden: byId(dom, "tray-detail-note").hidden,
    bitsHidden: byId(dom, "tray-detail-bits").hidden,
    bits: ruler(dom)
  };
}

function tipState(dom) {
  const tables = byId(dom, "tray-tip-tables");
  return {
    hidden: byId(dom, "tray-tip").hidden,
    name: byId(dom, "tray-tip-name").textContent,
    desc: byId(dom, "tray-tip-desc").textContent,
    tables: tables.textContent,
    tablesHidden: tables.hidden
  };
}

function focused(dom) {
  const node = dom.document.activeElement;
  return node ? node.getAttribute("id") : null;
}

function keyEvent(key) {
  return {
    key: key,
    prevented: false,
    preventDefault() {
      this.prevented = true;
    }
  };
}

function lastHash(dom) {
  const calls = dom.window.history.calls;
  return calls.length ? calls[calls.length - 1] : null;
}

function paneState(dom) {
  return ["a0", "a2"].map(function (block) {
    const pane = byId(dom, "tray-pane-" + block);
    const tab = byId(dom, "tray-tab-" + block);
    return {
      block: block,
      hidden: pane.hidden,
      tabIndex: tab.getAttribute("tabindex"),
      selected: tab.getAttribute("aria-selected"),
      controls: tab.getAttribute("aria-controls"),
      labelledBy: pane.getAttribute("aria-labelledby"),
      role: pane.getAttribute("role")
    };
  });
}

/* ---------- 场景 ---------- */

const scenarios = {
  /* 点一格：盘下详情展开、地址写回片段。 */
  "select": function () {
    const dom = makeDom();
    load(dom);
    const cell = cellOf(dom, "a0", 92);
    cell.dispatch("click", {});
    return {
      selected: selected(dom),
      detail: detailState(dom),
      hash: lastHash(dom),
      scrolled: dom.document.scrolled
    };
  },

  /* 悬停：浮层出来、不改选中；移开就收起。 */
  "hover": function () {
    const dom = makeDom();
    load(dom);
    const cell = cellOf(dom, "a0", 92);
    cell.dispatch("mouseenter", {});
    const open = tipState(dom);
    const described = cell.getAttribute("aria-describedby");
    cell.dispatch("mouseleave", {});
    return { open: open, describedBy: described, afterLeave: tipState(dom) };
  },

  /* 三态：悬停不动选中。 */
  "hover-keeps-selection": function () {
    const dom = makeDom();
    load(dom);
    cellOf(dom, "a0", 0).dispatch("click", {});
    const before = detailState(dom).name;
    cellOf(dom, "a0", 1).dispatch("mouseenter", {});
    const hoveredName = tipState(dom).name;
    return {
      selected: selected(dom),
      nameBefore: before,
      hoveredName: hoveredName,
      nameAfter: detailState(dom).name
    };
  },

  /* 键盘：盘是一个 Tab 停靠点，方向键走位不越界。 */
  "keyboard": function () {
    const dom = makeDom();
    load(dom);
    const pane = byId(dom, "tray-pane-a0");
    pane.focus();
    const trail = [focused(dom)];
    const prevented = [];
    const moves = [
      ["ArrowRight", null],
      ["ArrowDown", null],
      ["ArrowDown", null],
      ["Home", null],
      ["End", null],
      ["ArrowLeft", null]
    ];
    moves.forEach(function (move) {
      const target = dom.document.activeElement;
      const event = keyEvent(move[0]);
      target.dispatch("keydown", event);
      trail.push(focused(dom));
      prevented.push(event.prevented);
    });
    return { start: trail[0], trail: trail, prevented: prevented };
  },

  /* 回车选中，空格同样。 */
  "keyboard-enter": function () {
    const dom = makeDom();
    load(dom);
    byId(dom, "tray-pane-a0").focus();
    const cell = dom.document.activeElement;
    cell.dispatch("keydown", keyEvent("ArrowRight"));
    cell.dispatch("keydown", keyEvent("ArrowRight"));
    const target = dom.document.activeElement;
    target.dispatch("keydown", keyEvent("Enter"));
    return { selected: selected(dom), hash: lastHash(dom) };
  },

  /* Esc 分层：先收浮层，再清选中。 */
  "escape-layers": function () {
    const dom = makeDom();
    load(dom);
    const cell = cellOf(dom, "a0", 92);
    cell.dispatch("click", {});
    cell.focus();
    const opened = tipState(dom).hidden;
    cell.dispatch("keydown", keyEvent("Escape"));
    const afterFirst = { tip: tipState(dom).hidden, selected: selected(dom) };
    const focusedCell = dom.document.activeElement;
    focusedCell.dispatch("keydown", keyEvent("Escape"));
    const afterSecond = { tip: tipState(dom).hidden, selected: selected(dom) };
    return {
      tipOpened: opened,
      afterFirst: afterFirst,
      afterSecond: afterSecond,
      detail: detailState(dom)
    };
  },

  /* 换盘：另一块地址同名不同义，选中要清掉。 */
  "tab-switch": function () {
    const dom = makeDom();
    load(dom);
    cellOf(dom, "a0", 92).dispatch("click", {});
    const before = selected(dom);
    byId(dom, "tray-tab-a2").dispatch("click", {});
    return {
      before: before,
      after: selected(dom),
      panes: paneState(dom),
      detail: detailState(dom)
    };
  },

  /* 冷启动深链：#cell-a2-92-bit4 要开第二盘、选中字节 92、点亮第 4 位。 */
  "deep-link": function () {
    const dom = makeDom({ hash: "#cell-a2-92-bit4" });
    load(dom);
    return {
      panes: paneState(dom),
      selected: selected(dom),
      hash: lastHash(dom),
      detail: detailState(dom),
      scrolled: dom.document.scrolled
    };
  },

  /* 越界地址：不 clamp，也不假装选中了 00。 */
  "deep-link-range": function () {
    const dom = makeDom({ hash: "#cell-a0-300" });
    load(dom);
    return {
      selected: selected(dom),
      hash: lastHash(dom),
      detail: detailState(dom)
    };
  },

  /* 该字节没有这一位：保留字节，但不点亮任何一位。 */
  "deep-link-bit": function () {
    const dom = makeDom({ hash: "#cell-a0-0-bit4" });
    load(dom);
    return {
      selected: selected(dom),
      detail: detailState(dom)
    };
  },

  /* 认不出的片段：只把盘面展开到默认那一块。 */
  "deep-link-garbage": function () {
    const dom = makeDom({ hash: "#watch-me" });
    load(dom);
    return {
      selected: selected(dom),
      detail: detailState(dom),
      panes: paneState(dom)
    };
  },

  /* 切语言：已填好的两处文字按新语言重拼一次，不重建页面。 */
  "language": function () {
    const dom = makeDom();
    load(dom);
    const cell = cellOf(dom, "a0", 92);
    cell.dispatch("click", {});
    cell.dispatch("mouseenter", {});
    const zh = {
      name: detailState(dom).name,
      desc: detailState(dom).desc,
      tables: detailState(dom).tables,
      tip: tipState(dom).desc
    };
    dom.document.documentElement.setAttribute("data-lang", "en");
    dom.window.observers.forEach(function (observer) {
      observer.callback([]);
    });
    const afterSwitch = { tipHidden: tipState(dom).hidden, detail: detailState(dom) };
    cell.dispatch("mouseenter", {});
    const en = {
      name: afterSwitch.detail.name,
      desc: afterSwitch.detail.desc,
      tables: afterSwitch.detail.tables,
      tip: tipState(dom).desc
    };
    return { zh: zh, en: en, tipHidden: afterSwitch.tipHidden };
  },

  /* 点盘外：详情收起，格上的选中标记也走。 */
  "outside-click": function () {
    const dom = makeDom();
    load(dom);
    cellOf(dom, "a0", 92).dispatch("click", {});
    const outside = dom.document.createElement("div");
    outside.dispatch("click", {});
    return { selected: selected(dom), detail: detailState(dom) };
  }
};

const name = process.argv[2];
if (!scenarios[name]) {
  console.error("unknown scenario: " + name);
  process.exit(2);
}
process.stdout.write(JSON.stringify(scenarios[name]()));
