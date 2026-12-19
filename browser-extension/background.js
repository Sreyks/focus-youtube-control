
const SERVER = "http://127.0.0.1:5000";
const TICK_PERIOD_MINUTES = 0.5; // 30 секунд

let cachedBlocked = true;

async function refreshStatus() {
  try {
    const res = await fetch(`${SERVER}/api/status`, { cache: "no-store" });
    if (!res.ok) return;
    const data = await res.json();
    cachedBlocked = !!data.shorts_blocked;
    await chrome.storage.local.set({
      shortsBlocked: cachedBlocked,
      remainingSeconds: data.remaining_seconds,
      lastCheck: Date.now(),
    });
  } catch (e) {
  }
}

async function sendTick(seconds) {
  try {
    const res = await fetch(`${SERVER}/api/tick`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seconds }),
    });
    if (!res.ok) return;
    const data = await res.json();
    cachedBlocked = !!data.shorts_blocked;
    await chrome.storage.local.set({
      shortsBlocked: cachedBlocked,
      remainingSeconds: data.remaining_seconds,
    });
  } catch (e) {
  }
}

function logVisit(url) {
  fetch(`${SERVER}/api/log`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, ts: new Date().toISOString() }),
  }).catch(() => {});
}

function isShortsUrl(urlString) {
  try {
    const u = new URL(urlString);
    return u.hostname.endsWith("youtube.com") && u.pathname.startsWith("/shorts/");
  } catch (e) {
    return false;
  }
}

function isYoutubeUrl(urlString) {
  try {
    const u = new URL(urlString);
    return u.hostname.endsWith("youtube.com");
  } catch (e) {
    return false;
  }
}

function redirectAwayFromShorts(tabId) {
  chrome.tabs.update(tabId, { url: "https://www.youtube.com/?focus_blocked=shorts" });
}

async function handleNavigation(details) {
  if (details.frameId !== 0) return; // только главный фрейм вкладки
  const url = details.url;
  if (!isYoutubeUrl(url)) return;

  logVisit(url);

  if (!isShortsUrl(url)) return;
  if (cachedBlocked) redirectAwayFromShorts(details.tabId);
}

chrome.webNavigation.onCommitted.addListener(handleNavigation);
chrome.webNavigation.onHistoryStateUpdated.addListener(handleNavigation);

async function onTick() {
  let watchingTabId = null;
  try {
    const win = await chrome.windows.getLastFocused({ populate: false });
    if (win && win.focused) {
      const tabs = await chrome.tabs.query({ active: true, windowId: win.id });
      const tab = tabs[0];
      if (tab && tab.url && isShortsUrl(tab.url)) {
        watchingTabId = tab.id;
      }
    }
  } catch (e) {
  }

  if (watchingTabId !== null) {
    await sendTick(TICK_PERIOD_MINUTES * 60);
    if (cachedBlocked) redirectAwayFromShorts(watchingTabId);
  } else {
    await refreshStatus();
  }
}

chrome.alarms.create("focus-tick", { periodInMinutes: TICK_PERIOD_MINUTES });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "focus-tick") onTick();
});

chrome.runtime.onStartup.addListener(refreshStatus);
chrome.runtime.onInstalled.addListener(refreshStatus);
refreshStatus();
