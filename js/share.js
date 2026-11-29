(function () {
  document.addEventListener("click", function (event) {
    var btn = event.target.closest("[data-copy-link]");
    if (!btn) return;
    var url = btn.getAttribute("data-copy-link") || window.location.href;
    var done = function () {
      var label = btn.getAttribute("data-copied-label") || "Copied";
      var prev = btn.textContent;
      btn.textContent = label;
      window.setTimeout(function () { btn.textContent = prev; }, 1600);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(done).catch(function () {
        window.prompt("Copy this link:", url);
      });
    } else {
      window.prompt("Copy this link:", url);
    }
  });
})();
