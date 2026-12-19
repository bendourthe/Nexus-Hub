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
    var drafts = {};
    var announced = "";
    var detailsOpen = false;
    var effortDetailsOpen = false;
    var shownConfirm = "";
    var answeredConfirm = "";
    var confirmOpen = {};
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
    function blocked() { return !model || model.readOnly || model.busy || pending; }
    function send(message) {
      if (blocked()) { return; }
      pending = true;
      app.querySelectorAll("select, button[data-setting]").forEach(function (control) { control.setAttribute("aria-disabled", "true"); });
      post(message);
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
      return button("Refresh", "refresh", function () { if (!model.busy && !pending) { post({ type: "refresh" }); } }, { class: "refresh", "aria-disabled": model.busy || pending ? "true" : null });
    }
    function header() {
      return el("header", {}, [el("div", { class: "brand" }, [el("img", { src: app.getAttribute("data-logo"), alt: "", width: "32", height: "32" }), text("h1", "Nexus Hub")])]);
    }
    function effortDetails() {
      var errors = (model.applicationIssues || model.uiEffort && model.uiEffort.errors || []).slice();
      if (!model.applicationIssues && model.liveEffort && model.liveEffort.error) { errors.unshift(model.liveEffort.error); }
      var node = el("details", { class: "settings-details", open: effortDetailsOpen || null }, [
        el("summary", { text: "Details", "data-focus": "details" }),
        text("p", "New sessions use the global effort level. Changing it also updates supported connected sessions. Manual session choices stay until the next global change or Apply to all."),
        compatibility(),
        errors.length ? el("ul", { class: "connection-errors" }, errors.map(function (error) { return text("li", error); })) : null,
        featureState(),
        vendorState(),
        text("p", "Enabled guardrails apply on the next hook run, including full-access mode. Coverage requires platform hooks."),
        text("p", "Refresh rereads settings and retries synchronization after external changes."),
        refreshButton(),
      ]);
      node.addEventListener("toggle", function () { effortDetailsOpen = node.open; });
      return node;
    }
    // What each control can do on each host on this build, one line per path with its source and reason. Text states the timing in words.
    function featureState() {
      var groups = model.featureLines || [];
      if (!groups.length) { return null; }
      var notes = (model.tabNotes || []).map(function (note) { return text("p", note, "hint"); });
      return el("div", { class: "feature-state" }, [].concat(groups.map(function (group) {
        var items = group.unchecked ? [text("li", "Could not check.", "hint")] : group.hosts.map(function (host) {
          return el("li", {}, [text("span", host.label + ": " + host.words + ".", "feature-headline"), el("ul", {}, host.paths.map(function (path) { return text("li", path.timing + " (" + path.source + "): " + path.reason, "hint"); }))]);
        });
        return el("div", { class: "feature-group" }, [text("p", group.label, "feature-label"), el("ul", { class: "feature-hosts" }, items)]);
      }), notes));
    }
    // Requested, acknowledged and in effect are three separate statements; a pick made inside a session is the user's choice.
    function effortEffect() {
      var lines = (model.effortEffect || []).concat(model.liveLines || []);
      if (!lines.length) { return null; }
      var items = lines.map(function (line) { return text("li", line, "hint"); });
      // A looser Fast value waits for a person; this button shows the host's own confirmation window.
      if (model.fastPending) { items.push(el("li", { class: "fast-confirm" }, [button("Confirm Fast for open chats", "fast-confirm", function () { if (!blocked()) { send({ type: "applyFast" }); } }, { class: "action-button", "data-setting": "confirmFast", disabled: model.readOnly, "aria-disabled": blocked() ? "true" : null })])); }
      return el("ul", { class: "effort-effect" }, items);
    }
    // Builds waiting for a qualified adapter and files restored to the vendor's original are information, not problems:
    // they are listed here and are not part of applicationIssues, so they raise no warning anywhere.
    function vendorState() {
      var state = model.uiEffort || {};
      var lines = [];
      // When the saved effort takes effect: a live change is stated only where a connected session read it back.
      if (model.liveEffort && model.liveEffort.timing) { lines.push(model.liveEffort.timing); }
      if (state.vendorChangesOff) { lines.push("Vendor changes are off in this editor. Run Nexus-Hub: Undo vendor changes to turn them back on."); }
      (state.vendorChangesOff ? [] : state.pending || []).forEach(function (line) { lines.push(line); });
      (state.notes || []).forEach(function (line) { lines.push(line); });
      return lines.length ? el("ul", { class: "vendor-state" }, lines.map(function (line) { return text("li", line, "hint"); })) : null;
    }
    // The vendor's own Fast setting beside the Nexus switch. A differing value gets an explicit apply action; nothing is written on its own.
    function fastDetails() {
      var fast = model.fast;
      if (!fast || !fast.rows || !fast.rows.length) { return null; }
      return el("ul", { class: "fast-state effort-effect" }, fast.rows.map(function (row) {
        var children = [text("span", row.note + " " + row.timing + ".", "hint")];
        if (row.differs) { children.push(button("Apply Nexus value", "fast-apply:" + row.host, function () { if (!blocked()) { send({ type: "applyFast" }); } }, { class: "action-button", "data-setting": "applyFast", "data-host": row.host, "aria-label": "Apply the Nexus Fast value to " + row.label, disabled: model.readOnly, "aria-disabled": blocked() ? "true" : null })); }
        return el("li", { class: "fast-row", "data-host": row.host }, children);
      }));
    }
    function effortSection(summary) {
      var c = control("effort");
      if (!c) { return null; }
      var current = model.busy && drafts.effort !== undefined ? drafts.effort : summary.effort;
      var labels = { low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max", ultra: "Ultra" };
      var choices = c.choices.filter(function (value) { return Object.prototype.hasOwnProperty.call(labels, value); });
      var selected = choices.indexOf(current);
      var group = el("div", { id: "effort", role: "radiogroup", class: "effort-choices", "aria-labelledby": "effort-title" });
      group.style.setProperty("--effort-fill", selected < 0 ? "0%" : selected / Math.max(1, choices.length - 1) * 100 + "%");
      choices.forEach(function (value, index) {
        var radio = button("", "effort:" + value, function () {
          if (blocked() || !c.canApply || value === current) { return; }
          drafts.effort = value;
          send({ type: "set", control: "effort", value: value, tool: null });
        }, { role: "radio", class: "effort-choice", "data-setting": "effort", "data-value": value, "aria-label": labels[value], "aria-checked": value === current ? "true" : "false", tabindex: index === (selected < 0 ? 0 : selected) ? "0" : "-1", disabled: model.readOnly || !c.canApply, "aria-disabled": model.busy || pending ? "true" : null });
        radio.appendChild(el("span", { class: "effort-dot", "aria-hidden": "true" }));
        radio.appendChild(text("span", labels[value], "effort-label"));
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
        effortEffect(),
        sessionToggle("fast", "Fast mode", model.sessionDefaults && model.sessionDefaults.fastMode, "setFastMode", "May increase usage or cost.", !model.editorCapabilities || model.editorCapabilities.fastMode),
        fastDetails(),
        effortDetails(),
      ]);
    }
    function approvalsSection() {
      var a = model.approvals;
      if (!a) { return null; }
      var selected = a.fallback ? "" : a.guardMissing ? a.requested : a.value;
      if (model.busy && drafts.approvals !== undefined) { selected = drafts.approvals; }
      var applying = !!model.busy || pending;
      var status = a.fallback ? "Acting as Manual: " + a.reason + ". Choose Manual to confirm it, or pick another mode." : a.text;
      var statusNode = el("p", { id: "approvals-status", class: "hint", role: "status", "aria-live": "polite", text: applying && drafts.approvals !== undefined ? "Applying..." : status });
      var rowsNode = a.rows && a.rows.length ? el("ul", { id: "approvals-rows", class: "approvals-rows hint" }, a.rows.map(function (row) {
        return el("li", { class: "approval-host-row", "data-host": row.host }, [
          text("span", row.line + (row.observed ? " (observed " + row.observed + ")" : "")),
        ]);
      })) : null;
      var group = el("div", { id: "approvals", role: "radiogroup", class: "approvals-choices", "aria-labelledby": "approvals-title", "aria-describedby": "approvals-status" });
      a.options.forEach(function (option, index) {
        var checked = option.value === selected;
        var label = option.value === "full-auto" && a.guardMissing ? option.label + " (runs as Auto here: no guard)" : option.label;
        var choice = button("", "approval:" + option.value, function () {
          if (blocked()) { return; }
          drafts.approvals = option.value;
          send({ type: "set", control: "approvals", value: option.value, tool: null });
        }, { role: "radio", class: "approval-choice", "data-setting": "approvals", "data-value": option.value, "aria-checked": checked ? "true" : "false", tabindex: checked || (!selected && index === 0) ? "0" : "-1", "aria-describedby": "approval-outcome-" + option.value });
        choice.appendChild(text("span", applying && drafts.approvals === option.value ? label + " - Applying..." : label, "approval-label"));
        if (applying) { choice.setAttribute("aria-disabled", "true"); if (drafts.approvals === option.value) { choice.setAttribute("data-applying", "true"); } }
        choice.appendChild(text("span", option.outcome, "hint approval-outcome"));
        choice.lastChild.setAttribute("id", "approval-outcome-" + option.value);
        choice.addEventListener("keydown", function (event) {
          if (blocked()) { return; }
          var count = a.options.length;
          var next = event.key === "ArrowRight" || event.key === "ArrowDown" ? (index + 1) % count : event.key === "ArrowLeft" || event.key === "ArrowUp" ? (index + count - 1) % count : -1;
          if (next < 0) { return; }
          event.preventDefault();
          var target = group.querySelectorAll("button")[next];
          target.focus();
          target.click();
        });
        group.appendChild(choice);
      });
      var tools = (a.options.find(function (option) { return option.value === (selected || a.value); }) || a.options[0]).toolLines || [];
      var children = [el("h2", { id: "approvals-title", text: "Approval mode" }), statusNode];
      if (rowsNode) { children.push(rowsNode); }
      var dialog = confirmDialog();
      if (dialog) { children.push(dialog); group.setAttribute("inert", ""); }
      children.push(group);
      if (!applying && a.applied) {
        var appliedNode = el("p", { id: "approvals-applied", class: "hint approvals-applied", role: "status", text: a.applied });
        children.push(appliedNode);
        setTimeout(function () { if (appliedNode.parentNode) { appliedNode.parentNode.removeChild(appliedNode); } }, 6000);
      }
      if (!applying && a.pending) {
        children.push(button("Confirm for open chats", "approvals-confirm-open", function () { if (!blocked()) { send({ type: "applyApprovals" }); } }, { class: "action-button", "data-setting": "applyApprovals", disabled: model.readOnly, "aria-disabled": blocked() ? "true" : null }));
      }
      if (!applying && !a.fallback && !a.hostToolsMatch) {
        if (a.mismatches && a.mismatches.length) {
          children.push(el("ul", { id: "approvals-mismatches", class: "hint" }, a.mismatches.map(function (line) { return text("li", line); })));
        }
        children.push(button("Apply to host tools", "approvals-apply", function () { if (!blocked()) { send({ type: "set", control: "approvals", value: a.value, tool: null }); } }, { class: "action-button", "aria-disabled": model.busy || pending ? "true" : null }));
      }
      if (tools.length) {
        children.push(el("details", { class: "settings-details" }, [text("summary", "What this changes per tool"), el("ul", {}, tools.map(function (line) { return text("li", line); }))]));
      }
      if (dialog) { children.forEach(function (node) { if (node !== dialog && node.setAttribute) { node.setAttribute("inert", ""); } }); }
      return el("section", { class: "settings-section approvals-section", "aria-labelledby": "approvals-title", "aria-busy": applying ? "true" : "false" }, children);
    }
    function confirmDetails(key, label, body) {
      var node = el("details", { class: "confirm-details", open: confirmOpen[key] || null }, [el("summary", { text: label }), body]);
      node.addEventListener("toggle", function () { confirmOpen[key] = node.open; });
      return node;
    }
    function confirmDialog() {
      var c = model.confirm;
      if (!c) { return null; }
      function answer(accepted) {
        if (answeredConfirm === c.id) { return; }
        answeredConfirm = c.id;
        post({ type: "confirm", id: c.id, accepted: accepted });
      }
      function icon(kind) {
        var ns = "http://www.w3.org/2000/svg";
        var svg = doc.createElementNS(ns, "svg");
        svg.setAttribute("viewBox", "0 0 16 16");
        svg.setAttribute("width", "14");
        svg.setAttribute("height", "14");
        svg.setAttribute("aria-hidden", "true");
        svg.setAttribute("focusable", "false");
        svg.setAttribute("class", "confirm-icon confirm-icon-" + kind);
        var path = doc.createElementNS(ns, kind === "warn" ? "circle" : "path");
        if (kind === "warn") { path.setAttribute("cx", "8"); path.setAttribute("cy", "8"); path.setAttribute("r", "4"); path.setAttribute("fill", "currentColor"); }
        else {
          path.setAttribute("d", kind === "pro" ? "M3 8.5l3.2 3.2L13 5" : "M4 4l8 8M12 4l-8 8");
          path.setAttribute("fill", "none"); path.setAttribute("stroke", "currentColor"); path.setAttribute("stroke-width", "2"); path.setAttribute("stroke-linecap", "round"); path.setAttribute("stroke-linejoin", "round");
        }
        svg.appendChild(path);
        return svg;
      }
      function point(kind, line) {
        return el("li", { class: "confirm-" + kind }, [icon(kind), text("span", kind === "pro" ? "Pro: " : "Con: ", "visually-hidden"), text("span", line)]);
      }
      var points = el("ul", { class: "confirm-points", "aria-label": "Pros and cons" }, (c.pros || []).map(function (line) { return point("pro", line); }).concat((c.cons || []).map(function (line) { return point("con", line); })));
      var table = null;
      if ((c.rows || []).length) {
        var head = el("tr", {}, [el("th", { scope: "col", class: "visually-hidden", text: "Tool" }), el("th", { scope: "col", text: "Mode" }), el("th", { scope: "col", text: "Backup" })]);
        var body = (c.rows || []).map(function (row) {
          var mode = el("td", { class: "confirm-mode" }, row.fallback ? [icon("warn"), text("span", "Fallback in use: ", "visually-hidden"), text("span", row.mode)] : [text("span", row.mode)]);
          var backup = el("td", { class: "confirm-backup" }, row.fallback ? [el("s", { text: row.backup }), row.needs ? text("span", "needs: " + row.needs, "confirm-needs") : null] : [text("span", row.backup)]);
          return el("tr", {}, [el("th", { scope: "row", text: row.name }), mode, backup]);
        });
        table = el("table", { class: "confirm-table" }, [el("caption", { class: "visually-hidden", text: "Mode and backup mode for each tool" }), el("thead", {}, [head]), el("tbody", {}, body)]);
      }
      var manual = (c.manual || []).length ? text("p", "Set it yourself: " + c.manual.join(", "), "hint confirm-manual") : null;
      var whyNode = (c.why || []).length ? confirmDetails("why", "Why", el("ul", {}, c.why.map(function (line) { return text("li", line); }))) : null;
      var sections = (c.sections || []).filter(function (section) { return section.lines && section.lines.length; }).map(function (section) {
        return confirmDetails(section.label, section.label, el("ul", {}, section.lines.map(function (line) { return text("li", line); })));
      });
      var cancel = button("Cancel", "confirm:cancel", function () { answer(false); }, { class: "confirm-button" });
      var apply = button(c.confirmLabel || "Apply", "confirm:apply", function () { answer(true); }, { class: "confirm-button confirm-primary" });
      var dialog = el("div", { class: "confirm-dialog", role: "dialog", "aria-modal": "true", "aria-labelledby": "confirm-title", "aria-describedby": "confirm-summary", tabindex: "-1", "data-confirm": c.id }, [
        text("h2", c.title, "confirm-title"),
        text("p", c.summary, "confirm-summary"),
        points,
        table,
        manual,
        whyNode,
        text("p", c.footer, "hint confirm-running"),
      ].concat(sections, [
        el("div", { class: "confirm-actions" }, [cancel, apply]),
      ]));
      dialog.querySelector(".confirm-title").setAttribute("id", "confirm-title");
      dialog.querySelector(".confirm-summary").setAttribute("id", "confirm-summary");
      dialog.addEventListener("keydown", function (event) {
        if (event.key === "Escape") { event.preventDefault(); answer(false); return; }
        if (event.key !== "Tab") { return; }
        var stops = Array.from(dialog.querySelectorAll("summary, button"));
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
      var toggle = button("", "session:" + id, function () { if (available && !blocked()) { send({ type: type, value: value !== true }); } }, {role: "switch", class: "switch", "data-setting": id, "aria-checked": value === true ? "true" : "false", "aria-labelledby": "label-" + id, "aria-describedby": "description-" + id, disabled: model.readOnly || !available, "aria-disabled": blocked() || !available ? "true" : null});
      toggle.appendChild(el("span", {class: "switch-track", "aria-hidden": "true"}, [el("span", {class: "switch-thumb"})]));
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
    function compatibility() {
      var node = el("footer", { class: "compatibility" }, [
        text("p", "Automatic effort: Claude Code, Codex, and qualified Cursor Agent builds."),
        text("p", "Manual effort: GitHub Copilot and Antigravity native agents. Cursor Auto and models without effort controls keep their native behavior."),
        text("p", "Older Codex clients map Max and Ultra to Extra high."),
      ]);
      return node;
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
      var children = [el("h2", { id: "attention-title", text: "Needs attention" }), el("ul", { class: "attention-issues" }, report.issues.map(function (issue) { return text("li", issue); }))];
      if (report.repair) {
        children.push(el("div", { class: "attention-actions" }, [
          button("Resolve", "resolve", function () { send({ type: "resolve" }); }, { class: "action-button", "data-setting": "resolve", "aria-disabled": blocked() ? "true" : null }),
          text("span", "Re-applies the " + report.repair.effort + " effort level and checks again.", "hint"),
        ]));
      }
      if (report.steps && report.steps.length) {
        children.push(el("ol", { class: "attention-steps" }, report.steps.map(function (step) { return text("li", step); })));
      }
      return el("section", { class: "notice attention", "data-level": "warn", "aria-labelledby": "attention-title" }, children);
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
      var focused = doc.activeElement && app.contains(doc.activeElement) ? doc.activeElement.getAttribute("data-focus") : null;
      var hadConfirm = !!(model && model.confirm);
      model = next;
      pending = false;
      if (model.confirm && shownConfirm !== model.confirm.id) { confirmOpen = {}; answeredConfirm = ""; }
      if (!model.busy) { delete drafts.effort; delete drafts.approvals; }
      app.setAttribute("aria-busy", model.busy ? "true" : "false");
      var children = [header()];
      if (model.error) {
        children.push(el("section", { class: "error-card", role: "alert" }, [text("h2", model.error.title), text("p", model.error.message), text("p", model.error.fix, "hint"), el("details", {}, [text("summary", "Technical details"), el("pre", {}, [text("code", model.error.command)])])]), refreshButton());
      } else if (!model.controls.length) {
        children.push(text("p", model.busy ? "Loading settings..." : "No settings were reported. Choose Refresh to try again.", "empty-state"), refreshButton());
      } else {
        if (model.readOnly) { children.push(text("p", "Trust this workspace to change settings.", "read-only")); }
        if (GUARDS.some(function (spec) { return !control(spec[0]); })) { children.push(el("p", { class: "notice engine-update", "data-level": "warn", text: ENGINE_UPDATE })); }
        children.push(notice(), attentionBanner(), effortSection(preferences()), approvalsSection(), guardSection(), editorSection(), usageAlertsSection(), el("section", { class: "settings-section version-section", "aria-labelledby": "version-title" }, [el("h2", { id: "version-title", text: "Version" }), el("div", { class: "version-row" }, [el("p", { class: "installed-version" }, [text("span", "Installed version: ", "version-label"), text("span", model.hubVersion || "Unknown", "version-number")]), button("Check for upgrades", "upgrade", function () { send({ type: "upgrade" }); }, { class: "action-button", "aria-disabled": blocked() ? "true" : null })])]));
      }
      var dialog = null;
      if (model.confirm) {
        children.forEach(function (node) { if (node && !(node.classList && node.classList.contains("approvals-section"))) { node.setAttribute("inert", ""); } });
      }
      app.replaceChildren.apply(app, children.filter(Boolean));
      if (model.confirm) { dialog = app.querySelector(".confirm-dialog"); }
      if (dialog) {
        var fresh = shownConfirm !== model.confirm.id;
        shownConfirm = model.confirm.id;
        var again = !fresh && focused && Array.from(app.querySelectorAll("[data-focus]")).find(function (node) { return node.getAttribute("data-focus") === focused; });
        if (again) { again.focus(); }
        else { dialog.focus({ preventScroll: true }); }
        if (fresh && typeof dialog.scrollIntoView === "function") { dialog.scrollIntoView({ block: "nearest" }); }
      } else if (hadConfirm || shownConfirm) {
        shownConfirm = "";
        var origin = app.querySelector("[data-focus^='approval:'][aria-checked='true']") || app.querySelector("[data-focus^='approval:']");
        if (origin) { origin.focus(); }
      } else if (focused) {
        var target = Array.from(app.querySelectorAll("[data-focus]")).find(function (node) { return node.getAttribute("data-focus") === focused && !node.disabled; }) || app.querySelector("[data-focus='details']") || app.querySelector("[data-focus='refresh']");
        if (target) { target.focus(); }
      }
      announce();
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
