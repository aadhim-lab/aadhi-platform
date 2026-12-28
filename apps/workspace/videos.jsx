import React, {useCallback, useEffect, useRef, useState} from 'react';
import {Empty, PageHeader, api, useRoute, useSession, useTenantData, when} from './ui.jsx';

const EXAMPLES = [
  ['My shop', 'A small family bakery in Pune. We start baking at 4 am so that the whole street wakes up to fresh bread. Orders come by phone and go out on a scooter before 8 am.'],
  ['A new product', 'A water bottle that glows softly when you have not had a drink for an hour. For office workers who forget to drink water.'],
  ['Explain an idea', 'How rainwater harvesting works: rain falls on the roof, runs through a filter, fills a tank under the ground, and the garden stays green all summer.'],
  ['A story for children', 'A shy little turtle wants to see the snow. A bird, a train and a friendly elephant help him to get there.'],
  ['Festival wishes', 'Diwali wishes from our whole team to our customers: light, sweets, family, and thank you for a wonderful year together.'],
];
const SHAPES = [['wide', 'Wide', 'YouTube, website, TV'], ['tall', 'Tall', 'Reels, Shorts, Status'], ['square', 'Square', 'Instagram, Facebook']];
const LENGTHS = [[15, '15 seconds'], [30, '30 seconds'], [60, '1 minute']];
const LOOKS = [['sunny', 'Sunny'], ['coral', 'Coral'], ['forest', 'Forest'], ['neon', 'Neon night'], ['royal', 'Royal gold'], ['candy', 'Candy']];
const MUSIC = [['happy', 'Happy'], ['calm', 'Calm'], ['epic', 'Epic'], ['playful', 'Playful'], ['tech', 'Modern'], ['festive', 'Festive']];
const RATIO = {wide: 16 / 9, tall: 9 / 16, square: 1};
const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

let engine; // the studio is a separate file, fetched the first time someone opens this page
export const studio = () => engine || (engine = new Promise((done, fail) => {
  const script = document.createElement('script');
  script.src = '/workspace-video.js';
  script.onload = () => done(window.aadhiVideo);
  script.onerror = () => { engine = null; script.remove(); fail(new Error('The video player could not be loaded. Check your connection and reload the page.')); };
  document.head.append(script);
}));

const Choice = ({label, options, value, onChange, disabled}) => <div className="vm-choice"><span id={'vm-' + label.replace(/\W/g, '')}>{label}</span>
  <div className="erp-chips" role="group" aria-labelledby={'vm-' + label.replace(/\W/g, '')}>{options.map(([id, name, hint]) =>
    <button type="button" key={id} aria-pressed={value === id} disabled={disabled} onClick={() => onChange(id)}>{name}{hint && <small> {hint}</small>}</button>)}</div></div>;

function NewVideo({tenant, onCreated}) {
  const [concept, setConcept] = useState('');
  const [shape, setShape] = useState(() => matchMedia('(max-width: 760px)').matches ? 'tall' : 'wide');
  const [seconds, setSeconds] = useState(30);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError('');
    try { onCreated(await api(tenant, '/videos', 'POST', {concept: concept.trim(), shape, seconds})); }
    catch (e) { setError(e.message); setBusy(false); }
  }
  return <form className="ax-panel vm-new" onSubmit={submit}>
    <label className="ax-ask-box"><span>What is your video about?</span>
      <textarea rows={4} required minLength={3} maxLength={3000} value={concept} onChange={e => setConcept(e.target.value)}
        placeholder="Tell the idea in your own words, in any language. A few words are enough: Aadhi thinks of the story. Names, prices and dates you write here can appear in the video." /></label>
    <div className="erp-chips" role="group" aria-label="Start from an example">{EXAMPLES.map(([name, text]) =>
      <button type="button" key={name} aria-pressed={concept === text} onClick={() => setConcept(text)}>{name}</button>)}</div>
    <div className="vm-choices"><Choice label="Shape" options={SHAPES} value={shape} onChange={setShape} /><Choice label="Length" options={LENGTHS} value={seconds} onChange={setSeconds} /></div>
    {error && <p className="erp-error" role="alert">{error}</p>}
    <div className="ax-row"><button className="ax-primary erp-primary" disabled={busy || concept.trim().length < 3}>{busy ? 'Starting…' : 'Make my video'}</button></div>
  </form>;
}

/** Plays the storyboard on a canvas, with its music. */
export function Player({board, shape, seek}) {
  const box = useRef(null), el = useRef(null), film = useRef(null), sound = useRef({}), at = useRef(0), frame = useRef(0);
  const [state, setState] = useState('loading'); // loading, ready, playing
  const [error, setError] = useState('');
  const [time, setTime] = useState(0);
  const [total, setTotal] = useState(0);
  const [muted, setMuted] = useState(false);
  const [wait, setWait] = useState(false); // for the music, on a slow phone
  const quiet = useRef(false);

  const paint = () => { if (film.current && el.current) film.current.draw(el.current.getContext('2d', {alpha: false}), at.current); };
  const stop = useCallback(() => {
    cancelAnimationFrame(frame.current);
    const s = sound.current; s.wanted = false; setWait(false);
    if (s.source) { s.source.onended = null; try { s.source.stop(); } catch { /* it had not started */ } s.source = null; }
    setState(now => now === 'playing' ? 'ready' : now);
  }, []);

  useEffect(() => {
    let alive = true;
    stop(); setState('loading'); setError('');
    const W = Math.round(Math.min(1280, Math.max(320, box.current.clientWidth * Math.min(2, devicePixelRatio || 1)))), H = Math.round(W / RATIO[shape]);
    studio().then(s => s.prepare(board, W, H)).then(made => {
      if (!alive) return;
      film.current = made; sound.current.buffer = null;
      el.current.width = W; el.current.height = H;
      at.current = at.current ? Math.min(at.current, made.total - .1) : Math.min(2.6, made.scenes[0].length * .75); // a still that shows something
      sound.current.fresh = at.current < made.scenes[0].length;
      setTotal(made.total); setTime(at.current); paint(); setState('ready');
      const s = sound.current; s.buffer = made.music(); s.buffer.catch(() => {}); // composed ahead, so that Play starts at once
    }).catch(e => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [board, shape]);
  useEffect(() => () => { stop(); sound.current.context?.close(); }, []);
  useEffect(() => { // coming back to a phone tab, or leaving it
    const hide = () => { if (document.hidden) stop(); };
    document.addEventListener('visibilitychange', hide);
    return () => document.removeEventListener('visibilitychange', hide);
  }, []);

  async function play(from = at.current) {
    stop();
    const made = film.current, s = sound.current;
    if (!made) return;
    if (from >= made.total - .15) from = 0;
    s.wanted = true; setState('playing'); setWait(true);
    try {
      s.context ||= new AudioContext();
      const awake = s.context.resume();
      s.gain ||= (g => { g.connect(s.context.destination); return g; })(s.context.createGain());
      s.gain.gain.value = quiet.current ? 0 : 1;
      const music = await s.buffer;
      await Promise.race([awake, new Promise(done => setTimeout(done, 1000))]);
      if (!s.wanted || film.current !== made) return;
      setWait(false);
      s.source = s.context.createBufferSource(); s.source.buffer = music; s.source.connect(s.gain); s.source.start(0, from);
      const began = performance.now() - from * 1000;
      let shown = 0;
      const next = () => {
        at.current = (performance.now() - began) / 1000;
        if (at.current >= made.total) { at.current = made.total - .5; stop(); setTime(made.total); at.current = made.total; return; }
        paint();
        if (performance.now() - shown > 200) { shown = performance.now(); setTime(at.current); }
        frame.current = requestAnimationFrame(next);
      };
      next();
    } catch (e) { stop(); setError('The video could not be played: ' + e.message); }
  }
  function go(to) {
    const playing = state === 'playing';
    at.current = Math.min(to, total - .05); sound.current.fresh = false; setTime(at.current);
    if (playing) play(at.current); else paint();
  }
  useEffect(() => { if (seek && film.current) { const scene = film.current.scenes[seek.scene]; if (scene) go(scene.start + Math.min(2.4, scene.length * .8)); } }, [seek]);
  const toggle = () => { if (state === 'playing') stop(); else play(sound.current.fresh ? 0 : at.current); sound.current.fresh = false; };

  return <div className="vm-player" data-shape={shape} ref={box}>
    <div className="vm-screen"><canvas ref={el} role="img" aria-label={'Video: ' + board.scenes.map(s => s.line).join('. ')} onClick={toggle} />
      {state === 'loading' && !error && <span className="vm-wait" role="status"><span className="erp-spinner" aria-hidden="true" /> Getting the video ready…</span>}
      {wait && <span className="vm-wait" role="status"><span className="erp-spinner" aria-hidden="true" /> Getting the music ready…</span>}
      {state === 'ready' && <button type="button" className="vm-big" aria-hidden="true" tabIndex={-1} onClick={toggle}><svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z" fill="currentColor" /></svg></button>}</div>
    {error && <p className="erp-error" role="alert">{error}</p>}
    <div className="vm-controls">
      <button type="button" disabled={state === 'loading'} onClick={toggle}>{state === 'playing' ? 'Pause' : 'Play'}</button>
      <input type="range" min={0} max={total || 1} step={.05} value={Math.min(time, total)} disabled={state === 'loading'} aria-label="Position in the video" aria-valuetext={`${clock(time)} of ${clock(total)}`} onChange={e => go(Number(e.target.value))} />
      <span className="vm-time">{clock(time)} / {clock(total)}</span>
      <button type="button" aria-pressed={muted} onClick={() => { quiet.current = !muted; setMuted(!muted); if (sound.current.gain) sound.current.gain.gain.value = muted ? 1 : 0; }}>{muted ? 'Sound on' : 'Mute'}</button>
    </div>
  </div>;
}

function Download({video}) {
  const [progress, setProgress] = useState(null);
  const [file, setFile] = useState(null);
  const [error, setError] = useState('');
  const job = useRef(null);
  useEffect(() => { setFile(null); setError(''); return () => job.current?.abort(); }, [video.board, video.shape]);
  function keep(made) {
    const url = URL.createObjectURL(made), a = document.createElement('a');
    a.href = url; a.download = made.name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
  async function make() {
    if (file) { keep(file); return; }
    const mine = job.current = new AbortController();
    setProgress(0); setError('');
    try {
      const made = await (await studio()).make({...video.board, shape: video.shape}, {signal: mine.signal, onProgress: p => { if (!mine.signal.aborted) setProgress(p); }});
      const name = (video.title.replace(/[^\p{L}\p{N}\p{M}]+/gu, '-').replace(/^-|-$/g, '').slice(0, 60) || 'video') + made.name.slice(made.name.lastIndexOf('.'));
      const named = new File([made], name, {type: made.type});
      setFile(named); keep(named);
    } catch (e) { if (e.name !== 'AbortError') setError(e.message || 'The video could not be saved. Try again.'); }
    finally { if (job.current === mine) setProgress(null); }
  }
  const canShare = file && navigator.canShare?.({files: [file]});
  return <div className="vm-download">
    <div className="ax-row"><button type="button" className="ax-primary erp-primary" disabled={progress !== null} onClick={make}>{progress !== null ? `Saving… ${Math.round(progress * 100)}%` : file ? 'Download again' : 'Download video'}</button>
      {progress !== null && <button type="button" onClick={() => { job.current?.abort(); setProgress(null); }}>Cancel</button>}
      {canShare && <button type="button" onClick={() => navigator.share({files: [file], title: video.title}).catch(() => {})}>Share</button>}</div>
    {progress !== null && <div className="ax-progress"><progress max={1} value={progress} aria-label="Saving the video" /><small className="erp-muted">Keep this page open while your video is saved in full HD.</small></div>}
    {file && progress === null && <p className="erp-muted" role="status">Saved to your downloads ({(file.size / 1e6).toFixed(1)} MB). The pictures and the music are free to use, also for business.</p>}
    {error && <p className="erp-error" role="alert">{error}</p>}
  </div>;
}

function Scene({scene, n, count, busy, onSave, onShow, onRemove, onMove}) {
  const [draft, setDraft] = useState(scene);
  useEffect(() => setDraft(scene), [scene]);
  const changed = JSON.stringify(draft) !== JSON.stringify(scene);
  const save = () => { if (changed && draft.line.trim()) onSave(draft); };
  const set = values => setDraft({...draft, ...values});
  return <li className="vm-scene"><form onSubmit={e => { e.preventDefault(); save(); }}>
    <div className="ax-row vm-scene-head"><button type="button" className="ax-link" onClick={onShow} aria-label={`Show scene ${n}`}>Scene {n}</button><span>
      <button type="button" className="ax-link" disabled={busy || n === 1} aria-label={`Move scene ${n} earlier`} onClick={() => onMove(-1)}>Earlier</button>
      <button type="button" className="ax-link" disabled={busy || n === count} aria-label={`Move scene ${n} later`} onClick={() => onMove(1)}>Later</button>
      <button type="button" className="ax-link" disabled={busy || count < 2} aria-label={`Remove scene ${n}`} onClick={onRemove}>Remove</button></span></div>
    <label>Text<input value={draft.line} required maxLength={90} onChange={e => set({line: e.target.value})} onBlur={save} /></label>
    {(scene.words || ['title', 'story', 'many', 'number', 'hub', 'end', 'journey'].includes(scene.kind)) && <label>{scene.kind === 'end' ? 'Button text' : 'Smaller text'}<input value={draft.words} maxLength={90} onChange={e => set({words: e.target.value})} onBlur={save} /></label>}
    {scene.number && <label>Number<input type="number" min={0} step="any" required value={draft.number.value} onChange={e => set({number: {...draft.number, value: e.target.value === '' ? '' : Number(e.target.value)}})} onBlur={save} /></label>}
    {['steps', 'many', 'hub', 'change'].includes(scene.kind) && <div className="vm-labels">{draft.things.map((thing, i) => <label key={thing.picture}>Label {i + 1}<input value={thing.label} maxLength={28} onChange={e => set({things: draft.things.map((x, k) => k === i ? {...x, label: e.target.value} : x)})} onBlur={save} /></label>)}</div>}
    {changed && <button className="vm-save" disabled={busy}>Save text</button>}
  </form></li>;
}

const GOAL = {sell: 'Make people want it', explain: 'Explain it', teach: 'Show how it is done', story: 'Tell a story', greet: 'Send wishes', inform: 'Give news', inspire: 'Move people'};

/** What Aadhi understood, and the story ideas it found. The person can pick another one. */
function Thinking({plan, locked, onPick}) {
  return <section className="vm-plan" aria-label="What Aadhi thought">
    <h3>How I understood your idea</h3>
    <dl>{[['You want', plan.wants], ['Goal', GOAL[plan.goal]], ['For', plan.viewer], ['To remember', plan.message]].map(([name, text]) => text && <div key={name}><dt>{name}</dt><dd>{text}</dd></div>)}</dl>
    {plan.script ? <p className="erp-muted">Your text reads like a finished script, so the video uses your own words.</p> : <>
      <h3>Story ideas</h3>
      <ul className="vm-ideas">{plan.ideas.map((idea, i) => <li key={i} data-chosen={i === plan.chosen || undefined}><strong>{idea.title}</strong><p>{idea.story}</p>
        {i === plan.chosen ? <small>{onPick ? 'In this video' : 'Chosen'}</small> : onPick && <button type="button" disabled={locked} aria-label={'Make this one: ' + idea.title} onClick={() => onPick(i)}>Make this one</button>}</li>)}</ul></>}
  </section>;
}

function Video({id, tenant, canWrite, onClose, onChanged}) {
  const [video, setVideo] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [change, setChange] = useState('');
  const [seek, setSeek] = useState(null);
  const board = video?.board, path = '/videos/' + encodeURIComponent(id), writing = video?.status === 'writing';
  // Keep the storyboard object while nothing in it changed, so that the player does not start over.
  const take = next => setVideo(old => old && JSON.stringify(old.board) === JSON.stringify(next.board) ? {...next, board: old.board} : next);
  useEffect(() => {
    let alive = true;
    const load = () => api(tenant, path).then(v => { if (alive) { take(v); setError(''); if (v.status !== 'writing') onChanged(); } }).catch(e => { if (alive) setError(e.message); });
    if (!video) load();
    const timer = writing ? setInterval(load, 2000) : 0;
    return () => { alive = false; clearInterval(timer); };
  }, [id, tenant, writing]);
  async function run(name, call) {
    setBusy(name); setError('');
    try { const next = await call(); if (next) take(next); onChanged(); return true; }
    catch (e) { setError(e.message); return false; } finally { setBusy(''); }
  }
  const save = (values, scene) => run('save', () => api(tenant, path, 'PATCH', values)).then(ok => { if (ok && scene !== undefined) setTimeout(() => setSeek({scene}), 400); });
  const saveScenes = (scenes, scene) => save({board: {...video.board, scenes}}, scene);
  const rewrite = text => run('rewrite', () => api(tenant, path + '/rewrite', 'POST', {change: text || null})).then(ok => { if (ok) setChange(''); });
  const pick = idea => { if (!board || confirm('Tell this story instead? It replaces the video you see now.')) run('rewrite', () => api(tenant, path + '/rewrite', 'POST', {idea})); };
  const plain = () => run('rewrite', () => api(tenant, path + '/rewrite', 'POST', {simple: true}));
  async function remove() {
    if (!confirm('Delete this video? This cannot be undone.')) return;
    setBusy('delete');
    try { await api(tenant, path, 'DELETE'); onChanged(); onClose(); } catch (e) { setError(e.message); setBusy(''); }
  }
  const back = <div className="ax-row"><button type="button" className="ax-link" onClick={onClose}>← All videos</button></div>;
  if (!video) return <section className="ax-panel">{back}<p className={error ? 'erp-error' : 'erp-muted'} role="status">{error || 'Opening the video…'}</p></section>;
  const plan = video.plan, locked = Boolean(busy) || writing;
  return <section className="ax-panel vm-video" aria-labelledby="vm-title">
    {back}
    <div className="ax-panel-head"><h2 id="vm-title">{writing && !board ? 'Making your video' : video.title}</h2></div>
    {error && <p className="erp-error" role="alert">{error}</p>}
    {video.note && <p className="ax-note" role="status">{video.note}</p>}
    {writing && <div className="vm-writing" role="status"><span className="erp-spinner" aria-hidden="true" /><div><strong>{board ? 'Changing your video' : plan ? 'Step 2 of 2: writing the scenes and choosing the pictures' : 'Step 1 of 2: thinking about your idea'}</strong>
      <p>This often takes less than a minute, and a few minutes when only the private model is used. You can leave this page; your video waits for you here.</p></div></div>}
    {!board && !writing && canWrite && <div className="ax-row"><button type="button" className="ax-primary erp-primary" disabled={locked} onClick={() => rewrite()}>Try again</button><button type="button" disabled={locked} title="No story: your sentences, with pictures and music" onClick={plain}>Use my own sentences</button><button type="button" disabled={locked} onClick={remove}>Delete</button></div>}
    {!board && plan && <Thinking plan={plan} />}
    {board && <div className="vm-body">
      <div className="vm-main"><Player board={board} shape={video.shape} seek={seek} /><Download video={video} /></div>
      {canWrite && <div className="vm-side">
        <form className="vm-change" onSubmit={e => { e.preventDefault(); rewrite(change.trim()); }}>
          <label>What should be different?<textarea rows={2} required minLength={3} maxLength={1000} value={change} onChange={e => setChange(e.target.value)} placeholder="e.g. Make it funnier, and add a scene about free delivery" /></label>
          <div className="ax-row"><button className="ax-primary erp-primary" disabled={locked || change.trim().length < 3}>{busy === 'rewrite' ? 'Sending…' : 'Change it'}</button>
            <button type="button" disabled={locked} title="Think again, and tell it in a new way" onClick={() => { if (confirm('Write a new story for the same concept? It replaces this one.')) rewrite(); }}>New idea</button></div></form>
        {plan && <details className="ax-more"><summary>What Aadhi thought, and other story ideas</summary><Thinking plan={plan} locked={locked} onPick={pick} /></details>}
        <Choice label="Colours" options={LOOKS} value={board.look} disabled={locked} onChange={look => save({board: {...board, look}})} />
        <Choice label="Music" options={MUSIC} value={board.music} disabled={locked} onChange={music => save({board: {...board, music}})} />
        <Choice label="Video shape" options={SHAPES.map(([a, b]) => [a, b])} value={video.shape} disabled={locked} onChange={shape => save({shape})} />
        <details className="ax-more"><summary>Change the text of each scene</summary><ol className="vm-scenes">{board.scenes.map((scene, i) => <Scene key={i} scene={scene} n={i + 1} count={board.scenes.length} busy={locked}
          onShow={() => setSeek({scene: i})} onSave={next => saveScenes(board.scenes.map((s, k) => k === i ? next : s), i)} onRemove={() => saveScenes(board.scenes.filter((_, k) => k !== i))}
          onMove={by => { const next = [...board.scenes]; [next[i], next[i + by]] = [next[i + by], next[i]]; saveScenes(next, i + by); }} />)}</ol></details>
        <details className="ax-more"><summary>Your concept</summary><p className="vm-concept">{video.concept}</p><button type="button" className="ax-link" disabled={locked} onClick={remove}>Delete this video</button></details>
      </div>}
    </div>}
  </section>;
}

function Card({video, onOpen}) {
  const el = useRef(null);
  useEffect(() => {
    if (!video.board) return;
    let alive = true;
    const W = 360, still = document.createElement('canvas');
    still.width = W; still.height = Math.round(W / RATIO[video.shape]);
    studio().then(s => s.poster(video.board, still)).then(() => { if (alive && el.current) { el.current.width = still.width; el.current.height = still.height; el.current.getContext('2d').drawImage(still, 0, 0); } }).catch(() => {});
    return () => { alive = false; };
  }, [JSON.stringify(video.board), video.shape]);
  return <li><button type="button" className="vm-card" onClick={onOpen} aria-label={'Open ' + video.title}>
    <span className="vm-still">{video.board ? <canvas ref={el} aria-hidden="true" /> : <span>{video.status === 'writing' ? <span className="erp-spinner" aria-hidden="true" /> : 'Not finished'}</span>}</span>
    <strong>{video.title}</strong><small>{video.status === 'writing' ? 'Being written' : `${video.seconds} seconds`} · {when(video.created_at)}</small></button></li>;
}

/** Video Maker: a concept in, a finished animated video with music out. */
export function VideoMaker() {
  const active = useRoute() === '/videos';
  const {role} = useSession();
  const {data, error, reload, ready, tenant} = useTenantData('/videos', {active});
  const [open, setOpen] = useState('');
  useEffect(() => {
    const read = () => { if (location.pathname === '/videos') setOpen(new URLSearchParams(location.search).get('video') || ''); };
    read();
    document.addEventListener('aadhi-route', read);
    return () => document.removeEventListener('aadhi-route', read);
  }, []);
  const before = useRef(tenant);
  useEffect(() => { if (before.current && before.current !== tenant) show(''); before.current = tenant; }, [tenant]);
  const waiting = Boolean(data?.some(v => v.status === 'writing'));
  useEffect(() => { if (!active || open || !waiting) return undefined; const timer = setInterval(reload, 4000); return () => clearInterval(timer); }, [active, open, waiting, reload]);
  if (!active || !ready) return null;
  function show(id) {
    setOpen(id);
    if (location.pathname === '/videos') { history.replaceState(null, '', '/videos' + (id ? '?video=' + encodeURIComponent(id) : '')); scrollTo({top: 0}); }
  }
  const canWrite = !['viewer', 'billing'].includes(role);
  return <div className="ax-page">
    {open ? <Video key={open} id={open} tenant={tenant} canWrite={canWrite} onClose={() => show('')} onChanged={reload} /> : <>
      <PageHeader title="Video Maker">Describe an idea. Aadhi thinks of a story for it and turns that into an animated video with music. Watch it, ask for changes, and download it.</PageHeader>
      {canWrite && <NewVideo tenant={tenant} onCreated={v => { reload(); show(v.id); }} />}
      {error && <p className="erp-error" role="alert">{error}</p>}
      {data && (data.length ? <section aria-labelledby="vm-yours"><h2 id="vm-yours">Your videos</h2><ul className="vm-cards">{data.map(v => <Card key={v.id} video={v} onOpen={() => show(v.id)} />)}</ul></section>
        : <Empty title="No videos yet">Your videos appear here. Not sure what to write? Pick one of the examples above.</Empty>)}
    </>}
  </div>;
}
