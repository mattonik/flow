// Commands from the film's page server (serve.py), by long poll: Chromium throttles a hidden page's timers, and a web
// app in another column is hidden. report() tells the server what the page did.
const app = location.pathname.split("/")[1]
function report(event, extra) {
  fetch(`/log?app=${app}&event=${event}&extra=${encodeURIComponent(extra || "")}`).catch(() => {})
}
async function control(handle) {
  let seq = 0
  report("loaded", typeof Notification === "undefined" ? "" : Notification.permission)
  for (;;) {
    try {
      const c = await (await fetch(`/control?app=${app}&after=${seq}`)).json()
      if (c.seq > seq) { seq = c.seq; await handle(c) }
    } catch (e) { report("exception", String(e)); await new Promise(r => setTimeout(r, 500)) }
  }
}
