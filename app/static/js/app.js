(function () {
  "use strict";

  const FLASH_KEY = "askdocs.flash";

  function toast(message, type, timeout) {
    const root = document.getElementById("toast-root");
    if (!root || !message) return;
    const node = document.createElement("div");
    node.className = "toast " + (type || "info");
    node.textContent = message;
    root.appendChild(node);
    window.setTimeout(function () {
      node.style.transition = "opacity .2s ease, transform .2s ease";
      node.style.opacity = "0";
      node.style.transform = "translateY(6px)";
      window.setTimeout(function () { node.remove(); }, 220);
    }, timeout || 5200);
  }
  window.askdocsToast = toast;

  function flash(message, type) {
    try {
      sessionStorage.setItem(FLASH_KEY, JSON.stringify({ message: message, type: type || "ok" }));
    } catch (error) { /* storage disabled */ }
  }

  function consumeFlash() {
    try {
      const raw = sessionStorage.getItem(FLASH_KEY);
      if (!raw) return;
      sessionStorage.removeItem(FLASH_KEY);
      const data = JSON.parse(raw);
      toast(data.message, data.type || "ok", 6000);
    } catch (error) { /* ignore */ }
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      try {
        document.execCommand("copy") ? resolve() : reject(new Error("copy failed"));
      } catch (error) {
        reject(error);
      } finally {
        area.remove();
      }
    });
  }

  function valueOf(target) {
    if (!target) return "";
    if (target.tagName === "INPUT" || target.tagName === "TEXTAREA") return target.value;
    return target.textContent || "";
  }

  document.addEventListener("DOMContentLoaded", function () {
    consumeFlash();

    document.addEventListener("click", function (event) {
      const copyButton = event.target.closest("[data-copy-target]");
      if (copyButton) {
        const target = document.querySelector(copyButton.getAttribute("data-copy-target"));
        const text = valueOf(target);
        if (!text) return;
        copyText(text)
          .then(function () { toast("Copied to clipboard.", "ok", 2600); })
          .catch(function () { toast("Could not copy — select the text manually.", "error"); });
        return;
      }

      const logout = event.target.closest("#logout-link");
      if (logout) {
        event.preventDefault();
        fetch("/api/auth/logout", { method: "POST" }).finally(function () {
          window.location.href = "/login";
        });
      }
    });

    const dropzone = document.getElementById("dropzone");
    const fileInput = document.getElementById("file-input");
    if (dropzone && fileInput) {
      const trigger = document.getElementById("upload-trigger");
      if (trigger) trigger.addEventListener("click", function () { fileInput.click(); });
      dropzone.addEventListener("click", function () { fileInput.click(); });
      dropzone.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); fileInput.click(); }
      });
      ["dragenter", "dragover"].forEach(function (name) {
        dropzone.addEventListener(name, function (event) {
          event.preventDefault();
          dropzone.classList.add("is-drag");
        });
      });
      ["dragleave", "drop"].forEach(function (name) {
        dropzone.addEventListener(name, function (event) {
          event.preventDefault();
          dropzone.classList.remove("is-drag");
        });
      });
      dropzone.addEventListener("drop", function (event) {
        const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
        if (file) uploadFile(file);
      });
      fileInput.addEventListener("change", function () {
        if (fileInput.files && fileInput.files[0]) uploadFile(fileInput.files[0]);
        fileInput.value = "";
      });
    }

    function uploadFile(file) {
      const status = document.getElementById("upload-status");
      const bar = document.getElementById("upload-bar");
      const text = document.getElementById("upload-text");
      const maxMb = Number(dropzone.getAttribute("data-max-mb") || 10);

      if (!/\.pdf$/i.test(file.name) || (file.type && file.type !== "application/pdf")) {
        toast("Only PDF files are supported.", "error");
        return;
      }
      if (file.size > maxMb * 1024 * 1024) {
        toast("This PDF is larger than " + maxMb + " MB.", "error");
        return;
      }

      status.hidden = false;
      bar.style.width = "3%";
      text.textContent = "Uploading " + file.name + "…";

      const form = new FormData();
      form.append("file", file);

      const request = new XMLHttpRequest();
      request.open("POST", "/api/documents");
      request.upload.addEventListener("progress", function (event) {
        if (event.lengthComputable) {
          bar.style.width = Math.max(3, Math.round((event.loaded / event.total) * 92)) + "%";
        }
      });
      request.addEventListener("load", function () {
        let body = {};
        try { body = JSON.parse(request.responseText); } catch (error) { /* ignore */ }
        if (request.status >= 200 && request.status < 300) {
          bar.style.width = "100%";
          text.textContent = "Indexed — reloading…";
          flash('"' + file.name + '" was added to the knowledge base.', "ok");
          window.setTimeout(function () { window.location.reload(); }, 550);
        } else {
          status.hidden = true;
          toast((body.error && body.error.message) || "Upload failed.", "error", 9000);
        }
      });
      request.addEventListener("error", function () {
        status.hidden = true;
        toast("Network error while uploading. Please try again.", "error");
      });
      request.send(form);
    }

    const regenerate = document.getElementById("regenerate-btn");
    if (regenerate) {
      regenerate.addEventListener("click", function () {
        if (!window.confirm("Regenerate the assistant token? The current link and embed code stop working immediately.")) return;
        regenerate.disabled = true;
        fetch("/api/assistant/regenerate", { method: "POST" })
          .then(function (response) { return response.json().then(function (body) { return { ok: response.ok, body: body }; }); })
          .then(function (result) {
            if (!result.ok) throw new Error((result.body.error && result.body.error.message) || "Could not regenerate.");
            flash("New assistant token generated. Update your embeds.", "ok");
            window.location.reload();
          })
          .catch(function (error) {
            regenerate.disabled = false;
            toast(error.message, "error");
          });
      });
    }

    document.querySelectorAll("[data-delete]").forEach(function (button) {
      button.addEventListener("click", function () {
        const id = button.getAttribute("data-delete");
        const name = button.getAttribute("data-name") || "this document";
        if (!window.confirm("Delete " + name + "? This removes it from the knowledge base permanently.")) return;
        button.disabled = true;
        fetch("/api/documents/" + encodeURIComponent(id), { method: "DELETE" })
          .then(function (response) {
            if (!response.ok && response.status !== 204) {
              return response.json().then(function (body) {
                throw new Error((body.error && body.error.message) || "Could not delete.");
              });
            }
            flash(name + " was removed.", "ok");
            window.location.reload();
          })
          .catch(function (error) {
            button.disabled = false;
            toast(error.message, "error");
          });
      });
    });
  });
})();
