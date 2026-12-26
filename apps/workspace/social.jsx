import React, {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {Empty, PageHeader, Status, api, session, tenantPath, useRoute, useSession, useTenantData, when} from './ui.jsx';
import {Player, studio} from './videos.jsx';

const NAMES = {facebook: 'Facebook', instagram: 'Instagram', youtube: 'YouTube'};
const EXAMPLES = [
  ['An offer', 'Tell everyone about our Diwali offer: 20% off all sweets until Sunday.'],
  ['A new product', 'We now have handmade clay water bottles in our shop. They keep water cool without a fridge.'],
  ['A whole week', 'One post every evening at 6 this week with a small tip on looking after indoor plants.'],
  ['Opening hours', 'We are open on Sundays from now on, from 9 in the morning to 1 in the afternoon.'],
];
const SAID = {draft: ['Needs your yes', 'warn'], approved: ['Planned', 'info'], publishing: ['Posting', 'info'], published: ['Posted', 'good'], failed: ['Not posted', 'bad'], check: ['Please check', 'warn'], cancelled: ['Left out', 'muted']};
const LOGIN = 'aadhi-social-login';

// Back from Facebook: take the one-time code out of the address before anything else looks at it.
const back = (() => {
  const q = new URLSearchParams(location.search);
  if (location.pathname !== '/social' || !(q.get('state') && (q.get('code') || q.get('error')))) return null;
  history.replaceState(null, '', '/social');
  return {state: q.get('state'), code: q.get('code')};
})();

const Tag = ({status}) => { const [text, tone] = SAID[status] || [status, 'muted']; return <span className="at-status" data-tone={tone}>{text}</span>; };
const editable = p => p.status === 'draft' || p.status === 'failed';
const localTime = ms => { const d = new Date(ms - new Date(ms).getTimezoneOffset() * 60000); return d.toISOString().slice(0, 16); };
const moment = ms => new Date(ms).toLocaleString('en-IN', {weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'});
const jpeg = canvas => new Promise((done, fail) => canvas.toBlob(b => b ? done(b) : fail(new Error('The picture could not be saved. Try again.')), 'image/jpeg', .92));
const dataUrl = blob => new Promise((done, fail) => { const r = new FileReader(); r.onload = () => done(r.result); r.onerror = fail; r.readAsDataURL(blob); });

async function draw(board) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 1080;
  await (await studio()).poster(board, canvas);
  return canvas;
}

/** The person's own picture as a JPEG that both networks take: at most 1440 wide, and not taller or wider than Instagram allows. */
async function ownPicture(file) {
  let image;
  try { image = await createImageBitmap(file); } catch { throw new Error('This picture could not be opened. Use a JPEG or PNG picture.'); }
  const ratio = Math.min(1.91, Math.max(.8, image.width / image.height));
  const scale = Math.min(1, 1440 / image.width, 1800 / image.height), w = image.width * scale, h = image.height * scale;
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(Math.max(w, h * ratio)); canvas.height = Math.round(Math.max(h, w / ratio));
  const c = canvas.getContext('2d');
  c.fillStyle = '#fff'; c.fillRect(0, 0, canvas.width, canvas.height);
  c.drawImage(image, (canvas.width - w) / 2, (canvas.height - h) / 2, w, h);
  return jpeg(canvas);
}

function Accounts({data, tenant, onChange}) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [pages, setPages] = useState(null);
  const [picked, setPicked] = useState([]);
  const login = useRef(null);
  const run = async call => { setBusy(true); setError(''); try { await call(); } catch (e) { setError(e.message); } finally { setBusy(false); } };
  useEffect(() => {
    if (!back || back.used) return;
    back.used = true;
    let started = tenant;
    try { started = sessionStorage.getItem(LOGIN) || tenant; sessionStorage.removeItem(LOGIN); } catch { /* private window */ }
    if (!back.code) { setError('Nothing was connected, because the sign-in was cancelled.'); return; }
    if (started !== tenant) { setError('You started this in another organization. Choose that one at the top, then press Connect again.'); return; }
    login.current = back.state;
    run(async () => {
      const {provider, pages: found} = await api(tenant, '/social/login/finish', 'POST', {state: back.state, code: back.code});
      const ids = found.map(p => p.id);
      if (provider === 'google') onChange(await api(tenant, '/social/login/choose', 'POST', {state: back.state, pages: ids})); // the channel was chosen at Google
      else { setPages(found); setPicked(ids); }
    });
  }, []);
  const connect = provider => run(async () => {
    const {url} = await api(tenant, '/social/login', 'POST', {provider});
    try { sessionStorage.setItem(LOGIN, tenant); } catch { /* private window */ }
    location.assign(url);
  });
  const choose = () => run(async () => { onChange(await api(tenant, '/social/login/choose', 'POST', {state: login.current, pages: picked})); setPages(null); });
  const remove = account => { if (confirm(`Disconnect ${account.name}? Posts that are planned for it become drafts again.`)) run(async () => onChange(await api(tenant, '/social/accounts/' + account.id, 'DELETE'))); };
  const none = !data.accounts.length, able = data.can_connect.meta || data.can_connect.google, has = (...names) => data.accounts.some(a => names.includes(a.network));
  return <section className="ax-panel sm-accounts" aria-labelledby="sm-accounts">
    <div className="ax-panel-head ax-row"><h2 id="sm-accounts">Your accounts</h2>
      {data.can_manage && !pages && <span className="ax-row">{busy && <span className="erp-spinner" role="status" aria-label="One moment" />}
        {data.can_connect.meta && <button type="button" className={has('facebook', 'instagram') ? '' : 'ax-primary'} disabled={busy} onClick={() => connect('meta')}>{has('facebook', 'instagram') ? 'Connect another Page' : 'Connect Facebook and Instagram'}</button>}
        {data.can_connect.google && <button type="button" className={has('youtube') ? '' : 'ax-primary'} disabled={busy} onClick={() => connect('google')}>{has('youtube') ? 'Connect another channel' : 'Connect YouTube'}</button>}</span>}</div>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {pages ? <fieldset className="sm-pages"><legend>Which Pages may Aadhi post to?</legend>
      {pages.map(p => <label key={p.id} className="ax-check"><input type="checkbox" checked={picked.includes(p.id)} onChange={e => setPicked(e.target.checked ? [...picked, p.id] : picked.filter(x => x !== p.id))} />
        <span>{p.name}<small>{p.instagram ? 'With Instagram: @' + p.instagram : 'No Instagram professional account is linked to this Page'}</small></span></label>)}
      <div className="ax-row"><button type="button" className="ax-primary" disabled={busy || !picked.length} onClick={choose}>Use {picked.length === 1 ? 'this Page' : 'these Pages'}</button><button type="button" disabled={busy} onClick={() => setPages(null)}>Cancel</button></div></fieldset>
      : none ? <p className="erp-muted">{!able ? 'Connecting accounts is not switched on yet. You can already let Aadhi write your posts, then copy the text and save the picture.'
        : data.can_manage ? 'You sign in at Facebook or Google, and choose your Page or channel there. Aadhi never sees your password. For Instagram, use a professional account that is linked to your Page.' : 'An owner or admin connects your accounts here.'}</p>
        : <ul className="sm-chips">{data.accounts.map(a => <li key={a.id}><strong>{NAMES[a.network]}</strong> {a.network === 'instagram' ? '@' : ''}{a.name}
          {a.status !== 'active' && <span className="at-status" data-tone="bad">Connect again</span>}
          {data.can_manage && <button type="button" className="ax-link" disabled={busy} aria-label={`Disconnect ${a.name} on ${NAMES[a.network]}`} onClick={() => remove(a)}>Disconnect</button>}</li>)}</ul>}
  </section>;
}

function NewPosts({tenant, accounts, onCreated}) {
  const [brief, setBrief] = useState('');
  const [networks, setNetworks] = useState(() => { const have = Object.keys(NAMES).filter(n => accounts.some(a => a.network === n)); return have.length ? have : ['facebook', 'instagram']; });
  const [lists, setLists] = useState(null);
  const [use, setUse] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const key = s => s.connector_id + ' ' + s.tool;
  const flip = n => setNetworks(networks.includes(n) ? networks.filter(x => x !== n) : [...networks, n]);
  const open = event => { if (event.currentTarget.open && !lists) api(tenant, '/social/sources').then(setLists).catch(e => setError(e.message)); };
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError('');
    try {
      onCreated(await api(tenant, '/social/requests', 'POST', {brief: brief.trim(), networks, tz_offset_minutes: -new Date().getTimezoneOffset(),
        use: (lists || []).filter(s => use.includes(key(s))).map(({connector_id, tool}) => ({connector_id, tool}))}));
    } catch (e) { setError(e.message); setBusy(false); }
  }
  return <form className="ax-panel vm-new" onSubmit={submit}>
    <label className="ax-ask-box"><span>What do you want to post?</span>
      <textarea rows={4} required minLength={3} maxLength={3000} value={brief} onChange={e => setBrief(e.target.value)}
        placeholder="Say it in your own words, in any language. Add prices, dates and the time to post if you have them." /></label>
    <div className="erp-chips" role="group" aria-label="Start from an example">{EXAMPLES.map(([name, text]) => <button type="button" key={name} aria-pressed={brief === text} onClick={() => setBrief(text)}>{name}</button>)}</div>
    <div className="vm-choice"><span id="sm-where">Where</span><div className="erp-chips" role="group" aria-labelledby="sm-where">{Object.entries(NAMES).map(([n, name]) =>
      <button type="button" key={n} aria-pressed={networks.includes(n)} onClick={() => flip(n)}>{name}</button>)}</div></div>
    <details className="ax-more" onToggle={open}><summary>Use information from my other systems{use.length ? ` (${use.length})` : ''}</summary>
      {!lists ? <p className="erp-muted">Looking at your connected systems…</p>
        : !lists.length ? <p className="erp-muted">No list is available. <a href="/integrations" data-page>Connect your shop, ERP or other system</a>, and its products or events can be used here.</p>
          : <div className="sm-lists"><p className="erp-muted">Aadhi reads what you tick, to write from it. Columns about people, costs and contacts are left out. Lists about customers and payments are not offered.</p>
            {lists.map(s => <label key={key(s)} className="ax-check"><input type="checkbox" checked={use.includes(key(s))} disabled={!use.includes(key(s)) && use.length >= 5}
              onChange={e => setUse(e.target.checked ? [...use, key(s)] : use.filter(x => x !== key(s)))} /><span>{s.name}<small>{s.system}</small></span></label>)}</div>}</details>
    {error && <p className="erp-error" role="alert">{error}</p>}
    <div className="ax-row"><button className="ax-primary erp-primary" disabled={busy || brief.trim().length < 3 || !networks.length}>{busy ? 'Starting…' : 'Write my posts'}</button></div>
  </form>;
}

/** The picture as it will be posted: the stored file when there is one, otherwise drawn here. */
function Picture({post, tenant, onDrawn}) {
  const [src, setSrc] = useState('');
  const [error, setError] = useState('');
  const board = JSON.stringify(post.picture);
  useEffect(() => {
    let alive = true;
    setSrc(''); setError('');
    if (post.media === 'none') return undefined;
    (async () => {
      if (post.media_id) {
        const blob = await (await session().response(tenantPath(tenant, '/social/media/' + post.media_id))).blob();
        return blob.type.startsWith('video') ? 'video' : dataUrl(blob);
      }
      const canvas = await draw(post.picture);
      if (alive) onDrawn(canvas);
      return canvas.toDataURL('image/jpeg', .85);
    })().then(x => { if (alive) setSrc(x); }).catch(e => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [post.media, post.media_id, board]);
  if (post.media === 'none') return <p className="erp-muted sm-none">Text only</p>;
  const line = post.picture?.scenes[0];
  return <div className="sm-picture">{error ? <p role="alert">{error}</p> : !src ? <span className="erp-spinner" role="status" aria-label="Drawing the picture" />
    : src === 'video' ? <p>Your video is added</p> : <img src={src} alt={post.media === 'drawn' && line ? `Picture with the text: ${line.line} ${line.words}` : 'Your picture'} />}</div>;
}

function ChangePicture({post, tenant, busy, onSave, onError}) {
  const film = post.network === 'youtube', scene = film ? null : post.picture?.scenes[0];
  const [line, setLine] = useState(scene?.line || '');
  const [words, setWords] = useState(scene?.words || '');
  const [work, setWork] = useState('');
  const [videos, setVideos] = useState(null);
  useEffect(() => { setLine(scene?.line || ''); setWords(scene?.words || ''); }, [scene?.line, scene?.words]);
  async function run(text, call) { setWork(text); onError(''); try { await call(); } catch (e) { onError(e.message); } finally { setWork(''); } }
  const add = async blob => onSave({media: 'own', media_id: (await api(tenant, '/social/media', 'POST', blob)).id});
  const file = event => {
    const chosen = event.target.files[0];
    event.target.value = '';
    if (chosen) run('Adding your file…', async () => {
      if (chosen.type.startsWith('video') && chosen.size > 40e6) throw new Error('A video can have up to 40 MB');
      await add(chosen.type.startsWith('video') ? chosen : await ownPicture(chosen));
    });
  };
  const video = event => {
    const chosen = videos.find(v => v.id === event.target.value);
    if (chosen) run('Saving your video. Keep this page open…', async () => {
      const full = await api(tenant, '/videos/' + chosen.id);
      await add(await (await studio()).make({...full.board, shape: full.shape}, {onProgress: p => setWork(`Saving your video, ${Math.round(p * 100)}%. Keep this page open…`)}));
    });
  };
  const off = busy || Boolean(work);
  return <details className="ax-more" onToggle={e => { if (e.currentTarget.open && !videos) api(tenant, '/videos').then(all => setVideos(all.filter(v => v.status === 'ready'))).catch(() => setVideos([])); }}>
    <summary>{film ? 'Change the video' : 'Change the picture'}</summary>
    <div className="sm-change">
      {scene && <><label>Large text<input value={line} maxLength={90} onChange={e => setLine(e.target.value)} /></label><label>Smaller text<input value={words} maxLength={90} onChange={e => setWords(e.target.value)} /></label>
        <button type="button" disabled={off || !line.trim()} onClick={() => run('Drawing…', () => onSave({picture: {...post.picture, scenes: [{...scene, line, words}]}}))}>{post.media === 'drawn' ? 'Draw it again' : 'Use a drawn picture'}</button></>}
      {film && post.media === 'own' && <button type="button" disabled={off} onClick={() => run('Changing…', () => onSave({picture: post.picture}))}>Use the video Aadhi made</button>}
      {film && post.media === 'drawn' && post.picture.scenes.map((s, i) => <label key={i + s.line}>Scene {i + 1}<input defaultValue={s.line} maxLength={90} disabled={off}
        onBlur={e => { const said = e.target.value.trim(); if (said && said !== s.line) run('Saving…', () => onSave({picture: {...post.picture, scenes: post.picture.scenes.map((x, k) => k === i ? {...x, line: said} : x)}})); }} /></label>)}
      <label>{film ? 'Your own MP4 video' : 'Your own picture or MP4 video'}<input type="file" accept={film ? 'video/mp4' : 'image/jpeg,image/png,image/webp,video/mp4'} disabled={off} onChange={file} /></label>
      {videos?.length > 0 && <label>A video from Video Maker<select value="" disabled={off} onChange={video}><option value="">Choose…</option>{videos.map(v => <option key={v.id} value={v.id}>{v.title}</option>)}</select></label>}
      {post.network === 'facebook' && post.media !== 'none' && <button type="button" className="ax-link" disabled={off} onClick={() => run('Saving…', () => onSave({media: 'none'}))}>Post without a picture</button>}
      {work && <p className="erp-muted" role="status">{work}</p>}
    </div></details>;
}

function Post({post, tenant, accounts, canWrite, canManage, locked, take, register}) {
  const [text, setText] = useState(post.text);
  const [title, setTitle] = useState(post.title);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [saving, setSaving] = useState(0);
  const canvas = useRef(null);
  const board = useMemo(() => post.picture, [JSON.stringify(post.picture)]); // the same object while nothing in it changed, so that the player goes on
  useEffect(() => { setText(post.text); }, [post.text]);
  useEffect(() => { setTitle(post.title); }, [post.title]);
  const film = post.network === 'youtube', written = film ? {text, title} : {text}, changed = text !== post.text || (film && title !== post.title);
  const open = editable(post) && canWrite, name = NAMES[post.network], mine = accounts.filter(a => a.network === post.network), account = mine.find(a => a.id === post.account_id), path = '/social/posts/' + post.id;
  const off = Boolean(busy) || locked;
  const save = async values => { const next = await api(tenant, path, 'PATCH', values); take(next); return next.posts.find(p => p.id === post.id); };
  async function run(what, call) { setBusy(what); setError(''); try { await call(); return true; } catch (e) { setError(e.message); return false; } finally { setBusy(''); } }
  const decide = (action, version) => run(action, async () => take(await api(tenant, path + '/decision', 'POST', {action, version})));
  const approve = () => run('approve', async () => {
    let now = post;
    if (changed) now = await save(written);
    const words = now.text;
    if (now.media === 'drawn' && !now.media_id) {
      const shown = JSON.stringify([now.title, now.picture, now.options]);
      const file = film ? await (await studio()).make({...now.picture, shape: now.options.shape}, {onProgress: setSaving}) : await jpeg(canvas.current || await draw(now.picture));
      now = await save({media: 'drawn', media_id: (await api(tenant, '/social/media', 'POST', file)).id});
      if (now.text !== words || JSON.stringify([now.title, now.picture, now.options]) !== shown) throw new Error('This post was changed after you opened it. Read it again, then approve it.');
    }
    take(await api(tenant, path + '/decision', 'POST', {action: 'approve', version: now.version}));
  });
  const ready = editable(post) && canManage && account?.status === 'active' && (!film || typeof post.options.kids === 'boolean');
  useEffect(() => { register(post.id, ready ? approve : null); return () => register(post.id, null); });
  async function download() {
    const link = document.createElement('a');
    link.href = (canvas.current || await draw(post.picture)).toDataURL('image/jpeg', .92); link.download = 'post.jpg';
    document.body.append(link); link.click(); link.remove();
  }
  return <li className="sm-post" aria-label={`${name} post`}>
    <div className="ax-row sm-head"><strong>{name}</strong><Tag status={post.status} /></div>
    {film && post.media === 'drawn' && editable(post) ? <Player board={board} shape={post.options.shape} /> : film ? <p className="erp-muted sm-none">{post.media === 'own' ? 'Your video is added' : post.picture.scenes[0].line}</p>
      : <Picture post={post} tenant={tenant} onDrawn={c => { canvas.current = c; }} />}
    {!open && film && <strong>{post.title}</strong>}
    {open ? <>{film && <label>Title<input value={title} maxLength={100} disabled={off} onChange={e => setTitle(e.target.value)} /></label>}<label>{film ? 'Description' : 'Text'}<textarea rows={7} maxLength={post.limit} value={text} disabled={off} onChange={e => setText(e.target.value)} /></label>
      {changed && <div className="ax-row"><button type="button" disabled={off} onClick={() => run('save', () => save(written))}>Save text</button></div>}</> : <p className="sm-text">{post.text}</p>}
    {post.check.length > 0 && <p className="ax-warning"><strong>Please check:</strong> {post.check.join(', ')}. You did not give Aadhi {post.check.length === 1 ? 'this' : 'these'}.</p>}
    {open && <>
      <ChangePicture post={post} tenant={tenant} busy={off} onSave={async v => { canvas.current = null; await save(v); }} onError={setError} />
      {film && <><label>Is it made for children?<select value={String(post.options.kids ?? '')} disabled={off} onChange={e => e.target.value && run('kids', () => save({kids: e.target.value === 'true'}))}>
        <option value="">Choose…</option><option value="false">No</option><option value="true">Yes, it is made for children</option></select></label>
        <label>Who can see it<select value={post.options.privacy} disabled={off} onChange={e => run('privacy', () => save({privacy: e.target.value}))}><option value="public">Everyone</option><option value="unlisted">Only people with the link</option><option value="private">Only me</option></select></label>
        {post.media === 'drawn' && <label>Shape<select value={post.options.shape} disabled={off} onChange={e => run('shape', () => save({shape: e.target.value}))}><option value="wide">Wide video</option><option value="tall">Tall, for Shorts</option></select></label>}</>}
      <label>When<select value={post.publish_at ? 'at' : 'now'} disabled={off} onChange={e => run('when', () => save({publish_at: e.target.value === 'now' ? null : Math.ceil((Date.now() + 3600e3) / 900e3) * 900e3}))}>
        <option value="now">As soon as I approve</option><option value="at">At a time I choose</option></select></label>
      {post.publish_at && <label>Date and time<input type="datetime-local" key={post.publish_at} defaultValue={localTime(post.publish_at)} disabled={off}
        onBlur={e => { const at = new Date(e.target.value).getTime(); if (at && localTime(at) !== localTime(post.publish_at)) run('when', () => save({publish_at: at})); }} /></label>}
      {mine.length > 1 && <label>Account<select value={post.account_id || ''} disabled={off} onChange={e => run('account', () => save({account_id: e.target.value}))}>{!post.account_id && <option value="">Choose…</option>}{mine.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>}</>}
    {post.status === 'approved' && <p className="erp-muted">Goes out {post.publish_at > Date.now() ? moment(post.publish_at) : 'in a moment'}{account ? ` on ${account.name}` : ''}.</p>}
    {post.status === 'publishing' && <p className="erp-muted" role="status">{name} is taking the post. This can take a few minutes.</p>}
    {post.status === 'published' && <p className="erp-muted">Posted {when(post.published_at).replace('Just', 'just')}. {post.link && <a href={post.link} target="_blank" rel="noopener noreferrer">See it on {name}</a>}</p>}
    {(error || post.error) && <p className="erp-error" role="alert">{error || post.error}</p>}
    {open && <div className="ax-row">
      {canManage && account && <button type="button" className="ax-primary" disabled={off || !text.trim() || !ready} onClick={approve}>{busy === 'approve' ? film && saving ? `Saving the video… ${Math.round(saving * 100)}%` : 'Saving…' : post.publish_at ? 'Approve' : 'Approve and post'}</button>}
      {!account && <><button type="button" onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true)).catch(() => setError('Select the text and copy it.'))}>{copied ? 'Copied' : 'Copy text'}</button>
        {!film && post.media === 'drawn' && <button type="button" onClick={() => run('download', download)}>Save picture</button>}</>}
      <button type="button" className="ax-link" disabled={off} onClick={() => decide('discard')}>Leave out</button></div>}
    {open && !account && <p className="erp-muted">Connect your {name} account above, and Aadhi can post this for you.</p>}
    {open && film && <p className="erp-muted sm-terms">By approving, you confirm that you own this video and agree to the <a href="https://www.youtube.com/t/terms" target="_blank" rel="noopener noreferrer">YouTube Terms of Service</a>. Keep this page open while the video is saved.</p>}
    {open && account && !canManage && <p className="erp-muted">An owner or admin approves this.</p>}
    {post.status === 'approved' && canWrite && <div className="ax-row"><button type="button" disabled={off} onClick={() => decide('take_back')}>Take back</button></div>}
    {post.status === 'check' && canManage && <div className="ax-row"><button type="button" className="ax-primary" disabled={off} onClick={() => decide('was_posted')}>It is there</button><button type="button" disabled={off} onClick={() => decide('not_posted')}>It is not there</button></div>}
  </li>;
}

function Request({id, tenant, overview, onClose, onChanged}) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [change, setChange] = useState('');
  const path = '/social/requests/' + encodeURIComponent(id);
  const approvals = useRef(new Map());
  const [ready, setReady] = useState(0);
  const register = useCallback((post, call) => { if (call) approvals.current.set(post, call); else approvals.current.delete(post); setReady(approvals.current.size); }, []);
  const load = useCallback(() => api(tenant, path).then(d => { setData(d); setError(''); }).catch(e => setError(e.message)), [tenant, path]);
  const writing = data?.status === 'writing', moving = data?.posts.some(p => p.status === 'publishing' || (p.status === 'approved' && p.publish_at < Date.now() + 60000));
  useEffect(() => { load(); }, [load, overview.accounts.length]);
  useEffect(() => { if (!writing && !moving) return undefined; const timer = setInterval(load, 3000); return () => clearInterval(timer); }, [writing, moving, load]);
  useEffect(() => { if (data && !writing) onChanged(); }, [writing]);
  const rewrite = async text => { setBusy('rewrite'); setError(''); try { setData(await api(tenant, path + '/rewrite', 'POST', {change: text || null})); setChange(''); } catch (e) { setError(e.message); } finally { setBusy(''); } };
  async function remove() {
    if (!confirm('Delete these posts from Aadhi? Posts that are already published stay there.')) return;
    try { await api(tenant, path, 'DELETE'); onChanged(); onClose(); } catch (e) { setError(e.message); }
  }
  async function all() {
    setBusy('all');
    for (const call of [...approvals.current.values()]) if (!await call()) break; // the post that did not work says why
    setBusy('');
  }
  const top = <div className="ax-row"><button type="button" className="ax-link" onClick={onClose}>← All posts</button></div>;
  if (!data) return <section className="ax-panel">{top}<p className={error ? 'erp-error' : 'erp-muted'} role="status">{error || 'Opening your posts…'}</p></section>;
  const posts = data.posts.filter(p => p.status !== 'cancelled'), drafts = posts.some(editable);
  return <section className="ax-panel" aria-labelledby="sm-title">
    {top}
    <div className="ax-panel-head"><h2 id="sm-title">{writing && !posts.length ? 'Writing your posts' : data.title}</h2><p>{data.brief}</p>{data.sources.length > 0 && <p>Uses: {data.sources.join(', ')}</p>}</div>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {data.note && <p className="ax-note" role="status">{data.note}</p>}
    {writing && <div className="vm-writing" role="status"><span className="erp-spinner" aria-hidden="true" /><div><strong>{posts.length ? 'Changing your posts' : 'Writing the text and making the pictures'}</strong><p>This often takes less than a minute. You can leave this page; your posts wait for you here.</p></div></div>}
    {posts.length > 0 && <ul className="sm-posts">{posts.map(p => <Post key={p.id} post={p} tenant={tenant} accounts={overview.accounts} canWrite={overview.can_write} canManage={overview.can_manage} locked={writing || busy === 'rewrite'} take={setData} register={register} />)}</ul>}
    {!writing && !posts.length && data.status === 'ready' && <p className="erp-muted">You left out all of these posts.</p>}
    {!writing && ready > 1 && <div className="ax-row"><button type="button" className="ax-primary" disabled={Boolean(busy)} onClick={all}>{busy === 'all' ? 'Approving…' : `Approve all ${ready} posts`}</button></div>}
    {overview.can_write && !writing && (drafts || !data.posts.length) && <form className="vm-change" onSubmit={e => { e.preventDefault(); rewrite(change.trim()); }}>
      {drafts && <label>What should be different?<textarea rows={2} required minLength={3} maxLength={1000} value={change} onChange={e => setChange(e.target.value)} placeholder="e.g. Shorter, and mention that we deliver for free" /></label>}
      <div className="ax-row">{drafts && <button className="ax-primary erp-primary" disabled={Boolean(busy) || change.trim().length < 3}>{busy === 'rewrite' ? 'Sending…' : 'Change them'}</button>}
        <button type="button" disabled={Boolean(busy)} onClick={() => { if (!drafts || confirm('Write new posts for the same request? They replace these drafts.')) rewrite(); }}>Write again</button></div></form>}
    {overview.can_write && !writing && <button type="button" className="ax-link sm-delete" onClick={remove}>Delete this request</button>}
  </section>;
}

function Row({request, onOpen}) {
  const posts = request.posts.filter(p => p.status !== 'cancelled'), states = [...new Set(posts.map(p => p.status))];
  const next = Math.min(...posts.filter(p => p.status === 'approved').map(p => p.publish_at));
  return <li><button type="button" className="sm-row" onClick={onOpen}><span><strong>{request.title}</strong>
    <small>{request.networks.map(n => NAMES[n]).join(' and ')} · {posts.length} post{posts.length === 1 ? '' : 's'}{Number.isFinite(next) ? ` · next ${moment(next)}` : ''} · {when(request.created_at)}</small></span>
    <span className="sm-tags">{request.status === 'writing' ? <Status value="preparing" /> : states.length ? states.map(s => <Tag key={s} status={s} />) : <Tag status="cancelled" />}</span></button></li>;
}

/** Social Media Agent: a request in, posts for each network out, published after a yes. */
export function SocialAgent() {
  const active = useRoute() === '/social';
  const {data, error, reload, ready, tenant} = useTenantData('/social', {active, every: 30000});
  const [changed, setChanged] = useState(null);
  const [open, setOpen] = useState('');
  useEffect(() => {
    const read = () => { if (location.pathname === '/social') setOpen(new URLSearchParams(location.search).get('request') || ''); };
    read();
    document.addEventListener('aadhi-route', read);
    return () => document.removeEventListener('aadhi-route', read);
  }, []);
  const before = useRef(tenant);
  useEffect(() => { if (before.current && before.current !== tenant) show(''); before.current = tenant; }, [tenant]);
  useEffect(() => { setChanged(null); }, [data]);
  if (!active || !ready) return null;
  function show(id) {
    setOpen(id);
    if (location.pathname === '/social') { history.replaceState(null, '', '/social' + (id ? '?request=' + encodeURIComponent(id) : '')); scrollTo({top: 0}); }
  }
  const now = changed || data;
  return <div className="ax-page">
    <PageHeader title="Social Media Agent">Say what you want to post. Aadhi writes it for Facebook, Instagram and YouTube, and makes the picture or the video. It goes out after your yes, now or at the time you choose.</PageHeader>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {now && <Accounts key={'a' + tenant} data={now} tenant={tenant} onChange={setChanged} />}
    {now && (open ? <Request key={open} id={open} tenant={tenant} overview={now} onClose={() => { show(''); reload(); }} onChanged={reload} /> : <>
      {now.can_write && <NewPosts key={tenant + now.accounts.length} tenant={tenant} accounts={now.accounts} onCreated={r => { reload(); show(r.id); }} />}
      {now.requests.length ? <section aria-labelledby="sm-yours"><h2 id="sm-yours">Your posts</h2><ul className="sm-rows">{now.requests.map(r => <Row key={r.id} request={r} onOpen={() => show(r.id)} />)}</ul></section>
        : <Empty title="No posts yet">Your posts appear here. Not sure what to write? Pick one of the examples above.</Empty>}</>)}
  </div>;
}
