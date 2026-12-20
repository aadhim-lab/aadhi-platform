'use strict';
// Live smoke test of the desktop client against a real Aadhi server: sign-in, chat
// (streaming, follow-up, links), uploads, search, an agent task end to end, and
// session renewal. Needs a verified QA account in AADHI_QA_EMAIL / AADHI_QA_PASSWORD.
const {WorkspaceClient} = require('../src/main/workspace.js');
const mem = {}; const sec = {};
const store = {get: k => mem[k], set: (k, v) => { mem[k] = v; }, getSecret: k => sec[k] || '', setSecret: (k, v) => { sec[k] = v; }};
const ws = new WorkspaceClient(store);
ws.canRemember = () => true;
const t0 = () => Date.now();
// A run's per-step output: the API returns it in `results`, as a JSON list (sometimes as text).
// A run that "succeeds" without producing anything fails the check.
function stepResults(r) {
  let results = r.results;
  if (typeof results === 'string') { try { results = JSON.parse(results); } catch { throw new Error('run results are not JSON'); } }
  const empty = v => v == null || (typeof v === 'string' && !v.trim()) || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length);
  if (!Array.isArray(results) || !results.length || results.every(empty)) throw new Error('run succeeded but returned no result');
  return results;
}
const out = [];
async function step(name, fn) {
  const s = t0();
  try { const r = await fn(); out.push({name, ok: true, ms: Date.now() - s, info: r}); console.log('PASS', name, Date.now() - s + 'ms', r ? JSON.stringify(r).slice(0, 300) : ''); }
  catch (e) { out.push({name, ok: false, ms: Date.now() - s, error: e.message}); console.log('FAIL', name, Date.now() - s + 'ms', e.message.slice(0, 400)); }
}
(async () => {
  const email = process.env.AADHI_QA_EMAIL, password = process.env.AADHI_QA_PASSWORD;
  const server = process.env.AADHI_URL || 'https://aadhi.online';
  if (!email || !password) { console.log('SKIP live smoke: set AADHI_QA_EMAIL and AADHI_QA_PASSWORD for a verified QA account.'); return; }
  store.set('workspaceUrl', server);
  await step('health', () => ws.health());
  await step('sign in', async () => { const s = await ws.login(email, password, server); return {signedIn: s.signedIn, tenants: s.tenants.length, verified: ws.me?.email_verified}; });
  await step('agents catalogue', async () => (await ws.agents()).length ?? 'ok');
  await step('chat: streaming assistant', async () => {
    let text = '', route = null, first = 0; const s = Date.now();
    const r = await ws.assistantStream({prompt: 'In one sentence, what is an ERP system?', model: 'auto', messages: [], file_ids: [], urls: [], web: 'off', safe: 'strict'}, ev => { if (ev.type === 'text') { if (!first) first = Date.now() - s; text += ev.text; } if (ev.type === 'route') route = ev; });
    if (r === null) throw new Error('stream endpoint missing');
    if (!text.trim()) throw new Error('empty answer');
    return {firstTokenMs: first, route: route && (route.label || route.model || route.provider), answer: text.slice(0, 160)};
  });
  await step('chat: second question (warm) first-token time', async () => {
    let text = '', first = 0; const s = Date.now();
    await ws.assistantStream({prompt: 'Give two benefits of inventory forecasting.', model: 'auto', web: 'off', safe: 'strict'}, ev => { if (ev.type === 'text') { if (!first) first = Date.now() - s; text += ev.text; } });
    return {firstTokenMs: first, totalMs: Date.now() - s, answer: text.slice(0, 120)};
  });
  await step('chat: follow-up keeps context', async () => {
    let text = '';
    await ws.assistantStream({prompt: 'And name one example product of it.', model: 'auto', messages: [{role: 'user', content: 'In one sentence, what is an ERP system?'}, {role: 'assistant', content: 'An ERP system integrates core business processes like finance, inventory and HR in one software platform.'}], web: 'off', safe: 'strict'}, ev => { if (ev.type === 'text') text += ev.text; });
    return text.slice(0, 160);
  });
  await step('chat: reads a web link', async () => {
    let text = '';
    await ws.assistantStream({prompt: 'Summarise https://aadhi.io in one line.', model: 'auto', urls: ['https://aadhi.io'], web: 'auto', safe: 'strict'}, ev => { if (ev.type === 'text') text += ev.text; });
    return text.slice(0, 160);
  });
  await step('upload a file', async () => ws.uploadFile('note.txt', Buffer.from('Quarterly revenue was 42 lakh.').toString('base64')));
  await step('Aadhi Search', async () => { const r = await ws.search('ERP software India'); return {results: r.results?.length, first: r.results?.[0]?.title}; });
  let plan;
  await step('agent task: create job + plan (agent 55)', async () => {
    const job = await ws.createJob(JSON.stringify({records: [{sku: 'A1', qty: 4, price: 120}, {sku: 'B2', qty: 0, price: 80}], columns: ['sku', 'qty', 'price']}));
    plan = await ws.createPlan(job.id, 55);
    return {job: job.id, plan: plan.id, status: plan.status};
  });
  let run;
  await step('approve + execute', async () => { await ws.review(plan.id, 'approved'); run = await ws.execute(plan.id); return {run: run.id || run.run_id, status: run.status}; });
  await step('run finishes with a result', async () => {
    const id = run.id || run.run_id;
    for (let i = 0; i < 40; i++) {
      const runs = await ws.runs();
      const r = (runs.items || runs).find(x => x.id === id);
      if (r && ['succeeded', 'completed', 'failed', 'cancelled'].includes(r.status)) {
        if (r.status !== 'succeeded' && r.status !== 'completed') throw new Error('run ' + r.status + ': ' + JSON.stringify(r).slice(0, 300));
        return {status: r.status, output: JSON.stringify(stepResults(r)).slice(0, 200)};
      }
      await new Promise(res => setTimeout(res, 3000));
    }
    throw new Error('run did not finish in 2 minutes');
  });
  await step('session keep-alive', () => ws.keepAlive());
  await step('expired token renews quietly', async () => { store.setSecret('workspace.token', 'expired-token'); await ws.profile(); return {renewed: sec['workspace.token'] !== 'expired-token'}; });
  await step('sign out', async () => (await ws.logout()).signedIn === false);
  const failed = out.filter(o => !o.ok);
  const slowChat = out.filter(o => o.name.startsWith('chat') && o.info?.firstTokenMs > 20000);
  for (const o of slowChat) console.log('SLOW', o.name, 'first token after', o.info.firstTokenMs, 'ms');
  console.log(`${out.length - failed.length}/${out.length} live steps passed`);
  if (failed.length || slowChat.length) process.exit(1);
})();
