// 07 搜索：前端过滤内嵌的扁平索引。
// 索引在构建期生成、随页面一起下发（script#search-index），这里只做过滤，
// 不发任何请求。查询不区分大小写；地址匹配忽略 0x 前缀，多字节字段按
// 范围里的每个地址分别比对（用户故事：不记住完整地址也能找到字段）。
//
// 占位文案不在 HTML 里写死：与全站机制一致，语言状态由 <html data-lang>
// 表达，这里观察它并同步 placeholder 的中英版（构建期已把两版写进
// data-placeholder-*）。
(function () {
  "use strict";

  function indexNode() {
    return document.getElementById("search-index");
  }

  function box() {
    return document.getElementById("search-box");
  }

  function resultsNode() {
    return document.getElementById("search-results");
  }

  function emptyNode() {
    return document.getElementById("search-empty");
  }

  function parseIndex(node) {
    if (!node) {
      return [];
    }
    try {
      return JSON.parse(node.textContent || "[]");
    } catch (error) {
      return [];
    }
  }

  function currentLang() {
    var value = document.documentElement.getAttribute("data-lang");
    return value === "en" ? "en" : "zh";
  }

  function syncPlaceholder(input) {
    var zh = input.getAttribute("data-placeholder-zh") || "";
    var en = input.getAttribute("data-placeholder-en") || "";
    input.setAttribute("placeholder", currentLang() === "en" ? en : zh);
  }

  // 查询里的地址形态：0x28 / 28 / 0X28 都归一成 28。
  function normalizeQuery(raw) {
    return raw.trim().toLowerCase().replace(/^0x/, "");
  }

  function entryAddresses(entry) {
    // "0x01-0x02" -> ["01", "02"]；单地址 -> ["00"]。
    var address = entry.a || "";
    return address.split("-").map(function (part) {
      return part.trim().toLowerCase().replace(/^0x/, "");
    });
  }

  function entryText(entry) {
    // 名称命中看中英两个字段：中文读者搜中文，英文读者搜英文。
    return [entry.z || "", entry.e || ""].join(" ").toLowerCase();
  }

  function matches(entry, query) {
    if (!query) {
      return false;
    }
    if (entryText(entry).indexOf(query) !== -1) {
      return true;
    }
    var addresses = entryAddresses(entry);
    for (var i = 0; i < addresses.length; i += 1) {
      if (addresses[i].indexOf(query) !== -1) {
        return true;
      }
    }
    return false;
  }

  function renderEntry(entry, lang) {
    var item = document.createElement("li");
    var link = document.createElement("a");
    link.setAttribute("href", entry.h || "#");
    var label = document.createElement("span");
    label.className = "i18n";
    label.setAttribute("data-zh", entry.z || "");
    label.setAttribute("data-en", entry.e || "");
    var zh = document.createElement("span");
    zh.className = "i18n-zh";
    zh.setAttribute("lang", "zh-CN");
    zh.textContent = entry.z || "";
    var en = document.createElement("span");
    en.className = "i18n-en";
    en.setAttribute("lang", "en");
    en.textContent = entry.e || "";
    label.appendChild(zh);
    label.appendChild(en);
    link.appendChild(label);
    var address = document.createElement("span");
    address.className = "search-address";
    address.textContent = entry.a || "";
    item.appendChild(link);
    item.appendChild(address);
    return item;
  }

  function paint(entries, query) {
    var list = resultsNode();
    var empty = emptyNode();
    if (!list || !empty) {
      return;
    }
    while (list.firstChild) {
      list.removeChild(list.firstChild);
    }
    var hits = [];
    if (query) {
      for (var i = 0; i < entries.length; i += 1) {
        if (matches(entries[i], query)) {
          hits.push(entries[i]);
        }
      }
    }
    if (query && hits.length === 0) {
      list.hidden = true;
      empty.hidden = false;
      return;
    }
    empty.hidden = true;
    if (!query) {
      list.hidden = true;
      return;
    }
    list.hidden = false;
    var lang = currentLang();
    for (var j = 0; j < hits.length; j += 1) {
      list.appendChild(renderEntry(hits[j], lang));
    }
  }

  function wire() {
    var input = box();
    if (!input) {
      return;
    }
    var entries = parseIndex(indexNode());
    syncPlaceholder(input);
    if (typeof MutationObserver === "function") {
      var observer = new MutationObserver(function () {
        syncPlaceholder(input);
      });
      observer.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["data-lang"],
      });
    }
    input.addEventListener("input", function () {
      paint(entries, normalizeQuery(input.value || ""));
    });
  }

  function boot() {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", wire);
    } else {
      wire();
    }
  }

  boot();
})();
