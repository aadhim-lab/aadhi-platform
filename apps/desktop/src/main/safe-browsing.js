'use strict';
// Safe Browsing for the Aadhi AI Browser. On by default:
// - DNS goes through CleanBrowsing's adult filter over HTTPS, so adult sites
//   do not resolve (falls back to the local checks below if that resolver is
//   unreachable, so browsing keeps working on networks that block it);
// - a local list and hostname check catch common adult sites immediately;
// - search engines and YouTube are forced into their strict safe modes.
// Explicit mode turns this off and can only be chosen by someone who
// confirms they are 18 or older.
const {app} = require('electron');

const CLEAN_DOH = 'https://doh.cleanbrowsing.org/doh/adult-filter/';
const ADULT_HOSTS = ['pornhub.com', 'xvideos.com', 'xnxx.com', 'xhamster.com', 'redtube.com', 'youporn.com', 'tube8.com', 'spankbang.com', 'chaturbate.com',
  'onlyfans.com', 'brazzers.com', 'stripchat.com', 'bongacams.com', 'livejasmin.com', 'cam4.com', 'eporner.com', 'tnaflix.com', 'hentaihaven.xxx',
  'rule34.xxx', 'e-hentai.org', 'nhentai.net', 'motherless.com', 'porn.com', 'beeg.com', 'txxx.com', 'hqporner.com', 'fapello.com', 'erome.com'];
const ADULT_WORDS = /(^|[.-])(porn|porno|xxx|sex|nsfw|hentai|camgirl|nudes|fetish)([.-]|\d|$)/i;
const ADULT_TLDS = /\.(xxx|porn|sex|adult)$/i;

function isAdultHost(hostname) {
  const host = String(hostname || '').toLowerCase().replace(/^www\./, '');
  return ADULT_TLDS.test(host) || ADULT_HOSTS.some(h => host === h || host.endsWith('.' + h)) || ADULT_WORDS.test(host);
}

// Adds each engine's strict safe-search switch to search URLs.
function enforceSafeSearch(rawUrl) {
  let url;
  try { url = new URL(rawUrl); } catch { return null; }
  const host = url.hostname.replace(/^www\./, '');
  const set = (k, v) => { if (url.searchParams.get(k) === v) return false; url.searchParams.set(k, v); return true; };
  let changed = false;
  if (/(^|\.)duckduckgo\.com$/.test(host) && url.searchParams.has('q')) changed = set('kp', '1');
  else if (/^google\.[a-z.]+$/.test(host) && url.pathname === '/search') changed = set('safe', 'active');
  else if (host === 'bing.com' && url.pathname === '/search') changed = set('adlt', 'strict');
  else if (/(^|\.)search\.yahoo\.com$/.test(host) && url.pathname.startsWith('/search')) changed = set('vm', 'r');
  return changed ? url.href : null;
}

class SafeBrowsing {
  constructor(store) {
    this.store = store;
    this.dohWorks = null;
  }

  get enabled() { return this.store.get('browser').safeMode !== false; }

  async apply() {
    if (!this.enabled) {
      app.configureHostResolver({secureDnsMode: 'automatic', secureDnsServers: []});
      return;
    }
    if (this.dohWorks === null) {
      try {
        const response = await fetch(CLEAN_DOH + '?dns=AAABAAABAAAAAAAAB2V4YW1wbGUDY29tAAABAAE', {headers: {Accept: 'application/dns-message'}, signal: AbortSignal.timeout(4000)});
        this.dohWorks = response.ok;
      } catch { this.dohWorks = false; }
    }
    if (this.dohWorks) app.configureHostResolver({secureDnsMode: 'secure', secureDnsServers: [CLEAN_DOH]});
  }

  // Called for every main-frame and sub-frame request in the browser session.
  check(details) {
    if (!this.enabled) return null;
    let url;
    try { url = new URL(details.url); } catch { return null; }
    if (!['http:', 'https:'].includes(url.protocol)) return null;
    if (isAdultHost(url.hostname)) return {cancel: true, blocked: url.hostname};
    if (details.resourceType === 'mainFrame') {
      const safe = enforceSafeSearch(details.url);
      if (safe) return {redirectURL: safe};
    }
    return null;
  }

  headers(details) {
    if (!this.enabled) return null;
    const host = (() => { try { return new URL(details.url).hostname; } catch { return ''; } })();
    if (/(^|\.)(youtube\.com|youtube-nocookie\.com|youtubei\.googleapis\.com)$/.test(host)) return {'YouTube-Restrict': 'Strict'};
    return null;
  }

  // Explicit mode needs a confirmed age of 18+.
  setMode({explicit, birthDate, confirm}) {
    if (!explicit) {
      this.store.patch({browser: {safeMode: true}});
      return this.apply().then(() => this.status());
    }
    const born = new Date(String(birthDate || ''));
    if (Number.isNaN(born.getTime())) throw new Error('Enter your date of birth.');
    const now = new Date();
    let age = now.getFullYear() - born.getFullYear();
    if (now.getMonth() < born.getMonth() || (now.getMonth() === born.getMonth() && now.getDate() < born.getDate())) age--;
    if (age < 18 || age > 120) throw new Error('Explicit mode is only for adults aged 18 or older.');
    if (!confirm) throw new Error('Confirm that you are 18 or older and accept responsibility for what you view.');
    this.store.patch({browser: {safeMode: false, explicitConfirmedAt: new Date().toISOString()}});
    return this.apply().then(() => this.status());
  }

  status() {
    return {safeMode: this.enabled, dnsFilter: this.enabled ? Boolean(this.dohWorks) : false, explicitConfirmedAt: this.store.get('browser').explicitConfirmedAt || null};
  }
}

module.exports = {SafeBrowsing, isAdultHost, enforceSafeSearch};
