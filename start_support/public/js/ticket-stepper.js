/* Start Support: ticket progress stepper and "Pending Customer" list label
   (Spec 1.5 §5 and §6, decision U4, approved 2026-12-08).

   Loaded only by our /helpdesk page override (start_support/www/helpdesk/index.py).
   No Helpdesk code is changed and no Vue internals are used: this reads the page
   address and two stable elements, and draws plain DOM.

   Safety rules (U4):
   - If the anchor (#app-header) is not found, nothing is drawn; the sidebar "Stage"
     field stays the fallback.
   - Every step is wrapped: an error here never breaks the page.
   - The stepper is read-only, fed by start_support.api.ticket_progress (Ticket Events).
*/
(function () {
  "use strict";

  var API = "/api/method/start_support.api.ticket_progress";
  var TICKET_PATH = /^\/helpdesk\/tickets\/([^/?#]+)\/?$/;
  var STEPPER_ID = "ss-ticket-stepper";
  var REFRESH_MS = 60000;
  // Ticket list status cell: Helpdesk renders the raw label_agent there, which the
  // English Translation does not reach (Spec 1.5 §5).
  var STATUS_CELL = "div.flex.items-center.justify-start.w-full > svg + span.truncate.flex-1.text-base";
  var RELABEL = ["Replied"];

  var state = { ticket: null, inflight: null, lastKey: "", timer: null, headerText: "" };

  function safe(fn) {
    return function () {
      try {
        return fn.apply(this, arguments);
      } catch (e) {
        if (window.console) console.warn("[start_support] stepper skipped:", e);
      }
    };
  }

  function translate(text) {
    var t = typeof window.__ === "function" ? window.__(text) : text;
    return t || text;
  }

  function currentTicket() {
    var m = window.location.pathname.match(TICKET_PATH);
    if (!m || m[1] === "new") return null;
    return decodeURIComponent(m[1]);
  }

  function anchor() {
    var header = document.getElementById("app-header");
    return header && header.parentElement && header.parentElement.parentElement ? header.parentElement : null;
  }

  function removeStepper() {
    var el = document.getElementById(STEPPER_ID);
    if (el) el.remove();
  }

  function ensureContainer() {
    var bar = anchor();
    if (!bar) return null;
    var el = document.getElementById(STEPPER_ID);
    if (el && el.previousElementSibling === bar) return el;
    if (el) el.remove();
    el = document.createElement("div");
    el.id = STEPPER_ID;
    el.className = "ss-stepper";
    el.setAttribute("data-start-support", "stepper");
    el.hidden = true;
    bar.parentElement.insertBefore(el, bar.nextSibling);
    return el;
  }

  function formatTime(value) {
    if (!value) return "";
    var d = new Date(String(value).replace(" ", "T"));
    return isNaN(d.getTime()) ? String(value) : d.toLocaleString();
  }

  function render(el, data) {
    var list = document.createElement("ol");
    list.className = "ss-steps";
    list.setAttribute("aria-label", translate("Ticket progress"));
    (data.stages || []).forEach(function (s, i) {
      if (i > 0) {
        var barEl = document.createElement("li");
        barEl.className = "ss-step__bar" + (s.state === "done" || s.state === "current" ? " is-done" : "");
        barEl.setAttribute("aria-hidden", "true");
        list.appendChild(barEl);
      }
      var li = document.createElement("li");
      li.className = "ss-step" + (s.state === "done" ? " is-done" : s.state === "current" ? " is-current" : "");
      li.setAttribute("data-stage", s.stage);
      if (s.state === "current") li.setAttribute("aria-current", "step");
      if (s.reached_at) li.title = translate("Reached") + ": " + formatTime(s.reached_at);
      var dot = document.createElement("span");
      dot.className = "ss-step__dot";
      dot.setAttribute("aria-hidden", "true");
      var label = document.createElement("span");
      label.textContent = s.label;
      li.appendChild(dot);
      li.appendChild(label);
      list.appendChild(li);
    });
    el.replaceChildren(list);
    if (data.reopened_count) {
      var meta = document.createElement("span");
      meta.className = "ss-stepper__meta";
      meta.textContent = translate("Reopened") + " ×" + data.reopened_count;
      el.appendChild(meta);
    }
    el.hidden = !(data.stages && data.stages.length && data.current);
  }

  function load(ticket) {
    var el = ensureContainer();
    if (!el) return;
    var url = API + "?ticket=" + encodeURIComponent(ticket);
    var req = fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) {
        return r.ok ? r.json() : null;
      })
      .then(
        safe(function (body) {
          if (state.inflight !== req) return;
          state.inflight = null;
          if (state.ticket !== ticket) {
            schedule();
            return;
          }
          var data = body && body.message;
          var target = ensureContainer();
          if (!target) return;
          if (!data || data.ticket !== ticket) {
            target.hidden = true;
            return;
          }
          var key = JSON.stringify(data);
          if (key === state.lastKey && target.firstChild) {
            target.hidden = false;
            return;
          }
          state.lastKey = key;
          render(target, data);
        }),
        function () {
          if (state.inflight === req) state.inflight = null;
        }
      );
    state.inflight = req;
  }

  function headerText() {
    var h = document.getElementById("app-header");
    return h ? h.innerText : "";
  }

  var sync = safe(function () {
    relabelList();
    var ticket = currentTicket();
    if (!ticket) {
      state.ticket = null;
      state.lastKey = "";
      removeStepper();
      return;
    }
    if (!anchor()) return; // graceful: nothing drawn, the sidebar Stage stays
    var text = headerText();
    var changed = ticket !== state.ticket || text !== state.headerText;
    var missing = !document.getElementById(STEPPER_ID) || !ensureContainer().firstChild;
    if (ticket !== state.ticket) {
      state.lastKey = "";
      var old = document.getElementById(STEPPER_ID);
      if (old) old.hidden = true;
    }
    state.ticket = ticket;
    state.headerText = text;
    if ((changed || missing) && !state.inflight) load(ticket);
  });

  var relabelList = safe(function () {
    var cells = document.querySelectorAll(STATUS_CELL);
    for (var i = 0; i < cells.length; i++) {
      var span = cells[i];
      var text = span.textContent.trim();
      if (RELABEL.indexOf(text) === -1) continue;
      var label = translate(text);
      if (label && label !== text) {
        span.textContent = label;
        span.setAttribute("data-ss-status", text);
      }
    }
  });

  var scheduled = false;
  function schedule() {
    if (scheduled) return;
    scheduled = true;
    setTimeout(function () {
      scheduled = false;
      sync();
    }, 250);
  }

  safe(function start() {
    if (!window.MutationObserver || !window.fetch) return;
    new MutationObserver(schedule).observe(document.documentElement, {
      childList: true,
      subtree: true,
      characterData: true,
    });
    window.addEventListener("popstate", schedule);
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) {
        state.headerText = "";
        schedule();
      }
    });
    state.timer = setInterval(function () {
      if (!document.hidden && state.ticket) {
        state.headerText = "";
        schedule();
      }
    }, REFRESH_MS);
    schedule();
  })();
})();
