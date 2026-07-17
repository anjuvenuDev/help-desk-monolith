let USERS = {};
let AGENTS = [];
let TRANSITIONS = {};
let PRIORITY_HOURS = {};
let state = { role: "customer", tickets: [] };
let selectedTicketId = "";

const PRIORITY_WEIGHT = { urgent: 4, high: 3, medium: 2, low: 1 };

const initialParams = new URLSearchParams(window.location.search);

const elements = {
  roleTabs: document.querySelectorAll(".role-tab"),
  roleSummary: document.querySelector("#roleSummary"),
  navItems: document.querySelectorAll(".nav-item"),
  views: {
    dashboard: document.querySelector("#dashboardView"),
    tickets: document.querySelector("#ticketsView"),
    new: document.querySelector("#newView")
  },
  metricsGrid: document.querySelector("#metricsGrid"),
  slaList: document.querySelector("#slaList"),
  slaCount: document.querySelector("#slaCount"),
  activityFeed: document.querySelector("#activityFeed"),
  ticketList: document.querySelector("#ticketList"),
  ticketDetail: document.querySelector("#ticketDetail"),
  ticketForm: document.querySelector("#ticketForm"),
  formNotice: document.querySelector("#formNotice"),
  searchInput: document.querySelector("#searchInput"),
  statusFilter: document.querySelector("#statusFilter"),
  priorityFilter: document.querySelector("#priorityFilter"),
  resetDemo: document.querySelector("#resetDemo"),
  exportState: document.querySelector("#exportState"),
  toast: document.querySelector("#toast")
};

boot();

async function boot() {
  bindShellEvents();
  showLoading();
  await loadApplicationState();
  if (USERS[initialParams.get("role")]) {
    await setRole(initialParams.get("role"), false);
  }
  selectedTicketId = initialParams.get("ticket") || state.tickets[0]?.id || "";
  render();
  switchView(initialParams.get("view") || "dashboard");
}

function bindShellEvents() {
  elements.roleTabs.forEach((button) => {
    button.addEventListener("click", () => setRole(button.dataset.role));
  });

  elements.navItems.forEach((button) => {
    button.addEventListener("click", () => switchView(button.dataset.view));
  });

  elements.searchInput.addEventListener("input", renderTickets);
  elements.statusFilter.addEventListener("change", renderTickets);
  elements.priorityFilter.addEventListener("change", renderTickets);
  elements.resetDemo.addEventListener("click", resetDemoData);
  elements.exportState.addEventListener("click", () => {
    window.location.href = "/api/export";
  });
  elements.ticketForm.addEventListener("submit", createTicket);
}

async function loadApplicationState() {
  const payload = await apiGet("/api/state");
  applyPayload(payload);
}

function applyPayload(payload) {
  USERS = payload.users;
  AGENTS = payload.agents;
  TRANSITIONS = payload.transitions;
  PRIORITY_HOURS = payload.priorityHours;
  state = payload.state;
  if (!state.tickets.some((ticket) => ticket.id === selectedTicketId)) {
    selectedTicketId = state.tickets[0]?.id || "";
  }
}

function showLoading() {
  elements.metricsGrid.innerHTML = `<div class="empty-state">Loading service desk data...</div>`;
  elements.ticketList.innerHTML = "";
  elements.ticketDetail.innerHTML = "";
}

function render() {
  elements.roleTabs.forEach((button) => {
    button.classList.toggle("active", button.dataset.role === state.role);
  });
  elements.roleSummary.textContent = USERS[state.role]?.summary || "";
  syncTicketFormForRole();

  renderDashboard();
  renderTickets();
}

function switchView(viewName) {
  elements.navItems.forEach((item) => item.classList.toggle("active", item.dataset.view === viewName));
  Object.entries(elements.views).forEach(([name, view]) => {
    view.classList.toggle("active-view", name === viewName);
  });
}

function renderDashboard() {
  const active = state.tickets.filter((ticket) => ticket.status !== "closed");
  const breached = state.tickets.filter((ticket) => getSla(ticket).state === "breached");
  const unresolvedUrgent = state.tickets.filter((ticket) => ticket.priority === "urgent" && ticket.status !== "closed");
  const assigned = state.tickets.filter((ticket) => Boolean(ticket.assignedTo));

  const metrics = [
    ["Active workload", active.length, "Tickets still moving through support"],
    ["SLA breached", breached.length, "Requests that need escalation"],
    ["Urgent active", unresolvedUrgent.length, "Highest priority open work"],
    ["Assigned", assigned.length, "Tickets owned by an agent"]
  ];

  elements.metricsGrid.innerHTML = metrics.map(([name, value, help]) => `
    <div class="metric-card">
      <p>${name}</p>
      <h4>${value}</h4>
      <p class="meta-text">${help}</p>
    </div>
  `).join("");

  const risky = [...state.tickets]
    .filter((ticket) => ticket.status !== "closed")
    .sort(compareByRisk)
    .slice(0, 5);

  elements.slaCount.textContent = `${risky.length} active`;
  elements.slaList.innerHTML = risky.length ? risky.map((ticket) => {
    const sla = getSla(ticket);
    return `
      <button class="risk-item ticket-card" type="button" data-select="${ticket.id}">
        <div class="risk-title">
          <strong>${ticket.id} - ${escapeHtml(ticket.title)}</strong>
          ${slaBadge(sla)}
        </div>
        <div class="ticket-badges">
          ${priorityBadge(ticket.priority)}
          ${statusBadge(ticket.status)}
        </div>
        <span class="meta-text">${ticket.assignedTo || "Unassigned"} · ${sla.text}</span>
      </button>
    `;
  }).join("") : `<div class="empty-state">No active SLA risk.</div>`;

  elements.slaList.querySelectorAll("[data-select]").forEach((button) => {
    button.addEventListener("click", () => {
      selectedTicketId = button.dataset.select;
      switchView("tickets");
      renderTickets();
    });
  });

  const activities = state.tickets
    .flatMap((ticket) => ticket.history.map((entry) => ({ ...entry, ticketId: ticket.id, title: ticket.title })))
    .sort((a, b) => new Date(b.at) - new Date(a.at))
    .slice(0, 8);

  elements.activityFeed.innerHTML = activities.length ? activities.map((entry) => `
    <div class="activity-item">
      <strong>${escapeHtml(entry.ticketId)} · ${escapeHtml(entry.message)}</strong>
      <p>${escapeHtml(entry.by)} · ${formatRelative(entry.at)}</p>
    </div>
  `).join("") : `<div class="empty-state">No activity yet.</div>`;
}

function renderTickets() {
  const tickets = getVisibleTickets();
  if (!tickets.some((ticket) => ticket.id === selectedTicketId)) {
    selectedTicketId = tickets[0]?.id || "";
  }

  elements.ticketList.innerHTML = tickets.length ? tickets.map((ticket) => {
    const sla = getSla(ticket);
    return `
      <button class="ticket-card ${ticket.id === selectedTicketId ? "active" : ""}" type="button" data-select="${ticket.id}">
        <div class="ticket-title-row">
          <span class="meta-text">${ticket.id}</span>
          ${slaBadge(sla)}
        </div>
        <h4>${escapeHtml(ticket.title)}</h4>
        <p>${escapeHtml(ticket.customer)} · ${escapeHtml(ticket.category)}</p>
        <div class="ticket-badges">
          ${priorityBadge(ticket.priority)}
          ${statusBadge(ticket.status)}
        </div>
      </button>
    `;
  }).join("") : `<div class="empty-state">No tickets match the current filters.</div>`;

  elements.ticketList.querySelectorAll("[data-select]").forEach((button) => {
    button.addEventListener("click", () => {
      selectedTicketId = button.dataset.select;
      renderTickets();
    });
  });

  renderTicketDetail(state.tickets.find((ticket) => ticket.id === selectedTicketId));
}

function renderTicketDetail(ticket) {
  if (!ticket) {
    elements.ticketDetail.innerHTML = `<div class="empty-state">Select a ticket to inspect ownership, workflow, comments, and audit history.</div>`;
    return;
  }

  const sla = getSla(ticket);
  const nextStatuses = allowedTransitions(ticket);
  const canAssignTicket = canAssign(ticket);
  const canCommentTicket = canComment(ticket);
  const canDeleteTicket = canDelete();

  elements.ticketDetail.innerHTML = `
    <div class="detail-header">
      <div>
        <p class="eyebrow">${ticket.id} · ${escapeHtml(ticket.category)}</p>
        <h3>${escapeHtml(ticket.title)}</h3>
        <div class="detail-meta">
          ${priorityBadge(ticket.priority)}
          ${statusBadge(ticket.status)}
          ${slaBadge(sla)}
          <span class="meta-text">Created ${formatRelative(ticket.createdAt)}</span>
        </div>
      </div>
      <div class="detail-actions">
        ${nextStatuses.map((status) => `<button class="state-button" data-status="${status}" type="button">${label(status)}</button>`).join("")}
        ${canDeleteTicket ? `<button class="danger-button" id="deleteTicketButton" type="button">Delete</button>` : ""}
      </div>
    </div>

    <p class="detail-copy">${escapeHtml(ticket.description)}</p>

    <section class="detail-section">
      <h4>Ownership</h4>
      <div class="assignment-row">
        <span class="meta-text">Current owner:</span>
        <strong>${ticket.assignedTo || "Unassigned"}</strong>
      </div>
      ${canAssignTicket ? `
        <div class="assignment-row">
          <select id="agentSelect" aria-label="Assign ticket to agent">
            <option value="">Unassigned</option>
            ${AGENTS.map((agent) => `<option value="${agent}" ${ticket.assignedTo === agent ? "selected" : ""}>${agent}</option>`).join("")}
          </select>
          <button id="assignButton" class="secondary-button" type="button">Update owner</button>
        </div>
      ` : `<p class="meta-text">This role cannot change ownership for the current ticket state.</p>`}
    </section>

    <section class="detail-section">
      <h4>Conversation</h4>
      <div class="comment-list">
        ${ticket.comments.length ? ticket.comments.map((entry) => `
          <div class="comment">
            <div class="comment-header">
              <strong>${escapeHtml(entry.by)} · ${label(entry.role)}</strong>
              <span class="meta-text">${formatRelative(entry.at)}</span>
            </div>
            <p>${escapeHtml(entry.message)}</p>
          </div>
        `).join("") : `<p class="meta-text">No comments yet.</p>`}
      </div>
      ${canCommentTicket ? `
        <form id="commentForm" class="comment-form">
          <textarea name="message" rows="3" placeholder="Add a clear customer-facing update or internal note" required></textarea>
          <button class="primary-button" type="submit">Add comment</button>
        </form>
      ` : `<p class="meta-text">Comments are locked for this role and ticket state.</p>`}
    </section>

    <section class="detail-section">
      <h4>Audit history</h4>
      <div class="history-list">
        ${ticket.history.slice().reverse().map((entry) => `
          <div class="history-row">
            <p><strong>${escapeHtml(entry.message)}</strong><span>${escapeHtml(entry.by)}</span></p>
            <span class="meta-text">${formatRelative(entry.at)}</span>
          </div>
        `).join("")}
      </div>
    </section>
  `;

  elements.ticketDetail.querySelectorAll("[data-status]").forEach((button) => {
    button.addEventListener("click", () => transitionTicket(ticket.id, button.dataset.status));
  });

  elements.ticketDetail.querySelector("#assignButton")?.addEventListener("click", () => {
    const value = elements.ticketDetail.querySelector("#agentSelect").value;
    assignTicket(ticket.id, value);
  });

  elements.ticketDetail.querySelector("#commentForm")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formData = new FormData(event.currentTarget);
    await addComment(ticket.id, String(formData.get("message")).trim());
    event.currentTarget.reset();
  });

  elements.ticketDetail.querySelector("#deleteTicketButton")?.addEventListener("click", () => deleteTicket(ticket.id));
}

function getVisibleTickets() {
  const query = elements.searchInput.value.trim().toLowerCase();
  const status = elements.statusFilter.value;
  const priority = elements.priorityFilter.value;

  return [...state.tickets]
    .filter((ticket) => {
      const roleAllows = state.role !== "customer" || ticket.customer === USERS.customer.name;
      const matchesQuery = !query || [ticket.id, ticket.title, ticket.customer, ticket.assignedTo, ticket.category].join(" ").toLowerCase().includes(query);
      const matchesStatus = status === "all" || ticket.status === status;
      const matchesPriority = priority === "all" || ticket.priority === priority;
      return roleAllows && matchesQuery && matchesStatus && matchesPriority;
    })
    .sort(compareByRisk);
}

function allowedTransitions(ticket) {
  const allowed = TRANSITIONS[state.role]?.[ticket.status] || [];
  if (state.role === "customer" && ticket.customer !== USERS.customer.name) return [];
  if (state.role === "agent" && isAgentOwned(ticket) && ticket.assignedTo !== USERS.agent.name) return [];
  if (state.role === "agent" && ticket.status === "open" && !isAgentOwned(ticket)) return ["in progress"];
  return allowed;
}

function canAssign(ticket) {
  if (state.role === "supervisor") return ticket.status !== "closed";
  if (state.role === "agent") return ticket.status === "open" && (!isAgentOwned(ticket) || ticket.assignedTo === USERS.agent.name);
  return false;
}

function canComment(ticket) {
  if (ticket.status === "closed") return state.role === "supervisor";
  if (state.role === "customer") return ticket.customer === USERS.customer.name;
  if (state.role === "agent") return !isAgentOwned(ticket) || ticket.assignedTo === USERS.agent.name;
  return true;
}

function isAgentOwned(ticket) {
  return AGENTS.includes(ticket.assignedTo);
}

function canDelete() {
  return state.role === "supervisor";
}

function syncTicketFormForRole() {
  const requester = elements.ticketForm.elements.customer;
  if (!requester || !USERS.customer) return;
  if (state.role === "customer") {
    requester.value = USERS.customer.name;
    requester.readOnly = true;
    requester.setAttribute("aria-readonly", "true");
  } else {
    requester.readOnly = false;
    requester.removeAttribute("aria-readonly");
  }
}

async function setRole(role, announce = true) {
  try {
    const payload = await apiPost("/api/role", { role });
    applyPayload(payload);
    render();
    if (announce) toast(`Role changed to ${label(role)}.`);
  } catch (error) {
    toast(error.message);
  }
}

async function transitionTicket(ticketId, nextStatus) {
  try {
    const payload = await apiPatch(`/api/tickets/${ticketId}/status`, { role: state.role, status: nextStatus });
    applyPayload(payload);
    selectedTicketId = ticketId;
    render();
    toast(`Ticket ${ticketId} moved to ${label(nextStatus)}.`);
  } catch (error) {
    toast(error.message);
  }
}

async function assignTicket(ticketId, agent) {
  try {
    const payload = await apiPatch(`/api/tickets/${ticketId}/assignment`, { role: state.role, assignedTo: agent });
    applyPayload(payload);
    selectedTicketId = ticketId;
    render();
    toast(agent ? `Ticket assigned to ${agent}.` : "Ticket is now unassigned.");
  } catch (error) {
    toast(error.message);
  }
}

async function addComment(ticketId, message) {
  if (!message) return;
  try {
    const payload = await apiPost(`/api/tickets/${ticketId}/comments`, { role: state.role, message });
    applyPayload(payload);
    selectedTicketId = ticketId;
    render();
    toast("Comment added.");
  } catch (error) {
    toast(error.message);
  }
}

async function createTicket(event) {
  event.preventDefault();
  syncTicketFormForRole();
  const formData = new FormData(elements.ticketForm);
  const request = {
    role: state.role,
    title: String(formData.get("title")).trim(),
    customer: String(formData.get("customer")).trim(),
    category: String(formData.get("category")),
    priority: String(formData.get("priority")),
    description: String(formData.get("description")).trim()
  };

  try {
    const payload = await apiPost("/api/tickets", request);
    applyPayload(payload);
    selectedTicketId = payload.ticket.id;
    elements.ticketForm.reset();
    render();
    switchView("tickets");
    toast(`${payload.ticket.id} created.`);
    elements.formNotice.textContent = `${payload.ticket.id} created and selected.`;
  } catch (error) {
    toast(error.message);
  }
}

async function deleteTicket(ticketId) {
  if (!window.confirm(`Delete ${ticketId}? This removes the ticket from the workspace.`)) return;
  try {
    const payload = await apiDelete(`/api/tickets/${ticketId}`, { role: state.role });
    applyPayload(payload);
    selectedTicketId = state.tickets[0]?.id || "";
    render();
    toast(`${ticketId} deleted.`);
  } catch (error) {
    toast(error.message);
  }
}

async function resetDemoData() {
  try {
    const payload = await apiPost("/api/reset", {});
    applyPayload(payload);
    selectedTicketId = state.tickets[0]?.id || "";
    render();
    switchView("dashboard");
    toast("Demo data reset.");
  } catch (error) {
    toast(error.message);
  }
}

function getSla(ticket) {
  if (ticket.status === "closed") return { state: "closed", text: "SLA stopped" };

  const dueAt = new Date(new Date(ticket.createdAt).getTime() + PRIORITY_HOURS[ticket.priority] * 60 * 60 * 1000);
  const remainingMs = dueAt - new Date();
  const remainingHours = remainingMs / 36e5;

  if (remainingHours <= 0) return { state: "breached", text: `${Math.abs(remainingHours).toFixed(1)}h overdue` };
  if (remainingHours <= Math.max(2, PRIORITY_HOURS[ticket.priority] * 0.25)) return { state: "risk", text: `${remainingHours.toFixed(1)}h left` };
  return { state: "healthy", text: `${remainingHours.toFixed(1)}h left` };
}

function compareByRisk(a, b) {
  const stateWeight = { breached: 3, risk: 2, healthy: 1, closed: 0 };
  const slaDiff = stateWeight[getSla(b).state] - stateWeight[getSla(a).state];
  if (slaDiff) return slaDiff;
  const priorityDiff = PRIORITY_WEIGHT[b.priority] - PRIORITY_WEIGHT[a.priority];
  if (priorityDiff) return priorityDiff;
  return new Date(b.updatedAt) - new Date(a.updatedAt);
}

function statusBadge(status) {
  return `<span class="badge badge-${status.replace(" ", "-")}">${label(status)}</span>`;
}

function priorityBadge(priority) {
  return `<span class="badge priority-${priority}">${label(priority)}</span>`;
}

function slaBadge(sla) {
  if (sla.state === "breached") return `<span class="badge sla-breached">SLA breached</span>`;
  if (sla.state === "risk") return `<span class="badge sla-risk">SLA risk</span>`;
  return `<span class="badge">SLA ${sla.state}</span>`;
}

async function apiGet(path) {
  return request(path);
}

async function apiPost(path, body) {
  return request(path, { method: "POST", body: JSON.stringify(body) });
}

async function apiPatch(path, body) {
  return request(path, { method: "PATCH", body: JSON.stringify(body) });
}

async function apiDelete(path, body) {
  return request(path, { method: "DELETE", body: JSON.stringify(body) });
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.detail || payload.error || "Request failed.");
  }
  return payload;
}

function formatRelative(value) {
  const diffHours = (Date.now() - new Date(value).getTime()) / 36e5;
  if (diffHours < 1) return `${Math.max(1, Math.round(diffHours * 60))}m ago`;
  if (diffHours < 24) return `${diffHours.toFixed(1)}h ago`;
  return `${Math.floor(diffHours / 24)}d ago`;
}

function label(value) {
  return value.replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function toast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add("visible");
  window.clearTimeout(toast.timer);
  toast.timer = window.setTimeout(() => elements.toast.classList.remove("visible"), 2600);
}
