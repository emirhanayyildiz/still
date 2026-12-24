// The pause screen. Counts attempts per site per day in extension storage (local only).
const PAUSE_SECONDS = 8;

const params = new URLSearchParams(location.search);
const to = params.get("to") || "";
const site = params.get("site") || "";
const today = new Date().toISOString().slice(0, 10);

const go = document.getElementById("go");
const leave = document.getElementById("leave");
document.getElementById("what").textContent = `You're about to open ${site}.`;

async function bump(field) {
  const key = `stats:${today}`;
  const all = (await browser.storage.local.get(key))[key] || {};
  const s = all[site] || { attempts: 0, dismissed: 0 };
  s[field] += 1;
  all[site] = s;
  await browser.storage.local.set({ [key]: all });
  return s;
}

bump("attempts").then((s) => {
  const kept = s.dismissed ? ` You've walked away ${s.dismissed} time${s.dismissed > 1 ? "s" : ""}.` : "";
  document.getElementById("count").textContent =
    `Attempt ${s.attempts} today.${kept}`;
});

let left = PAUSE_SECONDS;
go.textContent = `Continue in ${left}s`;
const timer = setInterval(() => {
  left -= 1;
  if (left > 0) {
    go.textContent = `Continue in ${left}s`;
  } else {
    clearInterval(timer);
    go.disabled = false;
    go.textContent = `Continue to ${site} (unlocks 15 min)`;
  }
}, 1000);

leave.addEventListener("click", async () => {
  await bump("dismissed");
  if (history.length > 1) {
    history.back();
  } else {
    const tab = await browser.tabs.getCurrent();
    browser.tabs.remove(tab.id);
  }
});

go.addEventListener("click", async () => {
  await browser.runtime.sendMessage({ type: "unlock", site });
  location.replace(to);
});
