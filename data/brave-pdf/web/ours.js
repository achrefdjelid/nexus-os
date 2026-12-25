"use strict";
const wanted = (() => { try { const u = new URL(new URLSearchParams(location.search).get("open")); return u.protocol === "file:" && /\.pdf$/i.test(u.pathname) ? u.href : ""; } catch { return ""; } })();
document.addEventListener("webviewerloaded", () => {
  const o = window.PDFViewerApplicationOptions;
  o.set("defaultUrl", ""); o.set("isEvalSupported", false); o.set("enableScripting", false); o.set("disablePreferences", true);
  o.set("externalLinkTarget", 2);                        // links leave this tab as it is
});
document.addEventListener("DOMContentLoaded", async () => {
  await new Promise(go => setTimeout(go, 0));
  const app = window.PDFViewerApplication, own = document.getElementById("ownViewer");
  await app.initializedPromise;
  own.addEventListener("click", () => chrome.runtime.sendMessage({ own: wanted }));
  if (!wanted) return;
  const ask = new XMLHttpRequest();
  ask.open("GET", wanted); ask.responseType = "arraybuffer";
  ask.onload = () => { app.setTitleUsingUrl(wanted); app.open(new Uint8Array(ask.response)); };
  ask.onerror = () => chrome.runtime.sendMessage({ own: wanted });       // Brave says what is wrong with the file
  ask.send();
});
