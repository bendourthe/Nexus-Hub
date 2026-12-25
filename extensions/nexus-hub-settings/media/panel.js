// The webview draws trusted engine data as text and sends only allowlisted control values.
(function (root, factory) {
  "use strict";
  var api = factory();
  if (typeof module === "object" && module.exports) { module.exports = api; }
  else { api.boot(root); }
})(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";
  var GUARDS = [
    ["git_safety", "Git safety", "Block dangerous Git commands."],
    ["secret_scan", "Secret scanning", "Check writes for exposed credentials."],
    ["edit_preservation", "Protect my edits", "Check before overwriting changes."],
    ["large_file_warning", "Large-file warnings", "Warn before unusually large writes."],
    ["git_guardrails", "Block Git bypass flags", "Prevent skipping hooks or commit signing."],
  ];
  var ENGINE_UPDATE = "Update the Nexus-Hub settings engine to use all guardrail switches.";
  function createPanel(doc, post) {
    var app = doc.getElementById("app");
    var model = null;
    var pending = false;
    // A choice made while the panel is busy is kept (latest per control) and sent when the current request ends.
    var queue = {};
    var queuedAt = {};
    var drafts = {};
    var draftMeta = {};
    var lastKey = "";
    var parked = null;
    var pointerDown = 0;
    var deferred = null;
    var announced = "";
    var detailsOpen = false;
    var effortDetailsOpen = false;
    var shownConfirm = "";
    var shownOrigin = "";
    var answeredConfirm = "";
    // "Applying" is drawn only after the person approved the card, never while it is still being asked.
    var approvedChoice = false;
    // One control at a time shows a spinner from the click until its request ends. The spinner is put on the control at the
    // click itself, so nothing waits for the engine: it is the first thing the person sees.
    var loading = { key: "", at: 0, seenBusy: false };
    function el(tag, attrs, children) {
      var node = doc.createElement(tag);
      Object.keys(attrs || {}).forEach(function (key) {
        var value = attrs[key];
        if (value === undefined || value === null || value === false) { return; }
        if (key === "text") { node.textContent = value; }
        else { node.setAttribute(key, value === true ? "" : String(value)); }
      });
      (children || []).forEach(function (child) { if (child) { node.appendChild(child); } });
      return node;
    }
    function text(tag, value, cls) { return el(tag, { text: value, class: cls }); }
    function blocked() { return !model || model.readOnly; }
    function busyNow() { return !!(model && model.busy) || pending; }
    function dispatch(message) { pending = true; post(message); }
    function startLoading(key, node) { loading = { key: key, at: Date.now(), seenBusy: false }; if (node) { showSpinner(node); } }
    function stopLoading() {
      loading = { key: "", at: 0, seenBusy: false };
      Array.prototype.forEach.call(app.querySelectorAll("[data-loading]"), function (node) {
        node.removeAttribute("data-loading");
        Array.prototype.forEach.call(node.querySelectorAll(".spinner"), function (spin) { spin.remove(); });
      });
    }
    // The spinner shows only while no card asks a question and the request has not ended.
    function loadingNow(key) { return loading.key === key && !(model && model.confirm); }
    function settleLoading() {
      if (!loading.key) { return; }
      if (model.busy) { loading.seenBusy = true; }
      else if (loading.seenBusy || Date.now() - loading.at > 15000) { loading = { key: "", at: 0, seenBusy: false }; }
    }
    function spinner() { return el("span", { class: "spinner", "aria-hidden": "true" }); }
    function showSpinner(node) {
      node.setAttribute("data-loading", "true");
      if (!node.querySelector(".spinner")) { node.appendChild(spinner()); }
    }
    // Never drop a choice: while a request runs, keep the latest one per control and send it when the request ends.
    function send(message, key) {
      if (blocked()) { return; }
      if (busyNow()) { queue[key || [message.type, message.control, message.provider, message.tool].filter(Boolean).join(":")] = message; return; }
      dispatch(message);
    }
    function flush() {
      if (!model || model.readOnly || busyNow()) { return; }
      var keys = Object.keys(queue);
      while (keys.length) {
        var key = keys.shift();
        var message = queue[key];
        delete queue[key];
        // A choice that equals what the engine already holds needs no request.
        if (key === "effort" && message.value === preferences().effort) { delete drafts.effort; continue; }
        if (message.type === "setFastMode" && model.sessionDefaults && model.sessionDefaults.fastMode === message.value) { continue; }
        var own = key === "approvals" && model.approvals && model.approvals.own;
        // Where the editor's own file says otherwise, the same value is still worth sending.
        if (key === "approvals" && model.approvals && message.value === model.approvals.value && model.approvals.hostToolsMatch !== false && !(own && own.selected !== undefined && own.selected !== message.value)) { delete drafts.approvals; continue; }
        dispatch(message);
        // The draft now waits for this request's own busy cycle, not one of the request before it.
        if (draftMeta[key]) { draftMeta[key].seenBusy = false; draftMeta[key].at = Date.now(); }
        return;
      }
    }
    function setDraft(key, value) { drafts[key] = value; draftMeta[key] = { at: Date.now(), seenBusy: false }; if (key === "approvals") { approvedChoice = false; } }
    function settleDrafts() {
      Object.keys(drafts).forEach(function (key) {
        var meta = draftMeta[key] || { at: 0, seenBusy: true };
        if (model.busy) { meta.seenBusy = true; return; }
        if (queue[key]) { return; }
        var held = key === "effort" ? preferences().effort : model.approvals && model.approvals.value;
        if (held === drafts[key] || meta.seenBusy || Date.now() - meta.at > 20000) { delete drafts[key]; delete draftMeta[key]; }
      });
    }
    function control(id) { return (model.controls || []).find(function (item) { return item.id === id; }); }
    function effective(row) { return row.state === "overridden-by" ? row.layerValue : row.value; }
    function preferences() {
      if (model.preferences) { return model.preferences; }
      var effort = control("effort");
      var shared = effort && effort.rows.find(function (row) { return row.tool === "internal"; });
      var native = effort ? effort.rows.filter(function (row) { return row.tool !== "internal" && row.installed !== false && row.state !== "tool-not-installed"; }) : [];
      var values = Array.from(new Set(native.filter(function (row) { return row.canSet; }).map(effective).filter(Boolean)));
      var chosen = shared && shared.value || (values.length === 1 ? values[0] : "");
      if (!effort || effort.choices.indexOf(chosen) < 0) { chosen = ""; }
      var conflict = !!(shared && ["cannot-detect", "unverified-for-version", "not-covered"].indexOf(shared.state) >= 0) || native.some(function (row) { return row.canSet && (["cannot-detect", "unverified-for-version", "not-covered"].indexOf(row.state) >= 0 || chosen && (row.matchesDefault === false || row.matchesDefault === undefined && effective(row) !== chosen)); });
      return { effort: chosen, needsAttention: !!conflict, effortStatus: conflict ? "Some defaults need synchronization. Choose an effort level to apply it again." : chosen ? "Mapped to native defaults for new sessions." : "Choose the default for new sessions." };
    }
    function button(label, key, action, attrs) {
      var node = el("button", Object.assign({ type: "button", text: label, "data-focus": key }, attrs || {}));
      node.addEventListener("click", action);
      return node;
    }
    function refreshButton() {
      return button("Refresh", "refresh", function () { if (!busyNow()) { post({ type: "refresh" }); } }, { class: "refresh", "aria-disabled": busyNow() ? "true" : null });
    }
    function header() {
      return el("header", {}, [el("div", { class: "brand" }, [el("img", { src: app.getAttribute("data-logo"), alt: "", width: "32", height: "32" }), text("h1", "Nexus Hub")])]);
    }
    // Only what an agent in this editor takes is drawn; a model without the list draws everything.
    function takes(name) { return !model.agentOptions || !!model.agentOptions[name]; }
    function noAgent() {
      var o = model.agentOptions;
      return o && !o.effort && !o.fast && !o.approvals.length ? text("p", "No agent here can be controlled.", "notice no-agent") : null;
    }
    function effortSection(summary) {
      var c = control("effort");
      if (!c || !takes("effort")) { return null; }
      var current = drafts.effort !== undefined ? drafts.effort : summary.effort;
      var labels = { low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max", ultra: "Ultra" };
      var choices = c.choices.filter(function (value) { return Object.prototype.hasOwnProperty.call(labels, value); });
      var selected = choices.indexOf(current);
      var group = el("div", { id: "effort", role: "radiogroup", class: "effort-choices", "aria-labelledby": "effort-title" });
      group.style.setProperty("--effort-fill", selected < 0 ? "0%" : selected / Math.max(1, choices.length - 1) * 100 + "%");
      choices.forEach(function (value, index) {
        var radio = button("", "effort:" + value, function () {
          if (blocked() || !c.canApply || value === current) { return; }
          setDraft("effort", value);
          paintChoice(group, "effort", value);
          current = value;
          startLoading("effort", group.querySelector("button[data-value='" + value + "']"));
          send({ type: "set", control: "effort", value: value, tool: null }, "effort");
        }, { role: "radio", class: "effort-choice", "data-setting": "effort", "data-value": value, "aria-label": labels[value], "aria-checked": value === current ? "true" : "false", tabindex: index === (selected < 0 ? 0 : selected) ? "0" : "-1", disabled: model.readOnly || !c.canApply });
        radio.appendChild(el("span", { class: "effort-dot", "aria-hidden": "true" }));
        radio.appendChild(text("span", labels[value], "effort-label"));
        if (loadingNow("effort") && drafts.effort === value) { showSpinner(radio); }
        radio.addEventListener("keydown", function (event) {
          if (blocked() || !c.canApply) { return; }
          var next = event.key === "ArrowRight" || event.key === "ArrowDown" ? (index + 1) % choices.length : event.key === "ArrowLeft" || event.key === "ArrowUp" ? (index + choices.length - 1) % choices.length : event.key === "Home" ? 0 : event.key === "End" ? choices.length - 1 : -1;
          if (next < 0) { return; }
          event.preventDefault();
          var target = group.querySelectorAll("button")[next];
          target.focus();
          target.click();
        });
        group.appendChild(radio);
      });
      return el("section", { class: "settings-section effort-section", "aria-labelledby": "effort-title" }, [
        el("div", { class: "section-heading" }, [el("h2", { id: "effort-title", text: "Global effort level" }), button("Apply to all", "applyAll", function () { send({ type: "applyAll" }); }, { class: "action-button", "data-setting": "applyAll", "aria-disabled": blocked() || !current ? "true" : null })]),
        group,
      ].concat(takes("fast") ? [sessionToggle("fast", "Fast mode", model.sessionDefaults && model.sessionDefaults.fastMode, "setFastMode", "May increase usage or cost.", !model.editorCapabilities || model.editorCapabilities.fastMode)].concat(fastExtras()) : []));
    }
    // The Fast card (when Fast asked), or one line when an open chat does not follow, sits right under the Fast switch.
    function fastExtras() {
      var extras = [];
      var card = model.confirm && model.confirm.origin === "fast" ? confirmDialog() : null;
      if (card) { extras.push(card); }
      if (model.fastPending && !card) { extras.push(text("p", "Some open chats keep their current speed.", "hint follow-line")); }
      return extras;
    }
    // Shows a chosen radio at once, in place, so the control under the pointer is never replaced.
    function paintChoice(group, kind, value) {
      var buttons = Array.from(group.querySelectorAll("button[data-value]"));
      var at = -1;
      buttons.forEach(function (node, index) {
        var on = node.getAttribute("data-value") === value;
        if (on) { at = index; }
        node.setAttribute("aria-checked", on ? "true" : "false");
        node.setAttribute("tabindex", on ? "0" : "-1");
      });
      if (kind === "effort" && at >= 0) { group.style.setProperty("--effort-fill", at / Math.max(1, buttons.length - 1) * 100 + "%"); }
    }
    function approvalsSection() {
      var a = model.approvals;
      if (!a) { return null; }
      var offered = a.options.filter(function (option) { return !model.agentOptions || model.agentOptions.approvals.indexOf(option.value) >= 0; });
      if (!offered.length) { return null; }
      var selected = a.fallback ? "" : a.guardMissing ? a.requested : a.value;
      var own = a.own, ownOnly = !!(own && own.only);
      if (own && own.selected !== undefined) { selected = own.selected; }
      if (drafts.approvals !== undefined) { selected = drafts.approvals; }
      // While an approvals card is open, the card itself says which option it is about; local click memory may be gone by then.
      if (model.confirm && model.confirm.origin !== "fast" && model.confirm.value) { selected = model.confirm.value; }
      var busy = busyNow(), applying = busy && approvedChoice && !model.confirm;
      var group = el("div", { id: "approvals", role: "radiogroup", class: "approvals-choices", "aria-labelledby": "approvals-title" });
      var dialog = model.confirm && model.confirm.origin !== "fast" ? confirmDialog() : null;
      offered.forEach(function (option, index) {
        var checked = option.value === selected;
        // The guard fallback is Claude Code's and Codex's. Beside an editor's own agent, which has none, it moves off the
        // button (shared with that agent) to the line that describes their runs.
        var fallback = option.value === "full-auto" && a.guardMissing && !ownOnly ? " (runs as Auto here: no guard)" : "";
        var label = own ? option.label : option.label + fallback;
        var choice = button("", "approval:" + option.value, function () {
          if (blocked()) { return; }
          setDraft("approvals", option.value);
          paintChoice(group, "approvals", option.value);
          startLoading("approvals", group.querySelector("button[data-value='" + option.value + "']"));
          send({ type: "set", control: "approvals", value: option.value, tool: null }, "approvals");
        }, { role: "radio", class: "approval-choice", "data-setting": "approvals", "data-value": option.value, "aria-checked": checked ? "true" : "false", tabindex: checked || (index === 0 && !offered.some(function (item) { return item.value === selected; })) ? "0" : "-1", "aria-describedby": ownOnly ? null : "approval-outcome-" + option.value });
        var applyingThis = applying && drafts.approvals === option.value;
        choice.appendChild(text("span", applyingThis ? label + " - Applying..." : label, "approval-label"));
        if (applyingThis) { choice.setAttribute("data-applying", "true"); }
        if (loadingNow("approvals") && drafts.approvals === option.value) { showSpinner(choice); }
        // The outcome texts describe Claude Code and Codex runs, which an editor's own agent does not have.
        if (!ownOnly) {
          choice.appendChild(text("span", own ? option.outcome + fallback : option.outcome, "hint approval-outcome"));
          choice.lastChild.setAttribute("id", "approval-outcome-" + option.value);
        }
        choice.addEventListener("keydown", function (event) {
          if (blocked()) { return; }
          var count = offered.length;
          var next = event.key === "ArrowRight" || event.key === "ArrowDown" ? (index + 1) % count : event.key === "ArrowLeft" || event.key === "ArrowUp" ? (index + count - 1) % count : -1;
          if (next < 0) { return; }
          event.preventDefault();
          var target = group.querySelectorAll("button")[next];
          target.focus();
          target.click();
        });
        group.appendChild(choice);
        // The card opens directly under the option that was clicked.
        if (dialog && option.value === selected) { group.appendChild(dialog); }
      });
      var tools = (offered.find(function (option) { return option.value === (selected || a.value); }) || offered[0]).toolLines || [];
      var children = [el("h2", { id: "approvals-title", text: "Approval mode" })];
      if (dialog && !group.contains(dialog)) { group.appendChild(dialog); }
      if (dialog) { Array.from(group.querySelectorAll("button.approval-choice")).forEach(function (node) { node.setAttribute("inert", ""); }); }
      children.push(group);
      if (own && own.line) { children.push(text("p", own.line, "hint follow-line own-line")); }
      if (!busy && a.pending) {
        children.push(text("p", "Some open chats keep their current mode.", "hint follow-line"));
      }
      if (!busy && !a.fallback && !a.hostToolsMatch) {
        children.push(button("Apply to host tools", "approvals-apply", function () { send({ type: "set", control: "approvals", value: a.value, tool: null }, "approvals"); }, { class: "action-button" }));
      }
      if (tools.length && !ownOnly) {
        children.push(el("details", { class: "settings-details" }, [text("summary", "What this changes per tool"), el("ul", {}, tools.map(function (line) { return text("li", line); }))]));
      }
      if (dialog) { children.forEach(function (node) { if (node !== group && node.setAttribute) { node.setAttribute("inert", ""); } }); }
      return el("section", { class: "settings-section approvals-section", "aria-labelledby": "approvals-title", "aria-busy": busyNow() ? "true" : "false" }, children);
    }
    // The card body is this one small component: the one-line summary and the rated rows. Everything else lives elsewhere.
    function ratingGoodness(rating) { return rating.better === "low" ? 6 - rating.level : rating.level; }
    function ratingTone(rating) { var good = ratingGoodness(rating); return good >= 4 ? "good" : good <= 2 ? "bad" : "mid"; }
    function ratingRow(rating) {
      var dots = [];
      for (var i = 1; i <= 5; i++) { dots.push(el("span", { class: "rating-dot" + (i <= rating.level ? " filled" : ""), "aria-hidden": "true" })); }
      var meter = el("span", { class: "rating-dots", role: "img", "aria-label": rating.label + " " + rating.level + " of 5" }, dots);
      return el("li", { class: "confirm-rating", "data-tone": ratingTone(rating) }, [text("span", rating.label, "rating-label"), meter, text("span", rating.note, "rating-note")]);
    }
    function confirmBody(c) {
      return [text("p", c.summary, "confirm-summary"), el("ul", { class: "confirm-ratings", "aria-label": "Ratings" }, (c.ratings || []).map(ratingRow))];
    }
    function confirmDialog() {
      var c = model.confirm;
      if (!c) { return null; }
      function answer(accepted) {
        if (answeredConfirm === c.id) { return; }
        answeredConfirm = c.id;
        if (c.origin !== "fast") {
          if (accepted) {
            // The card knows the option; the draft and the spinner may have been cleared by another job's end. setDraft resets approvedChoice, so it comes first.
            if (c.value) { setDraft("approvals", c.value); startLoading("approvals"); }
            approvedChoice = true;
          }
          // Cancel: the choice goes back to the mode in force at once, before the engine answers.
          else { delete drafts.approvals; delete draftMeta.approvals; approvedChoice = false; stopLoading(); }
        }
        post({ type: "confirm", id: c.id, accepted: accepted });
        // The card closes at once; what follows is drawn from the same model without it, so Apply shows its spinner and Cancel shows the old choice.
        var rest = Object.assign({}, model);
        delete rest.confirm;
        render(rest);
      }
      var cancel = button("Cancel", "confirm:cancel", function () { answer(false); }, { class: "confirm-button" });
      var apply = button(c.confirmLabel || "Apply", "confirm:apply", function () { answer(true); }, { class: "confirm-button confirm-primary" });
      var dialog = el("div", { class: "confirm-dialog", role: "dialog", "aria-modal": "true", "aria-labelledby": "confirm-title", "aria-describedby": "confirm-summary", tabindex: "-1", "data-confirm": c.id }, [
        text("h2", c.title, "confirm-title"),
      ].concat(confirmBody(c), [el("div", { class: "confirm-actions" }, [cancel, apply])]));
      dialog.querySelector(".confirm-title").setAttribute("id", "confirm-title");
      dialog.querySelector(".confirm-summary").setAttribute("id", "confirm-summary");
      dialog.addEventListener("keydown", function (event) {
        if (event.key === "Escape") { event.preventDefault(); answer(false); return; }
        if (event.key !== "Tab") { return; }
        var stops = Array.from(dialog.querySelectorAll("button"));
        if (!stops.length) { return; }
        var at = stops.indexOf(doc.activeElement);
        var next = event.shiftKey ? (at <= 0 ? stops.length - 1 : at - 1) : (at < 0 || at === stops.length - 1 ? 0 : at + 1);
        event.preventDefault();
        stops[next].focus();
      });
      return dialog;
    }
    function guardState(c) {
      var row = c.rows.find(function (item) { return item.tool === "internal"; }) || c.rows[0];
      if (!row || !c.canApply || ["cannot-detect", "unverified-for-version", "not-covered"].indexOf(row.state) >= 0) { return { known: false, on: false }; }
      var value = effective(row);
      return { known: true, on: value === "on" || value === "true" || (row.state === "tool-default" && c.id !== "git_guardrails") };
    }
    function sessionToggle(id, label, value, type, hint, available) {
      available = available !== false;
      if (!available) { value = false; hint = id === "fast" && model.fastModeReason ? model.fastModeReason : "Not available in this editor."; }
      var toggle = button("", "session:" + id, function () {
        if (!available || blocked()) { return; }
        // A second press while the first is still running is the same wish: it is not queued, so it cannot ask again.
        if (id === "fast" && loading.key === "fast") { return; }
        if (id === "fast") { startLoading("fast", toggle); }
        send({ type: type, value: value !== true });
      }, {role: "switch", class: "switch", "data-setting": id, "aria-checked": value === true ? "true" : "false", "aria-labelledby": "label-" + id, "aria-describedby": "description-" + id, disabled: model.readOnly || !available, "aria-disabled": blocked() || !available ? "true" : null});
      toggle.appendChild(el("span", {class: "switch-track", "aria-hidden": "true"}, [el("span", {class: "switch-thumb"})]));
      if (id === "fast" && loadingNow("fast")) { showSpinner(toggle); }
      return el("div", {class: "setting-row session-row", title: value == null ? "No shared speed is set. Existing session speeds stay unchanged until chosen. Fast mode may increase usage or cost." : hint}, [el("div", {class: "setting-copy"}, [el("span", {id: "label-" + id, text: label, class: "setting-label"}), el("p", {id: "description-" + id, text: value == null ? "Not set; may cost more." : hint, class: "hint"})]), toggle]);
    }
    function editorSection() {
      if (model.editorCapabilities && !model.editorCapabilities.extensionSettings) { return null; }
      function providerHeading(provider, label) { return el("h3", {}, [el("span", {class: "provider-icon provider-icon--" + provider, "aria-hidden": "true"}), text("span", label)]); }
      function restartReason(provider) { return model.restartReasons && model.restartReasons[provider]; }
      function restart(provider, label) { return button("Restart", "restart-" + provider, function () { if (!restartReason(provider)) { send({type: "restartExtension", provider: provider}); } }, {class: "action-button", "aria-label": "Restart " + label, disabled: restartReason(provider) ? true : null, "aria-disabled": blocked() || restartReason(provider) ? "true" : null}); }
      function restartHint(provider, fallback) { return text("p", restartReason(provider) ? "Restart is unavailable: " + restartReason(provider) : fallback, "hint"); }
      return el("section", {class: "settings-section editor-section", "aria-labelledby": "editor-title"}, [
        el("h2", {id: "editor-title", text: "Extensions"}),
        el("div", {class: "extension-group"}, [el("div", {class: "section-heading"}, [providerHeading("claude", "Claude Code"), restart("claude", "Claude Code")]), restartHint("claude", "Restart idle sessions now. Busy sessions restart after their current turn.")]),
        el("div", {class: "extension-group"}, [el("div", {class: "section-heading"}, [providerHeading("codex", "Codex"), restart("codex", "Codex")]), model.codexAvailable ? sessionToggle("codexTabs", "Open Codex in a new tab", !model.sessionDefaults || model.sessionDefaults.codexTabs !== false, "setCodexTabs", "Opens beside the current file. Off keeps Codex in the side bar.") : text("p", "Not installed in this editor.", "hint"), restartHint("codex", "Restart Codex and refresh its open session tabs.")]),
      ]);
    }
    function usageAlertsSection() {
      var providers = [["claude", "Claude Code"], ["codex", "Codex"], ["copilot", "GitHub Copilot"], ["cursor", "Cursor"], ["gemini", "Gemini / Antigravity"]];
      var scope = model.usageAlertProviders || ["claude", "codex", "copilot"];
      providers = providers.filter(function (item) { return scope.indexOf(item[0]) !== -1; });
      var values = model.usageAlerts || {};
      var enabled = providers.filter(function (item) { return values[item[0]] !== false; }).length;
      function row(provider, label, value, master) {
        var id = "alert-" + provider;
        var toggle = button("", "usage-alert:" + provider, function () { send({type: "setUsageAlert", provider: provider, enabled: value !== true}); }, {role: master ? "checkbox" : "switch", class: "switch", "data-setting": id, "aria-checked": value === "mixed" ? "mixed" : value ? "true" : "false", "aria-labelledby": "label-" + id, "aria-describedby": "usage-alerts-description", disabled: model.readOnly, "aria-disabled": blocked() ? "true" : null});
        toggle.appendChild(el("span", {class: "switch-track", "aria-hidden": "true"}, [el("span", {class: "switch-thumb"})]));
        return el("div", {class: "setting-row" + (master ? " alerts-master" : "")}, [el("div", {class: "setting-copy"}, [el("span", {id: "label-" + id, class: "setting-label", text: label}), master && providers.length > 1 ? text("p", enabled + " of " + providers.length + " enabled", "hint") : null]), toggle]);
      }
      return el("section", {class: "settings-section usage-alerts-section", "aria-labelledby": "usage-alerts-title"}, [el("h2", {id: "usage-alerts-title", text: "Usage alerts"}), row("all", providers.length === 1 ? providers[0][1] + " alerts" : "All usage alerts", enabled === providers.length ? true : enabled === 0 ? false : "mixed", true), el("p", {id: "usage-alerts-description", text: "Warnings dismiss after 10 seconds. Taskbar colors stay active.", class: "hint alerts-description"}), providers.length > 1 ? el("div", {class: "alerts-list"}, providers.map(function (item) { return row(item[0], item[1], values[item[0]] !== false, false); })) : null]);
    }
    function guardRow(spec) {
      var installed = control(spec[0]);
      var c = installed || { id: spec[0], rows: [], canApply: false };
      var state = guardState(c);
      var label = "label-" + c.id;
      var description = "description-" + c.id;
      var toggle = button("", "toggle:" + c.id, function () {
        if (state.known) { send({ type: "set", control: c.id, value: state.on ? "off" : "on", tool: null }); }
      }, { role: "switch", class: "switch", "data-setting": c.id, "aria-checked": state.on ? "true" : "false", "aria-labelledby": label, "aria-describedby": description, "aria-disabled": model.busy || pending ? "true" : null, disabled: model.readOnly || !state.known });
      toggle.appendChild(el("span", { class: "switch-track", "aria-hidden": "true" }, [el("span", { class: "switch-thumb" })]));
      return el("li", { class: "setting-row" }, [
        el("div", { class: "setting-copy" }, [el("span", { id: label, class: "setting-label", text: spec[1] }), el("p", { id: description, class: "hint", text: !installed ? "Requires an engine update." : state.known ? spec[2] : "Unavailable. Refresh to check this guardrail." })]),
        toggle,
      ]);
    }
    function guardSection() {
      var rows = GUARDS.map(guardRow).filter(Boolean);
      if (!rows.length) { return null; }
      return el("section", { class: "settings-section guardrails-section", "aria-labelledby": "guardrails-title" }, [el("h2", { id: "guardrails-title", text: "Guardrails" }), el("ul", { class: "setting-list" }, rows)]);
    }
    function notice() {
      if (!model.notice) { return null; }
      var n = model.notice;
      if (n.level === "info") { return null; }
      var node = el("div", { class: "notice", "data-level": n.level }, [text("p", n.text)]);
      if (n.level !== "info" && n.lines && n.lines.length) {
        var detail = el("details", { open: detailsOpen || null }, [text("summary", "Technical details"), el("ul", {}, n.lines.slice(0, 8).map(function (line) { return text("li", line); }))]);
        detail.addEventListener("toggle", function () { detailsOpen = detail.open; });
        node.appendChild(detail);
      }
      return node;
    }
    // The same attention report as the status bar and its hover: every issue, Resolve when the repair is known,
    // and numbered steps for anything Resolve does not repair. It disappears only when the report is empty.
    function attentionBanner() {
      var report = model.attention;
      if (!report || !report.issues || !report.issues.length) { return null; }
      var children = [el("h2", { id: "attention-title", text: "Needs attention" }), el("ul", { class: "attention-issues" }, report.issues.slice(0, 1).map(function (issue) { return text("li", issue); }))];
      if (report.repair) {
        children.push(el("div", { class: "attention-actions" }, [
          button("Resolve", "resolve", function () { send({ type: "resolve" }); }, { class: "action-button", "data-setting": "resolve", "aria-disabled": blocked() ? "true" : null }),
        ]));
      }
      return el("section", { class: "notice attention", "data-level": "warn", "aria-labelledby": "attention-title" }, children);
    }
    // One plain line, only when it is true: a running chat client that Nexus Hub cannot reach (it did not start through the relay, or through an older one).
    function notControlled() {
      var names = model.notControlled;
      if (!names || !names.length) { return null; }
      return text("p", names.join(" and ") + (names.length > 1 ? " are" : " is") + " not connected to Nexus Hub.", "notice failure-line");
    }
    function announce() {
      var missing = model.controls.length && !model.error && GUARDS.some(function (spec) { return !control(spec[0]); });
      var n = model.notice || (missing ? { level: "warn", text: ENGINE_UPDATE } : null);
      var value = n ? n.level + ":" + n.text : "";
      if (value === announced) { return; }
      announced = value;
      ["live-status", "live-alert"].forEach(function (id) { var region = doc.getElementById(id); if (region) { region.textContent = ""; } });
      if (n) { var region = doc.getElementById(n.level === "error" ? "live-alert" : "live-status"); if (region) { region.textContent = n.text; } }
    }
    function render(next) {
      // A press that is still down keeps its control: the newest model is drawn right after the release.
      if (pointerDown && Date.now() - pointerDown < 1500) { deferred = next; return; }
      deferred = null;
      pending = false;
      var key = JSON.stringify(next);
      // Only a change of what the panel shows redraws it; relay status writes that change nothing end here.
      if (model && key === lastKey) { model = next; settleDrafts(); flush(); return; }
      lastKey = key;
      var focused = doc.activeElement && app.contains(doc.activeElement) ? doc.activeElement.getAttribute("data-focus") : null;
      var hadConfirm = !!(model && model.confirm);
      // A redraw never takes the keyboard from a chat or a file, and moves the page only to show a new card.
      var held = !doc.hasFocus || doc.hasFocus();
      if (held) { parked = null; } else if (focused) { parked = focused; }
      var refocus = function (node) { if (held && node) { node.focus({ preventScroll: true }); } };
      model = next;
      settleLoading();
      if (model.confirm && shownConfirm !== model.confirm.id) { answeredConfirm = ""; }
      settleDrafts();
      app.setAttribute("aria-busy", model.busy ? "true" : "false");
      var children = [header()];
      if (model.error) {
        children.push(el("section", { class: "error-card", role: "alert" }, [text("h2", model.error.title), text("p", model.error.message), text("p", model.error.fix, "hint"), el("details", {}, [text("summary", "Technical details"), el("pre", {}, [text("code", model.error.command)])])]), refreshButton());
      } else if (!model.controls.length) {
        children.push(text("p", model.busy ? "Loading settings..." : "No settings were reported. Choose Refresh to try again.", "empty-state"), refreshButton());
      } else {
        if (model.readOnly) { children.push(text("p", "Trust this workspace to change settings.", "read-only")); }
        if (GUARDS.some(function (spec) { return !control(spec[0]); })) { children.push(el("p", { class: "notice engine-update", "data-level": "warn", text: ENGINE_UPDATE })); }
        children.push(notice(), attentionBanner(), notControlled(), noAgent(), effortSection(preferences()), approvalsSection(), guardSection(), editorSection(), usageAlertsSection(), el("section", { class: "settings-section version-section", "aria-labelledby": "version-title" }, [el("h2", { id: "version-title", text: "Version" }), el("div", { class: "version-row" }, [el("p", { class: "installed-version" }, [text("span", "Installed version: ", "version-label"), text("span", model.hubVersion || "Unknown", "version-number")]), button("Check for upgrades", "upgrade", function () { send({ type: "upgrade" }); }, { class: "action-button", "aria-disabled": blocked() ? "true" : null }), refreshButton()])]));
      }
      var dialog = null;
      if (model.confirm) {
        // Only the section that asked stays usable; it locks its own other controls.
        children.forEach(function (node) { if (node && !(node.querySelector && node.querySelector(".confirm-dialog"))) { node.setAttribute("inert", ""); } });
        children.forEach(function (node) {
          if (!node || !node.querySelector || !node.querySelector(".confirm-dialog")) { return; }
          Array.from(node.children).forEach(function (child) { if (!child.classList.contains("confirm-dialog") && !child.querySelector(".confirm-dialog")) { child.setAttribute("inert", ""); } });
        });
      }
      app.replaceChildren.apply(app, children.filter(Boolean));
      if (model.confirm) { dialog = app.querySelector(".confirm-dialog"); }
      if (dialog) {
        var fresh = shownConfirm !== model.confirm.id;
        shownConfirm = model.confirm.id;
        shownOrigin = model.confirm.origin || "approvals";
        var again = !fresh && focused && Array.from(app.querySelectorAll("[data-focus]")).find(function (node) { return node.getAttribute("data-focus") === focused; });
        refocus(again || dialog);
        if (fresh && typeof dialog.scrollIntoView === "function") { dialog.scrollIntoView({ block: "nearest" }); }
      } else if (hadConfirm || shownConfirm) {
        shownConfirm = "";
        var origin = shownOrigin === "fast" ? app.querySelector("[data-focus='session:fast']") : app.querySelector("[data-focus^='approval:'][aria-checked='true']") || app.querySelector("[data-focus^='approval:']");
        refocus(origin);
      } else if (focused) {
        var target = Array.from(app.querySelectorAll("[data-focus]")).find(function (node) { return node.getAttribute("data-focus") === focused && !node.disabled; }) || app.querySelector("[data-focus='refresh']");
        refocus(target);
      }
      announce();
      flush();
    }
    // Back in the panel after a redraw replaced the control in use: the open card, or that same control.
    function comeBack() {
      if (doc.activeElement && doc.activeElement !== doc.body) { return; }
      var node = app.querySelector(".confirm-dialog") || Array.from(app.querySelectorAll("[data-focus]")).find(function (item) { return item.getAttribute("data-focus") === parked; });
      parked = null;
      if (node) { node.focus({ preventScroll: true }); }
    }
    if (doc.defaultView) { doc.defaultView.addEventListener("focus", comeBack); }
    if (doc.addEventListener) {
      doc.addEventListener("pointerdown", function () { pointerDown = Date.now(); }, true);
      var released = function () {
        pointerDown = 0;
        // After the click handlers of this press have run.
        setTimeout(function () { if (deferred && !pointerDown) { render(deferred); } }, 0);
      };
      doc.addEventListener("pointerup", released, true);
      doc.addEventListener("pointercancel", released, true);
    }
    function onMessage(message) { if (message && message.type === "render" && message.model && Array.isArray(message.model.controls)) { render(message.model); } }
    return { render: render, onMessage: onMessage, drafts: drafts };
  }
  function boot(win) {
    var acquire = typeof win.acquireVsCodeApi === "function" ? win.acquireVsCodeApi : typeof acquireVsCodeApi === "function" ? acquireVsCodeApi : null;
    if (!acquire) { return null; }
    var vscode = acquire();
    var panel = createPanel(win.document, function (message) { vscode.postMessage(message); });
    win.addEventListener("message", function (event) { panel.onMessage(event.data); });
    vscode.postMessage({ type: "ready" });
    return panel;
  }
  return { createPanel: createPanel, boot: boot };
});
