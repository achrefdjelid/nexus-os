"use strict";
// A PDF file of this computer that is opened in a tab goes to our page. Brave's own viewer paints every picture of a movement with the
// processor; PDF.js paints a page once, and from then on the graphics card moves it.
const own = new Set();                                   // tabs that are to keep Brave's own viewer for the next file
const isPdf = u => { try { const l = new URL(u); return l.protocol === "file:" && /\.pdf$/i.test(l.pathname); } catch { return false; } };
const ours = u => chrome.runtime.getURL("web/viewer.html") + "?open=" + encodeURIComponent(u);
chrome.webNavigation.onBeforeNavigate.addListener(e => {
  if (e.frameId !== 0 || !isPdf(e.url) || own.delete(e.tabId)) return;
  chrome.tabs.update(e.tabId, { url: ours(e.url) });
}, { url: [{ schemes: ["file"] }] });
// Files that were opened together with Brave are there before this program listens for the first time.
const catchUp = async () => { for (const t of await chrome.tabs.query({ url: "file:///*" })) if (isPdf(t.url)) chrome.tabs.update(t.id, { url: ours(t.url) }); };
chrome.runtime.onInstalled.addListener(catchUp);
chrome.runtime.onStartup.addListener(catchUp);
chrome.runtime.onMessage.addListener((m, from) => {
  if (from.id === chrome.runtime.id && from.tab && isPdf(m.own)) { own.add(from.tab.id); chrome.tabs.update(from.tab.id, { url: m.own }); }
});
