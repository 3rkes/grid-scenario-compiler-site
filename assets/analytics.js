// Cookie-free, anonymous counts with GoatCounter: page views plus a few events
// (result view, package download, verify link, pilot form click). No cookies and no
// personal data, so no consent banner. Not loaded on /verify/, which must stay offline.
(function () {
  "use strict";
  var code = window.ERKGRID_GOATCOUNTER;
  if (!code || navigator.doNotTrack === "1") return;
  window.goatcounter = {no_onload: false, allow_local: false};
  var s = document.createElement("script");
  s.async = true;
  s.src = "https://gc.zgo.at/count.js";
  s.setAttribute("data-goatcounter", "https://" + code + ".goatcounter.com/count");
  document.head.appendChild(s);
  window.erkTrack = function (name) {
    if (window.goatcounter && window.goatcounter.count) window.goatcounter.count({path: "event/" + name, title: name, event: true});
  };
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a");
    if (!a) return;
    var href = a.getAttribute("href") || "";
    if (a.hasAttribute("download")) window.erkTrack("package-download");
    else if (href.indexOf("verify/") !== -1) window.erkTrack("verify-link");
    else if (href.indexOf("forms.gle") !== -1) window.erkTrack("pilot-click");
  });
  var f = document.querySelector("footer .wrap");
  if (f) f.insertAdjacentHTML("beforeend", " Visit counts are anonymous and cookie-free (GoatCounter); no personal data is collected.");
})();
