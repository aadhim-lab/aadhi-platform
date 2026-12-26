// Small drawing tools shared by every scene of a video: colours, easing, lettering and the cut-out pictures.
// Everything is drawn from the time alone, never from the clock, so the preview and the downloaded file are the same.

export const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
export const lerp = (a, b, t) => a + (b - a) * t;
export const TAU = Math.PI * 2;
export const ease = {
  out: t => 1 - Math.pow(1 - clamp(t), 3),
  inOut: t => { t = clamp(t); return t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; },
  back: t => { t = clamp(t); return 1 + 2.4 * Math.pow(t - 1, 3) + 1.4 * Math.pow(t - 1, 2); },
  bounce: t => {
    t = clamp(t);
    if (t < 1 / 2.75) return 7.5625 * t * t;
    if (t < 2 / 2.75) return 7.5625 * (t -= 1.5 / 2.75) * t + .75;
    if (t < 2.5 / 2.75) return 7.5625 * (t -= 2.25 / 2.75) * t + .9375;
    return 7.5625 * (t -= 2.625 / 2.75) * t + .984375;
  },
};
/** Progress of something that starts at `from` and takes `length` seconds. */
export const part = (t, from, length) => clamp((t - from) / length);

export function random(seed) {
  let a = (seed * 2654435761) >>> 0 || 1;
  return () => {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
export const mix = (a, b, t) => {
  const x = rgb(a), y = rgb(b);
  return '#' + x.map((v, i) => Math.round(lerp(v, y[i], clamp(t))).toString(16).padStart(2, '0')).join('');
};
export const fade = (hex, alpha) => `rgba(${rgb(hex).join(',')},${clamp(alpha)})`;
export const light = hex => { const [r, g, b] = rgb(hex); return (r * .299 + g * .587 + b * .114) / 255; };

export function canvas(w, h) {
  const el = document.createElement('canvas');
  el.width = Math.max(1, Math.ceil(w)); el.height = Math.max(1, Math.ceil(h));
  return el;
}

export function rounded(c, x, y, w, h, r) {
  c.beginPath(); c.roundRect(x, y, w, h, Math.min(r, w / 2, h / 2));
}

export function glow(c, x, y, r, color, alpha = 1) {
  const g = c.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, fade(color, alpha)); g.addColorStop(1, fade(color, 0));
  c.fillStyle = g; c.fillRect(x - r, y - r, r * 2, r * 2);
}

// ---------------------------------------------------------------- lettering

const FONT = '"Aadhi Video",Inter,system-ui,"Nirmala UI","Noto Sans",sans-serif';
const font = (size, weight) => `${weight} ${size}px ${FONT}`;
const settings = new Map();

function lines(c, words, width) {
  const space = c.measureText(' ').width, out = [];
  let line = [], x = 0;
  for (const text of words) {
    const w = c.measureText(text).width;
    if (line.length && x + w > width) { out.push({words: line, width: x - space}); line = []; x = 0; }
    line.push({text, x, w}); x += w + space;
  }
  if (line.length) out.push({words: line, width: x - space});
  return out;
}

/** Scripts written without spaces (Chinese, Japanese, Thai) may break between characters. */
const split = text => String(text).trim().split(/\s+/).flatMap(w => w.length > 14 && /[\u0E00-\u0E7F\u3040-\u30FF\u4E00-\u9FFF]/.test(w) ? w.match(/.{1,6}/gu) : [w]).filter(Boolean);

/** The largest setting of `text` that fits the box. */
export function setText(c, text, width, height, {max, min = max * .3, weight = 800, leading = 1.08}) {
  const key = [text, Math.round(width), Math.round(height), Math.round(max), weight].join('|');
  if (settings.has(key)) return settings.get(key);
  if (settings.size > 400) settings.clear();
  const words = split(text);
  let size = max, set;
  for (;;) {
    c.font = font(size, weight);
    set = lines(c, words, width);
    if (size <= min || (set.length * size * leading <= height && set.every(l => l.width <= width))) break;
    size *= .94;
  }
  const result = {lines: set, size, weight, height: set.length * size * leading, leading: size * leading, width: Math.max(0, ...set.map(l => l.width))};
  settings.set(key, result);
  return result;
}

/** Forget measured lettering, for when the font has just arrived. */
setText.reset = () => settings.clear();

/** Words rise into place one after the other; the words in `strong` are marked in the accent colour. */
export function drawText(c, set, x, y, {t = 9, from = 0, gap = .07, color, strong = '', accent, align = 'left', width = 0, shadow = ''}) {
  c.save();
  c.font = font(set.size, set.weight); c.textBaseline = 'alphabetic'; c.textAlign = 'left';
  const marked = markedWords(set, strong), whole = c.globalAlpha;
  let n = 0;
  set.lines.forEach((line, row) => {
    const left = x + (align === 'center' ? (width - line.width) / 2 : align === 'right' ? width - line.width : 0);
    const base = y + row * set.leading + set.size * .86;
    for (const word of line.words) {
      const p = part(t, from + n * gap, .45), rise = (1 - ease.back(p)) * set.size * .7;
      if (p > 0) {
        c.globalAlpha = whole * clamp(p * 2.2);
        const s = ease.out(part(t, from + n * gap + .25, .35)), on = marked.has(n) && s > 0;
        if (on) {
          const last = !marked.has(n + 1) || line.words[line.words.length - 1] === word;
          c.fillStyle = accent;
          rounded(c, left + word.x - set.size * .12, base - set.size * .82, (word.w + set.size * (last ? .24 : .42)) * s, set.size * 1.04, set.size * .16);
          c.fill();
        }
        if (shadow && !on) { c.shadowColor = shadow; c.shadowBlur = set.size * .22; }
        c.fillStyle = on ? (light(accent) > .55 ? '#1b1530' : '#ffffff') : color;
        c.fillText(word.text, left + word.x, base + rise);
        c.shadowBlur = 0; c.shadowColor = 'transparent';
      }
      n++;
    }
  });
  c.restore();
  return n;
}

const bare = w => w.toLowerCase().replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}\p{M}]+$/gu, '');
function markedWords(set, strong) {
  const want = split(strong || '').map(bare).filter(Boolean);
  const all = set.lines.flatMap(l => l.words).map(w => bare(w.text));
  if (!want.length || want.length > 4 || want.length === all.length) return new Set();
  for (let i = 0; i + want.length <= all.length; i++)
    if (want.every((w, k) => all[i + k] === w)) return new Set(want.map((_, k) => i + k));
  return new Set();
}

// ---------------------------------------------------------------- pictures

const EDGE = .035; // white cut-out edge, as a share of the picture
let library = null;
const ready = new Map(); // name -> {plain, cut}
const SIZE = 512;

export async function loadPictures(names) {
  if (!library) {
    const response = await fetch('/public/video-pictures.json');
    if (!response.ok) throw new Error('The pictures could not be loaded. Check your connection and try again.');
    library = await response.json();
  }
  await Promise.all([...new Set(names)].filter(n => library.pictures[n] && !ready.has(n)).map(async name => {
    const {body, flip} = library.pictures[name], box = library.size, pad = box * EDGE * 1.6;
    const img = new Image();
    img.src = 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="${SIZE}" height="${SIZE}" viewBox="${-pad} ${-pad} ${box + pad * 2} ${box + pad * 2}">${body}</svg>`);
    await img.decode();
    const plain = canvas(SIZE, SIZE), c = plain.getContext('2d');
    if (flip) { c.translate(SIZE, 0); c.scale(-1, 1); }
    c.drawImage(img, 0, 0, SIZE, SIZE);
    const white = canvas(SIZE, SIZE), w = white.getContext('2d');
    for (let i = 0; i < 24; i++) w.drawImage(plain, Math.cos(i / 24 * TAU) * SIZE * EDGE, Math.sin(i / 24 * TAU) * SIZE * EDGE);
    w.globalCompositeOperation = 'source-in'; w.fillStyle = '#fff'; w.fillRect(0, 0, SIZE, SIZE);
    w.globalCompositeOperation = 'source-over'; w.drawImage(plain, 0, 0);
    ready.set(name, {plain, cut: white, foot: footOf(plain)});
  }));
}

/** How far down the picture reaches, so that people and cars stand on the ground instead of above it. */
function footOf(el) {
  const small = canvas(32, 32), c = small.getContext('2d', {willReadFrequently: true});
  c.drawImage(el, 0, 0, 32, 32);
  const data = c.getImageData(0, 0, 32, 32).data;
  for (let y = 31; y > 0; y--) for (let x = 0; x < 32; x++) if (data[(y * 32 + x) * 4 + 3] > 90) return (y + 1) / 32;
  return 1;
}
export const hasPicture = name => ready.has(name);
export const footOfPicture = name => ready.get(name)?.foot || 1;

/** Draws a picture with its centre at x, y. */
export function picture(c, name, x, y, size, {turn = 0, sx = 1, sy = 1, alpha = 1, plain = false} = {}) {
  const art = ready.get(name);
  if (!art || size < 1 || alpha <= 0) return;
  c.save();
  c.globalAlpha *= clamp(alpha);
  c.translate(x, y); if (turn) c.rotate(turn); c.scale(sx, sy);
  c.drawImage(plain ? art.plain : art.cut, -size / 2, -size / 2, size, size);
  c.restore();
}

/** Draws a picture standing on the ground line, with a soft shadow. `lift` is its height above the ground. */
export function stand(c, name, x, ground, size, {lift = 0, turn = 0, squash = 0, alpha = 1, shadow = .22} = {}) {
  if (!ready.has(name) || size < 1 || alpha <= 0) return;
  const near = 1 / (1 + Math.max(0, lift) / size * 2);
  c.save();
  c.fillStyle = `rgba(20,12,40,${shadow * near * clamp(alpha)})`;
  c.beginPath(); c.ellipse(x, ground, size * .36 * (.6 + near * .4), size * .055, 0, 0, TAU); c.fill();
  c.translate(x, ground - lift); if (turn) c.rotate(turn);
  c.scale(1 + squash, 1 - squash);
  c.globalAlpha *= clamp(alpha);
  c.drawImage(ready.get(name).cut, -size / 2, -size * footOfPicture(name), size, size);
  c.restore();
}
