// The video studio: turns a storyboard into moving pictures and sound, in the browser. Built as its own file
// (workspace-video.js), which the Video Maker page loads only when someone opens it.
import {clamp, ease, lerp, loadPictures, part, picture, TAU, setText} from './video-draw.jsx';
import {LOOKS, PLACES, place} from './video-places.jsx';
import {KINDS, areas} from './video-scenes.jsx';
import {MOODS, beatOf, compose} from './video-music.jsx';
import {save} from './video-export.jsx';

export const SHAPES = {wide: [1920, 1080], tall: [1080, 1920], square: [1080, 1080]};
export const FPS = 30;
const CUT = .6;

/** Scenes with their start times. Every cut lands on the beat of the music. */
export function timeline(board) {
  const half = beatOf(board.music) * 2;
  let at = 0;
  const scenes = board.scenes.map(scene => {
    const length = Math.max(Math.ceil(2.4 / half), Math.round(scene.seconds / half)) * half, start = at;
    at += length;
    return {...scene, start, length};
  });
  return {scenes, total: at};
}

const seedOf = text => { let h = 11; for (const ch of text) h = (h * 33 + ch.codePointAt(0)) >>> 0; return h % 9973; };

/** Loads everything a video needs and returns `draw(context, seconds)` for a frame of W by H pixels. */
export async function prepare(board, W, H) {
  const text = [board.title, ...board.scenes.flatMap(s => [s.line, s.words, ...s.things.map(x => x.label)])].join(' ') + '0123456789';
  await Promise.all([loadPictures(board.scenes.flatMap(s => s.things.map(x => x.picture))),
    ...[600, 700, 800].map(w => document.fonts.load(`${w} 40px "Aadhi Video"`, text).catch(() => {}))]);
  setText.reset();
  const {scenes, total} = timeline(board), unit = Math.min(W, H) / 100, seed = seedOf(board.title + board.scenes.length);
  const ready = new Map();
  const stage = i => {
    if (ready.has(i)) return ready.get(i);
    const scene = scenes[i], where = scene.kind === 'words' || scene.kind === 'change' ? 'shapes' : scene.place;
    const turned = scene.kind === 'story' && i % 2 === 0, look = place(where, scene.time, board.look, W, H, seed + i * 17, turned), start = look.wall ? 0 : i * W * .23, speed = W * 1.9;
    const s = {W, H, unit, scene, length: scene.length, seed: seed + i, place: look, colors: look.colors, ...areas(W, H, turned, look.name),
      scroll: t => {
        if (scene.kind !== 'journey') return start + t * unit * 2.2;
        const q = t / scene.length, u = clamp(q - .72, 0, .22);
        return start + speed * (Math.min(q, .72) + u - u * u / .44);
      }};
    ready.set(i, s);
    // Two neighbours are enough; the painted scenery of a long video would fill a phone's memory.
    for (const key of ready.keys()) if (Math.abs(key - i) > 1) ready.delete(key);
    return s;
  };
  const paint = (c, i, t) => {
    const s = stage(i), scroll = s.scroll(t), zoom = s.scene.kind === 'journey' ? 1 : 1 + .035 * t / s.length;
    c.save();
    c.translate(W / 2, H * .7); c.scale(zoom, zoom); c.translate(-W / 2, -H * .7);
    s.place.draw(c, t, scroll);
    c.restore();
    c.save(); KINDS[s.scene.kind](c, s, t); c.restore();
    if (s.place.name === 'sea' && !['words', 'change'].includes(s.scene.kind)) s.place.front(c, t, scroll);
  };
  const cut = (c, i, t) => {
    const p = ease.inOut(t / CUT), before = () => paint(c, i - 1, scenes[i - 1].length + t), colors = stage(i).colors;
    if (i % 3 === 1) { // an iris opens from the middle
      before();
      const r = Math.hypot(W, H) * .52 * p;
      c.fillStyle = colors.accent; c.beginPath(); c.arc(W / 2, H * .55, r * 1.12 + unit * 2, 0, TAU); c.fill();
      c.save(); c.beginPath(); c.arc(W / 2, H * .55, r, 0, TAU); c.clip(); paint(c, i, t); c.restore();
    } else if (i % 3 === 2) { // sheets of colour sweep across
      if (p < .5) before(); else paint(c, i, t);
      const slant = H * .22;
      [colors.second, colors.accent, colors.extra].forEach((color, k) => {
        const q = clamp((t / CUT) * 1.3 - k * .15), left = lerp(-W * 1.45 - slant, W + slant, ease.inOut(q));
        c.fillStyle = color; c.beginPath(); c.moveTo(left + slant, 0); c.lineTo(left + W * 1.45 + slant, 0); c.lineTo(left + W * 1.45, H); c.lineTo(left, H); c.fill();
      });
    } else { // the next scene pushes the last one away
      const up = H > W;
      c.save(); c.translate(up ? 0 : -W * p, up ? -H * p : 0); before(); c.restore();
      c.save(); c.translate(up ? 0 : W * (1 - p), up ? H * (1 - p) : 0); c.beginPath(); c.rect(0, 0, W, H); c.clip(); paint(c, i, t); c.restore();
    }
  };
  const draw = (c, seconds) => {
    const t = clamp(seconds, 0, total - .001);
    let i = scenes.findIndex(s => t < s.start + s.length); if (i < 0) i = scenes.length - 1;
    const local = t - scenes[i].start;
    c.save(); c.setTransform(1, 0, 0, 1, 0, 0); c.globalAlpha = 1; c.beginPath(); c.rect(0, 0, W, H); c.clip();
    if (i && local < CUT) cut(c, i, local); else paint(c, i, local);
    const left = part(t, total - .45, .45); if (left) { c.fillStyle = `rgba(8,5,20,${left})`; c.fillRect(0, 0, W, H); }
    c.restore();
  };
  return {draw, total, scenes, music: () => compose(board, scenes, total)};
}

/** A still for the list of videos: the first scene once everything has arrived. */
export async function poster(board, el) {
  const video = await prepare({...board, scenes: board.scenes.slice(0, 1)}, el.width, el.height);
  video.draw(el.getContext('2d'), Math.min(video.total * .72, video.total - .6));
}

/** Makes the file to download. `onProgress` gets 0 to 1; `signal` stops it. */
export async function make(board, options) {
  const [W, H] = SHAPES[board.shape] || SHAPES.wide;
  return save(await prepare(board, W, H), W, H, FPS, options);
}

export {LOOKS, MOODS, PLACES, picture};
