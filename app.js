"use strict";

const STATUS = {
  operational: { label: "Operational", icon: "✓", rank: 0 },
  unknown:     { label: "Unknown",     icon: "?", rank: 1 },
  degraded:    { label: "Degraded",    icon: "!", rank: 2 },
  outage:      { label: "Outage",      icon: "✕", rank: 3 },
};
const POLL_MS = 60_000;
const STALE_MIN = 30; // cron is every 10 min; beyond this the data is suspect

let lastDoc = null;

const $ = (id) => document.getElementById(id);
const norm = (s) => (STATUS[s] ? s : "unknown");

// All data is written with textContent -- never innerHTML -- so upstream text
// cannot inject markup.
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

function safeUrl(u) {
  try {
    const url = new URL(u);
    return url.protocol === "https:" ? url.href : null;
  } catch { return null; }
}

function worst(statuses) {
  return statuses.reduce((a, b) => (STATUS[b].rank > STATUS[a].rank ? b : a), "operational");
}

function ago(date) {
  const s = Math.max(0, Math.round((Date.now() - date.getTime()) / 1000));
  if (s < 60) return "just now";
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.floor(m / 60);
  return h < 24 ? `${h} h ago` : `${Math.floor(h / 24)} d ago`;
}

function badge(status) {
  const st = norm(status);
  const b = el("span", `badge s-${st}`);
  b.append(el("span", null, STATUS[st].icon), el("span", null, STATUS[st].label));
  return b;
}

function renderOverall(services) {
  const statuses = services.map((s) => norm(s.status));
  const st = statuses.length ? worst(statuses) : "unknown";
  const count = (k) => statuses.filter((s) => s === k).length;
  const box = $("overall");
  box.className = `overall s-${st}`;
  const icon = box.querySelector(".overall-icon");
  icon.textContent = STATUS[st].icon;

  const title = {
    operational: "All systems operational",
    degraded: "Some services are degraded",
    outage: "Service outage detected",
    unknown: "Status unavailable",
  }[st];
  $("overall-title").textContent = title;

  const parts = [];
  for (const k of ["outage", "degraded", "unknown", "operational"]) {
    if (count(k)) parts.push(`${count(k)} ${STATUS[k].label.toLowerCase()}`);
  }
  $("overall-sub").textContent = `${statuses.length} services: ${parts.join(" · ")}`;
}

function renderIncident(inc) {
  const li = el("li", `incident i-${inc.impact || "none"}`);
  const head = el("div");
  head.append(el("span", "tag", inc.kind === "maintenance" ? "Maintenance" : "Incident"),
              document.createTextNode(" "));
  const link = inc.url && safeUrl(inc.url);
  if (link) {
    const a = el("a", "t", inc.name);
    a.href = link; a.target = "_blank"; a.rel = "noopener noreferrer";
    head.append(a);
  } else {
    head.append(el("span", "t", inc.name));
  }
  li.append(head);
  const bits = [inc.status && inc.status.replace(/_/g, " "),
                inc.updatedAt && `updated ${ago(new Date(inc.updatedAt))}`].filter(Boolean);
  if (bits.length) li.append(el("div", "muted", bits.join(" · ")));
  if (inc.latest) li.append(el("p", null, inc.latest));
  return li;
}

function renderCard(svc) {
  const st = norm(svc.status);
  const card = el("article", `card s-${st}`);

  const head = el("div", "card-head");
  const h2 = el("h2");
  const link = svc.url && safeUrl(svc.url);
  if (link) {
    const a = el("a", null, svc.name);
    a.href = link; a.target = "_blank"; a.rel = "noopener noreferrer";
    h2.append(a);
  } else { h2.textContent = svc.name; }
  head.append(h2, badge(st));
  card.append(head, el("p", "summary", svc.summary || ""));

  const when = svc.updatedAt ? new Date(svc.updatedAt) : null;
  if (when && !isNaN(when)) {
    const u = el("div", "updated muted", `Provider updated ${ago(when)}`);
    u.title = when.toLocaleString();
    card.append(u);
  }
  if (svc.error) card.append(el("div", "errline muted", `Fetch issue: ${svc.error}`));

  const incidents = Array.isArray(svc.incidents) ? svc.incidents : [];
  if (incidents.length) {
    const ul = el("ul", "incidents");
    incidents.forEach((i) => ul.append(renderIncident(i)));
    card.append(ul);
  }

  const comps = Array.isArray(svc.components) ? svc.components : [];
  if (comps.length) {
    const bad = comps.filter((c) => norm(c.status) !== "operational").length;
    const d = el("details");
    d.open = bad > 0;
    d.append(el("summary", null,
      bad ? `Components (${bad} of ${comps.length} affected)` : `Components (${comps.length})`));
    const ul = el("ul", "comps");
    for (const c of comps) {
      const cs = norm(c.status);
      const li = el("li");
      const right = el("span", "comp-status");
      right.append(el("span", `dot s-${cs}`), document.createTextNode(STATUS[cs].label));
      li.append(el("span", null, c.name), right);
      ul.append(li);
    }
    d.append(ul);
    card.append(d);
  }
  return card;
}

function renderMeta() {
  if (!lastDoc) return;
  const when = new Date(lastDoc.lastUpdated);
  const box = $("last-checked");
  if (isNaN(when)) { box.textContent = "Last checked: unknown"; return; }
  box.textContent = `Last checked ${ago(when)} (${when.toLocaleString()})`;
  const stale = (Date.now() - when.getTime()) / 60000 > STALE_MIN;
  const n = $("notice");
  n.hidden = !stale;
  if (stale) {
    n.textContent = `Data is more than ${STALE_MIN} minutes old - the polling workflow may be delayed or paused.`;
  }
}

function render(doc) {
  if (!doc || !Array.isArray(doc.services)) throw new Error("status.json has no services array");
  lastDoc = doc;
  renderOverall(doc.services);
  const cards = $("cards");
  cards.replaceChildren(...doc.services.map(renderCard));
  renderMeta();
}

async function load() {
  const btn = $("refresh");
  btn.disabled = true;
  try {
    const res = await fetch(`status.json?t=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    render(await res.json());
  } catch (err) {
    const n = $("notice");
    n.hidden = false;
    n.textContent = `Could not load status.json (${err.message}).` +
      (lastDoc ? " Showing last known data." : "");
    if (!lastDoc) {
      $("overall-title").textContent = "Status unavailable";
      $("overall-sub").textContent = "";
    }
  } finally {
    btn.disabled = false;
  }
}

$("refresh").addEventListener("click", load);
document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });
setInterval(load, POLL_MS);
setInterval(renderMeta, 30_000);
load();
