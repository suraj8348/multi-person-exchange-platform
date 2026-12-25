// Frontend script for CycleSwap (plain JS + JWT auth, no framework)

const TOKEN_KEY = "cycleswap_jwt";
const DEMO_PW = "password123";

const appState = {
  graph: null,
  users: [],
  items: [],
  offers: [],
  exchanges: [],
  selectedCycleId: null,
  currentUser: null,
  token: localStorage.getItem(TOKEN_KEY) || null,
};

function qs(selector) {
  return document.querySelector(selector);
}

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[ch]));
}

function toast(msg, kind = "ok") {
  const box = qs("#toast");
  box.textContent = msg;
  box.className = `toast ${kind}`;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => box.classList.add("hidden"), 3800);
}

async function callApi(url, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (appState.token) {
    headers.Authorization = `Bearer ${appState.token}`;
  }
  const res = await fetch(url, { ...options, headers });
  let body = null;
  try {
    body = await res.json();
  } catch (e) {
    body = null;
  }
  return { ok: res.ok, status: res.status, data: body };
}

function setSession(token, user) {
  appState.token = token;
  appState.currentUser = user;
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
  renderAuthBar();
}

async function loadCurrentUser() {
  if (!appState.token) {
    appState.currentUser = null;
    renderAuthBar();
    return;
  }
  const res = await callApi("/api/auth/me");
  if (res.ok) {
    appState.currentUser = res.data;
  } else {
    setSession(null, null);
  }
  renderAuthBar();
}

async function loginAs(username, password) {
  const res = await callApi("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  if (res.ok) {
    setSession(res.data.access_token, res.data.user);
    toast(`Signed in as ${res.data.user.username} (JWT active).`);
    return true;
  }
  toast(`${res.status}: ${res.data?.detail || "Login failed"}`, "err");
  return false;
}

function renderAuthBar() {
  const dot = qs("#authDot");
  const label = qs("#authLabel");
  const logoutBtn = qs("#btnLogout");
  const select = qs("#demoUserSelect");

  if (appState.currentUser) {
    dot.classList.add("online");
    label.innerHTML = `Signed in as <code>@${escapeHtml(appState.currentUser.username)}</code> (${escapeHtml(appState.currentUser.display_name)})`;
    logoutBtn.classList.remove("hidden");
    select.value = appState.currentUser.username;
  } else {
    dot.classList.remove("online");
    label.textContent = "Not signed in (read-only mode — log in to trade)";
    logoutBtn.classList.add("hidden");
    select.value = "";
  }
}

async function refreshData() {
  const maxLen = qs("#maxCycleSelect").value;
  const [graphRes, usersRes, itemsRes, offersRes, exRes] = await Promise.all([
    callApi(`/api/graph?max_cycle_length=${maxLen}`),
    callApi("/api/users"),
    callApi("/api/items"),
    callApi("/api/offers"),
    callApi("/api/exchanges"),
  ]);

  if (graphRes.ok) appState.graph = graphRes.data;
  if (usersRes.ok) appState.users = usersRes.data;
  if (itemsRes.ok) appState.items = itemsRes.data;
  if (offersRes.ok) appState.offers = offersRes.data;
  if (exRes.ok) appState.exchanges = exRes.data;

  // Pick the first 3-way cycle by default so the main feature stands out
  if (appState.graph) {
    const stillExists = appState.graph.cycles.some((c) => c.cycle_id === appState.selectedCycleId);
    if (!stillExists) {
      const threeWay = appState.graph.cycles.find((c) => c.cycle_length === 3);
      appState.selectedCycleId = threeWay
        ? threeWay.cycle_id
        : (appState.graph.cycles[0] ? appState.graph.cycles[0].cycle_id : null);
    }
  }

  renderStats();
  renderGraph();
  renderCycles();
  renderExchanges();
  renderTables();
  renderSelectOptions();
  renderAuthBar();
}

function renderStats() {
  const s = (appState.graph && appState.graph.stats) || {};
  qs("#statItems").textContent = s.available_items ?? 0;
  qs("#statOffers").textContent = s.open_offers ?? 0;
  qs("#stat2Way").textContent = s.direct_swaps ?? 0;
  qs("#stat3Way").textContent = s.three_way_exchanges ?? 0;
  qs("#statPending").textContent = s.pending_exchanges ?? 0;
  qs("#statCompleted").textContent = s.completed_exchanges ?? 0;
}

function renderGraph() {
  const svg = qs("#graphSvg");
  const emptyMsg = qs("#graphEmpty");
  const nodes = (appState.graph && appState.graph.nodes) || [];
  const edges = (appState.graph && appState.graph.edges) || [];

  if (nodes.length === 0) {
    svg.innerHTML = "";
    emptyMsg.classList.remove("hidden");
    return;
  }
  emptyMsg.classList.add("hidden");

  const activeCycle = appState.graph.cycles.find((c) => c.cycle_id === appState.selectedCycleId);
  const activeOffers = new Set(activeCycle ? activeCycle.offer_ids : []);
  const activeItems = new Set(activeCycle ? activeCycle.item_ids : []);
  const highlight = activeCycle && activeCycle.cycle_length === 2 ? "#2563eb" : "#15803d";

  const cx = 380;
  const cy = 215;
  const rx = nodes.length <= 2 ? 185 : 250;
  const ry = nodes.length <= 2 ? 35 : 148;
  const coords = new Map();

  nodes.forEach((n, i) => {
    const angle = (2 * Math.PI * i) / nodes.length - Math.PI / 2;
    coords.set(n.item_id, {
      x: cx + rx * Math.cos(angle),
      y: cy + ry * Math.sin(angle),
    });
  });

  const markers = `
    <defs>
      <marker id="arr-gray" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto">
        <path d="M0,0 L0,6 L8,3 z" fill="#94a3b8" />
      </marker>
      <marker id="arr-green" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto">
        <path d="M0,0 L0,6 L8,3 z" fill="#15803d" />
      </marker>
      <marker id="arr-blue" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto">
        <path d="M0,0 L0,6 L8,3 z" fill="#2563eb" />
      </marker>
    </defs>
  `;

  const edgeMarkup = edges.map((e) => {
    const p1 = coords.get(e.from_item_id);
    const p2 = coords.get(e.to_item_id);
    if (!p1 || !p2) return "";

    const dx = p2.x - p1.x;
    const dy = p2.y - p1.y;
    const len = Math.hypot(dx, dy) || 1;
    const ux = dx / len;
    const uy = dy / len;

    // Curve slightly so A->B and B->A don't overlap
    const hasReverse = edges.some(
      (other) => other.from_item_id === e.to_item_id && other.to_item_id === e.from_item_id
    );
    const offset = hasReverse ? 28 : 12;
    const mx = (p1.x + p2.x) / 2 + -uy * offset;
    const my = (p1.y + p2.y) / 2 + ux * offset;

    const pad = 42;
    const sx = p1.x + ux * pad;
    const sy = p1.y + uy * pad;
    const ex = p2.x - ux * (pad + 4);
    const ey = p2.y - uy * (pad + 4);

    const on = activeOffers.has(e.offer_id);
    const color = on ? highlight : "#94a3b8";
    const width = on ? 2.8 : 1.5;
    const opacity = !activeCycle || on ? 1 : 0.4;
    const marker = on
      ? (activeCycle.cycle_length === 2 ? "url(#arr-blue)" : "url(#arr-green)")
      : "url(#arr-gray)";

    return `
      <g opacity="${opacity}">
        <path d="M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)}"
              fill="none" stroke="${color}" stroke-width="${width}" marker-end="${marker}" />
        <text x="${mx.toFixed(1)}" y="${(my - 4).toFixed(1)}" text-anchor="middle"
              font-size="11" font-weight="${on ? "700" : "500"}" fill="${on ? "#111827" : "#64748b"}">
          O#${e.offer_id}
        </text>
      </g>
    `;
  }).join("");

  const nodeMarkup = nodes.map((n) => {
    const p = coords.get(n.item_id);
    const on = activeItems.has(n.item_id);
    const label = n.item_title.length > 17 ? n.item_title.slice(0, 16) + "..." : n.item_title;

    return `
      <g transform="translate(${p.x.toFixed(1)}, ${p.y.toFixed(1)})">
        <rect x="-66" y="-27" width="132" height="54" rx="6"
              fill="${on ? "#ffffff" : "#f8fafc"}"
              stroke="${on ? highlight : "#94a3b8"}"
              stroke-width="${on ? 2.4 : 1.2}" />
        <text x="0" y="-5" text-anchor="middle" font-size="12" font-weight="600" fill="#111827">
          ${escapeHtml(label)}
        </text>
        <text x="0" y="13" text-anchor="middle" font-size="11" fill="#4b5563">
          ${escapeHtml(n.owner_username)} (#${n.item_id})
        </text>
      </g>
    `;
  }).join("");

  svg.innerHTML = markers + edgeMarkup + nodeMarkup;
}

function renderCycles() {
  const list = qs("#cyclesList");
  const cycles = (appState.graph && appState.graph.cycles) || [];

  if (cycles.length === 0) {
    list.innerHTML = `<div class="empty">No cycles found right now. Add offers or click Reset Demo.</div>`;
    return;
  }

  list.innerHTML = cycles.map((c) => {
    const active = c.cycle_id === appState.selectedCycleId ? "active" : "";
    const tagCls = c.cycle_length === 2 ? "tag-2" : (c.cycle_length === 3 ? "tag-3" : "tag-n");
    return `
      <div class="cycle-card ${active}" data-cycle-id="${c.cycle_id}">
        <div class="cycle-top">
          <span class="tag ${tagCls}">${c.cycle_length}-way</span>
          <span class="muted">Offers: ${c.offer_ids.map((id) => "#" + id).join(", ")}</span>
        </div>
        <p class="cycle-summary">${escapeHtml(c.summary)}</p>
        <div class="cycle-meta">Items: ${c.item_ids.map((id) => "#" + id).join(", ")}</div>
        <button class="btn btn-success btn-sm btn-propose"
                type="button"
                data-offers='${JSON.stringify(c.offer_ids)}'>
          Propose Exchange
        </button>
      </div>
    `;
  }).join("");

  list.querySelectorAll(".cycle-card").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.closest(".btn-propose")) return;
      appState.selectedCycleId = card.dataset.cycleId;
      renderGraph();
      renderCycles();
    });
  });

  list.querySelectorAll(".btn-propose").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const offerIds = JSON.parse(btn.dataset.offers);
      const res = await callApi("/api/exchanges", {
        method: "POST",
        body: JSON.stringify({
          offer_ids: offerIds,
          auto_confirm_initiator: true,
        }),
      });
      if (res.ok) {
        toast(`Exchange #${res.data.id} created and items locked.`);
        await refreshData();
      } else {
        toast(`${res.status}: ${res.data?.detail || "Could not lock cycle"}`, "err");
      }
    });
  });
}

function formatExpiry(isoStr) {
  if (!isoStr) return "";
  // Backend stores naive UTC timestamps, so append "Z" before comparing to Date.now()
  const target = new Date(isoStr.endsWith("Z") ? isoStr : isoStr + "Z").getTime();
  const diffSec = Math.floor((target - Date.now()) / 1000);
  if (diffSec <= 0) {
    return `<span class="expiry-note expired">Expired - click Clean Expired</span>`;
  }
  const mins = Math.floor(diffSec / 60);
  const secs = diffSec % 60;
  return `<span class="expiry-note">Expires in ${mins}m ${secs}s</span>`;
}

function renderExchanges() {
  const list = qs("#exchangesList");
  if (appState.exchanges.length === 0) {
    list.innerHTML = `<div class="empty">No exchanges yet. Pick a cycle above and click Propose Exchange.</div>`;
    return;
  }

  const meId = appState.currentUser ? appState.currentUser.id : null;

  list.innerHTML = appState.exchanges.map((ex) => {
    const statusTag = `tag-${ex.status.toLowerCase()}`;
    const expiryBadge = ex.status === "PENDING" ? formatExpiry(ex.expires_at) : "";
    const participants = ex.participants.map((p) => {
      const isMe = meId === p.from_user_id;
      let controls = `<span class="muted">${p.confirmed ? "Confirmed" : "Waiting"}</span>`;
      if (ex.status === "PENDING") {
        const confirmBtn = p.confirmed
          ? `<span class="tag tag-completed">Confirmed</span>`
          : `<button class="btn ${isMe ? "btn-success" : "btn-secondary"} btn-sm btn-confirm" data-ex="${ex.id}" type="button">Confirm${isMe ? "" : ` (switch to ${escapeHtml(p.from_username)})`}</button>`;
        controls = `
          <div class="part-actions">
            ${confirmBtn}
            ${isMe ? `
              <button class="btn btn-outline-danger btn-sm btn-cancel-ex" data-ex="${ex.id}" data-withdraw="false" type="button">Cancel</button>
              <button class="btn btn-danger btn-sm btn-cancel-ex" data-ex="${ex.id}" data-withdraw="true" type="button">Withdraw</button>
            ` : ""}
          </div>
        `;
      }
      return `
        <div class="part-box">
          <strong>${escapeHtml(p.from_username)} &rarr; ${escapeHtml(p.to_username)}${isMe ? " (you)" : ""}</strong>
          <span>Gives: ${escapeHtml(p.item_title)} (#${p.item_id}, O#${p.offer_id})</span>
          ${controls}
        </div>
      `;
    }).join("");

    const logs = (ex.events || []).slice(-5).map((ev) =>
      `<div><code>${escapeHtml(ev.event_type)}</code> ${escapeHtml(ev.detail)}</div>`
    ).join("");

    return `
      <div class="exchange-card">
        <div class="exchange-head">
          <div>
            <strong>Exchange #${ex.id}</strong>
            <span class="tag ${ex.cycle_length === 2 ? "tag-2" : "tag-3"}">${ex.cycle_length}-way</span>
            <span class="tag ${statusTag}">${ex.status}</span>
            ${expiryBadge}
          </div>
          <span class="muted">version ${ex.version}</span>
        </div>
        <div class="part-grid">${participants}</div>
        ${logs ? `<div class="audit-list">${logs}</div>` : ""}
      </div>
    `;
  }).join("");

  list.querySelectorAll(".btn-confirm").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const res = await callApi(`/api/exchanges/${btn.dataset.ex}/confirm`, { method: "POST" });
      if (res.ok) {
        const msg = res.data.status === "COMPLETED"
          ? `Exchange #${res.data.id} completed. Ownership updated.`
          : `Confirmed exchange #${res.data.id}.`;
        toast(msg);
        await refreshData();
      } else {
        toast(`${res.status}: ${res.data?.detail || "Error"}`, "err");
      }
    });
  });

  list.querySelectorAll(".btn-cancel-ex").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const withdraw = btn.dataset.withdraw === "true";
      const res = await callApi(`/api/exchanges/${btn.dataset.ex}/cancel`, {
        method: "POST",
        body: JSON.stringify({
          reason: withdraw ? "User withdrew their offer" : "Cancelled from UI",
          withdraw_offer: withdraw,
        }),
      });
      if (res.ok) {
        toast(`Exchange #${res.data.id} cancelled.`);
        await refreshData();
      } else {
        toast(`${res.status}: ${res.data?.detail || "Error"}`, "err");
      }
    });
  });
}

function renderTables() {
  qs("#itemsTableBody").innerHTML = appState.items.map((item) => `
    <tr>
      <td>#${item.id}</td>
      <td>${escapeHtml(item.title)}</td>
      <td>${escapeHtml(item.owner_username)}</td>
      <td><span class="tag tag-${item.status.toLowerCase()}">${item.status}</span></td>
      <td>v${item.version}</td>
    </tr>
  `).join("");

  qs("#offersTableBody").innerHTML = appState.offers.map((offer) => `
    <tr>
      <td>#${offer.id}</td>
      <td>${escapeHtml(offer.username)}: ${escapeHtml(offer.offered_item_title)}</td>
      <td>${escapeHtml(offer.requested_item_title)} (${escapeHtml(offer.requested_item_owner_username)})</td>
      <td><span class="tag tag-${offer.status.toLowerCase()}">${offer.status}</span></td>
      <td>
        ${offer.status === "OPEN"
          ? `<button class="btn btn-outline-danger btn-sm btn-cancel-offer" data-id="${offer.id}" type="button">Cancel</button>`
          : "-"}
      </td>
    </tr>
  `).join("");

  document.querySelectorAll(".btn-cancel-offer").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const res = await callApi(`/api/offers/${btn.dataset.id}/cancel`, { method: "POST" });
      if (res.ok) {
        toast(`Offer #${btn.dataset.id} cancelled.`);
        await refreshData();
      } else {
        toast(`${res.status}: ${res.data?.detail || "Error"}`, "err");
      }
    });
  });
}

function renderSelectOptions() {
  const demoOpts = [`<option value="">Switch...</option>`].concat(
    appState.users.map((u) => `<option value="${escapeHtml(u.username)}">${escapeHtml(u.username)}</option>`)
  );
  qs("#demoUserSelect").innerHTML = demoOpts.join("");

  const itemOpts = appState.items
    .filter((i) => i.status === "AVAILABLE")
    .map((i) => `<option value="${i.id}">#${i.id} ${escapeHtml(i.title)} (${escapeHtml(i.owner_username)})</option>`)
    .join("");
  qs("#offeredItemSelect").innerHTML = itemOpts;
  qs("#requestedItemSelect").innerHTML = itemOpts;
}

async function testConcurrentRequests() {
  const cycles = (appState.graph && appState.graph.cycles) || [];
  if (cycles.length === 0) {
    toast("No open cycles to test. Click Reset Demo first.", "err");
    return;
  }
  if (!appState.token) {
    toast("Please sign in first (e.g. pick alice in Demo user).", "err");
    return;
  }
  const target = cycles.find((c) => c.cycle_id === appState.selectedCycleId) || cycles[0];
  const payload = { offer_ids: target.offer_ids, auto_confirm_initiator: true };

  // Fire 3 identical authenticated requests at the same time to check locking
  const responses = await Promise.all([1, 2, 3].map(() =>
    callApi("/api/exchanges", { method: "POST", body: JSON.stringify(payload) })
  ));

  const created = responses.filter((r) => r.status === 201).length;
  const conflicts = responses.filter((r) => r.status === 409).length;
  const notice = qs("#raceResult");
  notice.classList.remove("hidden");
  notice.innerHTML =
    `Sent 3 parallel POSTs: ` +
    responses.map((r, i) => `#${i + 1} -> <code>${r.status}</code>`).join(", ") +
    `. Locked: <strong>${created}</strong>, rejected (409 conflict): <strong>${conflicts}</strong>.`;

  toast(`Done: ${created} succeeded, ${conflicts} got 409.`);
  await refreshData();
}

function setupEvents() {
  qs("#maxCycleSelect").addEventListener("change", refreshData);
  qs("#btnRefresh").addEventListener("click", refreshData);
  qs("#btnRaceTest").addEventListener("click", testConcurrentRequests);

  qs("#formQuickLogin").addEventListener("submit", async (e) => {
    e.preventDefault();
    const ok = await loginAs(qs("#loginUsername").value, qs("#loginPassword").value);
    if (ok) await refreshData();
  });

  qs("#demoUserSelect").addEventListener("change", async (e) => {
    if (!e.target.value) return;
    qs("#loginUsername").value = e.target.value;
    qs("#loginPassword").value = DEMO_PW;
    const ok = await loginAs(e.target.value, DEMO_PW);
    if (ok) await refreshData();
  });

  qs("#btnLogout").addEventListener("click", () => {
    setSession(null, null);
    toast("Signed out.");
    renderExchanges();
  });

  qs("#btnExpireStale").addEventListener("click", async () => {
    const res = await callApi("/api/exchanges/expire", { method: "POST" });
    if (res.ok) {
      const n = res.data.expired_count;
      toast(n > 0 ? `Expired ${n} stale exchange(s) and released items.` : "No expired exchanges found.");
      await refreshData();
    } else {
      toast("Could not run expiry cleanup.", "err");
    }
  });

  qs("#btnResetDemo").addEventListener("click", async () => {
    const res = await callApi("/api/demo/reset", { method: "POST" });
    if (res.ok) {
      setSession(null, null);
      qs("#raceResult").classList.add("hidden");
      toast("Demo data reset. Sign in to trade (demo password: password123).");
      await refreshData();
    } else {
      toast("Reset failed or is disabled.", "err");
    }
  });

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      tab.classList.add("active");
      qs(`#tab-${tab.dataset.tab}`).classList.add("active");
    });
  });

  qs("#formUser").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const res = await callApi("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(Object.fromEntries(fd.entries())),
    });
    if (res.ok) {
      e.target.reset();
      setSession(res.data.access_token, res.data.user);
      toast(`Registered and signed in as ${res.data.user.username}`);
      await refreshData();
    } else {
      toast(`${res.status}: ${res.data?.detail || "Error"}`, "err");
    }
  });

  qs("#formItem").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const res = await callApi("/api/items", {
      method: "POST",
      body: JSON.stringify({
        title: fd.get("title"),
        category: fd.get("category"),
        estimated_value: Number(fd.get("estimated_value")),
      }),
    });
    if (res.ok) {
      e.target.reset();
      toast(`Added item "${res.data.title}"`);
      await refreshData();
    } else {
      toast(`${res.status}: ${res.data?.detail || "Error"}`, "err");
    }
  });

  qs("#formOffer").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const res = await callApi("/api/offers", {
      method: "POST",
      body: JSON.stringify({
        offered_item_id: Number(fd.get("offered_item_id")),
        requested_item_id: Number(fd.get("requested_item_id")),
        note: fd.get("note") || "",
      }),
    });
    if (res.ok) {
      e.target.reset();
      toast(`Offer #${res.data.id} created`);
      await refreshData();
    } else {
      toast(`${res.status}: ${res.data?.detail || "Error"}`, "err");
    }
  });
}

setupEvents();
loadCurrentUser().then(refreshData);
