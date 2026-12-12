/* Small motion for the contractor UI. No framework. */
(function () {
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function savedTheme() {
    try {
      return localStorage.getItem("bidcheck-theme");
    } catch (error) {
      return "";
    }
  }

  var toggle = document.querySelector(".theme-toggle");
  if (toggle) {
    toggle.setAttribute("aria-pressed", document.documentElement.dataset.theme === "dark" ? "true" : "false");
    toggle.addEventListener("click", function () {
      var dark = document.documentElement.dataset.theme !== "dark";
      if (dark) document.documentElement.dataset.theme = "dark";
      else delete document.documentElement.dataset.theme;
      try {
        localStorage.setItem("bidcheck-theme", dark ? "dark" : "light");
      } catch (error) {
        /* keep the toggle working if storage is blocked */
      }
      toggle.setAttribute("aria-pressed", dark ? "true" : "false");
    });
  }
  if (!document.documentElement.dataset.theme && savedTheme() === "dark") {
    document.documentElement.dataset.theme = "dark";
    if (toggle) toggle.setAttribute("aria-pressed", "true");
  }

  function popNumbers(root) {
    if (reduce) return;
    (root || document).querySelectorAll(".pop-num").forEach(function (el) {
      if (el.dataset.popped) return;
      var text = el.textContent || "";
      if (!/\d/.test(text)) return;
      el.dataset.popped = "1";
      el.setAttribute("aria-label", text.trim());
      var index = 0;
      var fragment = document.createDocumentFragment();
      Array.from(text).forEach(function (char) {
        var span = document.createElement("span");
        span.className = "pop-d";
        span.textContent = char === " " ? "\u00a0" : char;
        if (/\d/.test(char)) {
          span.style.setProperty("--i", String(index));
          index += 1;
        } else {
          span.classList.add("pop-still");
        }
        fragment.appendChild(span);
      });
      el.textContent = "";
      el.appendChild(fragment);
    });
  }

  function armSwap(el) {
    if (!el || el.dataset.swapReady || !el.getAttribute("data-swap")) return;
    el.dataset.swapReady = "1";
    var from = document.createElement("span");
    from.className = "swap-from";
    from.textContent = (el.textContent || "").trim();
    var to = document.createElement("span");
    to.className = "swap-to";
    to.textContent = el.getAttribute("data-swap");
    el.textContent = "";
    el.classList.add("swap");
    el.appendChild(from);
    el.appendChild(to);
  }

  document.querySelectorAll("button").forEach(function (button) {
    if (button.hasAttribute("data-swap") || button.classList.contains("danger") || button.classList.contains("qa-main")) return;
    var label = (button.textContent || "").trim();
    if (/^save\b/i.test(label) || /^update\b/i.test(label) || /^confirm\b/i.test(label)) {
      button.setAttribute("data-swap", "Saved");
    } else if (/reprice|recalculate/i.test(label)) {
      button.setAttribute("data-swap", "Updated");
    } else if (/^copy\b/i.test(label)) {
      button.setAttribute("data-swap", "Copied");
    }
  });
  document.querySelectorAll("[data-swap]").forEach(armSwap);

  document.addEventListener("click", function (event) {
    var el = event.target.closest("[data-swap]");
    if (!el || el.classList.contains("is-swapped")) return;
    el.classList.add("is-swapped");
    if (el.tagName === "A") {
      event.preventDefault();
      showSuccess();
      window.setTimeout(function () {
        window.location.href = el.getAttribute("href");
      }, reduce ? 0 : 280);
    }
  });

  function showSuccess() {
    var mark = document.querySelector(".success-mark");
    if (!mark || reduce) return;
    mark.hidden = false;
    mark.classList.remove("is-on");
    void mark.offsetWidth;
    mark.classList.add("is-on");
  }

  var toast = document.querySelector(".toast");
  if (toast) {
    var note = (toast.textContent || "").trim();
    var good = /saved|updated|recorded|changed|used on this job/i.test(note) && !/could not|empty|fail|error/i.test(note);
    if (good) showSuccess();
    if (!reduce) {
      window.setTimeout(function () {
        toast.classList.add("is-leaving");
      }, 2600);
    }
  }

  function burst(anchor) {
    if (reduce || !anchor) return;
    var rect = anchor.getBoundingClientRect();
    var colors = ["#1e4d7b", "#1d6b45", "#8a5a12", "#d7c4a3", "#8eb4d8"];
    for (var i = 0; i < 22; i += 1) {
      var bit = document.createElement("i");
      var land = i < 6;
      bit.className = land ? "confetti land" : "confetti";
      bit.style.left = rect.left + rect.width / 2 + "px";
      bit.style.top = rect.top + 6 + "px";
      bit.style.background = colors[i % colors.length];
      bit.style.setProperty("--dx", (land ? Math.random() * 28 - 14 : Math.random() * 160 - 80) + "px");
      bit.style.setProperty("--dy", (land ? 10 + Math.random() * 16 : -(30 + Math.random() * 80)) + "px");
      bit.style.setProperty("--rot", Math.round(Math.random() * 240 - 120) + "deg");
      document.body.appendChild(bit);
      window.setTimeout(function (node) {
        node.remove();
      }, 1400, bit);
    }
  }

  document.querySelectorAll("form").forEach(function (form) {
    var status = form.querySelector("select[name=status]");
    form.addEventListener("submit", function (event) {
      if (status && !form.dataset.celebrated) {
        var next = status.value;
        var previous = status.getAttribute("data-initial") || "";
        if ((next === "sent" || next === "won") && next !== previous) {
          event.preventDefault();
          form.dataset.celebrated = "1";
          burst(form.querySelector("button[type=submit]") || status);
          window.setTimeout(function () {
            form.submit();
          }, reduce ? 0 : 700);
          return;
        }
      }
      if (form.hasAttribute("data-shimmer")) {
        form.classList.add("is-busy");
        var host = form.closest(".card, section");
        if (host) host.classList.add("is-working");
        var label = document.getElementById("sk-label");
        if (label) label.textContent = form.getAttribute("data-shimmer");
        if (!reduce) document.body.classList.add("is-loading");
      }
      syncProposal(form);
    });
  });

  function syncProposal(form) {
    var exclusions = form.querySelectorAll("[data-sync=exclusion]");
    var exclusionBox = form.querySelector("textarea[name=exclusions]");
    if (exclusions.length && exclusionBox) {
      var lines = [];
      exclusions.forEach(function (input) {
        if (input.checked) lines.push(input.getAttribute("data-line") || "");
      });
      exclusionBox.value = lines.join("\n");
    }
    var allowances = form.querySelectorAll("[data-sync=allowance]");
    var allowanceBox = form.querySelector("textarea[name=allowances]");
    if (allowances.length && allowanceBox) {
      var rows = [];
      allowances.forEach(function (input) {
        var amount = "";
        var field = input.parentElement.querySelector(".allow-amt");
        if (input.checked && field) amount = field.value.trim();
        rows.push((input.getAttribute("data-name") || "") + " | " + amount);
      });
      allowanceBox.value = rows.join("\n");
    }
  }

  document.querySelectorAll("[data-sync]").forEach(function (input) {
    input.addEventListener("change", function () {
      var form = input.closest("form");
      if (form) syncProposal(form);
    });
  });

  function shake(node) {
    if (!node) return;
    node.classList.remove("shake");
    void node.offsetWidth;
    node.classList.add("shake");
  }

  document.addEventListener("invalid", function (event) {
    var field = event.target;
    if (!field || !field.classList) return;
    field.classList.add("is-invalid");
    field.setAttribute("aria-invalid", "true");
    shake(field.closest("form") || field);
  }, true);

  var authError = document.querySelector(".auth .error");
  if (authError) {
    var authForm = document.querySelector(".auth form");
    if (authForm) {
      shake(authForm);
      authForm.querySelectorAll("input").forEach(function (input) {
        input.classList.add("is-invalid");
        input.setAttribute("aria-invalid", "true");
      });
    }
  }

  var downWarning = document.getElementById("down-warning");
  var downInput = document.getElementById("down-payment");
  function markDown() {
    if (!downWarning || !downInput) return;
    var over = !downWarning.hidden;
    downInput.classList.toggle("is-invalid", over);
    downInput.setAttribute("aria-invalid", over ? "true" : "false");
    if (over) shake(downInput.closest("form"));
  }
  if (downWarning) {
    new MutationObserver(markDown).observe(downWarning, { attributes: true, attributeFilter: ["hidden"] });
    markDown();
  }

  document.querySelectorAll("input.clearable").forEach(function (input) {
    var wrap = document.createElement("span");
    wrap.className = "clear-wrap";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    var button = document.createElement("button");
    button.type = "button";
    button.className = "clear-input";
    button.textContent = "Clear";
    button.addEventListener("click", function () {
      var value = input.value;
      if (!value) return;
      if (!reduce) {
        var ghost = document.createElement("span");
        ghost.className = "dissolve";
        ghost.textContent = value;
        wrap.appendChild(ghost);
        window.setTimeout(function () {
          ghost.remove();
        }, 360);
      }
      input.value = "";
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus();
    });
    wrap.appendChild(button);
  });

  var priceSearch = document.getElementById("price-search");
  var priceTable = document.getElementById("price-records");
  if (priceSearch && priceTable) {
    priceSearch.addEventListener("input", function () {
      var query = priceSearch.value.trim().toLowerCase();
      priceTable.querySelectorAll("tbody tr, tr").forEach(function (row) {
        if (row.querySelector("th")) return;
        row.hidden = query !== "" && row.textContent.toLowerCase().indexOf(query) === -1;
      });
    });
  }

  document.querySelectorAll("label.draw-check input[type=checkbox]").forEach(function (input) {
    if (input.nextElementSibling && input.nextElementSibling.classList.contains("check-svg")) return;
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "check-svg");
    svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("aria-hidden", "true");
    var path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", "M3.2 8.2 L6.4 11.4 L12.8 4.4");
    svg.appendChild(path);
    input.insertAdjacentElement("afterend", svg);
  });

  var actions = document.getElementById("quick-actions");
  if (actions) {
    var opener = actions.querySelector(".qa-main");
    var menu = actions.querySelector(".qa-menu");
    var quote = actions.querySelector(".qa-quote");
    var match = window.location.pathname.match(/^\/jobs\/(?!new$)([^/]+)$/);
    if (quote && match) quote.setAttribute("href", "/jobs/" + match[1] + "#quotes");
    function setOpen(open) {
      actions.classList.toggle("is-open", open);
      opener.setAttribute("aria-expanded", open ? "true" : "false");
      menu.querySelectorAll("a").forEach(function (link) {
        if (open) link.removeAttribute("tabindex");
        else link.setAttribute("tabindex", "-1");
      });
    }
    setOpen(false);
    opener.addEventListener("click", function () {
      setOpen(!actions.classList.contains("is-open"));
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") setOpen(false);
    });
    document.addEventListener("click", function (event) {
      if (!actions.contains(event.target)) setOpen(false);
    });
  }

  if (!reduce && window.matchMedia("(hover: hover) and (pointer: fine) and (min-width: 900px)").matches) {
    document.querySelectorAll(".tilt-cards .stat").forEach(function (card) {
      var glare = document.createElement("span");
      glare.className = "glare";
      glare.setAttribute("aria-hidden", "true");
      card.appendChild(glare);
      card.addEventListener("pointermove", function (event) {
        var rect = card.getBoundingClientRect();
        var x = (event.clientX - rect.left) / rect.width;
        var y = (event.clientY - rect.top) / rect.height;
        card.style.transform = "rotateX(" + ((0.5 - y) * 6).toFixed(2) + "deg) rotateY(" + ((x - 0.5) * 6).toFixed(2) + "deg)";
        glare.style.background = "radial-gradient(circle at " + (x * 100).toFixed(1) + "% " + (y * 100).toFixed(1) + "%, rgba(255,255,255,.5), transparent 58%)";
      });
      card.addEventListener("pointerleave", function () {
        card.style.transform = "";
        glare.style.background = "transparent";
      });
    });
  }

  var estimate = document.querySelector("[data-estimate]");
  if (estimate && !reduce && !document.body.classList.contains("is-loading")) {
    var sk = document.getElementById("sk-label");
    if (sk) {
      if (window.location.hash === "#contract") sk.textContent = "Checking contract rules...";
      else sk.textContent = "Reading plans...";
    }
    document.body.classList.add("is-loading");
    window.setTimeout(function () {
      document.body.classList.remove("is-loading");
      document.body.classList.add("is-done");
    }, 420);
  }

  popNumbers(document);
})();
