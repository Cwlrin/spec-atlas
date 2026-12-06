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
  }

  if (global.document.readyState === "loading") {
    global.document.addEventListener("DOMContentLoaded", ready);
  } else {
    ready();
  }
})(typeof window !== "undefined" ? window : this);
