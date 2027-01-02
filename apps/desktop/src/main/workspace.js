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
  get connected() { return Boolean((this.token || this.store.getSecret('workspace.password')) && this.tenant); }

  canRemember() {
    try { return require('electron').safeStorage.isEncryptionAvailable(); } catch { return false; }
  }

  // If a session still lapses (older servers issue fixed one-hour sessions), "stay
  // signed in" keeps the password in the OS-encrypted store to renew quietly.
  async renew() {
    const email = this.store.get('workspaceEmail');
    const password = this.store.getSecret('workspace.password');
    if (!email || !password || !this.canRemember()) return false;
    if (!this.renewing) {
      this.renewing = this.request('POST', '/api/login', {email, password}, {auth: false, timeout: 20000})
        .then(result => { this.store.setSecret('workspace.token', result.access_token); return true; })
        .catch(error => { if (/Aadhi 40[013]/.test(error.message)) this.store.setSecret('workspace.password', ''); return false; })
        .finally(() => { this.renewing = null; });
    }
    return this.renewing;
  }

  // Sessions slide on the server: any authenticated call renews them. This keeps
  // an idle desktop signed in; older servers without the route are ignored.
  async keepAlive() {
    if (!this.token || !this.base) return false;
    try {
      const result = await this.send('POST', '/api/session/refresh', undefined, {timeout: 15000});
      if (result?.access_token && result.access_token !== this.token) this.store.setSecret('workspace.token', result.access_token);
      return true;
    } catch (error) {
      if (error.expired) return this.renew();
      return false;
    }
  }

  // Retries: always on a stale session; on 502/503/504 and network errors only
  // for reads and the text assistant, so nothing is created twice.
  async request(method, route, body, options = {}) {
    const retryable = method === 'GET' || options.retry;
    for (let attempt = 0; ; attempt++) {
      try {
        return await this.send(method, route, body, options);
      } catch (error) {
        if (error.expired && attempt === 0 && await this.renew()) continue;
        if (error.expired) { this.store.setSecret('workspace.token', ''); throw new Error('Your Aadhi session expired. Sign in again in Settings → Workspace (tick "Stay signed in" to avoid this).'); }
        const transient = /^Aadhi 50[234]\b/.test(error.message) || error.name === 'TypeError' || error.name === 'TimeoutError';
        if (!retryable || !transient || attempt >= 2) throw error;
        await new Promise(resolve => setTimeout(resolve, attempt === 0 ? 1500 : 4000));
      }
    }
  }

  async send(method, route, body, {auth = true, timeout = 30000} = {}) {
    if (!this.base) throw new Error('Set the Aadhi workspace address in Settings.');
    const headers = {'Accept': 'application/json'};
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (auth) {
      if (!this.token) {
        if (this.store.getSecret('workspace.password')) throw Object.assign(new Error('expired'), {expired: true});
        throw new Error('Sign in to your Aadhi workspace first (Settings → Workspace).');
      }
      headers.Authorization = 'Bearer ' + this.token;
    }
    const response = await fetch(this.base + route, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(timeout),
    });
    if (response.status === 401 && auth) throw Object.assign(new Error('expired'), {expired: true});
    if (response.status === 204) return null;
    const text = await response.text();
    let data;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    if (!response.ok) {
      let detail = data && typeof data === 'object' ? data.detail : data;
      // Structured errors such as {code: 'subscription_expired', message} read as their message.
      if (detail && typeof detail === 'object' && !Array.isArray(detail)) detail = detail.message || detail.detail || detail.code || detail;
      const error = new Error(`Aadhi ${response.status}: ${typeof detail === 'string' ? detail : JSON.stringify(detail) || response.statusText}`);
      error.code = data?.code || data?.detail?.code;
      if (error.code === 'subscription_expired') this.meAt = 0;
      throw error;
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

  async login(email, password, url, remember = true) {
    if (url) this.store.set('workspaceUrl', url);
    const result = await this.request('POST', '/api/login', {email, password}, {auth: false});
    this.store.setSecret('workspace.token', result.access_token);
    this.store.setSecret('workspace.password', remember && this.canRemember() ? password : '');
    this.store.set('workspaceEmail', email);
    const me = await this.profile();
    if (me.tenants?.length && !me.tenants.some(t => t.id === this.tenant)) this.store.set('tenantId', me.tenants[0].id);
    return this.status();
  }

  async register(email, password, tenantName, url, remember = true, acceptTerms = undefined) {
    if (url) this.store.set('workspaceUrl', url);
    await this.request('POST', '/api/register', {email, password, tenant_name: tenantName, accept_terms: acceptTerms}, {auth: false});
    return this.login(email, password, undefined, remember);
  }

  async logout() {
    try { if (this.token) await this.request('POST', '/api/logout', undefined, {timeout: 5000}); } catch {}
    this.store.setSecret('workspace.token', '');
    this.store.setSecret('workspace.password', '');
    this.me = null;
    this.meAt = 0;
    return this.status();
  }

  resendVerification() { return this.request('POST', '/api/verify-email/resend', {}); }

  async profile() {
    this.me = await this.request('GET', '/api/me');
    this.meAt = Date.now();
    return this.me;
  }

  // Keeps the plan and trial days current. Asks at most every 5 minutes, or every
  // minute while something is waiting on the person (an ended plan, an unconfirmed
  // email). Resolves to true when what the app shows has changed.
  async refreshProfile() {
    if (!this.token || this.refreshing) return false;
    const waiting = this.access()?.readOnly || this.me?.email_verified === false;
    if (this.me && Date.now() - (this.meAt || 0) < (waiting ? 60000 : 300000)) return false;
    const before = JSON.stringify(this.status());
    this.refreshing = true;
    try { await this.profile(); } catch { this.meAt = Date.now(); } finally { this.refreshing = false; }
    return JSON.stringify(this.status()) !== before;
  }

  // The organization's trial or plan, or null when the server does not report one.
  // The server enforces it (402 on changes); the app only explains it.
  access() {
    const org = this.me?.organizations?.[this.tenant];
    const sub = org?.subscription;
    if (!sub?.status) return null;
    return {status: sub.status, plan: sub.plan, daysLeft: sub.days_left ?? null, endsAt: sub.ends_at || null, resetOn: sub.reset_on || null,
      readOnly: Boolean(sub.read_only), canBuy: !org.permissions || org.permissions.includes('billing')};
  }

  status() {
    return {url: this.base, email: this.store.get('workspaceEmail'), signedIn: Boolean(this.token || this.store.getSecret('workspace.password')), remembered: Boolean(this.store.getSecret('workspace.password')),
      tenantId: this.tenant, tenants: this.me?.tenants || [], emailVerified: this.me ? this.me.email_verified !== false : true,
      confirmEmailBy: this.me?.organizations?.[this.tenant]?.confirm_email_by || null, access: this.access()};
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
  // Streaming assistant (multi-turn, routed across Claude/OpenAI/DeepSeek/
  // local on the server). Returns null when the server is older and lacks it.
  async assistantStream(body, onEvent, signal) {
    if (!this.token && !(await this.renew())) throw new Error('Sign in to your Aadhi workspace first (Settings → Workspace).');
    for (let attempt = 0; attempt < 2; attempt++) {
      const response = await fetch(this.base + this.t('/assistant/stream'), {method: 'POST', signal,
        headers: {'Content-Type': 'application/json', Accept: 'text/event-stream', Authorization: 'Bearer ' + this.token}, body: JSON.stringify(body)});
      if (response.status === 401 && attempt === 0 && await this.renew()) continue;
      if (response.status === 404 || response.status === 405) return null;
      if (!response.ok) {
        let detail = '';
        try { const data = await response.json(); detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail); } catch {}
        throw new Error(`Aadhi ${response.status}: ${detail || response.statusText}`);
      }
      const decoder = new TextDecoder();
      let buffer = '';
      for await (const chunk of response.body) {
        buffer += decoder.decode(chunk, {stream: true});
        let index;
        while ((index = buffer.indexOf('\n')) >= 0) {
          const line = buffer.slice(0, index).trim();
          buffer = buffer.slice(index + 1);
          if (!line.startsWith('data:')) continue;
          let event;
          try { event = JSON.parse(line.slice(5).trim()); } catch { continue; }
          if (event.type === 'error') throw new Error(`Aadhi ${event.status || 502}: ${event.message || 'Model request failed'}`);
          onEvent(event);
        }
      }
      return true;
    }
    throw new Error('Your Aadhi session expired. Sign in again in Settings → Workspace.');
  }

  uploadFile(name, dataBase64) { return this.request('POST', this.t('/assistant/files'), {name, data_base64: dataBase64}, {timeout: 60000}); }
  search(query, safe = true) { return this.request('GET', this.t('/search') + '?' + new URLSearchParams({q: query, safe: safe ? 'strict' : 'moderate'}), undefined, {timeout: 20000}); }

  ask(prompt, model) { return this.request('POST', this.t('/assistant'), {prompt: prompt.slice(0, 4000), model: model || undefined}, {timeout: 120000, retry: true}); }
}

module.exports = {WorkspaceClient};
