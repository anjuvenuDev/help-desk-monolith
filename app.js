const appState = {
  user: null,
  meta: null,
  tickets: [],
  dashboard: null,
  selectedTicketId: null,
  currentView: "dashboard",
  queueView: "all"
};

const elements = {
  toast: document.querySelector("#toast"),
  loginView: document.querySelector("#loginView"),
  appShell: document.querySelector("#appShell"),
  loginForm: document.querySelector("#loginForm"),
  loginNotice: document.querySelector("#loginNotice"),
  navItems: document.querySelectorAll(".nav-item"),
  queueViews: document.querySelectorAll(".queue-chip"),
  userRoleLabel: document.querySelector("#userRoleLabel"),
  currentUserName: document.querySelector("#currentUserName"),
  currentUserEmail: document.querySelector("#currentUserEmail"),
  logoutButton: document.querySelector("#logoutButton"),
  refreshButton: document.querySelector("#refreshButton"),
  globalSearch: document.querySelector("#globalSearch"),
  viewTitle: document.querySelector("#viewTitle"),
  viewEyebrow: document.querySelector("#viewEyebrow"),
  metricsGrid: document.querySelector("#metricsGrid"),
  slaList: document.querySelector("#slaList"),
  slaCount: document.querySelector("#slaCount"),
  activityList: document.querySelector("#activityList"),
  workloadGrid: document.querySelector("#workloadGrid"),
  statusFilter: document.querySelector("#statusFilter"),
  priorityFilter: document.querySelector("#priorityFilter"),
  ticketCount: document.querySelector("#ticketCount"),
  ticketList: document.querySelector("#ticketList"),
  ticketDetail: document.querySelector("#ticketDetail"),
  ticketForm: document.querySelector("#ticketForm"),
  ticketFormNotice: document.querySelector("#ticketFormNotice"),
  customerField: document.querySelector("#customerField"),
  assigneeField: document.querySelector("#assigneeField"),
  userForm: document.querySelector("#userForm"),
  userTable: document.querySelector("#userTable"),
  seedResetButton: document.querySelector("#seedResetButton")
};

const viewCopy = {
  dashboard: ["Operations", "Dashboard"],
  tickets: ["Case management", "Tickets"],
  newTicket: ["Request intake", "New Ticket"],
  users: ["Access control", "Users"]
};

boot();

async function boot() {
  bindEvents();
  try {
    const payload = await apiGet("/api/me");
    appState.user = payload.user;
    await loadAppData();
    showApplication();
  } catch {
    showLogin();
  }
}

function bindEvents() {
  elements.loginForm.addEventListener("submit", login);
  document.querySelectorAll("[data-demo]").forEach((button) => {
    button.addEventListener("click", () => {
      const [email, password] = button.dataset.demo.split("|");
      elements.loginForm.elements.email.value = email;
      elements.loginForm.elements.password.value = password;
    });
  });
  elements.navItems.forEach((button) => button.addEventListener("click", () => switchView(button.dataset.view)));
  elements.queueViews.forEach((button) => {
    button.addEventListener("click", () => {
      appState.queueView = button.dataset.queue;
      renderTickets();
    });
  });
  elements.logoutButton.addEventListener("click", logout);
  elements.refreshButton.addEventListener("click", refreshCurrentView);
  elements.globalSearch.addEventListener("input", debounce(loadTickets, 180));
  elements.statusFilter.addEventListener("change", loadTickets);
  elements.priorityFilter.addEventListener("change", loadTickets);
  elements.ticketForm.addEventListener("submit", createTicket);
  elements.userForm.addEventListener("submit", createUser);
  elements.seedResetButton.addEventListener("click", resetDemoData);
}

async function login(event) {
  event.preventDefault();
  elements.loginNotice.textContent = "";
  const form = new FormData(elements.loginForm);
  try {
    const payload = await apiPost("/api/auth/login", {
      email: String(form.get("email")).trim(),
      password: String(form.get("password"))
    });
    appState.user = payload.user;
    await loadAppData();
    showApplication();
    toast(`Signed in as ${payload.user.name}.`);
  } catch (error) {
    elements.loginNotice.textContent = error.message;
  }
}

async function logout() {
  await apiPost("/api/auth/logout", {});
  appState.user = null;
  appState.meta = null;
  showLogin();
}

function showLogin() {
  elements.loginView.classList.remove("hidden");
  elements.appShell.classList.add("hidden");
}

function showApplication() {
  elements.loginView.classList.add("hidden");
  elements.appShell.classList.remove("hidden");
  renderShell();
  switchView(appState.currentView);
}

async function loadAppData() {
  await Promise.all([loadDashboard(), loadTickets(false)]);
  if (canViewUsers()) {
    await loadUsers();
  }
}

async function refreshCurrentView() {
  if (appState.currentView === "dashboard") await loadDashboard();
  if (appState.currentView === "tickets") await loadTickets();
  if (appState.currentView === "users") await loadUsers();
  toast("Data refreshed.");
}

function renderShell() {
  elements.userRoleLabel.textContent = `${label(appState.user.role)} workspace`;
  elements.currentUserName.textContent = appState.user.name;
  elements.currentUserEmail.textContent = appState.user.email;
  elements.navItems.forEach((item) => {
    if (item.dataset.view === "users") item.hidden = !canViewUsers();
  });
  if (!canViewUsers() && appState.currentView === "users") appState.currentView = "dashboard";
}

function switchView(viewName) {
  if (viewName === "users" && !canViewUsers()) return;
  appState.currentView = viewName;
  elements.navItems.forEach((item) => item.classList.toggle("active", item.dataset.view === viewName));
  document.querySelectorAll(".view").forEach((view) => view.classList.remove("active-view"));
  document.querySelector(`#${viewName}View`)?.classList.add("active-view");
  const [eyebrow, title] = viewCopy[viewName] || viewCopy.dashboard;
  elements.viewEyebrow.textContent = eyebrow;
  elements.viewTitle.textContent = title;
}

async function loadDashboard() {
  const payload = await apiGet("/api/dashboard");
  appState.dashboard = payload;
  renderDashboard();
}

function renderDashboard() {
  const dashboard = appState.dashboard;
  if (!dashboard) return;
  const metrics = [
    ["Active workload", dashboard.metrics.active, "Open, assigned, and in-progress"],
    ["SLA breached", dashboard.metrics.breached, "Past target response time"],
    ["Unassigned", dashboard.metrics.unassigned, "Waiting for ownership"],
    ["Visible tickets", dashboard.metrics.total, "In your permission scope"]
  ];
  elements.metricsGrid.innerHTML = metrics.map(([name, value, help]) => `
    <article class="metric-card">
      <div>
        <span>${name}</span>
        <strong>${value}</strong>
      </div>
      <p>${help}</p>
    </article>
  `).join("");

  elements.slaCount.textContent = `${dashboard.slaRisk.length} active`;
  elements.slaList.innerHTML = dashboard.slaRisk.length ? dashboard.slaRisk.map((ticket) => `
    <button class="risk-item" type="button" data-ticket-id="${ticket.id}">
      <span>
        <strong>${escapeHtml(ticket.ticketNumber)}</strong>
        ${escapeHtml(ticket.title)}
      </span>
      <span class="badge badge-${ticket.sla.state}">${ticket.sla.text}</span>
    </button>
  `).join("") : `<div class="empty-state">No active SLA risk.</div>`;
  elements.slaList.querySelectorAll("[data-ticket-id]").forEach((button) => {
    button.addEventListener("click", async () => {
      appState.selectedTicketId = Number(button.dataset.ticketId);
      await loadTickets();
      switchView("tickets");
    });
  });

  elements.activityList.innerHTML = dashboard.activity.length ? dashboard.activity.map((entry) => `
    <div class="activity-item">
      <strong>${escapeHtml(entry.ticketNumber)} - ${escapeHtml(entry.message)}</strong>
      <span>${escapeHtml(entry.actor)} · ${formatRelative(entry.createdAt)}</span>
    </div>
  `).join("") : `<div class="empty-state">No activity yet.</div>`;

  elements.workloadGrid.innerHTML = dashboard.workload.length ? dashboard.workload.map((item) => `
    <div class="workload-row">
      <span>${escapeHtml(item.agent.name)}</span>
      <strong>${item.active}</strong>
    </div>
  `).join("") : `<div class="empty-state">No agent workload available.</div>`;
}

async function loadTickets(render = true) {
  const params = new URLSearchParams({
    search: elements.globalSearch.value.trim(),
    status: elements.statusFilter.value || "all",
    priority: elements.priorityFilter.value || "all"
  });
  const payload = await apiGet(`/api/tickets?${params}`);
  appState.tickets = payload.tickets;
  appState.meta = payload.meta;
  hydrateTicketControls();
  if (!appState.tickets.some((ticket) => ticket.id === appState.selectedTicketId)) {
    appState.selectedTicketId = appState.tickets[0]?.id || null;
  }
  if (render) renderTickets();
}

function hydrateTicketControls() {
  if (!appState.meta) return;
  const statusValue = elements.statusFilter.value || "all";
  const priorityValue = elements.priorityFilter.value || "all";
  elements.statusFilter.innerHTML = [
    `<option value="all">All statuses</option>`,
    ...appState.meta.statuses.map((status) => `<option value="${status}">${label(status)}</option>`)
  ].join("");
  elements.priorityFilter.innerHTML = [
    `<option value="all">All priorities</option>`,
    ...appState.meta.priorities.map((priority) => `<option value="${priority}">${label(priority)}</option>`)
  ].join("");
  elements.statusFilter.value = statusValue;
  elements.priorityFilter.value = priorityValue;

  elements.ticketForm.elements.category.innerHTML = appState.meta.categories
    .map((category) => `<option value="${category}">${category}</option>`)
    .join("");
  elements.ticketForm.elements.priority.innerHTML = appState.meta.priorities
    .map((priority) => `<option value="${priority}">${label(priority)} - ${appState.meta.priorityHours[priority]}h</option>`)
    .join("");
  const customers = appState.meta.users.filter((user) => user.role === "customer" && user.isActive);
  const assignees = appState.meta.users.filter((user) => ["agent", "supervisor", "admin"].includes(user.role) && user.isActive);
  elements.ticketForm.elements.customerId.innerHTML = customers.map((user) => `<option value="${user.id}">${escapeHtml(user.name)}</option>`).join("");
  elements.ticketForm.elements.assignedToId.innerHTML = `<option value="">Unassigned</option>${assignees.map((user) => `<option value="${user.id}">${escapeHtml(user.name)}</option>`).join("")}`;
  const customerMode = appState.user.role === "customer";
  elements.customerField.hidden = customerMode;
  elements.assigneeField.hidden = customerMode;
}

function renderTickets() {
  const tickets = queueTickets();
  if (!tickets.some((ticket) => ticket.id === appState.selectedTicketId)) {
    appState.selectedTicketId = tickets[0]?.id || null;
  }
  elements.queueViews.forEach((button) => button.classList.toggle("active", button.dataset.queue === appState.queueView));
  elements.ticketCount.textContent = `${tickets.length} ${tickets.length === 1 ? "ticket" : "tickets"}`;
  elements.ticketList.innerHTML = tickets.length ? tickets.map((ticket) => `
    <button class="ticket-row ${ticket.id === appState.selectedTicketId ? "active" : ""}" data-ticket-id="${ticket.id}" type="button">
      <span class="row-main">
        <span class="row-subject">
          <strong>${escapeHtml(ticket.title)}</strong>
          <span>${escapeHtml(ticket.ticketNumber)}</span>
        </span>
        <span class="row-meta">${escapeHtml(ticket.customer.name)} · ${escapeHtml(ticket.category)} · Updated ${formatRelative(ticket.updatedAt)}</span>
      </span>
      <span class="row-owner">${ticket.assignedTo ? escapeHtml(ticket.assignedTo.name) : "Unassigned"}</span>
      <span class="row-badges">
        <span class="badge priority-${ticket.priority}">${label(ticket.priority)}</span>
        <span class="badge status-${ticket.status.replaceAll(" ", "-")}">${label(ticket.status)}</span>
        <span class="badge badge-${ticket.sla.state}">${ticket.sla.text}</span>
      </span>
    </button>
  `).join("") : `<div class="empty-state">No tickets match the current filters.</div>`;
  elements.ticketList.querySelectorAll("[data-ticket-id]").forEach((button) => {
    button.addEventListener("click", async () => {
      appState.selectedTicketId = Number(button.dataset.ticketId);
      renderTickets();
      await renderTicketDetail();
    });
  });
  renderTicketDetail();
}

async function renderTicketDetail() {
  if (!appState.selectedTicketId) {
    elements.ticketDetail.innerHTML = `<div class="empty-state">Select a ticket to open the workspace.</div>`;
    return;
  }
  const payload = await apiGet(`/api/tickets/${appState.selectedTicketId}`);
  const ticket = payload.ticket;
  appState.meta = payload.meta;
  const transitions = allowedTransitions(ticket);
  const canEdit = canEditTicket(ticket);
  const canAssign = canAssignTicket(ticket);
  const canDelete = ["supervisor", "admin"].includes(appState.user.role);
  const canDeleteComment = ["supervisor", "admin"].includes(appState.user.role);
  const assignees = appState.meta.users.filter((user) => ["agent", "supervisor", "admin"].includes(user.role) && user.isActive);

  elements.ticketDetail.innerHTML = `
    <header class="detail-header">
      <div>
        <p class="eyebrow">${escapeHtml(ticket.ticketNumber)} · ${escapeHtml(ticket.category)} · ${escapeHtml(ticket.customer.name)}</p>
        <h3>${escapeHtml(ticket.title)}</h3>
        <div class="badge-row">
          <span class="badge priority-${ticket.priority}">${label(ticket.priority)}</span>
          <span class="badge status-${ticket.status.replaceAll(" ", "-")}">${label(ticket.status)}</span>
          <span class="badge badge-${ticket.sla.state}">${ticket.sla.text}</span>
        </div>
      </div>
      <div class="detail-actions">
        ${transitions.map((status) => `<button class="state-button" data-status="${status}" type="button">${label(status)}</button>`).join("")}
        ${canDelete ? `<button id="deleteTicketButton" class="danger-button" type="button">Delete</button>` : ""}
      </div>
    </header>

    <div class="workspace-detail-grid">
      <main class="conversation-pane">
        <section class="detail-section">
          <div class="section-title">
            <h4>Conversation</h4>
            <span>${ticket.comments.length} ${ticket.comments.length === 1 ? "reply" : "replies"}</span>
          </div>
          <div class="comment-list">
            <article class="comment customer-message">
              <div class="comment-header">
                <strong>${escapeHtml(ticket.customer.name)}</strong>
                <span>${formatRelative(ticket.createdAt)}</span>
              </div>
              <p>${escapeHtml(ticket.description)}</p>
            </article>
            ${ticket.comments.length ? ticket.comments.map((comment) => `
              <article class="comment">
                <div class="comment-header">
                  <strong>${escapeHtml(comment.author.name)}</strong>
                  <span>${label(comment.author.role)} · ${formatRelative(comment.createdAt)}</span>
                </div>
                <p>${escapeHtml(comment.message)}</p>
                ${canDeleteComment && !comment.isDeleted ? `<button class="link-button" data-delete-comment="${comment.id}" type="button">Delete</button>` : ""}
              </article>
            `).join("") : ""}
          </div>
          ${canComment(ticket) ? `
            <form id="commentForm" class="comment-form">
              <textarea name="message" rows="4" placeholder="Write a clear update for this ticket" required></textarea>
              <div class="composer-actions">
                <span>Visible in the ticket conversation</span>
                <button class="primary-button" type="submit">Send Update</button>
              </div>
            </form>
          ` : ""}
        </section>

        <section class="detail-section">
          <div class="section-title">
            <h4>Audit History</h4>
            <span>${ticket.history.length} events</span>
          </div>
          <div class="history-list">
            ${ticket.history.slice().reverse().map((entry) => `
              <div class="history-row">
                <span>${escapeHtml(entry.message)}</span>
                <strong>${escapeHtml(entry.actor)} · ${formatRelative(entry.createdAt)}</strong>
              </div>
            `).join("")}
          </div>
        </section>
      </main>

      <aside class="properties-pane">
        <section class="properties-card">
          <div class="properties-heading">
            <h4>Ticket Properties</h4>
            <span>${escapeHtml(ticket.ticketNumber)}</span>
          </div>
          ${canEdit ? editTicketForm(ticket) : `<p class="detail-copy">${escapeHtml(ticket.description)}</p>`}
          <dl class="property-list">
            <div><dt>Customer</dt><dd>${escapeHtml(ticket.customer.name)}</dd></div>
            <div><dt>Email</dt><dd>${escapeHtml(ticket.customer.email)}</dd></div>
            <div><dt>Assignee</dt><dd>${ticket.assignedTo ? escapeHtml(ticket.assignedTo.name) : "Unassigned"}</dd></div>
            <div><dt>Status</dt><dd><span class="badge status-${ticket.status.replaceAll(" ", "-")}">${label(ticket.status)}</span></dd></div>
            <div><dt>Priority</dt><dd><span class="badge priority-${ticket.priority}">${label(ticket.priority)}</span></dd></div>
            <div><dt>SLA</dt><dd>${escapeHtml(ticket.sla.text)}</dd></div>
            <div><dt>Created</dt><dd>${formatRelative(ticket.createdAt)}</dd></div>
            <div><dt>Updated</dt><dd>${formatRelative(ticket.updatedAt)}</dd></div>
          </dl>
          ${canAssign ? `
            <div class="assignment-block">
              <label for="assignmentSelect">Assignment</label>
              <select id="assignmentSelect">
                <option value="">Unassigned</option>
                ${assignees.map((user) => `<option value="${user.id}" ${ticket.assignedTo?.id === user.id ? "selected" : ""}>${escapeHtml(user.name)}</option>`).join("")}
              </select>
              <button id="assignmentButton" class="secondary-button" type="button">Assign</button>
            </div>
          ` : ""}
        </section>
      </aside>
    </div>
  `;

  elements.ticketDetail.querySelectorAll("[data-status]").forEach((button) => {
    button.addEventListener("click", () => updateStatus(ticket.id, button.dataset.status));
  });
  elements.ticketDetail.querySelector("#deleteTicketButton")?.addEventListener("click", () => deleteTicket(ticket.id));
  elements.ticketDetail.querySelector("#assignmentButton")?.addEventListener("click", () => {
    const raw = elements.ticketDetail.querySelector("#assignmentSelect").value;
    updateAssignment(ticket.id, raw ? Number(raw) : null);
  });
  elements.ticketDetail.querySelector("#commentForm")?.addEventListener("submit", (event) => createComment(event, ticket.id));
  elements.ticketDetail.querySelector("#ticketEditForm")?.addEventListener("submit", (event) => updateTicket(event, ticket.id));
  elements.ticketDetail.querySelectorAll("[data-delete-comment]").forEach((button) => {
    button.addEventListener("click", () => deleteComment(ticket.id, Number(button.dataset.deleteComment)));
  });
}

function queueTickets() {
  const active = (ticket) => ticket.status !== "closed";
  const matchesMine = (ticket) => {
    if (appState.user.role === "customer") return ticket.customer.id === appState.user.id && active(ticket);
    return ticket.assignedTo?.id === appState.user.id && active(ticket);
  };
  return appState.tickets.filter((ticket) => {
    if (appState.queueView === "mine") return matchesMine(ticket);
    if (appState.queueView === "unassigned") return !ticket.assignedTo && active(ticket);
    if (appState.queueView === "priority") return ["urgent", "high"].includes(ticket.priority) && active(ticket);
    if (appState.queueView === "risk") return ["breached", "risk"].includes(ticket.sla.state) && active(ticket);
    return true;
  });
}

function editTicketForm(ticket) {
  return `
    <form id="ticketEditForm" class="edit-form">
      <input name="title" value="${escapeAttr(ticket.title)}" required>
      <div class="form-grid">
        <select name="category">${appState.meta.categories.map((category) => `<option value="${category}" ${ticket.category === category ? "selected" : ""}>${category}</option>`).join("")}</select>
        <select name="priority">${appState.meta.priorities.map((priority) => `<option value="${priority}" ${ticket.priority === priority ? "selected" : ""}>${label(priority)}</option>`).join("")}</select>
      </div>
      <textarea name="description" rows="5" required>${escapeHtml(ticket.description)}</textarea>
      <button class="secondary-button" type="submit">Save Changes</button>
    </form>
  `;
}

function allowedTransitions(ticket) {
  if (appState.user.role === "agent" && ticket.status === "open" && !ticket.assignedTo) return ["in progress"];
  return appState.meta.transitions[appState.user.role]?.[ticket.status] || [];
}

function canEditTicket(ticket) {
  if (["supervisor", "admin"].includes(appState.user.role)) return true;
  return appState.user.role === "customer" && ticket.customer.id === appState.user.id && ticket.status === "open";
}

function canAssignTicket(ticket) {
  if (ticket.status === "closed") return false;
  if (["supervisor", "admin"].includes(appState.user.role)) return true;
  return appState.user.role === "agent" && ticket.status === "open" && (!ticket.assignedTo || ticket.assignedTo.id === appState.user.id);
}

function canComment(ticket) {
  if (ticket.status === "closed") return ["supervisor", "admin"].includes(appState.user.role);
  if (appState.user.role === "customer") return ticket.customer.id === appState.user.id;
  if (appState.user.role === "agent") return !ticket.assignedTo || ticket.assignedTo.id === appState.user.id;
  return true;
}

async function createTicket(event) {
  event.preventDefault();
  const form = new FormData(elements.ticketForm);
  const body = {
    title: String(form.get("title")).trim(),
    category: String(form.get("category")),
    priority: String(form.get("priority")),
    description: String(form.get("description")).trim()
  };
  if (appState.user.role !== "customer") {
    body.customerId = Number(form.get("customerId"));
    const assignee = String(form.get("assignedToId"));
    body.assignedToId = assignee ? Number(assignee) : null;
  }
  try {
    const payload = await apiPost("/api/tickets", body);
    appState.selectedTicketId = payload.ticket.id;
    elements.ticketForm.reset();
    elements.ticketFormNotice.textContent = `${payload.ticket.ticketNumber} created.`;
    await Promise.all([loadDashboard(), loadTickets()]);
    switchView("tickets");
    toast(`${payload.ticket.ticketNumber} created.`);
  } catch (error) {
    toast(error.message);
  }
}

async function updateTicket(event, ticketId) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  await apiPatch(`/api/tickets/${ticketId}`, {
    title: String(form.get("title")).trim(),
    category: String(form.get("category")),
    priority: String(form.get("priority")),
    description: String(form.get("description")).trim()
  });
  await Promise.all([loadDashboard(), loadTickets()]);
  toast("Ticket updated.");
}

async function updateStatus(ticketId, status) {
  await apiPatch(`/api/tickets/${ticketId}/status`, { status });
  await Promise.all([loadDashboard(), loadTickets()]);
  toast(`Ticket moved to ${label(status)}.`);
}

async function updateAssignment(ticketId, assignedToId) {
  await apiPatch(`/api/tickets/${ticketId}/assignment`, { assignedToId });
  await Promise.all([loadDashboard(), loadTickets()]);
  toast("Assignment updated.");
}

async function deleteTicket(ticketId) {
  if (!window.confirm("Delete this ticket?")) return;
  await apiDelete(`/api/tickets/${ticketId}`);
  appState.selectedTicketId = null;
  await Promise.all([loadDashboard(), loadTickets()]);
  toast("Ticket deleted.");
}

async function createComment(event, ticketId) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  await apiPost(`/api/tickets/${ticketId}/comments`, { message: String(form.get("message")).trim() });
  await Promise.all([loadDashboard(), loadTickets()]);
  toast("Comment added.");
}

async function deleteComment(ticketId, commentId) {
  await apiDelete(`/api/tickets/${ticketId}/comments/${commentId}`);
  await renderTicketDetail();
  toast("Comment deleted.");
}

async function loadUsers() {
  if (!canViewUsers()) return;
  const payload = await apiGet("/api/users");
  appState.meta = payload.meta;
  renderUsers(payload.users);
}

function renderUsers(users) {
  const isAdmin = appState.user.role === "admin";
  elements.userForm.hidden = !isAdmin;
  elements.userForm.elements.role.innerHTML = (appState.meta?.roles || ["customer", "agent", "supervisor", "admin"])
    .map((role) => `<option value="${role}">${label(role)}</option>`)
    .join("");
  elements.userTable.innerHTML = `
    <div class="table-row table-head">
      <span>Name</span><span>Email</span><span>Role</span><span>Status</span><span></span>
    </div>
    ${users.map((user) => `
      <form class="table-row user-row" data-user-id="${user.id}">
        <input name="name" value="${escapeAttr(user.name)}" ${isAdmin ? "" : "disabled"}>
        <input name="email" type="email" value="${escapeAttr(user.email)}" ${isAdmin ? "" : "disabled"}>
        <select name="role" ${isAdmin ? "" : "disabled"}>
          ${(appState.meta?.roles || []).map((role) => `<option value="${role}" ${user.role === role ? "selected" : ""}>${label(role)}</option>`).join("")}
        </select>
        <label class="check-row compact-check">
          <input name="isActive" type="checkbox" ${user.isActive ? "checked" : ""} ${isAdmin ? "" : "disabled"}>
          Active
        </label>
        <span class="row-actions">
          ${isAdmin ? `<button class="secondary-button" type="submit">Save</button><button class="danger-button" data-disable-user="${user.id}" type="button">Disable</button>` : ""}
        </span>
      </form>
    `).join("")}
  `;
  elements.userTable.querySelectorAll(".user-row").forEach((row) => row.addEventListener("submit", updateUser));
  elements.userTable.querySelectorAll("[data-disable-user]").forEach((button) => {
    button.addEventListener("click", () => disableUser(Number(button.dataset.disableUser)));
  });
}

async function createUser(event) {
  event.preventDefault();
  const form = new FormData(elements.userForm);
  await apiPost("/api/users", {
    name: String(form.get("name")).trim(),
    email: String(form.get("email")).trim(),
    role: String(form.get("role")),
    password: String(form.get("password")),
    isActive: form.get("isActive") === "on"
  });
  elements.userForm.reset();
  elements.userForm.elements.isActive.checked = true;
  await Promise.all([loadUsers(), loadTickets(false)]);
  toast("User created.");
}

async function updateUser(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = new FormData(form);
  await apiPatch(`/api/users/${form.dataset.userId}`, {
    name: String(data.get("name")).trim(),
    email: String(data.get("email")).trim(),
    role: String(data.get("role")),
    isActive: data.get("isActive") === "on"
  });
  await loadUsers();
  toast("User updated.");
}

async function disableUser(userId) {
  await apiDelete(`/api/users/${userId}`);
  await loadUsers();
  toast("User disabled.");
}

async function resetDemoData() {
  if (!window.confirm("Reset the database to seeded demo data?")) return;
  await apiPost("/api/admin/seed-reset", {});
  await logout();
  toast("Demo data reset. Sign in again.");
}

function canViewUsers() {
  return ["supervisor", "admin"].includes(appState.user?.role);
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

async function apiDelete(path) {
  return request(path, { method: "DELETE" });
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.detail || "Request failed.");
  return payload;
}

function debounce(fn, delay) {
  let timer;
  return (...args) => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => fn(...args), delay);
  };
}

function label(value) {
  return String(value).replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatRelative(value) {
  const diffHours = (Date.now() - new Date(value).getTime()) / 36e5;
  if (diffHours < 1) return `${Math.max(1, Math.round(diffHours * 60))}m ago`;
  if (diffHours < 24) return `${diffHours.toFixed(1)}h ago`;
  return `${Math.floor(diffHours / 24)}d ago`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escapeAttr(value) {
  return escapeHtml(value).replaceAll("`", "&#096;");
}

function toast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add("visible");
  window.clearTimeout(toast.timer);
  toast.timer = window.setTimeout(() => elements.toast.classList.remove("visible"), 2600);
}
