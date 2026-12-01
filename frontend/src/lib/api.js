async function callRpc(school, op, data = {}) {
  const res = await fetch('/api/rpc', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ school, op, data }),
  });
  return res.json();
}

export function getSchoolStatus(school) {
  return callRpc(school, 's0');
}

export function loginAccount(school, { username, password, phonenumber = '' }) {
  return callRpc(school, 'a1', { username, password, phonenumber });
}

export function startBrowserLogin(school, { username = '', password = '' } = {}) {
  return callRpc(school, 'a2', { username, password });
}

export function saveSchoolToken(school, token) {
  return callRpc(school, 'a3', { token });
}

export function lookupCourse(school, { course_id, study_type }) {
  return callRpc(school, 'c1', { course_id, study_type });
}

export function startWatchJob(school, { course_id, study_type, class_ids, interval, dry_run }) {
  return callRpc(school, 'j1', {
    course_id,
    study_type,
    class_ids,
    interval,
    dry_run,
  });
}

export function stopWatchJob(school, job_id) {
  return callRpc(school, 'j2', { job_id });
}

export function clearFinishedJobs(school) {
  return callRpc(school, 'j3');
}

export function getPortalOverview(school, { study_type, program_id } = {}) {
  return callRpc(school, 'p5', { study_type, program_id });
}

export function getRegisteredClasses(school, { turn_id, program_id } = {}) {
  return callRpc(school, 'p4', { turn_id, program_id });
}

export function getAllowRegistClasses(school, { study_type, program_id, year_study, term_id, keyword = '' }) {
  return callRpc(school, 'p6', {
    study_type,
    program_id,
    year_study,
    term_id,
    keyword,
  });
}

export function startHuflitLhpJobs({ school = 'huflit', pairs, interval, dry_run, study_type }) {
  return callRpc(school, 'h1', {
    pairs,
    interval,
    dry_run,
    study_type,
  });
}

export function cancelHuflitRegisteredClass({ school = 'huflit', row, turn_id, program_id }) {
  return callRpc(school, 'h2', {
    row,
    turn_id,
    program_id,
  });
}

export function changeHuflitRegisteredGroup({
  school = 'huflit',
  row,
  target_theory_id,
  target_practice_id = '',
  study_type = 'NKH',
  turn_id,
  program_id,
}) {
  return callRpc(school, 'h3', {
    row,
    target_theory_id,
    target_practice_id,
    study_type,
    turn_id,
    program_id,
  });
}

export function playBeep(freq = 880, duration = 0.25) {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = freq;
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + duration);
    osc.stop(ctx.currentTime + duration);
  } catch {
    // ignore browser autoplay block
  }
}

// --- Tool Auth, License, Billing & Admin CRUD (via web_ui.py -> Central Backend) ---
export function getToolAuthStatus(force = false) {
  return callRpc('vhu', 'u_status', { force });
}

export function toolLogin({ identifier, password }) {
  return callRpc('vhu', 'u_login', { identifier, password });
}

export function toolRegister({ email, username, password, full_name = '' }) {
  return callRpc('vhu', 'u_register', { email, username, password, full_name });
}

export function toolLogout() {
  return callRpc('vhu', 'u_logout');
}

export function activateLicenseKey(key_code) {
  return callRpc('vhu', 'k_activate', { key_code });
}

function beProxy(method, path, { body = null, params = null, auth = true } = {}) {
  return callRpc('vhu', 'be_proxy', { method, path, body, params, auth });
}

// Store & User Billing
export const getStorePlans = () => beProxy('GET', '/api/v1/plans', { auth: false });
export const getMyKeys = () => beProxy('GET', '/api/v1/license/my-keys');
export const removeMyKeyDevice = (keyId, deviceId) =>
  beProxy('DELETE', `/api/v1/license/my-keys/${keyId}/devices/${deviceId}`);
export const getMyOrders = () => beProxy('GET', '/api/v1/orders/my');
export const previewCoupon = (plan_id, coupon_code) =>
  beProxy('POST', '/api/v1/coupons/preview', { body: { plan_id, coupon_code } });
export const createStoreOrder = (payload) =>
  beProxy('POST', '/api/v1/orders', { body: payload });

// Admin Dashboard & Audit
export const adminGetStats = () => beProxy('GET', '/api/v1/admin/stats');
export const adminGetAuditLogs = (params = {}) => beProxy('GET', '/api/v1/admin/audit-logs', { params });

// Admin Users CRUD
export const adminListUsers = (params = {}) => beProxy('GET', '/api/v1/admin/users', { params });
export const adminCreateUser = (body) => beProxy('POST', '/api/v1/admin/users', { body });
export const adminUpdateUser = (id, body) => beProxy('PATCH', `/api/v1/admin/users/${id}`, { body });
export const adminDeleteUser = (id) => beProxy('DELETE', `/api/v1/admin/users/${id}`);

// Admin Plans CRUD
export const adminListPlans = () => beProxy('GET', '/api/v1/admin/plans');
export const adminCreatePlan = (body) => beProxy('POST', '/api/v1/admin/plans', { body });
export const adminUpdatePlan = (id, body) => beProxy('PATCH', `/api/v1/admin/plans/${id}`, { body });
export const adminDeletePlan = (id) => beProxy('DELETE', `/api/v1/admin/plans/${id}`);

// Admin Keys CRUD
export const adminListKeys = (params = {}) => beProxy('GET', '/api/v1/admin/keys', { params });
export const adminCreateKey = (body) => beProxy('POST', '/api/v1/admin/keys', { body });
export const adminBatchCreateKeys = (body) => beProxy('POST', '/api/v1/admin/keys/batch', { body });
export const adminUpdateKey = (id, body) => beProxy('PATCH', `/api/v1/admin/keys/${id}`, { body });
export const adminExtendKey = (id, add_days) => beProxy('POST', `/api/v1/admin/keys/${id}/extend`, { body: { add_days } });
export const adminResetKeyHwid = (id) => beProxy('POST', `/api/v1/admin/keys/${id}/reset-hwid`);
export const adminDeleteKey = (id) => beProxy('DELETE', `/api/v1/admin/keys/${id}`);

// Admin Coupons CRUD
export const adminListCoupons = (params = {}) => beProxy('GET', '/api/v1/admin/coupons', { params });
export const adminCreateCoupon = (body) => beProxy('POST', '/api/v1/admin/coupons', { body });
export const adminUpdateCoupon = (id, body) => beProxy('PATCH', `/api/v1/admin/coupons/${id}`, { body });
export const adminDeleteCoupon = (id) => beProxy('DELETE', `/api/v1/admin/coupons/${id}`);

// Admin Orders CRUD
export const adminListOrders = (params = {}) => beProxy('GET', '/api/v1/admin/orders', { params });
export const adminCreateOrder = (body) => beProxy('POST', '/api/v1/admin/orders', { body });
export const adminUpdateOrder = (id, body) => beProxy('PATCH', `/api/v1/admin/orders/${id}`, { body });
export const adminApproveOrder = (id, body = {}) => beProxy('POST', `/api/v1/admin/orders/${id}/approve`, { body });
export const adminCancelOrder = (id) => beProxy('POST', `/api/v1/admin/orders/${id}/cancel`);
export const adminDeleteOrder = (id) => beProxy('DELETE', `/api/v1/admin/orders/${id}`);
