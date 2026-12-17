'use strict';
// Client for the Aadhi workspace API (services/core). Runs in the main process
// with a bearer token kept in encrypted storage.

class WorkspaceClient {
  constructor(store) {
    this.store = store;
    this.me = null;
  }

  get base() { return String(this.store.get('workspaceUrl') || '').replace(/\/+$/, ''); }
  get token() { return this.store.getSecret('workspace.token'); }
  get tenant() { return this.store.get('tenantId'); }
  get connected() { return Boolean(this.token && this.tenant); }

  async request(method, route, body, {auth = true, timeout = 30000} = {}) {
    if (!this.base) throw new Error('Set the Aadhi workspace address in Settings.');
    const headers = {'Accept': 'application/json'};
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (auth) {
      if (!this.token) throw new Error('Sign in to your Aadhi workspace first (Settings → Workspace).');
      headers.Authorization = 'Bearer ' + this.token;
    }
    const response = await fetch(this.base + route, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(timeout),
    });
    if (response.status === 401 && auth) {
      this.store.setSecret('workspace.token', '');
      throw new Error('Your Aadhi session expired. Sign in again in Settings.');
    }
    if (response.status === 204) return null;
    const text = await response.text();
    let data;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    if (!response.ok) {
      const detail = data && typeof data === 'object' ? data.detail : data;
      throw new Error(`Aadhi ${response.status}: ${typeof detail === 'string' ? detail : JSON.stringify(detail) || response.statusText}`);
    }
    return data;
  }

  async health() {
    const started = Date.now();
    try {
      await this.request('GET', '/api/health', undefined, {auth: false, timeout: 8000});
      return {ok: true, latency: Date.now() - started};
    } catch (error) {
      return {ok: false, error: error.message};
    }
  }

  async login(email, password, url) {
    if (url) this.store.set('workspaceUrl', url);
    const result = await this.request('POST', '/api/login', {email, password}, {auth: false});
    this.store.setSecret('workspace.token', result.access_token);
    this.store.set('workspaceEmail', email);
    const me = await this.profile();
    if (me.tenants?.length && !me.tenants.some(t => t.id === this.tenant)) this.store.set('tenantId', me.tenants[0].id);
    return this.status();
  }

  async register(email, password, tenantName, url) {
    if (url) this.store.set('workspaceUrl', url);
    await this.request('POST', '/api/register', {email, password, tenant_name: tenantName}, {auth: false});
    return this.login(email, password);
  }

  async logout() {
    try { if (this.token) await this.request('POST', '/api/logout', undefined, {timeout: 5000}); } catch {}
    this.store.setSecret('workspace.token', '');
    this.me = null;
    return this.status();
  }

  async profile() {
    this.me = await this.request('GET', '/api/me');
    return this.me;
  }

  status() {
    return {url: this.base, email: this.store.get('workspaceEmail'), signedIn: Boolean(this.token),
      tenantId: this.tenant, tenants: this.me?.tenants || []};
  }

  t(route) {
    if (!this.tenant) throw new Error('Choose an Aadhi organization in Settings.');
    return `/api/tenants/${encodeURIComponent(this.tenant)}${route}`;
  }

  agents() { return this.request('GET', '/api/agents', undefined, {auth: false}); }
  capabilities() { return this.request('GET', '/api/agents/capabilities', undefined, {auth: false}); }
  jobs() { return this.request('GET', this.t('/jobs')); }
  runs(status) { return this.request('GET', this.t('/runs') + (status ? '?status=' + encodeURIComponent(status) : '')); }
  plans(jobId) { return this.request('GET', this.t(`/jobs/${encodeURIComponent(jobId)}/plans`)); }
  createJob(description) { return this.request('POST', this.t('/jobs'), {description}); }
  createPlan(jobId, agentId) {
    return this.request('POST', this.t(`/jobs/${encodeURIComponent(jobId)}/plans`), agentId ? {agent_id: String(agentId)} : undefined);
  }
  review(planId, decision) { return this.request('POST', this.t(`/plans/${encodeURIComponent(planId)}/review`), {decision}); }
  execute(planId) { return this.request('POST', this.t(`/plans/${encodeURIComponent(planId)}/execute`), {}); }
  cancelRun(runId) { return this.request('POST', this.t(`/runs/${encodeURIComponent(runId)}/cancel`), {}); }
  summary() { return this.request('GET', this.t('/control-summary')); }
  artifacts() { return this.request('GET', this.t('/artifacts')); }
  assistantStatus() { return this.request('GET', this.t('/assistant')); }
  ask(prompt, model) { return this.request('POST', this.t('/assistant'), {prompt: prompt.slice(0, 4000), model: model || undefined}, {timeout: 120000}); }
}

module.exports = {WorkspaceClient};
