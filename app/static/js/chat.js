(function () {
  "use strict";

  const root = document.getElementById("chat-root");
  if (!root) return;

  const token = root.getAttribute("data-token") || "";
  const log = document.getElementById("chat-log");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  const sendButton = document.getElementById("chat-send");
  const suggestions = document.getElementById("chat-suggestions");
  let busy = false;

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function scrollToEnd() {
    log.scrollTop = log.scrollHeight;
  }

  function withLineBreaks(text) {
    const nodes = [];
    text.split("\n").forEach(function (line, index) {
      if (index > 0) nodes.push(document.createElement("br"));
      nodes.push(document.createTextNode(line));
    });
    return nodes;
  }

  function appendText(container, text) {
    String(text || "").split(/\n{2,}/).forEach(function (paragraph) {
      const p = document.createElement("p");
      p.appendChild(document.createTextNode(""));
      withLineBreaks(paragraph).forEach(function (node) { p.appendChild(node); });
      container.appendChild(p);
    });
  }

  function addMessage(role, text) {
    const wrapper = element("div", "msg msg-" + role);
    const bubble = element("div", "msg-bubble");
    appendText(bubble, text);
    wrapper.appendChild(bubble);
    log.appendChild(wrapper);
    scrollToEnd();
    return bubble;
  }

  function addTyping() {
    const wrapper = element("div", "msg msg-bot");
    wrapper.id = "chat-typing";
    const bubble = element("div", "msg-bubble");
    const dots = element("span", "typing");
    dots.appendChild(element("span"));
    dots.appendChild(element("span"));
    dots.appendChild(element("span"));
    bubble.appendChild(dots);
    wrapper.appendChild(bubble);
    log.appendChild(wrapper);
    scrollToEnd();
    return wrapper;
  }

  function sourceList(references) {
    const list = element("div", "source-list");
    references.forEach(function (reference) {
      const chip = element(
        "span",
        "source-ref",
        (reference.document || "document") + " · p." + (reference.page || "?")
      );
      if (reference.snippet) chip.title = reference.snippet;
      list.appendChild(chip);
    });
    return list;
  }

  function decisionChip(label, kind) {
    return element("span", "decision-chip " + kind, label);
  }

  function tracePanel(trace) {
    const wrapper = element("div", "trace");
    const toggle = element("button", "trace-toggle", "How this was decided ▾");
    toggle.type = "button";

    const body = element("div", "trace-body");
    body.hidden = true;

    const chips = element("div", "decision-chips");
    (trace.decisions || []).forEach(function (decision) {
      if (decision.kind === "boolean") {
        const state = decision.passed === true ? "pass" : decision.missing ? "missing" : "fail";
        const icon = decision.passed === true ? "✓ " : decision.missing ? "? " : "✕ ";
        chips.appendChild(decisionChip(icon + decision.label, state));
      } else if (decision.kind === "choice") {
        chips.appendChild(decisionChip("Category: " + (decision.value || "none"), "info"));
      } else if (decision.kind === "score") {
        const value = typeof decision.score === "number" ? Math.round(decision.score) : "?";
        chips.appendChild(decisionChip("Support " + value + "/100 · " + (decision.band || "n/a"), "score"));
      }
    });
    body.appendChild(chips);

    if (trace.combined && trace.combined.explanation) {
      body.appendChild(element("p", "trace-note", trace.combined.explanation));
    }

    if (trace.combined && trace.combined.score && typeof trace.combined.score.value === "number") {
      const meter = element("div", "score-meter");
      const bar = document.createElement("span");
      bar.style.width = Math.max(2, Math.min(100, trace.combined.score.value)) + "%";
      meter.appendChild(bar);
      body.appendChild(meter);
    }

    toggle.addEventListener("click", function () {
      body.hidden = !body.hidden;
      toggle.textContent = body.hidden ? "How this was decided ▾" : "How this was decided ▴";
    });

    wrapper.appendChild(toggle);
    wrapper.appendChild(body);
    return wrapper;
  }

  function renderAnswer(payload) {
    const bubble = element("div", "msg-bubble");
    appendText(bubble, payload.answer || "No answer was returned.");

    const references = payload.references || [];
    if (references.length) bubble.appendChild(sourceList(references));

    const trace = payload.decision_trace;
    if (trace && trace.decisions && trace.decisions.length) bubble.appendChild(tracePanel(trace));

    const meta = element("div", "meta-line");
    const parts = [];
    parts.push(references.length + (references.length === 1 ? " source" : " sources"));
    if (payload.meta && payload.meta.total_ms) parts.push(payload.meta.total_ms + " ms");
    if (payload.meta && payload.meta.degraded) parts.push("fallback mode");
    meta.textContent = parts.join(" · ");

    const wrapper = element("div", "msg msg-bot");
    wrapper.appendChild(bubble);
    if (parts.length) wrapper.appendChild(meta);
    log.appendChild(wrapper);
    scrollToEnd();
  }

  function renderError(message) {
    const wrapper = element("div", "msg msg-bot");
    const bubble = element("div", "msg-bubble msg-error", message);
    wrapper.appendChild(bubble);
    log.appendChild(wrapper);
    scrollToEnd();
  }

  async function ask(question) {
    const text = (question || "").trim();
    if (!text || busy) return;
    busy = true;
    if (sendButton) sendButton.disabled = true;
    if (suggestions) suggestions.remove();

    addMessage("user", text);
    input.value = "";
    input.style.height = "auto";
    const typing = addTyping();

    const controller = new AbortController();
    const timer = window.setTimeout(function () { controller.abort(); }, 90000);

    try {
      const response = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: token, question: text }),
        signal: controller.signal,
      });
      const body = await response.json().catch(function () { return {}; });
      typing.remove();
      if (!response.ok) {
        renderError(
          (body.error && body.error.message) ||
            "The assistant is temporarily unavailable. Please try again."
        );
        return;
      }
      renderAnswer(body);
    } catch (error) {
      typing.remove();
      renderError(
        error && error.name === "AbortError"
          ? "The assistant took too long to respond. Please try again."
          : "Network error — please check your connection and try again."
      );
    } finally {
      window.clearTimeout(timer);
      busy = false;
      if (sendButton) sendButton.disabled = false;
      input.focus();
    }
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    ask(input.value);
  });

  input.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  input.addEventListener("input", function () {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 120) + "px";
  });

  if (suggestions) {
    suggestions.addEventListener("click", function (event) {
      const button = event.target.closest(".suggestion");
      if (button) ask(button.textContent);
    });
  }

  input.focus();
})();
