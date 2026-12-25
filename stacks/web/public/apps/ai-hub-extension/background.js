const SITES = [
  { key: "chatgpt", urlMatch: "chatgpt.com", url: "https://chatgpt.com/" },
  { key: "gemini", urlMatch: "gemini.google.com/app", url: "https://gemini.google.com/app" },
  {
    key: "gemini-images",
    urlMatch: "gemini.google.com/images",
    url: "https://gemini.google.com/images",
  },
  { key: "claude", urlMatch: "claude.ai", url: "https://claude.ai/chat" },
  { key: "midjourney", urlMatch: "midjourney.com", url: "https://www.midjourney.com/imagine" },
  {
    key: "aistudio",
    urlMatch: "aistudio.google.com",
    url: "https://aistudio.google.com/prompts/new_chat",
  },
];

// One-shot self-reload so a manifest host_permissions change lands without a
// manual chrome://extensions click. Guarded by storage so it fires once.
(async () => {
  try {
    const r = await chrome.storage.local.get("aiHubManifestReloadGuard");
    if (!r.aiHubManifestReloadGuard) {
      await chrome.storage.local.set({ aiHubManifestReloadGuard: Date.now() });
      chrome.runtime.reload();
    }
  } catch (_) {}
})();

chrome.action.onClicked.addListener(() => {
  chrome.sidePanel.open({ windowId: chrome.windows.WINDOW_ID_CURRENT });
});

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.cmd === "BROADCAST_PROMPT") {
    broadcast(request)
      .then((results) => sendResponse({ ok: true, results }))
      .catch((err) => sendResponse({ ok: false, error: err.message }));
    return true;
  }
  if (request.cmd === "RESPONSE") {
    chrome.storage.local.get("responses", (r) => {
      const list = Array.isArray(r.responses) ? r.responses : [];
      list.push({ site: request.site, text: request.text, ts: Date.now() });
      chrome.storage.local.set({ responses: list.slice(-20) });
    });
    return false;
  }
  if (request.cmd === "CAPTURE_TRACKED") {
    captureTrackedTabs()
      .then((results) => sendResponse({ ok: true, results }))
      .catch((err) => sendResponse({ ok: false, error: String(err.message || err) }));
    return true;
  }
  if (request.cmd === "NAVIGATE_CAPTURE") {
    navigateAndCapture(request.url, request.slug)
      .then((r) => sendResponse(r))
      .catch((err) => sendResponse({ ok: false, error: String(err.message || err) }));
    return true;
  }
  if (request.cmd === "RELOAD_CONFIG") {
    loadConfig()
      .then((cfg) => sendResponse({ ok: true, recipes: (cfg.recipes || []).length }))
      .catch((err) => sendResponse({ ok: false, error: String(err.message || err) }));
    return true;
  }
  return false;
});

async function sendPrompt(text, siteKey) {
  function setNativeValue(element, value) {
    if (element.isContentEditable) {
      element.focus();
      document.execCommand("selectAll", false, null);
      document.execCommand("insertText", false, value);
      return;
    }
    const isTextArea = element.tagName === "TEXTAREA";
    const proto = isTextArea
      ? window.HTMLTextAreaElement.prototype
      : window.HTMLInputElement.prototype;
    const descriptor = Object.getOwnPropertyDescriptor(proto, "value");
    if (descriptor && descriptor.set) {
      descriptor.set.call(element, value);
    } else {
      element.value = value;
    }
    element.dispatchEvent(new Event("input", { bubbles: true }));
    element.dispatchEvent(new Event("change", { bubbles: true }));
  }
  const ADAPTERS = {
    chatgpt: {
      promptSelector: "#prompt-textarea",
      sendSelector: 'button[data-testid="send-button"]',
    },
    gemini: {
      promptSelector: 'div[contenteditable="true"], textarea',
      sendSelector: 'button[aria-label="Send message"]',
    },
    "gemini-images": {
      promptSelector:
        'textarea[placeholder*="image" i], textarea, div[contenteditable="true"], input[type="text"]',
      sendSelector:
        'button[aria-label="Create" i], button[aria-label="Generate" i], button[type="submit"], [data-testid="generate-button"], [data-testid="create-button"]',
    },
    claude: {
      promptSelector: 'div[contenteditable="true"]',
      sendSelector: 'button[aria-label="Send message"], button[aria-label="Send"]',
    },
    midjourney: {
      promptSelector:
        'textarea, input[type="text"], div[contenteditable="true"], [data-testid="prompt-input"], [placeholder*="imagine" i]',
      sendSelector:
        'button[type="submit"], button[aria-label="Imagine"], button[aria-label="Create"], button[aria-label="Generate"], [data-testid="imagine-button"], [data-testid="generate-button"]',
    },
    aistudio: {
      promptSelector:
        'textarea, div[contenteditable="true"], ms-prompt-input-wrapper textarea, [aria-label*="prompt" i]',
      sendSelector:
        'button[aria-label="Run"], button[aria-label*="Run" i], button[title*="Run" i], button[data-testid="run-button"], .run-button',
    },
  };
  const adapter = ADAPTERS[siteKey];
  if (!adapter) return { ok: false, error: "no adapter for " + siteKey };
  const el = document.querySelector(adapter.promptSelector);
  if (!el) return { ok: false, error: "prompt not found", siteKey };
  setNativeValue(el, text);
  // Send buttons are often disabled until the framework processes the
  // input events — poll briefly (re-querying, since React may swap nodes).
  const deadline = Date.now() + 2500;
  let btn = null;
  while (Date.now() < deadline) {
    btn = document.querySelector(adapter.sendSelector);
    if (btn && !btn.disabled) break;
    await new Promise((r) => setTimeout(r, 150));
  }
  if (!btn) return { ok: false, error: "send button not found", siteKey };
  if (btn.disabled) return { ok: false, error: "send button stayed disabled", siteKey };
  btn.click();
  return { ok: true, siteKey };
}

async function broadcast({ text, targets }) {
  const list = targets?.length ? SITES.filter((s) => targets.includes(s.key)) : SITES;

  const results = [];
  for (const site of list) {
    let opened = false;
    try {
      const allTabs = await chrome.tabs.query({});
      const existing = allTabs.find((t) => t.url && t.url.includes(site.urlMatch));
      let tab = existing;
      if (!tab) {
        tab = await chrome.tabs.create({ url: site.url, active: false });
        opened = true;
        await waitForTab(tab.id);
      }
      const res = await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        func: sendPrompt,
        args: [text, site.key],
      });
      const result = res?.[0]?.result;
      if (!result?.ok) throw new Error(result?.error || "unknown");
      results.push({ key: site.key, ok: true, opened });
    } catch (err) {
      results.push({ key: site.key, ok: false, error: String(err.message || err), opened });
    }
  }
  return results;
}

function waitForTab(tabId) {
  return new Promise((resolve) => {
    const listener = (id, info) => {
      if (id === tabId && info.status === "complete") {
        chrome.tabs.onUpdated.removeListener(listener);
        setTimeout(resolve, 800);
      }
    };
    chrome.tabs.onUpdated.addListener(listener);
  });
}

const NOTEBOOKLM_URLS = [
  "https://notebooklm.google.com/",
  "https://notebook.google.com/",
  "https://accounts.google.com/",
];

function mapSameSite(value) {
  if (value === "strict") return "Strict";
  if (value === "lax") return "Lax";
  if (value === "no_restriction") return "None";
  return "Lax";
}

function formatCookie(c) {
  return {
    name: c.name,
    value: c.value,
    domain: c.domain,
    path: c.path,
    expires: c.expirationDate ? Math.floor(c.expirationDate) : -1,
    httpOnly: !!c.httpOnly,
    secure: !!c.secure,
    sameSite: mapSameSite(c.sameSite),
  };
}

function getCookiesForUrl(url) {
  return new Promise((resolve, reject) => {
    chrome.cookies.getAll({ url }, (cookies) => {
      if (chrome.runtime.lastError) return reject(new Error(chrome.runtime.lastError.message));
      resolve(cookies || []);
    });
  });
}

function captureAndSendCookies() {
  chrome.storage.local.get("bridgeUrl", async ({ bridgeUrl }) => {
    const url = (bridgeUrl || "http://127.0.0.1:9876").replace(/\/+$/, "");
    const sets = await Promise.all(NOTEBOOKLM_URLS.map((u) => getCookiesForUrl(u)));
    const seen = new Set();
    const cookies = [];
    for (const set of sets) {
      for (const c of set) {
        const key = `${c.name}|${c.domain}|${c.path}`;
        if (seen.has(key)) continue;
        seen.add(key);
        cookies.push(formatCookie(c));
      }
    }
    try {
      const res = await fetch(`${url}/cookies`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cookies }),
      });
      const text = await res.text();
      if (res.status === 409) {
        console.log("cookie-bridge refused sync (protected state):", text);
        chrome.storage.local.set({ lastCookieSyncResult: `protected: ${text.slice(0, 80)}` });
      } else if (!res.ok) {
        console.error("cookie-bridge returned", res.status, text);
        chrome.storage.local.set({ lastCookieSyncResult: `error ${res.status}` });
      } else {
        console.log("cookie-bridge updated with", cookies.length, "cookies");
        chrome.storage.local.set({ lastCookieSync: Date.now(), lastCookieSyncResult: "ok" });
      }
    } catch (err) {
      console.error("cookie-bridge error:", err.message);
    }
  });
}

let lastCookieSend = 0;
const COOKIE_SEND_COOLDOWN = 300_000;

function isRelevantCookie(cookie) {
  return cookie && cookie.domain && /(?:^|\.)google\.com$/.test(cookie.domain);
}

chrome.cookies.onChanged.addListener((changeInfo) => {
  if (!isRelevantCookie(changeInfo.cookie)) return;
  const now = Date.now();
  if (now - lastCookieSend < COOKIE_SEND_COOLDOWN) return;
  lastCookieSend = now;
  captureAndSendCookies();
});

// --- Pre-programmed page capture bot -------------------------------------
// Tracked pages are dumped to the local bridge automatically when they
// finish loading, and on demand via CAPTURE_TRACKED from the sidepanel.
// No cookies or auth headers are sent — only visible page contents.
// Config is hot-loaded from the bridge (~/.local/ai-hub/config.json) on every
// alarm tick — adding a page or changing the allowlist needs no Chrome reload.
const DEFAULT_CONFIG = {
  allow_hosts: [
    "app.devin.ai",
    "aistudio.google.com",
    "console.cloud.google.com",
    "colab.research.google.com",
  ],
  render_delay_ms: 8000,
  recipes: [
    {
      key: "devin_usage_history",
      contains: ["app.devin.ai/", "/settings/usage?tab=history"],
      slug: "devin_usage_history",
    },
    { key: "devin_usage", contains: ["app.devin.ai/", "/settings/usage"], slug: "devin_usage" },
    { key: "devin_billing", contains: ["app.devin.ai/", "/settings/plans"], slug: "devin_billing" },
    {
      key: "gemini_rate_limits",
      contains: ["aistudio.google.com/", "/app/rate-limit"],
      slug: "gemini_rate_limits",
    },
    {
      key: "gcp_quotas",
      contains: ["console.cloud.google.com/", "/iam-admin/quotas"],
      slug: "gcp_quotas",
    },
  ],
};
let activeConfig = DEFAULT_CONFIG;
const CAPTURE_COOLDOWN_MS = 30 * 60 * 1000;
const CAPTURE_RENDER_DELAY_MS = 3000;
const lastCapture = {};

function recipeForUrl(url) {
  const u = String(url || "");
  return (activeConfig.recipes || []).find(
    (r) => (r.contains || []).every((c) => u.includes(c))
  ) || null;
}

async function loadConfig() {
  try {
    const resp = await bridgeFetch("/config");
    if (resp.ok) {
      const cfg = await resp.json();
      if (Array.isArray(cfg.recipes) && Array.isArray(cfg.allow_hosts)) {
        activeConfig = cfg;
        await chrome.storage.local.set({ aiHubConfig: cfg });
      }
    }
  } catch (_) {
    // bridge down — keep the last known config
  }
  return activeConfig;
}

(async () => {
  try {
    const r = await chrome.storage.local.get("aiHubConfig");
    if (r.aiHubConfig?.recipes) activeConfig = r.aiHubConfig;
  } catch (_) {}
})();

// Injected verbatim — must be self-contained (no closure references).
function extractPage() {
  const clean = (s) => (s || "").replace(/\s+/g, " ").trim();
  // body.innerText does not pierce shadow roots — SPA shells built from web
  // components (Colab's colab-external-homepage, etc.) report empty text.
  // Collect each open shadow root's text once; nested roots are visited via
  // recursion and deduped by the root object itself.
  const shadowBits = [];
  const seenRoots = new Set();
  const visit = (root) => {
    let els;
    try {
      els = root.querySelectorAll("*");
    } catch (e) {
      return;
    }
    for (const el of els) {
      const sr = el.shadowRoot;
      if (sr && !seenRoots.has(sr)) {
        seenRoots.add(sr);
        const t = clean(sr.textContent).slice(0, 20000);
        if (t) shadowBits.push(t);
        visit(sr);
      }
    }
  };
  visit(document);
  const rows = [];
  const seen = new Set();
  for (const sel of ["table tbody tr", '[role="row"]', ".mat-row", "tr"]) {
    for (const el of document.querySelectorAll(sel)) {
      const cells = Array.from(
        el.querySelectorAll("th,td,[role='cell'],[role='columnheader']")
      ).map((c) => clean(c.innerText));
      const text = cells.length ? cells.join(" | ") : clean(el.innerText);
      if (!text || seen.has(text)) continue;
      seen.add(text);
      rows.push(text);
      if (rows.length >= 400) break;
    }
    if (rows.length >= 400) break;
  }
  const bodyText = clean(document.body ? document.body.innerText : "");
  const deepText = shadowBits.length ? "\n" + shadowBits.join("\n") : "";
  return {
    url: location.href,
    text: (bodyText + deepText).slice(0, 200000),
    rows,
  };
}

async function bridgeBase() {
  const r = await chrome.storage.local.get("bridgeUrl");
  return (r.bridgeUrl || "http://127.0.0.1:9876").replace(/\/+$/, "");
}

// Bridge auth (card aihub-bridge-hardening): once the bridge's deployed
// config.json carries auth_token, every endpoint except /health requires
// `Authorization: Bearer <token>`. The token is entered once in the
// sidepanel ("Bridge token") and kept in chrome.storage.local — it is
// never shipped in the extension bundle. No token configured = open bridge.
async function bridgeAuthHeaders() {
  try {
    const r = await chrome.storage.local.get("bridgeToken");
    const t = String(r.bridgeToken || "").trim();
    return t ? { Authorization: `Bearer ${t}` } : {};
  } catch (_) {
    return {};
  }
}

async function bridgeFetch(path, opts = {}) {
  const base = await bridgeBase();
  const headers = { ...(opts.headers || {}), ...(await bridgeAuthHeaders()) };
  return fetch(`${base}${path}`, { ...opts, headers });
}

async function appendCaptureLog(entry) {
  const r = await chrome.storage.local.get("captureLog");
  const list = Array.isArray(r.captureLog) ? r.captureLog : [];
  list.unshift({ ...entry, at: Date.now() });
  await chrome.storage.local.set({ captureLog: list.slice(0, 20) });
}

async function captureTab(tab, recipe, force = false) {
  const key = recipe.key + "|" + tab.id;
  const now = Date.now();
  if (!force && now - (lastCapture[key] || 0) < CAPTURE_COOLDOWN_MS) {
    return { ok: false, recipe: recipe.key, skipped: "cooldown" };
  }
  lastCapture[key] = now;
  try {
    const res = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: extractPage,
    });
    const page = res?.[0]?.result || {};
    if (!page.text && !(page.rows || []).length) throw new Error("empty page");
    const payload = {
      ...page,
      title: recipe.slug,
      recipe: recipe.key,
      captured_at: new Date().toISOString(),
    };
    const resp = await bridgeFetch("/page-dump", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const text = await resp.text();
    if (!resp.ok) throw new Error(`${resp.status} ${text.slice(0, 120)}`);
    const out = { ok: true, recipe: recipe.key, slug: recipe.slug, detail: text.slice(0, 200) };
    await appendCaptureLog(out);
    return out;
  } catch (err) {
    const out = { ok: false, recipe: recipe.key, error: String(err.message || err).slice(0, 200) };
    await appendCaptureLog(out);
    return out;
  }
}

async function captureTrackedTabs(force = false) {
  const tabs = await chrome.tabs.query({});
  const results = [];
  for (const tab of tabs) {
    const recipe = recipeForUrl(tab.url);
    if (!recipe) continue;
    results.push(await captureTab(tab, recipe, force));
  }
  return results;
}

chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.status !== "complete") return;
  const recipe = recipeForUrl(tab.url);
  if (!recipe) return;
  setTimeout(async () => {
    try {
      const fresh = await chrome.tabs.get(tabId);
      if (recipeForUrl(fresh.url)?.key !== recipe.key) return;
      await captureTab(fresh, recipe);
    } catch (_) {
      // tab may have been closed — never let a capture break navigation
    }
  }, activeConfig.render_delay_ms || CAPTURE_RENDER_DELAY_MS);
});

// --- On-demand command channel -------------------------------------------
// The bridge holds a small commands.json queue; an alarm polls it once a
// minute. This lets an agent ask the extension to open a tracked URL and
// capture it — or drive the page (eval_js / click / fill / navigate) —
// without anyone touching the browser.
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function hostAllowed(hostname) {
  return (activeConfig.allow_hosts || []).some(
    (h) => hostname === h || hostname.endsWith("." + h)
  );
}

function urlAllowed(urlStr) {
  try {
    return hostAllowed(new URL(urlStr).hostname);
  } catch (_) {
    return false;
  }
}

function parseCommandUrl(url) {
  let target;
  try {
    target = new URL(url);
  } catch (_) {
    return { error: "bad url" };
  }
  if (!hostAllowed(target.hostname)) {
    return { error: `host ${target.hostname} not in hot-config allowlist` };
  }
  return { target };
}

function tabMatchesUrl(tabUrl, target) {
  try {
    const x = new URL(tabUrl);
    return x.host === target.host && x.pathname === target.pathname;
  } catch (_) {
    return false;
  }
}

function waitForComplete(tabId, timeoutMs = 30000) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      chrome.tabs.onUpdated.removeListener(listener);
      reject(new Error("tab load timed out"));
    }, timeoutMs);
    const listener = (id, info) => {
      if (id === tabId && info.status === "complete") {
        clearTimeout(timer);
        chrome.tabs.onUpdated.removeListener(listener);
        resolve();
      }
    };
    chrome.tabs.onUpdated.addListener(listener);
  });
}

async function navigateAndCapture(url, slug) {
  const p = parseCommandUrl(url);
  if (p.error) return { ok: false, error: p.error };
  const target = p.target;
  const all = await chrome.tabs.query({});
  let tab = all.find((t) => tabMatchesUrl(t.url, target));
  if (tab) {
    await chrome.tabs.update(tab.id, { url, active: false });
  } else {
    tab = await chrome.tabs.create({ url, active: false });
  }
  await waitForComplete(tab.id);
  await new Promise((r) => setTimeout(r, activeConfig.render_delay_ms || CAPTURE_RENDER_DELAY_MS));
  const res = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: extractPage,
  });
  const page = res?.[0]?.result || {};
  if (!page.text && !(page.rows || []).length) {
    return { ok: false, error: "empty page after navigation" };
  }
  const payload = {
    ...page,
    title: slug || "devin_usage",
    recipe: "command",
    captured_at: new Date().toISOString(),
  };
  const resp = await bridgeFetch("/page-dump", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const detail = await resp.text();
  let dumpData = null;
  try { dumpData = JSON.parse(detail); } catch (_) {}
  if (!resp.ok) return { ok: false, error: `${resp.status} ${detail.slice(0, 120)}` };
  const out = {
    ok: true,
    deduped: !!(dumpData && dumpData.deduped),
    slug: payload.title,
    url,
    dump_path: dumpData?.path || null,
    receivedAt: dumpData?.receivedAt || null,
    detail: detail.slice(0, 200),
  };
  await appendCaptureLog(out);
  return out;
}

// Injected verbatim — must be self-contained (no closure references).
// spec: {op:"eval"|"click"|"fill", code?, selector?, text?, value?}
// op "eval" runs spec.code via direct eval, so the deep-DOM helpers below
// (deepQuery/deepQueryAll/findByText) are in scope for the evaluated code —
// this covers the playwright evaluate() patterns used on shadow-DOM pages
// like Colab.
// World notes: ISOLATED world CSP blocks eval() entirely, MAIN world eval is
// subject to the page CSP. eval_js therefore runs through the USER_SCRIPT
// world (chrome.userScripts.execute + configureWorld unsafe-eval) or the
// MAIN world as fallback — never ISOLATED. click/fill need no eval and stay
// on ISOLATED, which is exempt from page CSP for ordinary DOM APIs.
function aiHubPageCommand(spec) {
  spec = spec || {};
  var op = spec.op;

  function norm(s) {
    return String(s == null ? "" : s).replace(/\s+/g, " ").trim();
  }
  function skipTag(el) {
    var t = el.tagName;
    return t === "SCRIPT" || t === "STYLE" || t === "NOSCRIPT" || t === "TEMPLATE";
  }
  // Visit document plus every open shadow root (shadow DOM is not pierced
  // by querySelector, so each root is queried separately).
  function eachRoot(visit) {
    var stack = [document];
    while (stack.length) {
      var root = stack.pop();
      visit(root);
      var els;
      try {
        els = root.querySelectorAll("*");
      } catch (e) {
        continue;
      }
      for (var i = 0; i < els.length; i++) {
        if (els[i].shadowRoot) stack.push(els[i].shadowRoot);
      }
    }
  }
  function deepQueryAll(sel) {
    var out = [];
    eachRoot(function (root) {
      var hits;
      try {
        hits = root.querySelectorAll(sel);
      } catch (e) {
        throw new Error("bad selector " + JSON.stringify(sel) + ": " + e.message);
      }
      for (var i = 0; i < hits.length; i++) out.push(hits[i]);
    });
    return out;
  }
  function deepQuery(sel) {
    var all = deepQueryAll(sel);
    return all.length ? all[0] : null;
  }
  function isClickable(el) {
    try {
      return el.matches(
        "a,button,[role='button'],[role='link'],[role='tab'],[role='menuitem']," +
          "input[type='submit'],input[type='button'],input[type='image'],summary,label,[onclick]"
      );
    } catch (e) {
      return false;
    }
  }
  function isVisible(el) {
    try {
      if (typeof el.checkVisibility === "function") {
        return el.checkVisibility({
          checkOpacity: false,
          checkVisibilityCSS: true,
          contentVisibilityAuto: true,
        });
      }
      return el.getClientRects().length > 0;
    } catch (e) {
      return true;
    }
  }
  // Best visible element whose rendered text contains `text` — shortest
  // match wins (most specific element), clickable elements win ties.
  function findByText(text) {
    var needle = norm(text).toLowerCase();
    if (!needle) return null;
    var best = null;
    var bestScore = Infinity;
    eachRoot(function (root) {
      var els;
      try {
        els = root.querySelectorAll("*");
      } catch (e) {
        return;
      }
      for (var i = 0; i < els.length; i++) {
        var el = els[i];
        if (skipTag(el)) continue;
        var raw = el.textContent;
        if (!raw || raw.length > 8000) continue;
        if (raw.toLowerCase().indexOf(needle) === -1) continue;
        if (!isVisible(el)) continue;
        var t;
        try {
          t = norm(el.innerText || raw).toLowerCase();
        } catch (e) {
          continue;
        }
        if (!t || t.indexOf(needle) === -1) continue;
        var score = t.length - (isClickable(el) ? 0.5 : 0);
        if (score < bestScore) {
          bestScore = score;
          best = el;
        }
      }
    });
    return best;
  }
  function isEditable(el) {
    if (!el || !el.tagName) return false;
    var tag = el.tagName;
    if (tag === "TEXTAREA" || tag === "SELECT") return true;
    if (tag === "INPUT") {
      var t = (el.type || "text").toLowerCase();
      return (
        ["hidden", "checkbox", "radio", "button", "submit", "reset", "file", "image", "range", "color"].indexOf(t) === -1
      );
    }
    return !!el.isContentEditable;
  }
  function editableHay(el) {
    var parts = [];
    ["placeholder", "aria-label", "name", "id", "title"].forEach(function (a) {
      var v = el.getAttribute(a);
      if (v) parts.push(v);
    });
    try {
      if (el.labels) {
        for (var i = 0; i < el.labels.length; i++) {
          parts.push(el.labels[i].innerText || el.labels[i].textContent || "");
        }
      }
    } catch (e) {}
    try {
      var l = el.closest("label");
      if (l) parts.push(l.innerText || l.textContent || "");
    } catch (e) {}
    return norm(parts.join(" ")).toLowerCase();
  }
  // Editable element whose label/placeholder/name matches `text`.
  function findEditableByText(text) {
    var needle = norm(text).toLowerCase();
    if (!needle) return null;
    var best = null;
    var bestScore = Infinity;
    eachRoot(function (root) {
      var els;
      try {
        els = root.querySelectorAll("input,textarea,select,[contenteditable]");
      } catch (e) {
        return;
      }
      for (var i = 0; i < els.length; i++) {
        var el = els[i];
        if (!isEditable(el)) continue;
        var score = Infinity;
        var hay = editableHay(el);
        if (hay.indexOf(needle) !== -1) score = hay.length;
        if (score === Infinity) {
          var t = "";
          try {
            t = norm(el.innerText || el.textContent).toLowerCase();
          } catch (e) {}
          if (t.indexOf(needle) !== -1) score = t.length + 1000;
        }
        if (score < bestScore) {
          bestScore = score;
          best = el;
        }
      }
    });
    return best;
  }
  // Native-setter value write so React/Vue controlled inputs see the change
  // (same trick as sendPrompt above).
  function setNativeValue(element, value) {
    if (element.isContentEditable) {
      element.focus();
      document.execCommand("selectAll", false, null);
      document.execCommand("insertText", false, value);
      return;
    }
    if (element.tagName === "SELECT") {
      element.value = value;
      element.dispatchEvent(new Event("input", { bubbles: true }));
      element.dispatchEvent(new Event("change", { bubbles: true }));
      return;
    }
    var isTextArea = element.tagName === "TEXTAREA";
    var proto = isTextArea ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
    var descriptor = Object.getOwnPropertyDescriptor(proto, "value");
    if (descriptor && descriptor.set) {
      descriptor.set.call(element, value);
    } else {
      element.value = value;
    }
    element.dispatchEvent(new Event("input", { bubbles: true }));
    element.dispatchEvent(new Event("change", { bubbles: true }));
  }

  try {
    if (op === "eval") {
      if (typeof spec.code !== "string" || !spec.code) {
        return { ok: false, error: "code required" };
      }
      // Direct eval: the helpers above are in scope for spec.code.
      var v = eval(spec.code);
      if (typeof v === "function") {
        try {
          v = v();
        } catch (e) {
          return { ok: false, error: "eval function threw: " + String((e && e.message) || e).slice(0, 300) };
        }
      }
      if (v && typeof v === "object" && typeof v.then === "function") {
        return { ok: false, error: "async results unsupported — return a sync value" };
      }
      if (v && typeof v === "object" && v.nodeType) {
        v = { __dom_node: v.nodeName, __text: String(v.innerText || v.textContent || "").slice(0, 4000) };
      }
      if (v === undefined) v = null;
      var out;
      try {
        var s = JSON.stringify(v, function (k, x) {
          return typeof x === "string" && x.length > 20000 ? x.slice(0, 20000) + "…[truncated]" : x;
        });
        if (s === undefined) out = String(v);
        else if (s.length > 200000) out = { __truncated: true, chars: s.length, preview: s.slice(0, 190000) };
        else out = JSON.parse(s);
      } catch (e) {
        out = { __unserializable: String((e && e.message) || e) };
      }
      return { ok: true, data: out };
    }

    if (op === "click") {
      var cel = null;
      if (spec.selector) cel = deepQuery(spec.selector);
      else if (spec.text) cel = findByText(spec.text);
      if (!cel) {
        return {
          ok: false,
          error: spec.selector
            ? "selector not found: " + spec.selector
            : "no visible element matching text: " + spec.text,
        };
      }
      try {
        cel.scrollIntoView({ block: "center", inline: "center" });
      } catch (e) {}
      cel.click();
      return {
        ok: true,
        data: { tag: cel.tagName, text: norm(cel.innerText || cel.textContent).slice(0, 200) },
      };
    }

    if (op === "fill") {
      var fel = null;
      if (spec.selector) {
        fel = deepQuery(spec.selector);
        if (fel && !isEditable(fel)) {
          return { ok: false, error: "selector matched non-editable " + fel.tagName };
        }
      } else if (spec.text) {
        fel = findEditableByText(spec.text);
        if (!fel) {
          var cand = findByText(spec.text);
          if (cand && isEditable(cand)) fel = cand;
        }
      }
      if (!fel) {
        return {
          ok: false,
          error: spec.selector
            ? "editable element not found for selector: " + spec.selector
            : "no editable element matching text: " + spec.text,
        };
      }
      if (!isEditable(fel)) return { ok: false, error: "target not editable: " + fel.tagName };
      try {
        fel.scrollIntoView({ block: "center" });
        fel.focus();
      } catch (e) {}
      setNativeValue(fel, spec.value == null ? "" : String(spec.value));
      var after = fel.isContentEditable ? fel.innerText : fel.value;
      return {
        ok: true,
        data: { tag: fel.tagName, value: String(after == null ? "" : after).slice(0, 500) },
      };
    }

    return { ok: false, error: "unknown op: " + op };
  } catch (e) {
    return { ok: false, error: String((e && e.message) || e).slice(0, 500) };
  }
}

// Resolve which tab a page command runs against. Order: explicit tab_id >
// existing host+path match > newly created tab. The live tab URL is
// re-checked against allow_hosts before any injection — a tab that
// navigated off-list between queueing and polling is refused.
async function commandTab(cmd) {
  let tab = null;
  if (cmd.tab_id) {
    try {
      tab = await chrome.tabs.get(cmd.tab_id);
    } catch (_) {
      return { error: `tab ${cmd.tab_id} not found` };
    }
  } else {
    const p = parseCommandUrl(cmd.url);
    if (p.error) return p;
    const all = await chrome.tabs.query({});
    tab = all.find((t) => tabMatchesUrl(t.url, p.target));
    // Fallback: cmd.tab_match is a URL substring — catches tabs that
    // drifted off the exact path (e.g. SETtrade's UnauthorizedAccess
    // redirect) so commands reuse them instead of spawning new tabs.
    if (!tab && cmd.tab_match) {
      tab = all.find((t) => t.url && t.url.includes(cmd.tab_match));
    }
    const settleMs = Math.max(0, Math.min(cmd.settle_ms != null ? cmd.settle_ms : 1000, 15000));
    if (!tab) {
      try {
        tab = await chrome.tabs.create({ url: cmd.url, active: !!cmd.active });
      } catch (e) {
        return { error: String((e && e.message) || e).slice(0, 200) };
      }
      await waitForComplete(tab.id).catch(() => {});
      await sleep(settleMs);
    } else if (cmd.reload) {
      try {
        await chrome.tabs.reload(tab.id);
      } catch (_) {}
      await waitForComplete(tab.id).catch(() => {});
      await sleep(settleMs);
    }
  }
  let live;
  try {
    live = await chrome.tabs.get(tab.id);
  } catch (_) {
    return { error: "tab closed before command ran" };
  }
  if (!urlAllowed(live.url)) {
    return { error: `tab url not in allowlist: ${String(live.url).slice(0, 120)}` };
  }
  if (live.status !== "complete") await waitForComplete(tab.id).catch(() => {});
  return { tab: live };
}

async function navigateOnly(cmd) {
  const p = parseCommandUrl(cmd.url);
  if (p.error) return { ok: false, error: p.error };
  if (cmd.tab_id) {
    try {
      await chrome.tabs.update(cmd.tab_id, { url: cmd.url, active: !!cmd.active });
    } catch (e) {
      return { ok: false, error: String((e && e.message) || e).slice(0, 200) };
    }
    await waitForComplete(cmd.tab_id);
    const t = await chrome.tabs.get(cmd.tab_id).catch(() => null);
    return { ok: true, url: t?.url || cmd.url, tabId: cmd.tab_id };
  }
  const all = await chrome.tabs.query({});
  let tab = cmd.new_tab ? null : all.find((t) => tabMatchesUrl(t.url, p.target));
  if (!tab && !cmd.new_tab && cmd.tab_match) {
    tab = all.find((t) => t.url && t.url.includes(cmd.tab_match));
  }
  if (tab) {
    await chrome.tabs.update(tab.id, { url: cmd.url, active: !!cmd.active });
  } else {
    tab = await chrome.tabs.create({ url: cmd.url, active: !!cmd.active });
  }
  await waitForComplete(tab.id);
  const live = await chrome.tabs.get(tab.id).catch(() => null);
  return { ok: true, url: live?.url || cmd.url, tabId: tab.id };
}

async function runPageCommand(cmd) {
  const spec = { op: cmd.action, selector: cmd.selector || null, text: cmd.text || null };
  if (!spec.selector && !spec.text) {
    return { ok: false, error: "selector or text required" };
  }
  if (spec.op === "fill") {
    if (cmd.value === undefined) return { ok: false, error: "value required" };
    spec.value = cmd.value;
  }
  const resolved = await commandTab(cmd);
  if (resolved.error) return { ok: false, error: resolved.error };
  const tab = resolved.tab;
  try {
    const res = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: aiHubPageCommand,
      args: [spec],
    });
    const out = res?.[0]?.result || {};
    if (!out.ok) {
      return { ok: false, error: out.error || "page command failed", url: tab.url, tabId: tab.id };
    }
    return { ok: true, url: tab.url, tabId: tab.id, data: out.data === undefined ? null : out.data };
  } catch (e) {
    return {
      ok: false,
      error: String((e && e.message) || e).slice(0, 300),
      url: tab.url,
      tabId: tab.id,
    };
  }
}

// --- eval_js lanes ---------------------------------------------------------
// ISOLATED world CSP forbids eval() and MAIN world eval follows the page CSP,
// so arbitrary code goes through chrome.userScripts.execute in the
// USER_SCRIPT world (exempt from page CSP) when available, with a MAIN-world
// eval fallback for CSP-lenient pages. USER_SCRIPT does not share page JS
// globals — cmd.world:"MAIN" forces the MAIN lane for code that needs them.
let userScriptWorldReady = null;
function ensureUserScriptWorld() {
  if (!userScriptWorldReady) {
    userScriptWorldReady = chrome.userScripts
      .configureWorld({ csp: "script-src 'unsafe-eval' 'wasm-unsafe-eval'" })
      .catch((e) => {
        userScriptWorldReady = null;
        throw e;
      });
  }
  return userScriptWorldReady;
}

function userScriptsAvailable() {
  return !!(chrome.userScripts && typeof chrome.userScripts.execute === "function");
}

// The injected script reuses aiHubPageCommand verbatim (self-contained) so
// eval/click/fill share one implementation across injection lanes. Its
// promise result is awaited by userScripts.execute and returned as `result`.
async function evalViaUserScripts(tab, spec) {
  await ensureUserScriptWorld();
  const wrapped = `(() => {
    var __aih_fn = ${aiHubPageCommand.toString()};
    return Promise.resolve(__aih_fn(${JSON.stringify(spec)})).then(
      function (r) {
        try { return JSON.parse(JSON.stringify(r)); }
        catch (e) { return { __unserializable: String(e) }; }
      },
      function (e) { return { ok: false, error: String((e && e.message) || e).slice(0, 500) }; }
    );
  })()`;
  const results = await chrome.userScripts.execute({
    injectImmediately: true,
    target: { tabId: tab.id },
    js: [{ code: wrapped }],
    world: "USER_SCRIPT",
  });
  const r = results?.[0] || {};
  if (r.error !== undefined) throw new Error(String(r.error).slice(0, 300));
  return r.result || {};
}

async function evalViaMainWorld(tab, spec) {
  const res = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    world: "MAIN",
    func: aiHubPageCommand,
    args: [spec],
  });
  return res?.[0]?.result || {};
}

async function runEvalJs(cmd) {
  if (typeof cmd.code !== "string" || !cmd.code) {
    return { ok: false, error: "code required" };
  }
  const resolved = await commandTab(cmd);
  if (resolved.error) return { ok: false, error: resolved.error };
  const tab = resolved.tab;
  const spec = { op: "eval", code: cmd.code };
  let out = null;
  let laneError = null;
  if (cmd.world !== "MAIN" && userScriptsAvailable()) {
    try {
      out = await evalViaUserScripts(tab, spec);
    } catch (e) {
      laneError = String((e && e.message) || e).slice(0, 200);
    }
  }
  if (!out) {
    try {
      out = await evalViaMainWorld(tab, spec);
    } catch (e) {
      const err = String((e && e.message) || e).slice(0, 300);
      return {
        ok: false,
        error: laneError ? `${err} (userScripts lane failed: ${laneError})` : err,
        url: tab.url,
        tabId: tab.id,
      };
    }
  }
  if (!out.ok) {
    return { ok: false, error: out.error || "eval failed", url: tab.url, tabId: tab.id };
  }
  return { ok: true, url: tab.url, tabId: tab.id, data: out.data === undefined ? null : out.data };
}

// list_tabs — inventory of every tab (id, url, title, active). Optional
// cmd.match filters by URL substring, cmd.limit caps the list. Answers
// "which tabs match X" without any page injection.
async function listTabs(cmd) {
  const all = await chrome.tabs.query({});
  let tabs = all.map((t) => ({
    id: t.id,
    windowId: t.windowId,
    active: !!t.active,
    pinned: !!t.pinned,
    url: String(t.url || "").slice(0, 300),
    title: String(t.title || "").slice(0, 160),
  }));
  if (cmd && cmd.match) {
    tabs = tabs.filter((t) => t.url.includes(cmd.match));
  }
  const total = tabs.length;
  const limit = cmd && cmd.limit ? Math.max(1, Number(cmd.limit) || 200) : 200;
  return { ok: true, data: { total, returned: Math.min(total, limit), tabs: tabs.slice(0, limit) } };
}

// close_tabs — close every tab whose URL contains cmd.match. Guards:
// match is required (no "close everything" footgun), only web-ish URLs
// are eligible (never chrome://, edge://, extension or devtools pages),
// cmd.keep_tab_id / cmd.keep_match spare specific tabs, cmd.dry_run
// reports what would close without touching anything.
async function closeTabs(cmd) {
  const match = cmd && cmd.match;
  if (!match || typeof match !== "string") {
    return { ok: false, error: "match (url substring) required" };
  }
  const all = await chrome.tabs.query({});
  const eligible = (u) => /^(https?|ftp|file):/i.test(String(u || ""));
  const matched = all.filter((t) => eligible(t.url) && t.url.includes(match));
  const keep = new Set();
  if (cmd.keep_tab_id != null && cmd.keep_tab_id !== "") {
    keep.add(Number(cmd.keep_tab_id));
  }
  if (cmd.keep_match) {
    for (const t of all) {
      if (t.url && t.url.includes(cmd.keep_match)) keep.add(t.id);
    }
  }
  const victims = matched.filter((t) => !keep.has(t.id));
  const describe = (t) => ({
    id: t.id,
    url: String(t.url).slice(0, 200),
    title: String(t.title || "").slice(0, 120),
    active: !!t.active,
  });
  if (cmd.dry_run) {
    return {
      ok: true,
      data: {
        dry_run: true,
        matched: matched.length,
        kept: matched.length - victims.length,
        would_close: victims.length,
        tabs: victims.slice(0, 100).map(describe),
      },
    };
  }
  let closed = 0;
  const errors = [];
  for (const t of victims) {
    try {
      await chrome.tabs.remove(t.id);
      closed++;
    } catch (e) {
      errors.push(`${t.id}: ${String((e && e.message) || e).slice(0, 120)}`);
    }
  }
  return {
    ok: errors.length === 0,
    data: {
      closed,
      requested: victims.length,
      errors: errors.slice(0, 10),
      closed_ids: victims.map((t) => t.id),
    },
  };
}

const COMMAND_ACTIONS = {
  navigate_capture: (cmd) => navigateAndCapture(cmd.url, cmd.slug),
  navigate: (cmd) => navigateOnly(cmd),
  eval_js: (cmd) => runEvalJs(cmd),
  click: (cmd) => runPageCommand(cmd),
  fill: (cmd) => runPageCommand(cmd),
  list_tabs: (cmd) => listTabs(cmd),
  close_tabs: (cmd) => closeTabs(cmd),
};

let commandBusy = false;
async function pollCommands() {
  if (commandBusy) return;
  commandBusy = true;
  try {
    await loadConfig();
    const resp = await bridgeFetch("/commands");
    if (!resp.ok) return;
    const data = await resp.json();
    for (const cmd of data.commands || []) {
      if (!cmd || !cmd.id) continue;
      const handler = COMMAND_ACTIONS[cmd.action];
      // A failing command must not wedge the queue: ack every command with
      // its outcome so one bad page can't block the rest forever.
      let result = { ok: false, error: handler ? "not run" : `unknown action: ${cmd.action}` };
      if (handler) {
        try {
          result = await handler(cmd);
        } catch (e) {
          result = { ok: false, error: String((e && e.message) || e).slice(0, 200) };
        }
      }
      try {
        await bridgeFetch("/commands/ack", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            id: cmd.id,
            status: result.ok ? (result.deduped ? "deduped" : "ok") : "error",
            ok: !!result.ok,
            error: result.error || null,
            url: result.url || cmd.url || null,
            dump_path: result.dump_path || null,
            receivedAt: result.receivedAt || null,
            data: result.data !== undefined ? result.data : null,
            tab_id: result.tabId !== undefined ? result.tabId : null,
          }),
        });
      } catch (_) {
        // ack failed — command stays queued for the next tick
      }
    }
  } catch (_) {
    // bridge down — keep the queue for the next tick
  } finally {
    commandBusy = false;
  }
}

// Poll latency (card aihub-bridge-hardening): chrome.alarms floors at
// 30s (periodInMinutes 0.5, Chrome 120+; older builds clamp to 1min) —
// down from the old 60s tick. A debounced tabs.onUpdated wake gives a
// near-immediate pickup when a page finishes loading, which is also when
// queued commands most often need to run.
let lastPollAt = 0;
let tabWakeTimer = null;
const TAB_WAKE_MIN_GAP_MS = 15 * 1000;
const TAB_WAKE_DEBOUNCE_MS = 5 * 1000;

function ensureCommandAlarm() {
  chrome.alarms.create("aiHubCommandTick", { periodInMinutes: 0.5 });
}
function kickPoll() {
  const now = Date.now();
  if (now - lastPollAt < TAB_WAKE_MIN_GAP_MS) return;
  lastPollAt = now;
  pollCommands();
}
chrome.runtime.onInstalled.addListener(() => {
  ensureCommandAlarm();
  kickPoll();
});
chrome.runtime.onStartup.addListener(() => {
  ensureCommandAlarm();
  kickPoll();
});
ensureCommandAlarm();
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "aiHubCommandTick") {
    lastPollAt = Date.now();
    pollCommands();
  }
});
chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status !== "complete") return;
  if (tabWakeTimer) return;
  tabWakeTimer = setTimeout(() => {
    tabWakeTimer = null;
    kickPoll();
  }, TAB_WAKE_DEBOUNCE_MS);
});
