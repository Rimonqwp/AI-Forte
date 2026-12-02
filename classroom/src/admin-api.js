// Admin console API client backed by the local workbench service (/api/workbench/admin/*).
import { auth } from './firebase.js';

const base = (import.meta.env.VITE_WORKBENCH_API_BASE || '/api/workbench') + '/admin';
const workbenchBase = import.meta.env.VITE_WORKBENCH_API_BASE || '/api/workbench';

export const BUILT_IN_ADMIN_EMAILS = new Set(['119313a@gmail.com']);

export function isKnownAdminEmail(user) {
  if (!user || user.isAnonymous) return false;
  const email = (user.email || '').trim().toLowerCase();
  return Boolean(email && BUILT_IN_ADMIN_EMAILS.has(email));
}

async function authHeaders() {
  const current = auth.currentUser;
  if (!current) {
    throw Object.assign(new Error('请先登录管理员账号。'), { status: 401 });
  }
  const token = await current.getIdToken();
  return {
    Authorization: `Bearer ${token}`,
    'Content-Type': 'application/json',
  };
}

async function adminRequest(path, options = {}) {
  const headers = await authHeaders();
  let response;
  try {
    response = await fetch(base + path, {
      ...options,
      headers: { ...headers, ...options.headers },
    });
  } catch {
    throw Object.assign(new Error('无法连接到工作台管理接口，请确认本地工作台服务已启动。'), { offline: true });
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = Array.isArray(data?.detail) ? data.detail.map(item => item.msg).join('；') : data?.detail;
    const offline = response.status >= 500 && !data;
    throw Object.assign(
      new Error(offline ? '无法连接到工作台管理接口，请确认本地工作台服务已启动。' : detail || `请求失败（HTTP ${response.status}）`),
      { status: response.status, offline },
    );
  }
  return data;
}

export async function checkAdminAccess() {
  return adminRequest('/me');
}

export async function fetchAdminOverview({ refresh = false } = {}) {
  const qs = refresh ? '?refresh=true' : '';
  return adminRequest('/overview' + qs);
}

export async function fetchAdminJobDetail(jobId) {
  return adminRequest(`/jobs/${encodeURIComponent(jobId)}/detail`);
}

export async function setUserAdminRole(uid, isAdmin) {
  return adminRequest(`/users/${encodeURIComponent(uid)}/role`, {
    method: 'POST',
    body: JSON.stringify({ admin: Boolean(isAdmin) }),
  });
}

export async function updateAdminUser(uid, patch) {
  return adminRequest(`/users/${encodeURIComponent(uid)}`, {
    method: 'PATCH',
    body: JSON.stringify(patch),
  });
}

export async function deleteAdminUser(uid) {
  return adminRequest(`/users/${encodeURIComponent(uid)}`, {
    method: 'DELETE',
  });
}

export const createAdminTag = body => adminRequest('/tags', { method: 'POST', body: JSON.stringify(body) });
export const updateAdminTag = (id, body) => adminRequest(`/tags/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(body) });
export const deleteAdminTag = id => adminRequest(`/tags/${encodeURIComponent(id)}`, { method: 'DELETE' });
export const batchUpdateAdminUsers = body => adminRequest('/users/batch', { method: 'POST', body: JSON.stringify(body) });
export const assignAdminUserTags = (uid, tagIds) => adminRequest(`/users/${encodeURIComponent(uid)}/tags`, { method: 'PUT', body: JSON.stringify({ tag_ids: tagIds }) });

export async function deleteAdminUserLogins(uid, { at, provider } = {}) {
  const params = new URLSearchParams();
  if (at !== undefined && at !== null) params.set('at', String(at));
  if (provider) params.set('provider', String(provider));
  const qs = params.toString() ? `?${params.toString()}` : '';
  return adminRequest(`/users/${encodeURIComponent(uid)}/logins${qs}`, {
    method: 'DELETE',
  });
}

export async function deleteAdminJob(jobId) {
  return adminRequest(`/jobs/${encodeURIComponent(jobId)}`, {
    method: 'DELETE',
  });
}

export async function cancelWorkbenchJob(jobId) {
  const response = await fetch(`${workbenchBase}/jobs/${encodeURIComponent(jobId)}/cancel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(data?.detail || '取消任务失败。');
  }
  return data;
}

// Embellishment models and transcription devices offered on the AI transcription workbench.
export async function fetchAdminSettings() {
  return adminRequest('/settings');
}

export async function saveAdminModels(body) {
  return adminRequest('/settings/models', { method: 'PUT', body: JSON.stringify(body) });
}

export async function saveAdminDevices(body) {
  return adminRequest('/settings/devices', { method: 'PUT', body: JSON.stringify(body) });
}

export async function testAdminModel(modelId) {
  return adminRequest(`/settings/models/${encodeURIComponent(modelId)}/test`, { method: 'POST' });
}

export async function testAdminDevice(deviceId) {
  return adminRequest(`/settings/devices/${encodeURIComponent(deviceId)}/test`, { method: 'POST' });
}
