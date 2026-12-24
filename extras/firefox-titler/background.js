// timetrack helper for Firefox. Everything stays in the browser; nothing is sent anywhere.
//
// 1. Title preface: "[host/first-path-segment] " on the active tab's window, e.g.
//    "[youtube.com/shorts] ", so the timetrack collector knows the site. Only the host
//    and first path segment are exposed, and private windows get no preface.
// 2. Shorts -> normal video: youtube.com/shorts/ID opens as /watch?v=ID (no swipe feed).
// 3. Pause before feeds (the one sec idea): opening a listed site shows a short
//    breathing pause with "I don't want to open it" as the main button. Continuing
//    unlocks that site for UNLOCK_MINUTES.

const PAUSE_HOSTS = ["instagram.com", "x.com", "twitter.com", "reddit.com", "facebook.com", "tiktok.com"];
const UNLOCK_MINUTES = 15;
const REDIRECT_SHORTS = true;

const unlocked = new Map();   // base host -> expiry ms

function baseHost(host) {
  return PAUSE_HOSTS.find((h) => host === h || host.endsWith("." + h));
}

function preface(tab) {
  if (tab.incognito || !tab.url) return "";
  try {
    const u = new URL(tab.url);
    if (u.protocol !== "http:" && u.protocol !== "https:") return "";
    const seg = u.pathname.split("/")[1];
    return `[${u.host}${seg ? "/" + seg : ""}] `;
  } catch (e) {
    return "";
  }
}

async function updateTitle(tab) {
  if (!tab || !tab.active) return;
  try {
    await browser.windows.update(tab.windowId, { titlePreface: preface(tab) });
  } catch (e) {
    // window closed between events
  }
}

function intercept(tabId, url) {
  let u;
  try {
    u = new URL(url);
  } catch (e) {
    return false;
  }
  if (u.protocol !== "https:" && u.protocol !== "http:") return false;
  const host = u.hostname;
  if (REDIRECT_SHORTS && /(^|\.)youtube\.com$/.test(host)) {
    const m = u.pathname.match(/^\/shorts\/([\w-]{6,})/);
    if (m) {
      browser.tabs.update(tabId, { url: `https://www.youtube.com/watch?v=${m[1]}` });
      return true;
    }
  }
  const base = baseHost(host);
  if (base && !(unlocked.get(base) > Date.now())) {
    const page = browser.runtime.getURL(`pause.html?to=${encodeURIComponent(url)}&site=${base}`);
    browser.tabs.update(tabId, { url: page });
    return true;
  }
  return false;
}

browser.runtime.onMessage.addListener((msg) => {
  if (msg && msg.type === "unlock" && PAUSE_HOSTS.includes(msg.site)) {
    unlocked.set(msg.site, Date.now() + UNLOCK_MINUTES * 60 * 1000);
  }
});

browser.tabs.onActivated.addListener(async ({ tabId }) => updateTitle(await browser.tabs.get(tabId)));
browser.tabs.onUpdated.addListener((tabId, change, tab) => {
  if (change.url && !tab.incognito && intercept(tabId, change.url)) return;
  if (change.url || change.status === "complete") updateTitle(tab);
});
browser.windows.onFocusChanged.addListener(async (windowId) => {
  if (windowId === browser.windows.WINDOW_ID_NONE) return;
  const [tab] = await browser.tabs.query({ active: true, windowId });
  updateTitle(tab);
});

browser.tabs.query({ active: true }).then((tabs) => tabs.forEach(updateTitle));
