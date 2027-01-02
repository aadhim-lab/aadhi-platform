import React, {useEffect, useRef, useState} from 'react';
import {createPortal} from 'react-dom';
import {Icon} from './nav.jsx';
import {PageHeader, useRoute, useSession} from './ui.jsx';

// The user guide. Each page has one short entry, shown beside that page by the Guide button in the header,
// and all of them together with the common questions on /guide. When a page changes, change its entry here.
// Keep words the same as on the screen: a guide that names a button nobody can find is worse than none.
export const GUIDES = {
  '/app': {title: 'Home', what: 'Start here every day. Say what you want done, and see what your agents did and what waits for you.',
    steps: ['Write what you want in the big box, as you would tell a colleague.', 'Choose how often: once, or every day or week.', 'Press Start. Or press “Show me the plan first” to read the steps before anything runs.', 'When an agent needs your yes, it shows on this page and on the bell at the top.'],
    example: 'Every morning, check what is overdue and prepare a reminder for each person', tip: 'You can close the page. Agents keep working in the background.'},
  '/actions': {title: 'Give an agent work', what: 'An agent reads or adds records in the system you already use, and you check them first.',
    steps: ['Connect your system: its web address and your sign-in. Or press “Try with sample data”.', 'Say what you need. You can also give an Excel file, a Google Sheet or a list.', 'Check the records. Fill in what is missing, correct what is wrong.', 'Approve. The agent saves each one and tells you which were saved and which were not.'],
    example: 'Add these 3 customers: …', tip: 'If a record is refused, press “Correct and try again”. Records that were already saved are not added twice.'},
  '/orchestration': {title: 'Orchestration', what: 'For goals that need several agents. Aadhi picks the team, and you see every step.',
    steps: ['Say the goal, and press Start or “Show me the plan first”.', 'To make the plan yourself, press “Build it myself” and add members from the team list.', 'Follow each step: up next, working, needs you, done.', 'Tell Aadhi in the same page when you want something changed.'],
    example: 'Read our stock, tell me what will run out this week, and write a message to the suppliers', tip: 'Aadhi’s own helpers (Hermes, OpenClaw and n8n) join when a goal needs the web, news or exchange rates. There is nothing to set up. You can also connect your own.'},
  '/workspace': {title: 'Approvals', what: 'Everything your agents want to add, send or change waits here for your yes.',
    steps: ['Open an item to see exactly what will be done.', 'Approve or reject it. Nothing happens until you do.', 'Tick “From now on” when you no longer want to be asked for that kind of work.'],
    tip: 'Payments, deletions, emails and made-up examples always ask first. You can take a permission back on this page at any time.'},
  '/runs': {title: 'Activity', what: 'Everything your agents have done or are doing now.',
    steps: ['Select a line to see each step and its result.', 'Use Running, Needs approval, Succeeded or Failed to find work faster.', '“Stop all agents” pauses everything at once, if something looks wrong.'],
    tip: 'A failed line says why. Often the sign-in of a connected system has changed.'},
  '/agent-builder': {title: 'Agent Builder', what: 'Make an agent for a job that comes back every day or week.',
    steps: ['Describe the job, or pick a ready-made agent for your business.', 'Press “Design my agent” and answer its questions.', 'Choose the system it works in and when it runs.', 'Deploy it. You find it under “My agents”.'],
    example: 'Check overdue invoices every Monday and draft a polite reminder for each customer', tip: 'Not sure what an agent can do? Try a demo agent first. It uses real public data and changes nothing.'},
  '/my-agents': {title: 'My agents', what: 'The agents your organization built.',
    steps: ['Run one now, or open it to see its results.', 'Change its schedule, its system or who gets the result by email.', 'Pause it when you do not need it for a while.']},
  '/demo-agents': {title: 'Demo agents', what: 'Aadhi’s own agents on real, public data, to see how they work.',
    steps: ['Choose one and press “Try it now”.', 'Compare the result with the original source; each one has its link.', 'Press “Make my own” to build the same agent for your work.'], tip: 'Trying one saves nothing and needs no setup.'},
  '/builder': {title: 'App Builder', what: 'Describe an app, and Aadhi builds a working one that you can publish.',
    steps: ['Pick a kind of app, and say what it should do.', 'Look at the preview on phone, tablet and computer size.', 'Ask for changes in your own words.', 'Publish it, and share its web address.'], example: 'A stock app with suppliers, low-stock alerts and a dashboard'},
  '/videos': {title: 'Video Maker', what: 'Describe an idea in your own words, and Aadhi makes an animated video with music.',
    steps: ['Write your idea, or start from an example.', 'Choose the shape and the length, and press “Make my video”.', 'Read how Aadhi understood your idea, and pick another of its story ideas if you like.', 'Watch it. Ask for changes in your own words, or edit the text of a scene.', 'Download it, and share it where you like.'],
    example: 'A video for my bakery: fresh bread every morning, cakes to order, come and visit us', tip: 'You can write in any language. Prices and other figures appear only when you wrote them yourself.'},
  '/social': {title: 'Social Media Agent', what: 'Say what you want to post. The agent writes it for Facebook, Instagram and YouTube, makes the picture or the video, and posts it after your yes.',
    steps: ['Connect your Facebook Page once. An Instagram professional account that is linked to it comes along. For YouTube, sign in to Google and choose your channel.', 'Say what you want to post, and when. Press “Write my posts”.', 'Check the text and the picture or video. Change them yourself, or say what should be different.', 'Approve. The post goes out now or at the time you chose.'],
    example: 'Post our Diwali offer, 20% off all sweets until Sunday, every evening at 6 this week', tip: 'Tick a list from a connected system, such as your products, and the agent writes from it. Lists about customers and payments are never offered.'},
  '/applications': {title: 'My apps', what: 'The apps you have built.',
    steps: ['Open an app to change it or publish it.', 'Copy one to start a new one from it.', 'Download its code if you want to run it yourself.']},
  '/integrations': {title: 'Connect your systems', what: 'Let agents work with the software you already use.',
    steps: ['Open “Add a system” and search for yours. Any web app that you sign in to works, even without an API.', 'Enter the address and the sign-in once. They are stored encrypted.', 'Under “What agents may do”, choose what they are allowed to do.', 'If something stops working, press “Check connection”.'],
    tip: 'Use a separate user for Aadhi, with only the rights it needs.'},
  '/agents': {title: 'Agent library', what: 'Specialists for writing, analysis, planning and more.',
    steps: ['Search by name or category.', 'Press “Give it a task”, and say what you need.'], tip: 'You do not have to choose. Say what you need on Home, and Aadhi picks for you.'},
  '/marketplace': {title: 'Marketplace', what: 'Ready-made agents and tools for everyone in your organization.',
    steps: ['Browse by area, or search.', 'Press Install. “Live” ones work straight away.'], tip: 'Only an owner or admin can install.'},
  '/erp': {title: 'ERP Agent', what: 'Checks purchasing, bills and stock, or adds records in your own ERP.',
    steps: ['“Review ERP data” only looks. It works on a file from your ERP or on sample data.', '“Work in your own ERP” adds records, after your approval.']},
  '/agent-tower': {title: 'Agent Tower', what: 'How all your agents are doing, in one place.',
    steps: ['“Needs attention” shows agents whose last work failed.', 'Select an agent to see its recent work.']},
  '/tasks': {title: 'Tasks & schedules', what: 'Work that needs no connected system: writing, research, forecasts, checklists.',
    steps: ['Say what you want. Include the numbers or details it needs.', 'Read the plan, and approve it.', 'Run it now, or let it repeat on a schedule.'], example: 'Write a polite reminder to customers whose payment is 15 days late'},
  '/team': {title: 'Team', what: 'Who can work in your organization, and what each person may do.',
    steps: ['Enter a teammate’s email and choose a role. Member fits most people.', 'They get a link to join.', 'Change a role or remove a person here at any time.'], tip: 'What each role can do is listed under “Workspace settings”.'},
  '/billing': {title: 'Plan & billing', what: 'Your plan, and your invoices.',
    steps: ['See how long your trial or plan runs.', 'Choose a plan, and press “Request for quote”.', 'We email your quote. Your plan starts when the payment arrives.']},
  '/ai-hub': {title: 'AI models', what: 'Which AI answers you and runs your agents.',
    steps: ['Keep Auto if you are not sure. It picks a good one for each job.', 'See here how much of today’s allowance is used.']},
  '/security': {title: 'Workspace settings', what: 'The kind of systems you work with, and what each role can do.',
    steps: ['Choose Sandbox while you learn, and Production for your live systems.', 'Check the table to see what each role may do.']},
};

const FIRST = [['Look around safely', 'Run a demo agent on real public data. Nothing to set up.', '/demo-agents', 'Try a demo agent'],
  ['Connect your system', 'Your ERP, CRM or portal, or the sample company.', '/actions', 'Connect'],
  ['Give the first work', 'Say what you need in your own words, and check it before it is saved.', '/actions', 'Give work'],
  ['Make it repeat', 'Build an agent that does it every day or week without being asked.', '/agent-builder', 'Build an agent']];

const WANTS = [['Add records to my ERP, CRM or portal', '/actions'], ['Add many records from Excel or Google Sheets', '/actions'], ['Reach a goal that needs several steps', '/orchestration'],
  ['Have something done every day', '/agent-builder'], ['Write, research or forecast something', '/tasks'], ['Build an app or a website', '/builder'], ['Make a video from an idea', '/videos'], ['Post on Facebook, Instagram or YouTube', '/social'], ['See what waits for my yes', '/control-tower'],
  ['See what went wrong', '/runs'], ['Connect another system', '/integrations'], ['Invite a colleague', '/settings']];

const QUESTIONS = [
  ['Can an agent change something without asking me?', 'Not at first. Everything that adds, sends or changes something waits for your yes. You can allow one kind of work “From now on”, and take that back under Approvals. Payments, deletions and emails always ask.'],
  ['Do I have to keep the page open?', 'No. The work goes on in the background. The bell at the top tells you when it is done or needs you.'],
  ['Some records were not saved. What now?', 'Open the work in Activity. Each record says what your system answered, for example a field that is required. Press “Correct and try again”. Records that were saved are not added again.'],
  ['The sign-in to my system failed.', 'Open “Connect your systems”, then “Manage this connection” and “Edit”, and enter the password again. If your system says there were too many tries, wait a few minutes first.'],
  ['My system has no API. Does it work?', 'Yes, when you sign in to it in a browser. Aadhi signs in the same way and fills in the same forms. Pages that need a code from your phone at every sign-in do not work.'],
  ['Which AI does it use?', 'Auto picks a good one for each job. You can choose another under “AI models”. Some need a paid plan.'],
  ['How do I stop everything?', 'Press “Stop all agents” in Activity. Nothing runs until you allow it again.'],
];

const NEWS = [
  ['Social Media Agent', 'Say what you want to post. The agent writes it for Facebook, Instagram and YouTube, and posts it after your approval.', '/social'],
  ['A guide on every page', 'Press Guide at the top of any page to see how that page works.', ''],
  ['Video Maker', 'Describe an idea, and get an animated video with music to download and share.', '/videos'],
  ['Orchestration', 'Say one goal, and a team of agents works on it step by step.', '/orchestration'],
  ['Hermes, OpenClaw and n8n', 'Aadhi runs them for you. They join a goal when it needs them, and you approve what they do.', '/orchestration'],
  ['Demo agents', 'Seven agents on real public data, to try without any setup.', '/demo-agents'],
  ['Missing details are asked for', 'Say “add 20 books”, and Aadhi asks for the details: type them in, use a list, or let it make up examples.', '/actions'],
];
const NEWS_KEY = 'aadhi-guide-seen', NEWS_DATE = '2026-12-26';
const seen = () => { try { return localStorage.getItem(NEWS_KEY) === NEWS_DATE; } catch { return true; } };
const markSeen = () => { try { localStorage.setItem(NEWS_KEY, NEWS_DATE); } catch { /* private window */ } };

// app.js shows these pages under another path; a page that was just opened may still have its own.
const SAME = {'/control-tower': '/workspace', '/factory': '/applications', '/settings': '/team'};
export const guideFor = path => GUIDES[SAME[path] || path.replace(/^(\/agents)\/\d+$/, '$1')];

function Entry({guide}) {
  return <>
    <p>{guide.what}</p>
    <ol className="gd-steps">{guide.steps.map(s => <li key={s}>{s}</li>)}</ol>
    {guide.example && <p className="gd-example"><strong>Example</strong>{guide.example}</p>}
    {guide.tip && <p className="gd-tip"><strong>Good to know</strong>{guide.tip}</p>}
  </>;
}

/** The Guide button in the header, and the guide of the page that is open. */
export function GuideButton() {
  const path = useRoute();
  const {ready} = useSession();
  const [open, setOpen] = useState(false);
  const [fresh, setFresh] = useState(!seen());
  const button = useRef(null);
  const close = useRef(null);
  const guide = guideFor(path);
  useEffect(() => { setOpen(false); }, [path]);
  useEffect(() => {
    if (!open) return undefined;
    close.current?.focus();
    const esc = event => { if (event.key === 'Escape') { setOpen(false); button.current?.focus(); } };
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
  }, [open]);
  if (!ready) return null;
  function toggle() {
    markSeen(); setFresh(false);
    if (guide) setOpen(!open); else window.aadhiNavigate('/guide');
  }
  return <>
    <button type="button" ref={button} className="gd-button" aria-expanded={guide ? open : undefined} aria-label={fresh ? 'Guide, new' : 'Guide'} title="How this page works" onClick={toggle}>
      <Icon name="book" /><span>Guide</span>{fresh && <i aria-hidden="true" />}</button>
    {open && guide && createPortal(<>
      <div className="gd-scrim" aria-hidden="true" onClick={() => setOpen(false)} />
      <div className="gd-panel" role="dialog" aria-label={'Guide: ' + guide.title}>
        <div className="gd-head"><h2>{guide.title}</h2><button type="button" ref={close} className="icon-button" aria-label="Close guide" onClick={() => { setOpen(false); button.current?.focus(); }}><Icon name="close" /></button></div>
        <Entry guide={guide} />
        <a className="ax-link" href="/guide" data-page>Open the full guide</a>
      </div></>, document.body)}
  </>;
}

/** Everything in one place: first steps, "I want to…", every page, common questions and what is new. */
export function GuidePage() {
  const path = useRoute();
  const active = path === '/guide';
  const [find, setFind] = useState('');
  useEffect(() => { if (active) markSeen(); }, [active]);
  const words = find.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const fits = (...texts) => { const all = texts.flat().join(' ').toLowerCase(); return words.every(w => all.includes(w)); };
  const wants = WANTS.filter(([t]) => fits(t));
  const pages = Object.entries(GUIDES).filter(([, g]) => fits(g.title, g.what, g.steps, g.tip || '', g.example || ''));
  const questions = QUESTIONS.filter(q => fits(q));
  return <div className="ax-page gd-page">
    <PageHeader title="Guide">Short answers for new and experienced users. On any page, press Guide at the top to see how that page works.</PageHeader>
    <input type="search" aria-label="Search the guide" placeholder="Search, for example Excel, password or stop" value={find} onChange={e => setFind(e.target.value)} />
    {!words.length && <section className="ax-panel" aria-labelledby="gd-first"><h2 id="gd-first">New here? Your first steps</h2>
      <ol className="ax-start-steps">{FIRST.map(([title, text, href, label], i) => <li key={title}><span className="ax-start-num" aria-hidden="true">{i + 1}</span>
        <span><strong>{title}</strong><small>{text}</small><a className="ax-link" href={href} data-page>{label}</a></span></li>)}</ol></section>}
    {!words.length && <section className="ax-panel" aria-labelledby="gd-new"><h2 id="gd-new">Been here before? What is new</h2>
      <ul className="gd-news">{NEWS.map(([title, text, href]) => <li key={title}><strong>{title}</strong><span>{text} {href && <a className="ax-link" href={href} data-page aria-label={'Open ' + title}>Open</a>}</span></li>)}</ul></section>}
    {wants.length > 0 && <section className="ax-panel" aria-labelledby="gd-want"><h2 id="gd-want">I want to…</h2>
      <ul className="gd-wants">{wants.map(([text, href]) => <li key={text}><a href={href} data-page>{text}</a></li>)}</ul></section>}
    {pages.length > 0 && <section className="ax-panel" aria-labelledby="gd-pages"><h2 id="gd-pages">Every page</h2>
      {pages.map(([href, g]) => <details key={href} className="gd-entry" open={words.length > 0 && pages.length < 4}><summary>{g.title}</summary><div><Entry guide={g} />
        <a className="ax-link" href={href === '/workspace' ? '/control-tower' : href} data-page>Open {g.title}</a></div></details>)}</section>}
    {questions.length > 0 && <section className="ax-panel" aria-labelledby="gd-questions"><h2 id="gd-questions">Common questions</h2>
      {questions.map(([q, a]) => <details key={q} className="gd-entry" open={words.length > 0 && questions.length < 4}><summary>{q}</summary><div><p>{a}</p></div></details>)}</section>}
    {!wants.length && !pages.length && !questions.length && <p className="ax-note" role="status">Nothing found for “{find}”. Try one simple word, or press “Ask Aadhi” at the top and ask in your own words.</p>}
  </div>;
}
