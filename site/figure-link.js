(function (global) {
  "use strict";

  var FOLD_ID = "bus-map-fold";

  function openFold() {
    var fold = global.document.getElementById(FOLD_ID);
    if (!fold) { return; }
    var hash = global.location.hash;
    if (hash === "#" + FOLD_ID) {
      fold.open = true;
    }
  }

  function ready() {
    openFold();
    global.addEventListener("hashchange", openFold);
    // 从首页带锚点进入后，收起再点同一链接不会触发 hashchange。
    // 保留浏览器的原生定位；锚点不同时仍由 hashchange 展开。
    var link = global.document.querySelector('a.figure-link[href="#' + FOLD_ID + '"]');
    if (link) {
      link.addEventListener("click", function (event) {
        if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
          return;
        }
        openFold();
      });
    }
  }

  if (global.document.readyState === "loading") {
    global.document.addEventListener("DOMContentLoaded", ready);
  } else {
    ready();
  }
})(typeof window !== "undefined" ? window : this);
