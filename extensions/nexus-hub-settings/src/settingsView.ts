import * as crypto from "node:crypto";
import * as vscode from "vscode";
import { SettingsController } from "./controller";
import { validateMessage } from "./messages";
import { ViewModel, attentionReport } from "./viewModel";

/**
 * The webview host. The page is a fixed shell; every value comes from the engine's
 * JSON and is drawn by `media/panel.js` with `textContent`, never `innerHTML`. The
 * content security policy allows exactly one script (the panel's, by per-load nonce)
 * and the extension's own stylesheet and logo, and no network at all.
 */

export interface HtmlParts {
  cspSource: string;
  nonce: string;
  scriptUri: string;
  styleUri: string;
  logoUri: string;
}

export function newNonce(): string {
  return crypto.randomBytes(16).toString("base64url");
}

function attr(text: string): string {
  return text.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

export function contentSecurityPolicy(cspSource: string, nonce: string): string {
  return [
    "default-src 'none'",
    `img-src ${cspSource}`,
    `style-src ${cspSource}`,
    `script-src 'nonce-${nonce}'`,
    "font-src 'none'",
    "connect-src 'none'",
    "frame-src 'none'",
    "form-action 'none'",
    "base-uri 'none'",
  ].join("; ");
}

export function buildHtml(parts: HtmlParts): string {
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta http-equiv="Content-Security-Policy" content="${attr(contentSecurityPolicy(parts.cspSource, parts.nonce))}">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Nexus Hub Settings</title>
<link rel="stylesheet" href="${attr(parts.styleUri)}">
</head>
<body>
<main id="app" data-logo="${attr(parts.logoUri)}"><p>Loading the current settings...</p></main>
<div id="live-status" class="visually-hidden" role="status" aria-live="polite" aria-atomic="true"></div>
<div id="live-alert" class="visually-hidden" role="alert" aria-live="assertive" aria-atomic="true"></div>
<script nonce="${attr(parts.nonce)}" src="${attr(parts.scriptUri)}"></script>
</body>
</html>`;
}

/** The fields `media/panel.js` reads. Anything else (relay status, feature lines, session rows) never reaches the page, so a status write that changes nothing the page shows sends the same model again. */
const PANEL_FIELDS = ["readOnly", "busy", "error", "controls", "notice", "attention", "approvals", "confirm", "preferences", "sessionDefaults", "editorCapabilities", "fastModeReason", "fastPending", "codexAvailable", "agentOptions", "restartReasons", "usageAlerts", "usageAlertProviders", "hubVersion"] as const;
const APPROVAL_FIELDS_UNSHOWN = ["rows", "text", "applied", "mismatches", "reason"] as const;
export function panelModel(model: ViewModel): Record<string, unknown> {
  const source: Record<string, unknown> = { ...model, attention: attentionReport(model) };
  const view: Record<string, unknown> = {};
  for (const key of PANEL_FIELDS) { if (source[key] !== undefined) { view[key] = source[key]; } }
  // The one fact the page keeps from relay status: which providers have chats Nexus Hub does not control.
  if (model.liveEffort?.missing?.length) { view.notControlled = [...model.liveEffort.missing]; }
  if (model.approvals) {
    const approvals: Record<string, unknown> = { ...model.approvals };
    for (const key of APPROVAL_FIELDS_UNSHOWN) { delete approvals[key]; }
    view.approvals = approvals;
  }
  return view;
}

export class SettingsViewProvider implements vscode.WebviewViewProvider {
  static readonly viewType = "nexusHubSettings.view";

  constructor(
    private readonly extensionUri: vscode.Uri,
    private readonly controller: SettingsController,
  ) {}

  private current: vscode.WebviewView | undefined;

  /** True while the panel is on screen, so it can show a confirmation itself. */
  visible(): boolean {
    return this.current?.visible === true;
  }

  resolveWebviewView(view: vscode.WebviewView): void {
    this.current = view;
    const media = vscode.Uri.joinPath(this.extensionUri, "media");
    const webview = view.webview;
    webview.options = { enableScripts: true, localResourceRoots: [media] };
    const uri = (name: string): string => webview.asWebviewUri(vscode.Uri.joinPath(media, name)).toString();
    webview.html = buildHtml({ cspSource: webview.cspSource, nonce: newNonce(), scriptUri: uri("panel.js"), styleUri: uri("panel.css"), logoUri: uri("logo.png") });

    let lastPosted = "";
    const post = (model: ViewModel): void => {
      const view = panelModel(model);
      const key = JSON.stringify(view);
      if (key === lastPosted) { return; }
      lastPosted = key;
      void webview.postMessage({ type: "render", model: view });
    };
    const subscription = this.controller.onChange(post);
    const received = webview.onDidReceiveMessage(async (raw: unknown) => {
      const checked = validateMessage(raw, this.controller.current());
      if (!checked.ok) {
        post({ ...this.controller.current(), notice: { level: "warn", text: `The panel sent a request that was ignored (${checked.reason}).` } });
        return;
      }
      await this.controller.handle(checked.message);
    });
    const visible = view.onDidChangeVisibility(() => {
      if (view.visible) {
        void this.controller.refresh();
      } else {
        this.controller.cancelConfirm();
      }
    });
    view.onDidDispose(() => {
      this.controller.cancelConfirm();
      if (this.current === view) { this.current = undefined; }
      subscription.dispose();
      received.dispose();
      visible.dispose();
    });
  }
}
