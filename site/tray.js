/*
 * 首页托盘：一格一字节的可视图（票 #15、#18）。
 *
 * 页面在构建时已经说完了该说的话：格面是地址、分区色是 --mix、每个字段的
 * 双语名称与说明在 script#tray-fields 里各存一份（去重后随页面下发一次）。
 * 脚本只做三件事——按当前语言把浮层与详情条填上文字、把键盘走位与选中态
 * 记在格上、把选中的地址写回 location 的片段。
 *
 * 它不重建任何标记，所以脚本迟到或被拦掉时，读者拿到的仍是一张能读、
 * 能点的表，只是没有浮层与详情条。
 */
(function (global) {
  "use strict";

  var ZH = 0;
  var EN = 1;
  var HIDE_DELAY = 120;

  var tray = null;
  var tabs = [];
  var panes = [];
  var payload = {};
  var tip = null;
  var detail = {};

  /* 选中与悬停是两件事：悬停不动选中，选中要等 Esc 或换格才走。 */
  var current = null;
  var hovered = null;
  var hideTimer = 0;
  var lastCellOfBlock = {};

  function list(scope, selector) {
    if (!scope || !scope.querySelectorAll) {
      return [];
    }
    return Array.prototype.slice.call(scope.querySelectorAll(selector));
  }

  function one(scope, selector) {
    return scope && scope.querySelector ? scope.querySelector(selector) : null;
  }

  function byId(id) {
    return global.document.getElementById(id);
  }

  function text(node, value) {
    if (node) {
      node.textContent = value == null ? "" : String(value);
    }
  }

  function show(node, visible) {
    if (node) {
      node.hidden = !visible;
    }
  }

  function langIndex() {
    var root = global.document.documentElement;
    return root && root.getAttribute("data-lang") === "en" ? EN : ZH;
  }

  function pick(pair) {
    if (!pair) {
      return "";
    }
    return pair[langIndex()] || pair[ZH] || "";
  }

  /* 摘要只要第一句：整段说明塞进浮层会盖住半个盘面。 */
  function firstSentence(value) {
    var cut = String(value || "").match(/^[\s\S]*?[。．.!?！？]/);
    return (cut ? cut[0] : String(value || "")).trim();
  }

  /* 降级文案在构建时写成 data-note-*，脚本只挑语言、填占位符。 */
  function note(name, values) {
    var index = langIndex() === EN ? "en" : "zh";
    var pattern = tray.getAttribute("data-note-" + name + "-" + index) || "";
    var out = pattern;
    if (values) {
      Object.keys(values).forEach(function (key) {
        out = out.split("{" + key + "}").join(String(values[key]));
      });
    }
    return out;
  }

  function parseFragment(raw) {
    var hash = String(raw || "").replace(/^#/, "");
    if (!hash) {
      return null;
    }
    var match = /^cell-([a-z0-9]+)-(\d{1,3})(?:-bit([0-7]))?$/.exec(hash);
    if (!match) {
      return { kind: "hash", hash: "#" + hash };
    }
    return {
      kind: "cell",
      block: match[1],
      address: parseInt(match[2], 10),
      bit: match[3] === undefined ? null : parseInt(match[3], 10),
    };
  }

  function paneOf(block) {
    for (var index = 0; index < panes.length; index += 1) {
      if (panes[index].getAttribute("data-tray-pane") === block) {
        return panes[index];
      }
    }
    return null;
  }

  function fieldOf(block, cell) {
    var entry = payload[block];
    if (!entry || !entry.fields) {
      return null;
    }
    return entry.fields[parseInt(cell.getAttribute("data-f"), 10)] || null;
  }

  function hex(value) {
    var text_ = Number(value).toString(16).toUpperCase();
    return "0x" + (text_.length < 2 ? "0" + text_ : text_);
  }

  function cells(pane) {
    return list(pane, ".tray-cell");
  }

  /* ---------- 浮层 ---------- */

  function positionTip(cell) {
    if (!cell.getBoundingClientRect) {
      return;
    }
    var box = cell.getBoundingClientRect();
    var board = tray.getBoundingClientRect();
    var width = tip.offsetWidth || 0;
    var height = tip.offsetHeight || 0;
    var left = box.left - board.left;
    if (width && left + width > board.width) {
      left = Math.max(0, board.width - width);
    }
    var top = box.bottom - board.top + 6;
    if (height && top + height > board.height) {
      top = Math.max(0, box.top - board.top - height - 6);
    }
    tip.style.left = Math.round(left) + "px";
    tip.style.top = Math.round(top) + "px";
  }

  function fillTip(block, cell) {
    var field = fieldOf(block, cell);
    if (!field) {
      return false;
    }
    text(detail.tipName, pick(field.n));
    text(detail.tipDesc, firstSentence(pick(field.d)));
    var refs = field.t || [];
    var labels = refs.map(function (ref) {
      return note("ref", { number: ref[0] });
    });
    text(detail.tipTables, labels.join(" "));
    show(detail.tipTables, labels.length > 0);
    return true;
  }

  function openTip(block, cell) {
    if (!cell.getAttribute("data-a")) {
      return;
    }
    if (!fillTip(block, cell)) {
      return;
    }
    hovered = cell;
    tip.hidden = false;
    positionTip(cell);
    cell.setAttribute("aria-describedby", "tray-tip");
  }

  function closeTip() {
    if (!tip) {
      return;
    }
    tip.hidden = true;
    if (hovered) {
      hovered.removeAttribute("aria-describedby");
      hovered = null;
    }
  }

  function scheduleClose() {
    global.clearTimeout(hideTimer);
    hideTimer = global.setTimeout(closeTip, HIDE_DELAY);
  }

  function cancelClose() {
    global.clearTimeout(hideTimer);
    hideTimer = 0;
  }

  /* ---------- 详情条 ---------- */

  function bitRuler(field, wanted) {
    var nodes = list(detail.bits, ".tray-bit");
    if (!field || !field.b) {
      show(detail.bits, false);
      return;
    }
    show(detail.bits, true);
    var defined = {};
    field.b.forEach(function (bit) {
      defined[bit[0]] = bit;
    });
    nodes.forEach(function (node) {
      var number = parseInt(node.getAttribute("data-bit"), 10);
      var bit = defined[number];
      var classes = ["tray-bit"];
      if (!bit) {
        classes.push("is-empty");
      } else if (bit[5]) {
        classes.push("is-reserved");
      } else {
        classes.push("is-defined");
      }
      if (wanted !== null && wanted === number && bit) {
        classes.push("is-current");
      }
      node.className = classes.join(" ");
      node.hidden = !bit;
    });
  }

  function tableList(field) {
    var container = detail.tables;
    if (!container) {
      return;
    }
    while (container.firstChild) {
      container.removeChild(container.firstChild);
    }
    var refs = (field && field.t) || [];
    if (!refs.length) {
      return;
    }
    var pending = 0;
    refs.forEach(function (ref) {
      var node;
      if (ref[1]) {
        node = global.document.createElement("a");
        node.className = "tray-ref";
        node.setAttribute(
          "href",
          path("table/" + encodeURIComponent(ref[0]) + ".html")
        );
      } else {
        /* 待补的表照样写号，只是不给链接：读者在别处看到「见表 9-5」会回来找，
           吞掉号就成了看起来完整、实际缺料的索引。不逐条解释，只在末尾说一句。 */
        pending += 1;
        node = global.document.createElement("span");
        node.className = "tray-ref is-pending";
      }
      node.textContent = note("ref", { number: ref[0] });
      container.appendChild(node);
      container.appendChild(global.document.createTextNode(" "));
    });
    if (pending > 0) {
      var after = global.document.createElement("span");
      after.className = "tray-ref-pending";
      after.textContent = note("table");
      container.appendChild(after);
    }
  }

  function path(tail) {
    var pane = current && paneOf(current.block);
    if (!pane) {
      return tail;
    }
    return (
      pane.getAttribute("data-spec") +
      "/" +
      pane.getAttribute("data-revision") +
      "/" +
      pane.getAttribute("data-block") +
      "/" +
      tail
    );
  }

  function renderDetail() {
    if (!detail.root) {
      return;
    }
    if (!current) {
      show(detail.idle, true);
      show(detail.body, false);
      show(detail.toggle, false);
      if (detail.toggle) {
        detail.toggle.setAttribute("aria-expanded", "false");
      }
      return;
    }
    var pane = paneOf(current.block);
    var cell = pane && byId("cell-" + current.block + "-" + current.address);
    var field = cell && fieldOf(current.block, cell);
    if (!field) {
      return;
    }
    show(detail.idle, false);
    show(detail.body, true);
    show(detail.toggle, true);
    if (detail.toggle) {
      detail.toggle.setAttribute("aria-expanded", "true");
    }
    text(detail.name, numberLabel(current.address) + "  " + pick(field.n));
    var range =
      field.l > 1
        ? hex(field.a) + "–" + hex(field.a + field.l - 1)
        : hex(current.address);
    text(
      detail.meta,
      field.l > 1 ? note("meta", { address: range, length: field.l }) : range
    );
    text(detail.desc, pick(field.d));
    bitRuler(field, current.bit);
    tableList(field);
    if (detail.link && cell) {
      detail.link.setAttribute("href", cell.getAttribute("data-href") || "#");
    }
    if (detail.note) {
      var message = current.note || "";
      text(detail.note, message);
      show(detail.note, message !== "");
    }
  }

  function numberLabel(address) {
    var value = Number(address).toString(16).toUpperCase();
    return (value.length < 2 ? "0" + value : value) + "h";
  }

  /* ---------- 选中 ---------- */

  function clearMarks() {
    panes.forEach(function (pane) {
      cells(pane).forEach(function (cell) {
        cell.removeAttribute("data-selected");
      });
    });
  }

  function mark(cell) {
    clearMarks();
    cell.setAttribute("data-selected", "true");
  }

  function select(block, address, bit, message) {
    var pane = paneOf(block);
    if (!pane) {
      return false;
    }
    var cell = byId("cell-" + block + "-" + address);
    if (!cell || !cell.getAttribute("data-a")) {
      return false;
    }
    var field = fieldOf(block, cell);
    if (!message && field && field.l > 1 && field.a !== address) {
      /* 格在跨字节字段的中间：只说「这是它的第几个字节」，别让读者以为
         这一格自己就是完整的一条。 */
      message = note("span", {
        field: pick(field.n),
        offset: address - field.a,
        length: field.l
      });
    }
    current = {
      block: block,
      address: address,
      bit: bit == null ? null : bit,
      note: message || ""
    };
    lastCellOfBlock[block] = cell;
    mark(cell);
    renderDetail();
    writeFragment();
    return true;
  }

  function clearSelection() {
    current = null;
    clearMarks();
    renderDetail();
  }

  function writeFragment() {
    if (!current) {
      return;
    }
    var hash = "#cell-" + current.block + "-" + current.address;
    if (current.bit !== null) {
      hash += "-bit" + current.bit;
    }
    if (!global.history || !global.history.replaceState) {
      return;
    }
    try {
      global.history.replaceState(null, "", hash);
    } catch (error) {
      /* file:// 下会抛：地址栏更不上并不影响使用，静默丢掉。 */
    }
  }

  /* ---------- 页签 ---------- */

  function activate(block, focusTab) {
    var target = paneOf(block);
    if (!target) {
      return;
    }
    var found = false;
    panes.forEach(function (pane) {
      var on = pane === target;
      pane.hidden = !on;
      if (on) {
        found = true;
      }
    });
    if (!found) {
      return;
    }
    tabs.forEach(function (tab) {
      var on = tab.getAttribute("data-tray-tab") === block;
      tab.setAttribute("aria-selected", on ? "true" : "false");
      tab.setAttribute("tabindex", on ? "0" : "-1");
    });
    /* 两块地址同名不同义（A2h 的 92 与 A0h 的 92 毫无关系），跨盘保留选中
       会让人以为看的是同一件事，所以切盘时清掉选中。 */
    if (current && current.block !== block) {
      clearSelection();
    }
    if (focusTab) {
      var tab = tabs.filter(function (item) {
        return item.getAttribute("data-tray-tab") === block;
      })[0];
      if (tab && tab.focus) {
        tab.focus();
      }
    }
  }

  function tabFrom(block) {
    for (var index = 0; index < tabs.length; index += 1) {
      if (tabs[index].getAttribute("data-tray-tab") === block) {
        return tabs[index];
      }
    }
    return null;
  }

  /* ---------- 键盘 ---------- */

  function moveFocus(pane, cell, delta) {
    var list_ = cells(pane);
    var index = list_.indexOf(cell);
    if (index === -1) {
      return;
    }
    var next = index + delta;
    if (next < 0 || next >= list_.length) {
      return;
    }
    var target = list_[next];
    if (target.getAttribute("data-a")) {
      target.focus && target.focus();
    } else {
      moveFocus(pane, target, delta > 0 ? 1 : -1);
    }
  }

  function onPaneKeydown(pane, event) {
    var key = event.key;
    var cell = event.target;
    var address = cell && cell.getAttribute ? cell.getAttribute("data-a") : null;
    if (!address) {
      return;
    }
    var column = parseInt(address, 10) % 16;
    if (key === "ArrowRight") {
      moveFocus(pane, cell, 1);
    } else if (key === "ArrowLeft") {
      moveFocus(pane, cell, -1);
    } else if (key === "ArrowDown") {
      moveFocus(pane, cell, 16);
    } else if (key === "ArrowUp") {
      moveFocus(pane, cell, -16);
    } else if (key === "Home") {
      moveFocus(pane, cell, -column);
    } else if (key === "End") {
      moveFocus(pane, cell, 15 - column);
    } else if (key === "Enter" || key === " " || key === "Spacebar") {
      select(pane.getAttribute("data-tray-pane"), parseInt(address, 10), null, "");
    } else if (key === "Escape") {
      if (!tip.hidden) {
        closeTip();
      } else if (current) {
        clearSelection();
      }
    } else {
      return;
    }
    if (event.preventDefault) {
      event.preventDefault();
    }
  }

  function onPaneFocus(pane) {
    /* 盘只占一个 Tab 停靠点：Tab 进来先落在容器上，再交给格，读者不必
       按 128 次才走过这张盘。 */
    if (global.document.activeElement !== pane) {
      return;
    }
    var block = pane.getAttribute("data-tray-pane");
    var remembered = lastCellOfBlock[block];
    var target = remembered || cells(pane)[0];
    if (target && target.getAttribute("data-a") && target.focus) {
      target.focus();
    }
  }

  /* ---------- 绑定 ---------- */

  function bindPane(pane) {
    var block = pane.getAttribute("data-tray-pane");
    pane.addEventListener("keydown", function (event) {
      onPaneKeydown(pane, event);
    });
    pane.addEventListener("focus", function () {
      onPaneFocus(pane);
    });
    cells(pane).forEach(function (cell) {
      if (!cell.getAttribute("data-a")) {
        return;
      }
      var address = parseInt(cell.getAttribute("data-a"), 10);
      cell.addEventListener("click", function () {
        select(block, address, null, "");
      });
      cell.addEventListener("mouseenter", function () {
        cancelClose();
        openTip(block, cell);
      });
      cell.addEventListener("mouseleave", function () {
        scheduleClose();
      });
      cell.addEventListener("focus", function () {
        cancelClose();
        openTip(block, cell);
      });
      cell.addEventListener("blur", scheduleClose);
    });
  }

  function bindTabs() {
    tabs.forEach(function (tab) {
      tab.addEventListener("click", function () {
        activate(tab.getAttribute("data-tray-tab"), false);
      });
      tab.addEventListener("keydown", function (event) {
        var index = tabs.indexOf(tab);
        var next = -1;
        if (event.key === "ArrowRight") {
          next = (index + 1) % tabs.length;
        } else if (event.key === "ArrowLeft") {
          next = (index + tabs.length - 1) % tabs.length;
        } else if (event.key === "Home") {
          next = 0;
        } else if (event.key === "End") {
          next = tabs.length - 1;
        } else {
          return;
        }
        if (event.preventDefault) {
          event.preventDefault();
        }
        activate(tabs[next].getAttribute("data-tray-tab"), true);
      });
    });
  }

  function bindDetail() {
    if (detail.toggle) {
      detail.toggle.addEventListener("click", function () {
        if (!current) {
          return;
        }
        var collapsed = detail.body.hidden;
        show(detail.body, collapsed);
        detail.toggle.setAttribute("aria-expanded", collapsed ? "true" : "false");
        if (!collapsed) {
          var pane = paneOf(current.block);
          var cell = byId("cell-" + current.block + "-" + current.address);
          if (pane && cell && cell.focus) {
            cell.focus();
          }
        }
      });
    }
    if (tip) {
      tip.addEventListener("mouseenter", cancelClose);
      tip.addEventListener("mouseleave", scheduleClose);
    }
  }

  function bindOutside() {
    global.document.addEventListener("click", function (event) {
      var node = event.target;
      if (!node || !node.closest) {
        return;
      }
      if (node.closest(".tray-cell[data-a]") || node.closest("#tray-detail")) {
        return;
      }
      if (node.closest("#tray-figure")) {
        return;
      }
      if (current) {
        clearSelection();
      }
    });
    global.document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") {
        return;
      }
      if (tip && !tip.hidden) {
        closeTip();
      }
    });
  }

  /* ---------- 入口 ---------- */

  function boot() {
    tray = byId("tray-figure");
    if (!tray) {
      return;
    }
    var data = byId("tray-fields");
    if (data) {
      try {
        payload = JSON.parse(data.textContent || "{}");
      } catch (error) {
        payload = {};
      }
    }
    tabs = list(tray, "[data-tray-tab]");
    panes = list(tray, "[data-tray-pane]");
    tip = byId("tray-tip");
    detail = {
      root: byId("tray-detail"),
      idle: byId("tray-detail-idle"),
      toggle: byId("tray-detail-toggle"),
      body: byId("tray-detail-body"),
      name: byId("tray-detail-name"),
      meta: byId("tray-detail-meta"),
      desc: byId("tray-detail-desc"),
      bits: byId("tray-detail-bits"),
      tables: byId("tray-detail-tables"),
      link: byId("tray-detail-link"),
      note: byId("tray-detail-note"),
      tipName: byId("tray-tip-name"),
      tipDesc: byId("tray-tip-desc"),
      tipTables: byId("tray-tip-tables"),
    };
    if (!panes.length) {
      return;
    }
    panes.forEach(bindPane);
    bindTabs();
    bindDetail();
    bindOutside();
    restore();
    if (global.addEventListener) {
      global.addEventListener("hashchange", restore);
    }
    if (global.MutationObserver) {
      /* 切语言只改根元素的 data-lang：把已经填好的两处文字重新按新语言拼一次。 */
      new global.MutationObserver(function () {
        closeTip();
        renderDetail();
      }).observe(global.document.documentElement, {
        attributes: true,
        attributeFilter: ["data-lang"],
      });
    }
  }

  function restore() {
    var wanted = parseFragment(global.location ? global.location.hash : "");
    if (!wanted) {
      return;
    }
    if (wanted.kind === "hash") {
      /* 认不出的片段不猜，只把盘面留在默认那一块。 */
      activate(panes[0].getAttribute("data-tray-pane"), false);
      return;
    }
    var pane = paneOf(wanted.block);
    if (!pane) {
      return;
    }
    activate(wanted.block, false);
    var size = parseInt(pane.getAttribute("data-size"), 10) || 0;
    if (!(wanted.address >= 0 && wanted.address < size)) {
      /* 越界不 clamp：把 300 挪回 0 会让人以为真的选中了某一格。 */
      renderNote(note("range", { label: pane.getAttribute("data-label"), address: wanted.address }));
      return;
    }
    var cell = byId("cell-" + wanted.block + "-" + wanted.address);
    if (!cell || !cell.getAttribute("data-a")) {
      return;
    }
    var field = fieldOf(wanted.block, cell);
    var message = "";
    var bit = wanted.bit;
    if (bit !== null) {
      var known = (field && field.b ? field.b : []).some(function (item) {
        return item[0] === bit;
      });
      if (!known) {
        message = note("bit", { bit: bit });
        bit = null;
      }
    }
    select(wanted.block, wanted.address, bit, message);
    if (cell.scrollIntoView) {
      cell.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }

  function renderNote(message) {
    if (!detail.root) {
      return;
    }
    show(detail.idle, false);
    show(detail.body, false);
    show(detail.toggle, false);
    if (detail.note) {
      text(detail.note, message);
      show(detail.note, true);
    }
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", boot);
    } else {
      boot();
    }
  }
})(typeof window !== "undefined" ? window : this);
