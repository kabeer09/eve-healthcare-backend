/* EVE Healthcare dashboard — no build step, no external libraries. */
const $ = (selector) => document.querySelector(selector);

const state = {
  token: localStorage.getItem('eve_token') || null,
  user: null,
  config: null,
  dashboard: null,
  conversations: [],
  activeId: null,
  turns: [],
  busy: false,
};

/* ------------------------------ helpers --------------------------------- */

function esc(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function fmtDate(value) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString();
}

function money(value) {
  return Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 });
}

function formatAnswer(raw) {
  let text = esc(raw || '');
  text = text.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  text = text.replace(/`([^`]+)`/g, '<code>$1</code>');
  let html = '';
  let inList = false;
  for (const line of text.split('\n')) {
    if (/^[-*] /.test(line)) {
      if (!inList) { html += '<ul>'; inList = true; }
      html += `<li>${line.slice(2)}</li>`;
    } else {
      if (inList) { html += '</ul>'; inList = false; }
      if (line.trim()) html += `<p>${line}</p>`;
    }
  }
  if (inList) html += '</ul>';
  return html || '<p>…</p>';
}

let toastTimer = null;
function toast(message) {
  const el = $('#toast');
  el.textContent = message;
  el.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add('hidden'), 4000);
}

async function api(path, { method = 'GET', body, form = false } = {}) {
  const headers = {};
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  if (body && !form) headers['Content-Type'] = 'application/json';
  const response = await fetch(path, {
    method,
    headers,
    body: body ? (form ? new URLSearchParams(body) : JSON.stringify(body)) : undefined,
  });
  let payload = null;
  try { payload = await response.json(); } catch (_) { /* empty body */ }
  if (response.status === 401 && !path.endsWith('/auth/login')) {
    showAuth('Your session expired. Please sign in again.');
    throw new Error('Unauthorized');
  }
  if (!response.ok) {
    throw new Error(payload?.detail || `Request failed (${response.status})`);
  }
  return payload;
}

/* ------------------------------ auth ------------------------------------ */

function showAuth(message = '') {
  state.token = null;
  localStorage.removeItem('eve_token');
  $('#app').classList.add('hidden');
  $('#auth-screen').classList.remove('hidden');
  $('#auth-error').textContent = message;
}

function showApp() {
  $('#auth-screen').classList.add('hidden');
  $('#app').classList.remove('hidden');
}

async function signIn(email, password) {
  const result = await api('/auth/login', {
    method: 'POST',
    form: true,
    body: { username: email, password },
  });
  state.token = result.access_token;
  localStorage.setItem('eve_token', state.token);
  await start();
}

document.querySelectorAll('.auth-tab').forEach((tab) => {
  tab.addEventListener('click', () => {
    document.querySelectorAll('.auth-tab').forEach((t) => t.classList.remove('active'));
    tab.classList.add('active');
    const signup = tab.dataset.authTab === 'signup';
    $('#login-form').classList.toggle('hidden', signup);
    $('#signup-form').classList.toggle('hidden', !signup);
    $('#auth-error').textContent = '';
  });
});

$('#login-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try { await signIn(form.get('email'), form.get('password')); }
  catch (error) { $('#auth-error').textContent = error.message; }
});

$('#signup-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  try {
    await api('/auth/signup', {
      method: 'POST',
      body: {
        name: form.get('name'),
        email: form.get('email'),
        password: form.get('password'),
      },
    });
    await signIn(form.get('email'), form.get('password'));
  } catch (error) { $('#auth-error').textContent = error.message; }
});

$('#sign-out').addEventListener('click', () => showAuth());

/* ---------------------------- navigation -------------------------------- */

function showSection(name) {
  document.querySelectorAll('.section').forEach((section) => {
    section.classList.toggle('active', section.id === `section-${name}`);
  });
  document.querySelectorAll('.nav-link').forEach((link) => {
    link.classList.toggle('active', link.dataset.section === name);
  });
}

document.querySelectorAll('[data-section]').forEach((element) => {
  element.addEventListener('click', () => showSection(element.dataset.section));
});

/* ---------------------------- dashboard --------------------------------- */

function renderStats() {
  const summary = state.dashboard?.summary?.data || {};
  const statuses = summary.booking_status || {};
  const payments = summary.payment_status || {};
  const refunds = state.dashboard?.refunds?.data?.refunds || [];
  const refunded = refunds.reduce((total, item) => total + Number(item.amount || 0), 0);
  const cards = [
    { label: 'Centres', value: summary.centres, note: `${summary.centre_tests || 0} test listings`, accent: 'var(--sea-green)' },
    { label: 'Tests', value: summary.tests, note: 'in the catalogue', accent: 'var(--cerulean)' },
    { label: 'My bookings', value: summary.my_bookings, note: `${statuses.CONFIRMED || 0} confirmed`, accent: 'var(--marigold)' },
    { label: 'Pending bookings', value: statuses.PENDING || 0, note: 'awaiting payment', accent: 'var(--raspberry)' },
    { label: 'Successful payments', value: payments.SUCCESS || 0, note: `${money(summary.successful_payment_value)} collected`, accent: 'var(--sea-green)' },
    { label: 'Refunds', value: refunds.length, note: `${money(refunded)} returned`, accent: 'var(--raspberry)' },
  ];
  $('#stat-grid').innerHTML = cards.map((card) => `
    <div class="stat" style="--accent:${card.accent}">
      <div class="stat-label">${esc(card.label)}</div>
      <div class="stat-value">${esc(card.value ?? 0)}</div>
      <div class="stat-note">${esc(card.note)}</div>
    </div>`).join('');
}

function bookingTable(bookings, compact = false) {
  if (!bookings.length) return '<p class="empty-table">No bookings yet. Ask the assistant to book a test for you.</p>';
  const payments = state.dashboard?.payments?.data?.payments || [];
  const rows = bookings.slice(0, compact ? 5 : bookings.length).map((booking) => {
    const hasActivePayment = payments.some(
      (payment) => payment.booking_id === booking.id &&
        ['PENDING', 'SUCCESS'].includes(payment.status)
    );
    const actions = booking.status === 'PENDING'
      ? `<div class="row-actions">
           ${hasActivePayment ? '' : `<button class="btn small primary" data-pay="${booking.id}">Pay</button>`}
           <button class="btn small ghost" data-cancel="${booking.id}">Cancel</button>
         </div>`
      : '—';
    return `<tr>
      <td>#${esc(booking.id)}</td>
      <td>${esc(booking.test || '—')}</td>
      <td>${esc(booking.centre || '—')}</td>
      <td>${esc(fmtDate(booking.appointment_at))}</td>
      <td>${money(booking.amount)}</td>
      <td><span class="badge ${esc(booking.status)}">${esc(booking.status)}</span></td>
      <td>${actions}</td>
    </tr>`;
  }).join('');
  return `<table><thead><tr><th>ID</th><th>Test</th><th>Centre</th><th>Appointment</th><th>Amount</th><th>Status</th><th></th></tr></thead><tbody>${rows}</tbody></table>`;
}

function bindBookingButtons() {
  document.querySelectorAll('[data-pay]').forEach((button) => {
    button.addEventListener('click', async () => {
      try {
        await api('/payments/', { method: 'POST', body: { booking_id: Number(button.dataset.pay) } });
        toast('Payment started. Confirm it in the chat or with a webhook.');
        await loadDashboard();
      } catch (error) { toast(error.message); }
    });
  });
  document.querySelectorAll('[data-cancel]').forEach((button) => {
    button.addEventListener('click', async () => {
      if (!window.confirm('Cancel this booking?')) return;
      const reason = window.prompt(
        'Why are you cancelling? The local refund agent uses this reason.',
        'Change of plans'
      );
      if (reason === null) return;
      try {
        const result = await api(`/bookings/${button.dataset.cancel}/cancel`, {
          method: 'PATCH',
          body: { reason },
        });
        toast(result.refund_id
          ? `Booking cancelled. Refund #${result.refund_id}: ${result.refund_status} (${money(result.refund_amount)}).`
          : 'Booking cancelled. No eligible payment to refund.');
        await loadDashboard();
      } catch (error) { toast(error.message); }
    });
  });
}

function renderDashboard() {
  const data = state.dashboard || {};
  const centres = data.centres?.data?.centres || [];
  const tests = data.tests?.data?.tests || [];
  const bookings = data.bookings?.data?.bookings || [];
  const payments = data.payments?.data?.payments || [];
  const refunds = data.refunds?.data?.refunds || [];

  renderStats();
  $('#recent-bookings').innerHTML = bookingTable(bookings, true);
  bindBookingButtons();
  $('#popular-tests').innerHTML = tests.length
    ? tests.slice(0, 12).map((test) => `<span class="chip">${esc(test.name)} · ${esc(test.centres_offering)} centre(s)</span>`).join('')
    : '<span class="muted">No tests yet.</span>';

  $('#centre-list').innerHTML = centres.length ? centres.map((centre) => `
    <div class="item-card">
      <h3>${esc(centre.name)}</h3>
      <p>📍 ${esc(centre.location)}</p>
      <p>${(centre.tests || []).length} test(s) available</p>
      <ul>${(centre.tests || []).map((test) => `<li>${esc(test.name)} — <span class="price">${money(test.price)}</span></li>`).join('')}</ul>
    </div>`).join('') : '<p class="muted">No centres yet.</p>';

  $('#test-list').innerHTML = tests.length ? tests.map((test) => `
    <div class="item-card">
      <h3>${esc(test.name)}</h3>
      <p>${esc(test.description || 'No description provided.')}</p>
      <p><span class="price">${esc(test.centres_offering)}</span> centre(s) offer this test</p>
    </div>`).join('') : '<p class="muted">No tests yet.</p>';

  $('#booking-list').innerHTML = bookingTable(bookings);
  bindBookingButtons();

  $('#payment-list').innerHTML = payments.length ? `
    <table><thead><tr><th>ID</th><th>Booking</th><th>Amount</th><th>Status</th><th>Provider ID</th><th>Created</th></tr></thead><tbody>
    ${payments.map((payment) => `<tr>
      <td>#${esc(payment.id)}</td><td>#${esc(payment.booking_id)}</td><td>${money(payment.amount)}</td>
      <td><span class="badge ${esc(payment.status)}">${esc(payment.status)}</span></td>
      <td>${esc(payment.provider_payment_id || '—')}</td><td>${esc(fmtDate(payment.created_at))}</td>
    </tr>`).join('')}
    </tbody></table>` : '<p class="empty-table">No payments yet.</p>';

  $('#refund-list').innerHTML = refunds.length ? `
    <table><thead><tr><th>ID</th><th>Booking</th><th>Reason</th><th>Category</th><th>Before appt.</th><th>Decision</th><th>Amount</th><th>Status</th><th>Rationale</th><th>Helpful?</th></tr></thead><tbody>
    ${refunds.map((refund) => `<tr>
      <td>#${esc(refund.id)}</td><td>#${esc(refund.booking_id)}</td>
      <td>${esc(refund.reason)}</td><td>${esc(refund.reason_category.replaceAll('_', ' ').toLowerCase())}</td>
      <td>${Number(refund.hours_before_appointment).toFixed(1)}h</td>
      <td>${Number(refund.percentage).toFixed(0)}%${refund.suggested_percentage !== null && Number(refund.suggested_percentage) !== Number(refund.percentage) ? ` <span class="muted">(asked ${Number(refund.suggested_percentage).toFixed(0)}%)</span>` : ''}</td>
      <td>${money(refund.amount)}</td>
      <td><span class="badge ${esc(refund.status)}">${esc(refund.status)}</span></td>
      <td><details><summary class="link-btn">Why</summary><div class="muted">${esc(refund.agent_rationale)}</div></details></td>
      <td><div class="row-actions">
        <button class="btn small ghost" data-feedback="helpful" data-refund="${refund.id}">👍</button>
        <button class="btn small ghost" data-feedback="unhelpful" data-refund="${refund.id}">👎</button>
        ${refund.feedback ? `<span class="muted">${esc(refund.feedback)}</span>` : ''}
      </div></td>
    </tr>`).join('')}
    </tbody></table>` : '<p class="empty-table">No refunds yet. Cancel a confirmed booking with a reason to see the agent decide.</p>';
  bindRefundButtons();
}

function bindRefundButtons() {
  document.querySelectorAll('[data-refund]').forEach((button) => {
    button.addEventListener('click', async () => {
      try {
        await api(`/refunds/${button.dataset.refund}/feedback`, {
          method: 'POST',
          body: { feedback: button.dataset.feedback },
        });
        toast('Thanks — your feedback helps the refund agent improve next time.');
        await loadDashboard();
      } catch (error) { toast(error.message); }
    });
  });
}

async function loadDashboard() {
  try {
    state.dashboard = await api('/assistant/dashboard');
    renderDashboard();
  } catch (error) { toast(error.message); }
}

/* ------------------------------- chat ----------------------------------- */

const STEP_ICONS = {
  dashboard_summary: '◫', list_centres: '⌂', list_tests: '✚',
  find_centres_for_test: '⌕', list_bookings: '▤', get_booking: '▤',
  list_payments: '₹', create_booking: '✎', cancel_booking: '✕', create_payment: '₹',
};

function renderSteps(steps = []) {
  if (!steps.length) return '';
  return `<div class="steps">${steps.map((step) => {
    const status = step.status || 'ok';
    const body = step.result !== undefined ? step.result : { preview: step.preview };
    const label = step.kind === 'action' ? `Confirm: ${step.label}` : step.label;
    return `<details class="step">
      <summary>
        <span class="step-icon">${STEP_ICONS[step.name] || '•'}</span>
        <span class="step-label">${esc(label)}</span>
        <span class="step-status ${esc(status)}">${esc(status.replaceAll('_', ' '))}</span>
      </summary>
      <div class="step-body"><pre>${esc(JSON.stringify(body, null, 2))}</pre></div>
    </details>`;
  }).join('')}</div>`;
}

function renderConfirmations(confirmations = []) {
  return confirmations.map((confirmation) => {
    const pending = confirmation.status === 'PENDING';
    return `<div class="confirm-card">
      <div class="confirm-title">${pending ? 'Needs your approval' : `Action ${esc(confirmation.status.toLowerCase())}`}</div>
      <div>${esc(confirmation.preview)}</div>
      ${pending ? `<div class="confirm-actions">
        <button class="confirm-yes" data-confirm="${confirmation.id}" data-approve="true">Approve</button>
        <button class="confirm-no" data-confirm="${confirmation.id}" data-approve="false">Cancel</button>
      </div>` : ''}
    </div>`;
  }).join('');
}

function renderTurns() {
  const turns = state.turns;
  const container = $('#turns');
  if (!turns.length) {
    $('#empty-state').classList.remove('hidden');
    container.innerHTML = '';
    return;
  }
  $('#empty-state').classList.add('hidden');
  container.innerHTML = turns.map((turn) => `
    <article class="turn" data-turn="${turn.id}">
      <div class="question">${esc(turn.question)}</div>
      ${renderSteps(turn.steps)}
      ${renderConfirmations(turn.confirmations || [])}
      <div class="answer ${turn.status === 'FAILED' ? 'error' : ''}">${formatAnswer(turn.answer)}</div>
      <div class="turn-meta">${esc(turn.status.replaceAll('_', ' ').toLowerCase())} · ${esc(fmtDate(turn.created_at))}</div>
    </article>`).join('');

  container.querySelectorAll('[data-confirm]').forEach((button) => {
    button.addEventListener('click', () => resolveConfirmation(
      Number(button.dataset.confirm), button.dataset.approve === 'true'
    ));
  });
  container.scrollTop = container.scrollHeight;
}

function renderHistory() {
  const select = $('#conversation-select');
  select.innerHTML = state.conversations.length
    ? state.conversations.map((conversation) => {
        const title = conversation.title.length > 35
          ? `${conversation.title.slice(0, 34)}…` : conversation.title;
        return `<option value="${conversation.id}" ${conversation.id === state.activeId ? 'selected' : ''}>${esc(title)}</option>`;
      }).join('')
    : '<option value="">No conversations</option>';
}

async function loadConversations() {
  state.conversations = await api('/assistant/conversations');
  renderHistory();
}

async function selectConversation(id) {
  if (!id) return;
  const conversation = await api(`/assistant/conversations/${id}`);
  state.activeId = conversation.id;
  state.turns = conversation.turns || [];
  renderHistory();
  renderTurns();
}

async function newConversation() {
  const conversation = await api('/assistant/conversations', {
    method: 'POST',
    body: { title: 'New conversation' },
  });
  await loadConversations();
  state.activeId = conversation.id;
  state.turns = [];
  renderHistory();
  renderTurns();
  return conversation;
}

function setBusy(busy) {
  state.busy = busy;
  $('#send-button').disabled = busy;
  $('#message-input').disabled = busy;
  $('#copilot-status').innerHTML = busy
    ? '<span class="spinner"></span>thinking…'
    : esc(state.config?.model || 'local model');
}

async function sendQuestion(question) {
  const text = String(question || '').trim();
  if (!text || state.busy) return;
  $('#message-input').value = '';
  try {
    if (!state.activeId) await newConversation();
    setBusy(true);
    renderTurns();
    $('#empty-state').classList.add('hidden');
    $('#turns').insertAdjacentHTML('beforeend',
      `<article class="turn"><div class="question">${esc(text)}</div>
       <div class="answer"><span class="spinner"></span> working…</div></article>`);
    $('#turns').scrollTop = $('#turns').scrollHeight;

    const turn = await api(`/assistant/conversations/${state.activeId}/messages`, {
      method: 'POST',
      body: { content: text },
    });
    state.turns.push(turn);
    const conversation = state.conversations.find((item) => item.id === state.activeId);
    if (conversation && conversation.title === 'New conversation') {
      conversation.title = text.length > 45 ? `${text.slice(0, 44)}…` : text;
    }
    await loadConversations();
    renderHistory();
    renderTurns();
    await loadDashboard();
  } catch (error) {
    toast(error.message);
    renderTurns();
  } finally {
    setBusy(false);
  }
}

async function resolveConfirmation(id, approve) {
  try {
    const confirmation = await api(`/assistant/confirmations/${id}/answer`, {
      method: 'POST',
      body: { approve },
    });
    toast(approve ? `Action approved: ${confirmation.status.toLowerCase()}` : 'Action cancelled.');
    await selectConversation(state.activeId);
    await loadDashboard();
  } catch (error) { toast(error.message); }
}

$('#composer').addEventListener('submit', (event) => {
  event.preventDefault();
  sendQuestion($('#message-input').value);
});

$('#message-input').addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    sendQuestion(event.currentTarget.value);
  }
});

document.querySelectorAll('.suggestion').forEach((button) => {
  button.addEventListener('click', () => sendQuestion(button.dataset.question));
});

$('#new-conversation').addEventListener('click', async () => {
  if (state.busy) return;
  try { await newConversation(); await loadDashboard(); }
  catch (error) { toast(error.message); }
});

$('#conversation-select').addEventListener('change', (event) => {
  selectConversation(Number(event.target.value));
});

$('#refresh-dashboard').addEventListener('click', loadDashboard);

$('#show-refund-policy').addEventListener('click', async () => {
  const panel = $('#refund-policy-panel');
  if (!panel.classList.contains('hidden')) {
    panel.classList.add('hidden');
    return;
  }
  try {
    const policy = await api('/refunds/policy');
    panel.innerHTML = `
      <p>${esc(policy.policy)}</p>
      <p><strong>Reason categories:</strong> ${policy.all_categories.map((item) => esc(item)).join(' · ')}</p>
      <p class="muted">The agent's suggestion is always capped by these rules. Your 👍/👎 feedback is shown to it on future decisions.</p>`;
    panel.classList.remove('hidden');
  } catch (error) { toast(error.message); }
});

/* ------------------------- chat open / close ---------------------------- */

function setCopilotOpen(open) {
  $('#copilot').classList.toggle('hidden', !open);
  $('#open-copilot').classList.toggle('hidden', open);
  localStorage.setItem('eve-copilot-open', open ? '1' : '0');
}

$('#collapse-copilot').addEventListener('click', () => setCopilotOpen(false));
$('#open-copilot').addEventListener('click', () => setCopilotOpen(true));

/* ------------------------------ bootstrap ------------------------------- */

async function start() {
  showApp();
  setCopilotOpen(localStorage.getItem('eve-copilot-open') !== '0');
  try {
    state.user = await api('/auth/me');
    $('#user-chip').textContent = state.user.name;
    $('#greeting-name').textContent = state.user.name.split(' ')[0];
    state.config = await api('/assistant/config');
    const modelLabel = `${state.config.model}${state.config.available ? '' : ' (offline)'}`;
    $('#model-chip').textContent = modelLabel;
    $('#foot-model').textContent = state.config.model;
    $('#copilot-status').textContent = modelLabel;
    if (!state.config.available) {
      toast('Ollama is not reachable. Start Ollama and pull the model to chat.');
    }
    await loadConversations();
    if (state.conversations.length) {
      await selectConversation(state.conversations[0].id);
    } else {
      renderTurns();
    }
    await loadDashboard();
  } catch (error) {
    toast(error.message);
  }
}

if (state.token) {
  start().catch((error) => { toast(error.message); showAuth(); });
} else {
  showAuth();
}
