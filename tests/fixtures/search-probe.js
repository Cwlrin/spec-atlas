/* node 侧的浏览器桩：只模拟 search.js 用到的那一小块 DOM。
 * 索引在构建期由 tools/build.py 内嵌成 script#search-index，前端过滤逻辑
 * 在没有浏览器的地方也要被测到——这正是 #8 的接缝。
 * 用法：node tests/fixtures/search-probe.js <scenario>，结果以 JSON 打到 stdout。
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const SEARCH_JS = path.join(__dirname, "..", "..", "site", "search.js");

/* 固定索引：字段/位/取值三类各至少一条，与 tests/fixtures/search-data 对齐。
 * 0x28-0x37 那条用来测区间中段命中（片段 30 指到厂商料号）。 */
const FIXTURE_INDEX = [
  { a: "0x00", h: "0.html", t: "field", z: "标识符", e: "Identifier" },
  { a: "0x01-0x02", h: "1.html", t: "field", z: "扩展标识码", e: "Extended identifier code" },
  { a: "0x03", h: "3.html", t: "field", z: "连接器类型", e: "Connector type" },
  { a: "0x08", h: "8.html", t: "field", z: "探测位域", e: "Probe flags" },
  { a: "0x28-0x37", h: "28.html", t: "field", z: "厂商料号", e: "Vendor part number" },
  { a: "0x42", h: "66.html", t: "field", z: "最大信号速率", e: "Signaling rate, max", q: [{ zh: "BR max", en: "BR max" }] },
  { a: "0x08 b7", h: "8.html", t: "bit", z: "探测高位", e: "Probe high bit" },
  { a: "0x08 b0", h: "8.html", t: "bit", z: "GBIC 探测位", e: "GBIC probe bit" },
  { a: "0x00", h: "0.html", t: "value", z: "01h GBIC", e: "01h GBIC" },
  { a: "0x00", h: "0.html", t: "value", z: "00h 未知或未指定", e: "00h Unknown or unspecified" }
];

function makeNode(tag, attributes) {
  const node = {
    tagName: tag,
    attributes: Object.assign({}, attributes),
    children: [],
    handlers: {},
    hidden: false,
    ownerDocument: null,
    className: "",
    textContent: "",
    value: "",
    getAttribute(name) {
      return name in this.attributes ? this.attributes[name] : null;
    },
    setAttribute(name, value) {
      this.attributes[name] = String(value);
    },
    addEventListener(type, handler) {
      this.handlers[type] = this.handlers[type] || [];
      this.handlers[type].push(handler);
    },
    appendChild(child) {
      child.ownerDocument = this.ownerDocument;
      this.children.push(child);
      return child;
    },
    get firstChild() {
      return this.children.length > 0 ? this.children[0] : null;
    },
    removeChild(child) {
      const index = this.children.indexOf(child);
      if (index !== -1) {
        this.children.splice(index, 1);
      }
      return child;
    },
    dispatch(type) {
      (this.handlers[type] || []).forEach((handler) => handler.call(this, { target: this }));
    },
    /* 搜索结果行读第一层：链接 href 与双语文本。 */
    links() {
      return this.children.map((item) => {
        const link = item.children[0];
        return { href: link.attributes.href, z: link.children[0].attributes["data-zh"], e: link.children[0].attributes["data-en"] };
      });
    }
  };
  return node;
}

function makeDom(lang) {
  const root = makeNode("html", { "data-lang": lang, lang: lang === "en" ? "en" : "zh-CN" });
  const indexNode = makeNode("script", {});
  indexNode.textContent = JSON.stringify(FIXTURE_INDEX);
  const input = makeNode("input", {
    id: "search-box",
    "data-placeholder-zh": "搜索地址、名称或取值",
    "data-placeholder-en": "Search address, name, or value"
  });
  const results = makeNode("ul", { id: "search-results" });
  const empty = makeNode("p", { id: "search-empty" });
  results.hidden = true;
  empty.hidden = true;

  const nodes = { "search-index": indexNode, "search-box": input, "search-results": results, "search-empty": empty };
  const listeners = {};
  const document = {
    readyState: "complete",
    documentElement: root,
    getElementById(id) {
      return nodes[id] || null;
    },
    createElement(tag) {
      return makeNode(tag, {});
    },
    createTextNode() {
      return makeNode("#text", {});
    },
    addEventListener(type, handler) {
      (listeners[type] = listeners[type] || []).push(handler);
    }
  };
  root.ownerDocument = document;
  input.ownerDocument = document;
  results.ownerDocument = document;
  empty.ownerDocument = document;

  return {
    document,
    root,
    input,
    results,
    empty,
    indexNode,
    type(query) {
      input.value = query;
      input.dispatch("input");
    },
    setLang(next) {
      root.setAttribute("data-lang", next);
    }
  };
}

function load(dom) {
  const context = vm.createContext({
    document: dom.document,
    MutationObserver: function MutationObserver(callback) {
      this.observe = () => {};
      this.disconnect = () => {};
      void callback;
    }
  });
  vm.runInContext(fs.readFileSync(SEARCH_JS, "utf8"), context, { filename: SEARCH_JS });
  return context;
}

function snapshot(dom) {
  return {
    placeholder: dom.input.attributes.placeholder || null,
    resultsHidden: dom.results.hidden,
    emptyHidden: dom.empty.hidden,
    links: dom.results.links(),
    resultCount: dom.results.children.length
  };
}

const scenarios = {
  /* 地址片段命中：0x08 与裸 8 都指到 8.html。 */
  "filter-address": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("0x08");
    return snapshot(dom);
  },
  "filter-address-bare": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("8");
    return snapshot(dom);
  },
  /* 多字节字段按范围里的地址命中：搜 2 命中 0x01-0x02。 */
  "filter-address-range": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("2");
    return snapshot(dom);
  },
  /* 区间中段命中：30 在 0x28-0x37 里，指到厂商料号页。 */
  "filter-address-mid-range": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("30");
    return snapshot(dom);
  },
  "filter-address-0x28": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("0x28");
    return snapshot(dom);
  },
  /* 两位地址片段：08 命中 0x08（位域字段与两个位）。 */
  "filter-address-padded": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("08");
    return snapshot(dom);
  },
  /* 中文名命中字段与位。 */
  "filter-zh": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("探测");
    return snapshot(dom);
  },
  /* 英文名命中同一批条目。 */
  "filter-en": () => {
    const dom = makeDom("en");
    load(dom);
    dom.type("probe");
    return snapshot(dom);
  },
  /* 取值命中：GBIC 指到 0.html。 */
  "filter-value": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("gbic");
    return snapshot(dom);
  },
  /* 无匹配：空状态显示、结果列表收起。 */
  "filter-alias": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("BR MAX");
    return snapshot(dom);
  },
  "filter-none": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("不存在的词");
    return snapshot(dom);
  },
  /* 清空查询：回到初始的收起状态。 */
  "filter-cleared": () => {
    const dom = makeDom("zh");
    load(dom);
    dom.type("gbic");
    dom.type("");
    return snapshot(dom);
  },
  /* 占位文案跟随语言状态。 */
  "placeholder-zh": () => {
    const dom = makeDom("zh");
    load(dom);
    return snapshot(dom);
  },
  "placeholder-en": () => {
    const dom = makeDom("en");
    load(dom);
    return snapshot(dom);
  }
};

const name = process.argv[2];
if (!scenarios[name]) {
  console.error("unknown scenario: " + name);
  process.exit(2);
}
process.stdout.write(JSON.stringify(scenarios[name]()));
