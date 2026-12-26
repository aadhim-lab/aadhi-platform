import React, {useCallback, useEffect, useRef, useState} from 'react';
import {Empty, PageHeader, api, session, useRoute, useSession, when} from './ui.jsx';
import {Icon} from './nav.jsx';

// Account, trial, billing, environment and operator screens.

const rupees = paise => paise == null ? '—' : '₹' + (paise / 100).toLocaleString('en-IN', {minimumFractionDigits: paise % 100 ? 2 : 0, maximumFractionDigits: 2});
const day = seconds => seconds ? new Date(seconds * 1000).toLocaleDateString('en-IN', {day: 'numeric', month: 'short', year: 'numeric'}) : '—';
const ENV_LABEL = {sandbox: 'Sandbox (learning)', dev: 'Development', test: 'Test', prod: 'Production'};
const ROLE_TEXT = {
  owner: 'Everything, including billing, roles, environment and closing the organization.',
  admin: 'Approve plans, run agents, manage the team (members and viewers), billing and environment.',
  member: 'Create tasks, agents and apps. Cannot approve or manage the team.',
  billing: 'Read-only workspace access plus plan, payments and invoices.',
  viewer: 'Read-only: sees dashboards, runs and results. Cannot change anything.',
};
const PERMISSION_TEXT = {read: 'View workspace', write: 'Create and change', approve: 'Approve and run', manage_team: 'See the team',
  invite: 'Invite teammates', manage_roles: 'Change roles', billing: 'Billing and invoices', environment: 'Change where agents work', delete_org: 'Close organization'};

let asking = null; // several parts of the page want the same answer at the same moment
const askMe = () => asking ||= session().api('me').finally(() => { asking = null; });

/** The signed-in person's profile and organizations, refreshed on sign-in, organization change and account events. */
export function useMe() {
  const {ready, tenant} = useSession();
  const [me, setMe] = useState(null);
  const load = useCallback(async () => {
    if (!session()?.signedIn()) { setMe(null); return; }
    try {
      const data = await askMe();
      setMe(data);
      document.body.dataset.platformAdmin = String(Boolean(data.platform_admin));
    } catch { /* the session handler signs out on 401 */ }
  }, []);
  useEffect(() => { load(); }, [ready, tenant, load]);
  useEffect(() => {
    document.addEventListener('aadhi-account-changed', load);
    return () => document.removeEventListener('aadhi-account-changed', load);
  }, [load]);
  // The link in the email often opens in another tab or app: look again when the person comes back.
  const waiting = Boolean(me?.verification_required && !me.email_verified);
  useEffect(() => {
    if (!waiting) return;
    const back = () => { if (document.visibilityState === 'visible') load(); };
    document.addEventListener('visibilitychange', back);
    return () => document.removeEventListener('visibilitychange', back);
  }, [waiting, load]);
  const org = me?.organizations?.[tenant];
  return {me, org, tenant, ready, reload: load};
}

const changed = () => document.dispatchEvent(new Event('aadhi-account-changed'));

/** One line above every page: email to confirm, trial days left, read-only workspace, and the environment. */
export function AccountBanner() {
  const {me, org, ready} = useMe();
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  if (!ready || !me) return null;
  const sub = org?.subscription;
  const env = org?.environment || 'sandbox';
  async function resend() {
    setBusy(true);
    try {
      const result = await session().api('verify-email/resend', 'POST');
      setMessage(result.sent ? 'Sent. Check your inbox and spam folder.' : 'We could not send the email right now. Try again in a few minutes.');
    } catch (e) { setMessage(e.message); }
    finally { setBusy(false); }
  }
  const notices = [];
  if (me.mail_failing) notices.push(<div key="mail" className="acct-banner" data-tone="bad" role="alert">
    <Icon name="tower" /><p><strong>Aadhi’s emails are not going out.</strong> The mail server refuses them, so new people get no confirmation or password links. Check the mail login in the server settings.</p>
    <a className="acct-cta" href="/admin" data-page>Open operator admin</a></div>);
  if (me.verification_required && !me.email_verified && sub?.status !== 'expired') {
    const by = org?.confirm_email_by || 0;
    const late = me.confirmation_sent && by * 1000 <= Date.now();
    notices.push(<div key="verify" className="acct-banner" data-tone={late ? 'warn' : 'info'} role="status">
      <Icon name="user" /><p><strong>{late ? 'Confirm your email to carry on.' : 'Your account is ready.'}</strong> {late
        ? `Open the link we sent to ${me.email}. Until then you can look around, but not change anything.`
        : me.confirmation_sent ? `Please open the link we sent to ${me.email} by ${day(by)}, so that you keep access.`
          : `We will email a link to ${me.email}. Please open it when it arrives. You can start working now.`}</p>
      <button type="button" onClick={resend} disabled={busy}>{busy ? 'Sending…' : 'Send it again'}</button>
      {message && <small>{message}</small>}
    </div>);
  } else if (sub?.status === 'expired') {
    notices.push(<div key="expired" className="acct-banner" data-tone="bad" role="alert">
      <Icon name="tower" /><p><strong>This workspace is read-only.</strong> {sub.plan === 'trial'
        ? (sub.reset_on ? `The trial has ended. Choose a plan before ${day(sub.reset_on)} or the workspace data will be reset.` : 'The trial has ended. Choose a plan to start again.')
        : 'The paid period has ended. Renew to continue; your data is kept.'}</p>
      <a className="ax-primary acct-cta" href="/billing" data-page>Choose a plan</a>
    </div>);
  } else if (sub?.status === 'trial') {
    notices.push(<div key="trial" className="acct-banner acct-trial" data-tone={sub.days_left <= 2 ? 'warn' : 'info'} role="status">
      <Icon name="spark" /><p><strong>Free trial: {sub.days_left} {sub.days_left === 1 ? 'day' : 'days'} left</strong><span className="acct-more"> (until {day(sub.ends_at)}). Try every feature. Premium AI models come with a paid plan.</span></p>
      <a className="acct-cta" href="/billing" data-page>See plans</a>
    </div>);
  }
  return <div className="acct-banners">
    {notices}
    <a className="env-chip" data-env={env} href="/security" data-page title="Where your agents work. Select to change it.">
      <span aria-hidden="true" className="env-dot" />{ENV_LABEL[env]}</a>
  </div>;
}

/** Plan & billing: status, plans, online/UPI payment, invoice requests and invoices. */
export function Billing() {
  const path = useRoute();
  const {ready, tenant} = useSession();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [cycle, setCycle] = useState('monthly');
  const [busy, setBusy] = useState('');
  const [upi, setUpi] = useState(null);
  const [invoiceFor, setInvoiceFor] = useState('');
  const [invoice, setInvoice] = useState(null);
  const [notice, setNotice] = useState('');
  const top = useRef(null);
  const form = useRef(null);
  const active = path === '/billing';
  // Messages and the invoice form open away from the button that was pressed, so bring them into view.
  useEffect(() => { if (notice) top.current?.scrollIntoView({block: 'center', behavior: 'smooth'}); }, [notice]);
  useEffect(() => { if (invoiceFor) { form.current?.scrollIntoView({block: 'center', behavior: 'smooth'}); form.current?.querySelector('input')?.focus({preventScroll: true}); } }, [invoiceFor]);
  const load = useCallback(async () => {
    if (!ready || !tenant || !active) return;
    try { setData(await api(tenant, '/billing')); setError(''); } catch (e) { setError(e.message); }
  }, [ready, tenant, active]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!active) return;
    const result = new URLSearchParams(location.search).get('payment');
    if (result === 'paid') { setNotice('Payment received. Thank you! Your plan is active and your invoice is below.'); changed(); }
    if (result === 'failed') setNotice('The payment was not completed. Nothing was charged; you can try again.');
    if (result === 'pending') setNotice('Your payment is being confirmed by the bank. This page updates once it is done.');
  }, [active]);
  if (!active || !ready) return null;

  async function order(plan, method, extra = {}) {
    setBusy(plan + method); setNotice('');
    try {
      const result = await api(tenant, '/billing/orders', 'POST', {plan, cycle, method, ...extra});
      if (method === 'gateway' && result.payment_url) { location.href = result.payment_url; return; }
      if (method === 'upi') setUpi(result);
      if (method === 'invoice') { setInvoiceFor(''); setNotice('Invoice requested. We will email it within one business day; your workspace stays as it is meanwhile.'); }
      await load();
    } catch (e) { setNotice(e.message); }
    finally { setBusy(''); }
  }

  async function openUpi(row) {
    try { const payload = await api(tenant, `/billing/orders/${encodeURIComponent(row.id)}/upi`); setUpi({...row, upi: payload}); }
    catch (e) { setNotice(e.message); }
  }

  async function showInvoice(id) {
    try { setInvoice(await api(tenant, `/billing/orders/${encodeURIComponent(id)}/invoice`)); } catch (e) { setNotice(e.message); }
  }

  const sub = data?.subscription;
  const statusText = !sub ? '' : {
    trial: `Free trial · ${sub.days_left} ${sub.days_left === 1 ? 'day' : 'days'} left`, active: `Active until ${day(sub.ends_at)}`,
    expired: 'Read-only: trial or plan ended', complimentary: 'Complimentary access', pending_verification: 'Waiting for email confirmation',
  }[sub.status];
  const tone = {trial: 'info', active: 'good', expired: 'bad', complimentary: 'good', pending_verification: 'warn'}[sub?.status];

  return <div className="ax-page">
    <PageHeader title="Plan & billing">
      See your plan, choose a new one, and find your invoices. {data && (data.gateway || data.upi)
        ? `Pay ${data.gateway ? 'online by UPI, card or net banking' : 'by UPI'}, or ask for a GST invoice to pay by bank transfer.`
        : data ? 'To buy a plan, request an invoice and pay by bank transfer or UPI.' : ''}
    </PageHeader>
    {error && <p role="alert" className="ax-error">{error}</p>}
    {notice && <p role="status" className="acct-notice" ref={top}>{notice}</p>}
    {!data && !error && <p className="erp-muted">Loading your plan…</p>}
    {data && <>
      <section className="ax-panel" aria-labelledby="billing-status">
        <div className="ax-panel-head"><h2 id="billing-status">Current plan: {sub.plan === 'trial' ? 'Free trial' : (data.plans[sub.plan]?.name || sub.plan)}</h2>
          <span className="at-status" data-tone={tone}>{statusText}</span></div>
        {sub.status === 'trial' && <div className="ax-meter" role="meter" aria-label="Trial days used" aria-valuemin={0} aria-valuemax={sub.trial_days} aria-valuenow={sub.trial_days - sub.days_left}>
          <span style={{width: Math.min(100, 100 * (sub.trial_days - sub.days_left) / sub.trial_days) + '%'}} /></div>}
        <p className="ax-note">{sub.status === 'trial' && `We email you ${2} days before the trial ends. If no plan is chosen, the workspace turns read-only on ${day(sub.ends_at)} and its data is reset ${sub.grace_days} days later. Your account and team stay.`}
          {sub.status === 'expired' && sub.reset_on && `Workspace data will be reset on ${day(sub.reset_on)} unless a plan is paid.`}
          {sub.status === 'active' && 'We email you before each renewal date. Cancelling keeps the plan until the end of the paid period.'}
          {' '}<a href="https://aadhi.io/data-policy" target="_blank" rel="noopener">Data policy</a> · <a href="https://aadhi.io/refunds" target="_blank" rel="noopener">Refunds &amp; cancellation</a></p>
      </section>

      <div className="acct-cycle" role="group" aria-label="Billing cycle">
        <button type="button" aria-pressed={cycle === 'monthly'} onClick={() => setCycle('monthly')}>Monthly</button>
        <button type="button" aria-pressed={cycle === 'yearly'} onClick={() => setCycle('yearly')}>Yearly <small>2 months free</small></button>
      </div>
      <div className="ax-plan-grid">
        {Object.entries(data.plans).map(([id, plan]) => {
          const price = plan[cycle];
          const current = sub.plan === id && sub.status === 'active';
          return <article key={id} className="ax-plan-card" data-current={current}>
            <div className="ax-plan-top"><h3>{plan.name}</h3><strong>{price == null ? 'Custom' : rupees(price)}<small>{price == null ? '' : cycle === 'monthly' ? ' / month' : ' / year'}</small></strong></div>
            <p className="ax-plan-engine">For {plan.for.toLowerCase()}{price != null && ` · plus ${data.gst_percent}% GST`}</p>
            <ul>{plan.features.map(f => <li key={f}>{f}</li>)}</ul>
            {!data.can_manage ? <p className="ax-note">Ask an owner, admin or billing contact to change the plan.</p>
              : <div className="acct-pay">
                {price != null && data.gateway && <button type="button" className="ax-primary" disabled={!!busy} onClick={() => order(id, 'gateway')}>
                  {busy === id + 'gateway' ? 'Opening payment…' : current ? 'Renew online' : 'Pay online'}</button>}
                {price != null && data.upi && <button type="button" className={data.gateway ? '' : 'ax-primary'} disabled={!!busy} onClick={() => order(id, 'upi')}>
                  {busy === id + 'upi' ? 'Preparing…' : 'Pay by UPI'}</button>}
                <button type="button" className={price != null && !data.gateway && !data.upi ? 'ax-primary' : ''} disabled={!!busy} onClick={() => setInvoiceFor(id)}>{id === 'enterprise' ? 'Contact us for a quote' : 'Request an invoice'}</button>
              </div>}
          </article>;
        })}
      </div>
      {data.gateway_mode === 'test' && <p className="acct-notice" role="status"><strong>Test mode.</strong> Payments go through Razorpay's test environment; no real money moves. Use Razorpay's test UPI ID or test cards.</p>}
      {!data.gateway && !data.upi && <p className="ax-note">How to pay: select <strong>Request an invoice</strong>. We email the invoice and payment details from {data.contact} within one business day, and your plan starts once the payment arrives. Paying online opens soon.</p>}

      {invoiceFor && <div ref={form}><InvoiceRequest plan={data.plans[invoiceFor]} busy={!!busy} onCancel={() => setInvoiceFor('')}
        onSubmit={fields => order(invoiceFor, 'invoice', fields)} contact={data.contact} /></div>}

      <section className="ax-panel" aria-labelledby="billing-history">
        <h2 id="billing-history">Payments and invoices</h2>
        {!data.orders.length ? <Empty title="No payments yet">Your invoices appear here after each payment.</Empty>
          : <div className="acct-table-wrap"><table className="acct-table">
            <thead><tr><th scope="col">Order</th><th scope="col">Plan</th><th scope="col">Amount</th><th scope="col">Status</th><th scope="col">Date</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
            <tbody>{data.orders.map(row => <tr key={row.id}>
              <td><code>{row.id}</code>{row.invoice_no && <small>Invoice {row.invoice_no}</small>}</td>
              <td>{data.plans[row.plan]?.name || row.plan} · {row.cycle}</td>
              <td>{row.total ? rupees(row.total) : 'Quote'}</td>
              <td><span className="at-status" data-tone={{paid: 'good', verifying: 'info', pending: 'warn', invoice_requested: 'info', cancelled: 'muted'}[row.status]}>
                {{paid: 'Paid', verifying: 'Confirming', pending: 'Awaiting payment', invoice_requested: 'Invoice requested', cancelled: 'Cancelled'}[row.status] || row.status}</span></td>
              <td>{day(row.paid_at || row.created_at)}</td>
              <td className="acct-actions">
                {row.status === 'paid' && <button type="button" onClick={() => showInvoice(row.id)}>Invoice</button>}
                {row.status === 'pending' && row.method === 'gateway' && row.payment_url && <a className="ax-button" href={row.payment_url}>Pay now</a>}
                {['pending', 'verifying'].includes(row.status) && row.method === 'upi' && <button type="button" onClick={() => openUpi(row)}>UPI details</button>}
                {['pending', 'invoice_requested'].includes(row.status) && data.can_manage && <button type="button" onClick={async () => {
                  try { await api(tenant, `/billing/orders/${encodeURIComponent(row.id)}/cancel`, 'POST'); await load(); } catch (e) { setNotice(e.message); }
                }}>Cancel</button>}
              </td>
            </tr>)}</tbody></table></div>}
      </section>
    </>}
    {upi && <UpiDialog order={upi} tenant={tenant} onClose={() => { setUpi(null); load(); }} />}
    {invoice && <InvoiceDialog invoice={invoice} onClose={() => setInvoice(null)} />}
  </div>;
}

function InvoiceRequest({plan, busy, onCancel, onSubmit, contact}) {
  const [fields, setFields] = useState({name: '', gstin: '', address: '', note: ''});
  const set = key => e => setFields({...fields, [key]: e.target.value});
  return <form className="ax-panel acct-form" method="post" aria-labelledby="invoice-request-title" onSubmit={e => { e.preventDefault(); onSubmit(fields); }}>
    <h2 id="invoice-request-title">Request an invoice for {plan.name}</h2>
    <p className="ax-note">For bank transfer, purchase orders or a GST invoice before payment. We reply from {contact} within one business day.</p>
    <div className="acct-grid">
      <label>Billing name<input value={fields.name} onChange={set('name')} maxLength={200} placeholder="Company name on the invoice" /></label>
      <label>GSTIN (optional)<input value={fields.gstin} onChange={set('gstin')} maxLength={15} pattern="[0-9]{2}[A-Za-z0-9]{13}" title="15 characters, for example 29ABCDE1234F1Z5" placeholder="29ABCDE1234F1Z5" /></label>
    </div>
    <label>Billing address<textarea rows="2" value={fields.address} onChange={set('address')} maxLength={500} /></label>
    <label>Anything else? (optional)<textarea rows="2" value={fields.note} onChange={set('note')} maxLength={1000} placeholder="Number of users, PO number, preferred billing date…" /></label>
    <div className="ax-row"><button className="ax-primary" disabled={busy}>{busy ? 'Sending…' : 'Send request'}</button><button type="button" onClick={onCancel}>Cancel</button></div>
  </form>;
}

function Modal({title, onClose, children, wide}) {
  useEffect(() => {
    const onKey = e => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);
  return <div className="acct-modal" role="presentation" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
    <div className={'acct-modal-card' + (wide ? ' wide' : '')} role="dialog" aria-modal="true" aria-label={title}>
      <div className="acct-modal-head"><h2>{title}</h2><button type="button" className="icon-button" aria-label="Close" onClick={onClose}><Icon name="close" /></button></div>
      {children}
    </div>
  </div>;
}

function UpiDialog({order, tenant, onClose}) {
  const [reference, setReference] = useState('');
  const [message, setMessage] = useState('');
  const [done, setDone] = useState(order.status === 'verifying');
  const upi = order.upi;
  async function submit(e) {
    e.preventDefault();
    try {
      await api(tenant, `/billing/orders/${encodeURIComponent(order.id)}/upi-reference`, 'POST', {reference: reference.trim()});
      setDone(true); setMessage('Thanks! We will confirm the payment against our bank statement, usually within a few hours, and email your invoice.');
    } catch (e2) { setMessage(e2.message); }
  }
  return <Modal title="Pay by UPI" onClose={onClose}>
    <div className="upi-body">
      {upi.qr ? <img src={upi.qr} alt={'UPI QR code to pay ' + rupees(upi.amount) + ' to ' + upi.vpa} width="220" height="220" /> : null}
      <div>
        <p className="upi-amount">{rupees(upi.amount)}</p>
        <p>Scan with any UPI app (Google Pay, PhonePe, Paytm, BHIM or your bank's app), or pay to <strong>{upi.vpa}</strong> ({upi.name}).</p>
        <p className="ax-note">Order {order.id}. Keep the order number in the payment note.</p>
        <a className="ax-button ax-primary upi-app" href={upi.uri}>Open UPI app</a>
      </div>
    </div>
    {!done ? <form onSubmit={submit} className="acct-form" method="post">
      <label>UPI reference (UTR) after paying<input value={reference} onChange={e => setReference(e.target.value)} inputMode="numeric" minLength={6} maxLength={40} required placeholder="12-digit number from your UPI app" /></label>
      <button className="ax-primary">I have paid</button>
    </form> : <p role="status" className="acct-notice">{message || 'Payment reported. We are confirming it.'}</p>}
    {!done && message && <p role="alert" className="ax-error">{message}</p>}
  </Modal>;
}

function InvoiceDialog({invoice, onClose}) {
  const half = invoice.gst_percent / 2;
  return <Modal title={'Invoice ' + invoice.invoice_no} onClose={onClose} wide>
    <article className="invoice" id="invoice-print">
      <header><div><img src="/public/aadhi-mark-96.png" alt="" width="40" height="40" /><strong>{invoice.seller.name}</strong>
        <small>{invoice.seller.address}</small>{invoice.seller.gstin && <small>GSTIN {invoice.seller.gstin}</small>}<small>{invoice.seller.email}</small></div>
        <div className="invoice-meta"><h3>Tax invoice</h3><p>No. {invoice.invoice_no}</p><p>Date {day(invoice.paid_at)}</p><p>Order {invoice.id}</p></div></header>
      <section><h4>Billed to</h4><p>{invoice.billing_name || invoice.organization}</p>{invoice.billing_address && <p>{invoice.billing_address}</p>}{invoice.billing_gstin && <p>GSTIN {invoice.billing_gstin}</p>}</section>
      <table className="acct-table"><thead><tr><th>Description</th><th>Amount</th></tr></thead><tbody>
        <tr><td>{invoice.plan_name} subscription ({invoice.cycle}) · SAC 998314</td><td>{rupees(invoice.amount)}</td></tr>
        <tr><td>CGST {half}% + SGST {half}% (or IGST {invoice.gst_percent}%)</td><td>{rupees(invoice.tax)}</td></tr>
        <tr className="invoice-total"><td>Total paid</td><td>{rupees(invoice.total)}</td></tr>
      </tbody></table>
      <p className="ax-note">Paid {invoice.method === 'gateway' ? 'online' : invoice.method === 'upi' ? 'by UPI' : 'by bank transfer'}{invoice.payment_ref ? ', reference ' + invoice.payment_ref : ''}. This is a computer-generated invoice.</p>
    </article>
    <div className="ax-row"><button type="button" className="ax-primary" onClick={() => window.print()}>Print or save as PDF</button></div>
  </Modal>;
}

/** Workspace settings: environment, roles and permissions, sign-in and policies. */
export function WorkspaceSettings() {
  const path = useRoute();
  const {me, org, ready, tenant, reload} = useMe();
  const [env, setEnv] = useState(null);
  const [choice, setChoice] = useState('');
  const [ack, setAck] = useState(false);
  const [roles, setRoles] = useState(null);
  const [message, setMessage] = useState('');
  const active = path === '/security';
  useEffect(() => {
    if (!active || !ready || !tenant) return;
    api(tenant, '/environment').then(value => { setEnv(value); setChoice(value.environment); }).catch(e => setMessage(e.message));
    session().api('roles').then(setRoles).catch(() => {});
  }, [active, ready, tenant]);
  if (!active || !ready) return null;
  // Account details load after the page opens; wait for them instead of rendering half a page.
  if (!me) return <div className="ax-page"><p className="erp-muted" role="status">Loading your settings…</p></div>;
  const canSwitch = org?.permissions?.includes('environment');
  async function save(e) {
    e.preventDefault(); setMessage('');
    try {
      const value = await api(tenant, '/environment', 'PUT', {environment: choice, acknowledge: ack});
      setEnv(value); setAck(false); setMessage('Saved. This workspace is now labelled ' + ENV_LABEL[value.environment] + '.'); changed();
    } catch (e2) { setMessage(e2.message); }
  }
  async function acceptTerms() {
    try { await session().api('terms/accept', 'POST'); reload(); } catch (e) { setMessage(e.message); }
  }
  return <div className="ax-page">
    <PageHeader title="Workspace settings">
      Label the systems you work with, see what each role can do, and review the policies your organization works under.
    </PageHeader>
    {message && <p role="status" className="acct-notice">{message}</p>}
    <form className="ax-panel" onSubmit={save} method="post" aria-labelledby="env-title">
      <div className="ax-panel-head"><h2 id="env-title">Which systems you work with</h2>{env && <span className="env-chip" data-env={env.environment}><span className="env-dot" aria-hidden="true" />{ENV_LABEL[env.environment]}</span>}</div>
      <p className="ax-note">This label tells everyone on your team what kind of systems this workspace is connected to. It does not limit your agents: they work in any system you connect, and ask for your approval before they change anything there. While you are learning, connect only the sample company.</p>
      <div className="env-options" role="radiogroup" aria-label="Environment">
        {(env?.options || []).map(option => <label key={option.id} className="env-option" data-env={option.id} data-checked={choice === option.id}>
          <input type="radio" name="environment" value={option.id} checked={choice === option.id} disabled={!canSwitch} onChange={() => setChoice(option.id)} />
          <strong>{ENV_LABEL[option.id]}</strong><span>{(d => d.charAt(0).toUpperCase() + d.slice(1))(option.description.split(": ").slice(1).join(": "))}</span>
        </label>)}
      </div>
      {choice && choice !== 'sandbox' && choice !== env?.environment && <label className="acct-check">
        <input type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)} required />
        <span>I confirm that our organization is responsible for what we approve agents to do in our own systems and accounts, as set out in the <a href="https://aadhi.io/terms#responsibility" target="_blank" rel="noopener">customer responsibility terms</a>.</span>
      </label>}
      {canSwitch ? <div className="ax-row"><button className="ax-primary" disabled={!env || choice === env.environment}>Save</button></div>
        : <p className="ax-note">Only owners and admins can change this.</p>}
      {env?.acknowledged_at && <p className="ax-note">Responsibility confirmed {when(env.acknowledged_at * 1000)}.</p>}
    </form>

    <section className="ax-panel" aria-labelledby="roles-title">
      <div className="ax-panel-head"><h2 id="roles-title">Roles and permissions</h2>{org && <span className="at-status" data-tone="info">Your role: {session().role()}</span>}</div>
      {roles && <div className="acct-table-wrap"><table className="acct-table acct-matrix">
        <thead><tr><th scope="col">Role</th>{Object.keys(PERMISSION_TEXT).map(p => <th scope="col" key={p}>{PERMISSION_TEXT[p]}</th>)}</tr></thead>
        <tbody>{roles.roles.map(role => <tr key={role.id}><th scope="row"><strong>{role.id}</strong><small>{ROLE_TEXT[role.id]}</small></th>
          {Object.keys(PERMISSION_TEXT).map(p => <td key={p}>{role.permissions.includes(p) ? <span className="perm-yes" aria-label="Allowed">✓</span> : <span className="perm-no" aria-label="Not allowed">–</span>}</td>)}
        </tr>)}</tbody></table></div>}
      <p className="ax-note">Owners invite admins, members, billing contacts and viewers; admins invite members and viewers. Manage people on the <a href="/settings" data-page>Team</a> page.</p>
    </section>

    <section className="ax-panel" aria-labelledby="signin-title">
      <h2 id="signin-title">Sign-in and data</h2>
      <ul className="ax-list acct-facts">
        <li><strong>Sessions</strong><span>You stay signed in while you work. A session ends after 12 hours without activity or 30 days in all, and when you sign out.</span></li>
        <li><strong>Email</strong><span>{me?.email} · {me?.email_verified ? 'confirmed' : 'not confirmed yet'}</span></li>
        <li><strong>Policies</strong><span>{me?.terms_version === me?.current_terms_version ? `Accepted version ${me.terms_version}.`
          : <>Version {me?.current_terms_version} is current. <button type="button" onClick={acceptTerms}>Accept</button></>}{' '}
          <a href="https://aadhi.io/privacy" target="_blank" rel="noopener">Privacy</a> · <a href="https://aadhi.io/data-policy" target="_blank" rel="noopener">Data</a> · <a href="https://aadhi.io/terms" target="_blank" rel="noopener">Terms</a> · <a href="https://aadhi.io/acceptable-use" target="_blank" rel="noopener">Acceptable use</a></span></li>
      </ul>
    </section>
  </div>;
}

/** Operator console for Aadhi staff (AADHI_PLATFORM_ADMINS): confirm payments, extend trials, see emails. */
export function OperatorAdmin() {
  const path = useRoute();
  const {me, ready} = useMe();
  const [tab, setTab] = useState('orders');
  const [orgs, setOrgs] = useState(null);
  const [orders, setOrders] = useState(null);
  const [emails, setEmails] = useState(null);
  const [message, setMessage] = useState('');
  const [detail, setDetail] = useState(null);
  const active = path === '/admin';
  const load = useCallback(async () => {
    if (!active || !ready || !me?.platform_admin) return;
    try {
      const [o, b, m] = await Promise.all([session().api('admin/organizations'), session().api('admin/orders'), session().api('admin/emails')]);
      setOrgs(o); setOrders(b); setEmails(m);
    } catch (e) { setMessage(e.message); }
  }, [active, ready, me]);
  useEffect(() => { load(); }, [load]);
  if (!active || !ready) return null;
  if (me && !me.platform_admin) return <div className="ax-page"><Empty title="Operator access only">{me.operator_pending
    ? 'Your address is on the operator list. Confirm your mailbox with the link we email you to turn operator access on.'
    : 'This page is for Aadhi operators.'}</Empty>
    {me.operator_pending && <button type="button" onClick={() => session().api('verify-email/resend', 'POST').then(r => setMessage(r.sent ? 'Link sent to ' + me.email + '.' : 'Email delivery is not set up yet; the link is recorded but cannot be sent.')).catch(e => setMessage(e.message))}>Email me the link</button>}
    {message && <p role="status" className="acct-notice">{message}</p>}</div>;
  async function act(fn) { setMessage(''); try { const r = await fn(); setMessage(r?.invoice_no ? 'Marked paid. Invoice ' + r.invoice_no : 'Saved.'); await load(); } catch (e) { setMessage(e.message); } }
  const pending = orders?.filter(o => ['verifying', 'invoice_requested', 'pending'].includes(o.status)).length || 0;
  return <div className="ax-page">
    <PageHeader title="Operator admin" actions={<button type="button" onClick={() => act(() => session().api('admin/lifecycle/run', 'POST'))}>Run trial checks now</button>}>
      Support back office: look up any customer, reset passwords, confirm emails, review an organization's usage and activity, confirm payments and extend trials.
    </PageHeader>
    {message && <p role="status" className="acct-notice">{message}</p>}
    <nav className="acct-tabs" aria-label="Operator sections">
      {[['orders', `Payments (${pending} open)`], ['orgs', `Organizations (${orgs?.length ?? '…'})`], ['users', 'Users'], ['emails', 'Email']].map(([id, label]) =>
        <button key={id} type="button" aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}
    </nav>
    {tab === 'orders' && orders && <div className="acct-table-wrap"><table className="acct-table">
      <thead><tr><th>Order</th><th>Organization</th><th>Plan</th><th>Amount</th><th>Method</th><th>Status</th><th>Reference</th><th /></tr></thead>
      <tbody>{orders.map(o => <tr key={o.id}><td><code>{o.id}</code><small>{when(o.created_at * 1000)}</small></td><td>{o.organization}<small>{o.requested_by}{o.billing_gstin ? ' · GSTIN ' + o.billing_gstin : ''}</small>{o.note && <small>{o.note}</small>}</td>
        <td>{o.plan} · {o.cycle}</td><td>{o.total ? rupees(o.total) : 'Quote'}</td><td>{o.method}</td><td>{o.status}</td><td>{o.payment_ref || '—'}{o.invoice_no && <small>{o.invoice_no}</small>}</td>
        <td>{o.status !== 'paid' && o.status !== 'cancelled' && <button type="button" onClick={() => {
          const reference = prompt('Bank or UPI reference for ' + o.id, o.payment_ref || '');
          if (!reference) return;
          let amount = null;
          if (!o.total) { const value = prompt('Amount received in rupees, including GST'); if (!value) return; amount = Math.round(parseFloat(value) * 100); }
          act(() => session().api(`admin/orders/${encodeURIComponent(o.id)}/paid`, 'POST', {reference, amount}));
        }}>Mark paid</button>}</td></tr>)}</tbody></table></div>}
    {tab === 'orgs' && orgs && <div className="acct-table-wrap"><table className="acct-table">
      <thead><tr><th>Organization</th><th>Owner</th><th>Members</th><th>Plan</th><th>Status</th><th>Ends</th><th /></tr></thead>
      <tbody>{orgs.map(o => <tr key={o.id}><td><button type="button" className="acct-linkish" onClick={() => setDetail(o.id)}>{o.name}</button><small>{o.created_at}</small></td><td>{o.owner_email}</td><td>{o.members}</td><td>{o.plan}</td><td>{o.status}{o.reset_at && <small>reset {day(o.reset_at)}</small>}</td><td>{day(o.ends_at)}</td>
        <td className="acct-actions"><button type="button" title="Extend the trial or plan by 7 days" onClick={() => act(() => session().api(`admin/organizations/${encodeURIComponent(o.id)}/subscription`, 'POST', {extend_days: 7}))}>Add 7 days</button>
          <button type="button" onClick={() => { if (confirm('Give ' + o.name + ' free access with no end date?')) act(() => session().api(`admin/organizations/${encodeURIComponent(o.id)}/subscription`, 'POST', {status: 'complimentary', plan: 'complimentary'})); }}>Give free access</button>
          <button type="button" onClick={() => setDetail(o.id)}>Details</button></td></tr>)}</tbody></table></div>}
    {tab === 'users' && <UserSupport onOpenOrg={setDetail} />}
    {detail && <OrganizationDetail tenant={detail} onClose={() => { setDetail(null); load(); }} />}
    {tab === 'emails' && emails && <section className="ax-panel">
      <p className="ax-note">{emails.smtp_configured ? 'SMTP is configured: emails are delivered.' : 'SMTP is not configured: emails are recorded here but not delivered. Set AADHI_SMTP_HOST, AADHI_SMTP_USER and AADHI_SMTP_PASSWORD.'}</p>
      <ul className="ax-list">{emails.emails.map(m => <li key={m.id} className="ax-history"><div><strong>{m.subject}</strong><small>{m.recipient} · {m.kind} · {when(m.created_at)}{m.error ? ' · ' + m.error : ''}</small></div>
        <span className="at-status" data-tone={m.status === 'sent' ? 'good' : m.status === 'failed' ? 'bad' : 'muted'}>{m.status}</span></li>)}</ul>
    </section>}
  </div>;
}

const ACTION_TEXT = {
  email_verified: 'Email confirmed', password_reset: 'Password reset by the user', operator_password_reset: 'Reset link sent by support',
  operator_email_confirmed: 'Email confirmed by support', operator_signed_out: 'Signed out everywhere by support',
  operator_suspended: 'Account suspended', operator_restored: 'Account restored', internal_organization: 'Marked internal',
  subscription_changed_by_operator: 'Plan changed by support',
};
const stamp = value => value ? when(value > 1e12 ? value : value * 1000) : '—';
const verifiedText = u => u.email_verified_at ? (u.email_verified_method === 'operator' ? 'Confirmed by support' : 'Confirmed') : 'Not confirmed';

/** Support actions for one person. Operators never see or set passwords: they send a reset link. */
function UserActions({user, onDone}) {
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  async function run(label, path, body) {
    if (busy) return;
    setBusy(true); setNote('');
    try {
      const r = await session().api(`admin/users/${encodeURIComponent(user.id)}/${path}`, 'POST', body);
      if (path === 'password-reset') setNote(r.delivery === 'sent' ? `Reset link emailed to ${r.email}. It works once, for 1 hour.` : `Email could not be sent (${r.delivery}). Give the person this one-time link: ${r.link}`);
      else if (path === 'sign-out') setNote(`Signed out of ${r.sessions_ended} session${r.sessions_ended === 1 ? '' : 's'}.`);
      else setNote(label + ' done.');
      onDone?.();
    } catch (e) { setNote(e.message); } finally { setBusy(false); }
  }
  return <div className="acct-user-actions">
    <div className="acct-actions">
      <button type="button" disabled={busy || Boolean(user.suspended_at)} onClick={() => run('Reset', 'password-reset')}>Send password reset</button>
      {!user.email_verified_at && <button type="button" disabled={busy} onClick={() => run('Email confirmation', 'verify-email')}>Confirm email</button>}
      <button type="button" disabled={busy} onClick={() => run('Sign out', 'sign-out')}>Sign out everywhere</button>
      {user.suspended_at
        ? <button type="button" disabled={busy} onClick={() => run('Restore', 'suspension', {suspended: false})}>Restore account</button>
        : <button type="button" className="danger" disabled={busy} onClick={() => { const reason = prompt('Why suspend ' + user.email + '? They will be signed out and cannot sign in until restored.'); if (reason !== null) run('Suspension', 'suspension', {suspended: true, reason}); }}>Suspend</button>}
    </div>
    {note && <p role="status" className="acct-note-line">{note}</p>}
  </div>;
}

function UserSupport({onOpenOrg}) {
  const [query, setQuery] = useState('');
  const [users, setUsers] = useState(null);
  const [message, setMessage] = useState('');
  const search = useCallback(async q => {
    try { setUsers(await session().api('admin/users?q=' + encodeURIComponent(q || ''))); setMessage(''); } catch (e) { setMessage(e.message); }
  }, []);
  useEffect(() => { search(''); }, [search]);
  return <section className="ax-panel">
    <form className="acct-search" role="search" onSubmit={e => { e.preventDefault(); search(query); }}>
      <label>Find a user<input type="search" value={query} placeholder="Email or part of it" onChange={e => setQuery(e.target.value)} maxLength={254} /></label>
      <button type="submit">Search</button>
    </form>
    {message && <p role="status" className="acct-notice">{message}</p>}
    {users && !users.length && <p className="ax-note">No users match.</p>}
    {users && users.length > 0 && <div className="acct-table-wrap"><table className="acct-table">
      <thead><tr><th>User</th><th>Organizations</th><th>Email status</th><th>Last sign-in</th><th>Support</th></tr></thead>
      <tbody>{users.map(u => <tr key={u.id}><td>{u.email}<small>joined {stamp(typeof u.created_at === 'string' ? Date.parse(u.created_at.replace(' ', 'T') + 'Z') : u.created_at)}</small>{u.suspended_at && <small className="acct-bad">Suspended</small>}</td>
        <td>{u.memberships.length ? u.memberships.map(m => <button key={m.tenant_id} type="button" className="acct-linkish" onClick={() => onOpenOrg(m.tenant_id)}>{m.name} · {m.role}</button>) : '—'}</td>
        <td className="acct-nowrap">{verifiedText(u)}</td><td className="acct-nowrap">{stamp(u.last_login_at)}</td>
        <td><UserActions user={u} onDone={() => search(query)} /></td></tr>)}</tbody></table></div>}
  </section>;
}

function OrganizationDetail({tenant, onClose}) {
  const [data, setData] = useState(null);
  const [message, setMessage] = useState('');
  const load = useCallback(async () => {
    try { setData(await session().api('admin/organizations/' + encodeURIComponent(tenant))); } catch (e) { setMessage(e.message); }
  }, [tenant]);
  useEffect(() => { load(); }, [load]);
  const sub = data?.subscription;
  return <Modal title={data ? data.organization.name : 'Organization'} onClose={onClose} wide>
    {message && <p role="status" className="acct-notice">{message}</p>}
    {!data && !message && <p className="ax-note">Loading…</p>}
    {data && <div className="acct-org-detail">
      <div className="acct-kv">
        <div><span>Plan</span><strong>{sub?.plan} · {sub?.status}</strong>{sub?.ends_at ? <small>ends {day(sub.ends_at)}</small> : null}</div>
        <div><span>Environment</span><strong>{ENV_LABEL[data.environment?.environment] || data.environment?.environment || '—'}</strong></div>
        <div><span>AI requests, 30 days</span><strong>{data.usage.ai_requests_30d.toLocaleString('en-IN')}</strong></div>
        <div><span>Stored records</span><strong>{data.usage.total_records.toLocaleString('en-IN')}</strong></div>
        <div><span>Created</span><strong>{String(data.organization.created_at).slice(0, 10)}</strong><small>ID <code>{data.organization.id.slice(0, 8)}</code></small></div>
      </div>
      <h3>Members</h3>
      <ul className="ax-list">{data.members.map(m => <li key={m.id} className="ax-history acct-member"><div><strong>{m.email}</strong><small>{m.role} · {verifiedText(m)} · last sign-in {stamp(m.last_login_at)}{m.suspended_at ? ' · suspended' : ''}</small></div>
        <UserActions user={m} onDone={load} /></li>)}</ul>
      {data.invitations.length > 0 && <><h3>Open invitations</h3><ul className="ax-list">{data.invitations.map(i => <li key={i.email} className="ax-history"><div><strong>{i.email}</strong><small>{i.role} · expires {day(i.expires_at)}</small></div></li>)}</ul></>}
      {Object.keys(data.usage.records).length > 0 && <><h3>Data by area</h3><div className="acct-chips">{Object.entries(data.usage.records).slice(0, 16).map(([k, v]) => <span key={k} className="acct-chip">{k.replace(/_/g, ' ')} <strong>{v.toLocaleString('en-IN')}</strong></span>)}</div></>}
      <h3>Payments</h3>
      {data.orders.length ? <ul className="ax-list">{data.orders.map(o => <li key={o.id} className="ax-history"><div><strong>{o.plan} · {o.cycle} · {o.total ? rupees(o.total) : 'Quote'}</strong><small>{o.method} · {o.status}{o.invoice_no ? ' · ' + o.invoice_no : ''} · {stamp(o.created_at)}</small></div></li>)}</ul> : <p className="ax-note">No orders yet.</p>}
      <h3>Activity</h3>
      {data.events.length ? <ul className="ax-list">{data.events.map((e, i) => <li key={i} className="ax-history"><div><strong>{ACTION_TEXT[e.action] || e.action.replace(/_/g, ' ')}</strong><small>{stamp(e.occurred_at)}{e.user_email ? ' · ' + e.user_email : ''}{e.detail ? ' · ' + e.detail : ''}</small></div></li>)}</ul> : <p className="ax-note">No account activity recorded yet.</p>}
    </div>}
  </Modal>;
}
