(function () {
  "use strict";

  var script = document.currentScript;
  if (!script) {
    var scripts = document.getElementsByTagName("script");
    script = scripts[scripts.length - 1];
  }
  if (!script) return;

  var token = script.getAttribute("data-token");
  if (!token) {
    console.warn("[AskDocs] missing data-token on embed.js");
    return;
  }
  if (window.__askdocsWidgetLoaded) return;
  window.__askdocsWidgetLoaded = true;

  var base = script.getAttribute("data-base");
  if (!base) {
    try { base = new URL(script.src).origin; } catch (error) { base = ""; }
  }
  base = String(base).replace(/\/$/, "");

  var style = document.createElement("style");
  style.textContent = [
    ".askdocs-launcher{position:fixed;right:22px;bottom:22px;width:58px;height:58px;border-radius:50%;border:0;cursor:pointer;z-index:2147483000;background:linear-gradient(135deg,#4f46e5,#7c3aed);color:#fff;box-shadow:0 14px 30px -8px rgba(79,70,229,.65);display:grid;place-items:center;transition:transform .15s ease,box-shadow .15s ease}",
    ".askdocs-launcher:hover{transform:translateY(-2px) scale(1.03);box-shadow:0 18px 36px -10px rgba(79,70,229,.75)}",
    ".askdocs-launcher svg{width:26px;height:26px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}",
    ".askdocs-panel{position:fixed;right:22px;bottom:92px;width:390px;height:min(640px,calc(100vh - 130px));max-width:calc(100vw - 32px);border-radius:20px;overflow:hidden;background:#fff;box-shadow:0 30px 70px -20px rgba(15,23,42,.45);z-index:2147483000;display:none;border:1px solid #e2e8f0}",
    ".askdocs-panel.is-open{display:block}",
    ".askdocs-panel iframe{width:100%;height:100%;border:0;display:block}",
    ".askdocs-close{position:absolute;top:10px;right:12px;width:28px;height:28px;border-radius:50%;border:1px solid #e2e8f0;background:#fff;color:#64748b;cursor:pointer;font-size:16px;line-height:1;z-index:2}",
    ".askdocs-close:hover{background:#f1f5f9}",
    "@media (max-width:640px){.askdocs-panel{right:8px;left:8px;bottom:86px;width:auto;height:calc(100vh - 110px)}}"
  ].join("");
  document.head.appendChild(style);

  var launcher = document.createElement("button");
  launcher.className = "askdocs-launcher";
  launcher.type = "button";
  launcher.setAttribute("aria-label", "Open assistant");
  launcher.innerHTML =
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12a8 8 0 0 1-8 8H7l-4 3v-5.5A8 8 0 0 1 11 4h2a8 8 0 0 1 8 8z"/><path d="M9 11h6M9 14.5h4"/></svg>';

  var panel = document.createElement("div");
  panel.className = "askdocs-panel";
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-label", "Assistant");

  var close = document.createElement("button");
  close.className = "askdocs-close";
  close.type = "button";
  close.setAttribute("aria-label", "Close assistant");
  close.textContent = "×";
  panel.appendChild(close);

  var frame = null;
  document.body.appendChild(launcher);
  document.body.appendChild(panel);

  function open() {
    if (!frame) {
      frame = document.createElement("iframe");
      frame.src = base + "/embed/" + encodeURIComponent(token);
      frame.title = "Assistant";
      frame.setAttribute("loading", "lazy");
      panel.appendChild(frame);
    }
    panel.classList.add("is-open");
    launcher.setAttribute("aria-expanded", "true");
    launcher.setAttribute("aria-label", "Close assistant");
  }

  function closePanel() {
    panel.classList.remove("is-open");
    launcher.setAttribute("aria-expanded", "false");
    launcher.setAttribute("aria-label", "Open assistant");
    launcher.focus();
  }

  launcher.addEventListener("click", function () {
    panel.classList.contains("is-open") ? closePanel() : open();
  });
  close.addEventListener("click", closePanel);
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && panel.classList.contains("is-open")) closePanel();
  });
})();
