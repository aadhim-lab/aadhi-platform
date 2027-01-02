import {TAU, clamp, drawText, ease, fade, glow, hasPicture, lerp, light, mix, part, picture, random, rounded, setText, stand} from './video-draw.jsx';

// Each kind of scene is one small choreography. It gets the time since the scene began and draws one frame.
// `s` holds the frame size, the place, the pictures and where lettering and figures may go.

/** Lettering goes on top, figures below it; a wide video puts them side by side. */
export function areas(W, H, turned, place) {
  if (W > H * 1.2) {
    const text = {x: W * (turned ? .5 : .07), y: H * .12, w: W * .43, h: H * .46};
    return {wide: true, text, figure: {x: W * (turned ? .05 : .5), w: W * .45, y: H * .1, h: H * .74}};
  }
  const tall = H > W * 1.2, top = tall ? .1 : place === 'shop' ? .12 : .07; // below the awning of a shop
  return {wide: false, tall, text: {x: W * .08, y: H * top, w: W * .84, h: H * (tall ? .24 : .35 - top)}, figure: {x: W * .06, w: W * .88, y: H * (tall ? .37 : .37), h: H * (tall ? .47 : .47)}};
}

function heading(c, s, t, {from = .3, box = s.text, align = s.wide ? 'left' : 'center', max = s.unit * (s.wide ? 13.5 : 11.5), line = s.scene.line, sub = s.scene.words} = {}) {
  if (!line) return from;
  const subRoom = sub ? .32 : 0, set = setText(c, line, box.w, box.h * (1 - subRoom), {max});
  const count = drawText(c, set, box.x, box.y, {t, from, color: s.place.ink, strong: s.scene.strong, accent: s.colors.accent, align, width: box.w, shadow: s.place.halo});
  const after = from + count * .07 + .25;
  if (sub) {
    const small = setText(c, sub, box.w * .96, box.h * subRoom * 1.1, {max: s.unit * (s.wide ? 4.6 : 4.8), min: s.unit * 2.8, weight: 600, leading: 1.22});
    c.save(); c.globalAlpha = ease.out(part(t, after, .5));
    drawText(c, small, box.x, box.y + set.height + s.unit * 2.6 + (1 - ease.out(part(t, after, .5))) * s.unit * 2, {color: s.place.ink, align, width: box.w, shadow: s.place.halo});
    c.restore();
  }
  return after;
}

/** A name tag under a picture. Returns nothing; it is drawn centred on x. */
function tag(c, s, text, x, y, width, p, {size = 3.9, fill = '#ffffff', ink = '#1b1530'} = {}) {
  if (!text || p <= 0) return;
  const set = setText(c, text, width, s.unit * size * 2.5, {max: s.unit * size, min: s.unit * 2.4, weight: 700, leading: 1.12});
  const w = set.width + s.unit * 3.6, h = set.height + s.unit * 2;
  c.save(); c.translate(x, y + h / 2); c.scale(ease.back(p), ease.back(p)); c.translate(0, -h / 2);
  c.fillStyle = 'rgba(20,10,45,.16)'; rounded(c, -w / 2, s.unit * .6, w, h, s.unit * 2.2); c.fill();
  c.fillStyle = fill; rounded(c, -w / 2, 0, w, h, s.unit * 2.2); c.fill();
  drawText(c, set, -set.width / 2, s.unit * .9, {color: ink, align: 'center', width: set.width});
  c.restore();
}

function burst(c, s, x, y, t, reach, count = 12) {
  const p = part(t, 0, .7);
  if (p <= 0 || p >= 1) return;
  c.save(); c.lineCap = 'round'; c.lineWidth = s.unit * .9 * (1 - p);
  for (let i = 0; i < count; i++) {
    const a = i / count * TAU + .2, near = reach * (.6 + ease.out(p) * .35), far = reach * (.65 + ease.out(p) * .75);
    c.strokeStyle = [s.colors.accent, s.colors.second, '#ffffff'][i % 3];
    c.beginPath(); c.moveTo(x + Math.cos(a) * near, y + Math.sin(a) * near); c.lineTo(x + Math.cos(a) * far, y + Math.sin(a) * far); c.stroke();
  }
  c.restore();
}

export function confetti(c, s, t, count = 70) {
  const r = random(s.seed + 77);
  c.save();
  for (let i = 0; i < count; i++) {
    const x = r() * s.W, speed = .22 + r() * .3, start = r(), turn = r() * TAU, size = s.unit * (.9 + r() * 1.2), color = [s.colors.accent, s.colors.second, s.colors.extra, '#ffffff'][i % 4];
    const y = -.1 + ((t * speed + start * 1.2) % 1.25);
    if (t * speed + start * 1.2 < 1.2 && start > .75 && t < 1) continue;
    c.save(); c.translate(x + Math.sin(t * 2.4 + turn) * s.unit * 3, y * s.H); c.rotate(turn + t * (2 + r() * 3)); c.scale(1, Math.cos(t * 5 + turn));
    c.fillStyle = color; if (i % 3) c.fillRect(-size, -size * .5, size * 2, size); else { c.beginPath(); c.arc(0, 0, size * .7, 0, TAU); c.fill(); }
    c.restore();
  }
  c.restore();
}

/** Figures enter one by one: the first hops in from the side, the second drops from above, the third springs up. */
function cast(c, s, t, names, box, from) {
  const n = names.length;
  if (!n) return;
  const size = Math.min(box.w / (n === 1 ? 1.05 : n * .68), box.h * (n === 1 ? .92 : .84), s.unit * (s.wide ? 58 : 62)), floor = s.place.ground + s.unit * 5;
  const order = n === 3 ? [1, 0, 2] : [...names.keys()];
  names.forEach((name, i) => {
    const slot = order[i], main = i === 0, big = size * (main ? 1 : .8), start = from + i * .55;
    const goal = box.x + box.w * (n === 1 ? .5 : (slot + .5) / n), p = part(t, start, i % 3 === 0 ? 1.1 : .75);
    if (p <= 0) return;
    if (s.place.floats) {
      const x = lerp(i % 2 ? s.W * 1.2 : -s.W * .2, goal, ease.out(p)), y = box.y + box.h * (.5 + (main ? 0 : i % 2 ? -.2 : .18)) + Math.sin(t * 1.7 + i * 2) * s.unit * 2.4;
      picture(c, name, x, y, big, {turn: Math.sin(t * 1.2 + i) * .09});
      return;
    }
    const front = main ? s.unit * 1.5 : -s.unit * 1.5;
    if (i % 3 === 0) {
      const x = lerp(goal - box.w * .5 - big, goal, ease.out(p)), step = (1 - p) * 1;
      const hop = Math.abs(Math.sin(p * Math.PI * 3)) * big * .16 * step + idleHop(t - start - 1.1, i) * big * .07;
      stand(c, name, x, floor + front, big, {lift: hop, turn: Math.sin(p * Math.PI * 6) * .07 * step + Math.sin(t * 2.1 + i) * .018, squash: p >= 1 ? Math.sin(t * 4.2 + i) * .012 : 0});
    } else if (i % 3 === 1) {
      const lift = (1 - ease.bounce(p)) * s.H * .75;
      stand(c, name, goal, floor + front, big, {lift: lift + idleHop(t - start - .8, i) * big * .07, squash: p < 1 && lift < s.unit * 3 ? .07 : Math.sin(t * 4.2 + i) * .012, turn: Math.sin(t * 1.9 + i) * .02});
    } else {
      const k = ease.back(p);
      stand(c, name, goal, floor + front, big * k, {lift: idleHop(t - start - .8, i) * big * .07, turn: (1 - k) * .4 + Math.sin(t * 2 + i) * .02});
    }
    if (i % 3 === 1) dust(c, s, goal, floor + front, t - start - .28, big);
  });
}
/** Now and then a figure gives a little jump. */
const idleHop = (t, i) => { if (t < 0) return 0; const p = (t / 1.9 + i * .37) % 1; return p < .24 ? Math.sin(p / .24 * Math.PI) : 0; };

function dust(c, s, x, y, t, size) {
  const p = part(t, 0, .5);
  if (p <= 0 || p >= 1) return;
  for (const side of [-1, -.6, .6, 1]) { c.fillStyle = `rgba(255,255,255,${.55 * (1 - p)})`; c.beginPath(); c.arc(x + side * size * (.3 + p * .35), y - p * s.unit * 2, s.unit * (1.4 + p * 2.4), 0, TAU); c.fill(); }
}

const names = s => s.scene.things.map(x => x.picture).filter(hasPicture);

export const KINDS = {
  title(c, s, t) {
    const all = names(s), wide = s.wide, main = all[0], cx = s.figure.x + s.figure.w / 2, size = Math.min(s.figure.w * (wide ? .74 : .64), s.figure.h * (wide ? .8 : .7));
    const cy = s.figure.y + s.figure.h * (wide ? .52 : .55);
    if (main) {
      const p = part(t, .15, .8), k = ease.back(p);
      c.save(); c.translate(cx, cy); c.rotate(t * .12);
      for (let i = 0; i < 16; i++) { c.fillStyle = fade(i % 2 ? s.colors.second : '#ffffff', .3 * p); c.beginPath(); c.moveTo(0, 0); c.arc(0, 0, size * .86 * k, i / 16 * TAU, (i + .55) / 16 * TAU); c.fill(); }
      c.restore();
      c.fillStyle = '#ffffff'; c.beginPath(); c.arc(cx, cy, size * .56 * k, 0, TAU); c.fill();
      c.fillStyle = s.colors.second; c.beginPath(); c.arc(cx, cy, size * .52 * k, 0, TAU); c.fill();
      all.slice(1, 6).forEach((name, i, rest) => {
        const q = part(t, .7 + i * .16, .6); if (!q) return;
        const a = -Math.PI / 2 + (i + .5) / rest.length * TAU + t * .22, r = size * .64 * ease.back(q);
        picture(c, name, cx + Math.cos(a) * r, cy + Math.sin(a) * r, size * .3 * ease.back(q), {turn: Math.sin(t * 2 + i) * .12});
      });
      picture(c, main, cx, cy + Math.sin(t * 2) * s.unit * .7, size * .76 * k, {turn: (1 - k) * -.5 + Math.sin(t * 1.6) * .035});
      burst(c, s, cx, cy, t - .55, size * .62, 18);
    }
    heading(c, s, t, {from: .35, max: s.unit * (wide ? 15 : 13), box: main ? s.text : {x: s.W * .1, y: s.H * .28, w: s.W * .8, h: s.H * .42}});
  },

  story(c, s, t) {
    cast(c, s, t, names(s).slice(0, 3), s.figure, .3);
    heading(c, s, t, {from: .45});
  },

  journey(c, s, t) {
    const all = names(s), rider = all[0], floor = s.place.ground + s.unit * 6, size = Math.min(s.W, s.H) * (s.wide ? .46 : .5);
    const stop = part(t, s.length * .72, s.length * .22), goal = all.length > 1 ? all[all.length - 1] : null;
    // What the traveller passes stands by the road and moves with it.
    s.scene.things.slice(1).filter(x => hasPicture(x.picture)).forEach((thing, i, list) => {
      const last = thing.picture === goal && i === list.length - 1, big = size * (last ? 1.05 : .62), at = s.W * (.95 + .6 * i / Math.max(1, list.length - 1));
      const travelled = s.scroll(s.length * .94) - s.scroll(0), now = s.scroll(t) - s.scroll(0);
      const x = last ? s.W * (s.wide ? .8 : .76) + (travelled - now) : at - now;
      if (x < -big || x > s.W + big) return;
      stand(c, thing.picture, x, floor - s.unit * 4, big, {turn: Math.sin(t * 2 + i) * .015});
      tag(c, s, thing.label, x, floor - s.unit * 1, big * 1.2, part(s.W * 1.1 - x, 0, s.W * .3), {size: 3.4});
    });
    if (rider) {
      const x = lerp(-size, s.W * (goal ? (s.wide ? .4 : .32) : .5), ease.out(part(t, 0, 1.3))), air = /^(airplane|helicopter|rocket|parachute|balloon|bird|dove|eagle|honeybee|butterfly|flying-saucer|kite|superhero|dragon|parrot|owl)$/.test(rider) || s.place.floats;
      const shake = Math.abs(Math.sin(t * 9)) * s.unit * .7 * (1 - stop * .8);
      if (air) picture(c, rider, x, s.H * (s.wide ? .64 : .6) + Math.sin(t * 2) * s.unit * 2.4, size * .86, {turn: Math.sin(t * 1.5) * .05});
      else {
        stand(c, rider, x, floor + s.unit * 2, size, {lift: shake, turn: Math.sin(t * 7) * .012 - .02 * (1 - stop)});
        if (stop < .5 && s.place.name !== 'sea') for (let i = 0; i < 4; i++) { const q = (t * 1.8 + i / 4) % 1; c.fillStyle = `rgba(255,255,255,${.5 * (1 - q) * (1 - stop * 2)})`; c.beginPath(); c.arc(x - size * .42 - q * size * .42, floor + s.unit * (1 - q * 4), s.unit * (1 + q * 3), 0, TAU); c.fill(); }
      }
      if (stop < 1) { c.strokeStyle = `rgba(255,255,255,${.5 * (1 - stop)})`; c.lineCap = 'round'; c.lineWidth = s.unit * .6; const r = random(s.seed + 3); for (let i = 0; i < 6; i++) { const q = (r() + t * 1.1) % 1, y = floor - size * (.25 + r() * .8); c.beginPath(); c.moveTo(s.W * (1.1 - q * 1.3), y); c.lineTo(s.W * (1.1 - q * 1.3) + s.unit * 12, y); c.stroke(); } }
    }
    heading(c, s, t, {from: .4, box: s.wide ? {...s.text, x: s.W * .07, w: s.W * .6, h: s.H * .34} : s.text});
  },

  change(c, s, t) {
    const [before, after] = s.scene.things, cut = s.length * .42, p = ease.inOut(part(t, cut, .8)), size = Math.min(s.W * (s.wide ? .3 : .62), s.H * .42);
    const top = s.wide ? s.H * .34 : s.H * .36, y = lerp(top, s.H * .86, .42), slant = s.W * .12;
    const side = (thing, tone, ink, good) => {
      if (!thing) return;
      const local = good ? t - cut - .35 : t - .2, k = ease.back(part(local, 0, .6));
      if (good) { c.save(); c.translate(s.W / 2, y); c.rotate(t * .15); for (let i = 0; i < 14; i++) { c.fillStyle = fade('#ffffff', .16); c.beginPath(); c.moveTo(0, 0); c.arc(0, 0, Math.max(s.W, s.H), i / 14 * TAU, (i + .5) / 14 * TAU); c.fill(); } c.restore(); }
      picture(c, thing.picture, s.W / 2 + (good ? 0 : Math.sin(t * 26) * s.unit * .35), y + (good ? Math.sin(t * 2.4) * s.unit : 0), size * k, {turn: good ? Math.sin(t * 2) * .04 : -.05});
      if (good) burst(c, s, s.W / 2, y, local - .2, size * .62, 16);
      tag(c, s, thing.label, s.W / 2, y + size * .54, s.W * .74, part(local, .3, .4), {size: 5, fill: tone, ink});
    };
    const words = color => { const saved = s.place.ink, halo = s.place.halo; s.place.ink = color; s.place.halo = ''; heading(c, s, t, {from: .15, align: 'center', box: {x: s.W * .1, w: s.W * .8, y: s.H * (s.wide ? .08 : .09), h: s.H * .23}, max: s.unit * 9, sub: ''}); s.place.ink = saved; s.place.halo = halo; };
    const dull = mix('#5d6478', s.colors.deep, .25);
    c.fillStyle = dull; c.fillRect(0, 0, s.W, s.H);
    c.fillStyle = 'rgba(0,0,0,.09)'; for (let i = -6; i < 16; i++) { c.beginPath(); c.moveTo(i * s.W / 10, 0); c.lineTo((i + .5) * s.W / 10, 0); c.lineTo((i + .5) * s.W / 10 - slant * 2, s.H); c.lineTo(i * s.W / 10 - slant * 2, s.H); c.fill(); }
    side(before, '#2b3040', '#ffffff', false); words('#ffffff');
    if (p > 0) {
      const x = lerp(-slant * 1.4, s.W + slant * 1.4, p);
      c.save(); c.beginPath(); c.moveTo(0, 0); c.lineTo(x + slant, 0); c.lineTo(x - slant, s.H); c.lineTo(0, s.H); c.clip();
      const g = c.createLinearGradient(0, 0, s.W, s.H); g.addColorStop(0, s.colors.second); g.addColorStop(1, mix(s.colors.second, s.colors.accent, .7)); c.fillStyle = g; c.fillRect(0, 0, s.W, s.H);
      side(after || before, '#ffffff', '#1b1530', true); words('#1b1530');
      c.restore();
      if (p < 1) { c.strokeStyle = '#ffffff'; c.lineWidth = s.unit * 1.4; c.beginPath(); c.moveTo(x + slant, 0); c.lineTo(x - slant, s.H); c.stroke(); }
    }
  },

  steps(c, s, t) {
    const items = s.scene.things.slice(0, 4), n = items.length, gap = Math.min(1, (s.length - 1.6) / n);
    const box = s.wide ? {x: s.W * .06, w: s.W * .88, y: s.H * .36, h: s.H * .42} : {x: s.W * .08, w: s.W * .84, y: s.H * (s.tall ? .3 : .34), h: s.H * (s.tall ? .58 : .56)};
    heading(c, s, t, {from: .15, align: s.wide ? 'left' : 'center', box: s.wide ? {x: s.W * .07, w: s.W * .86, y: s.H * .1, h: s.H * .2} : {...s.text, y: s.H * (s.tall ? .09 : .06), h: s.H * (s.tall ? .17 : .22)}, max: s.unit * 9.5, sub: ''});
    const grid = !s.wide && !s.tall && n > 2;
    const at = i => s.wide ? [box.x + box.w * (i + .5) / n, box.y + box.h * .42 + (i % 2 ? s.unit * 4 : -s.unit * 1)]
      : grid ? [box.x + box.w * (i % 2 ? .75 : .25), box.y + box.h * (i < 2 ? .2 : .72)]
        : n === 2 && !s.tall ? [box.x + box.w * (i ? .75 : .25), box.y + box.h * .45] : [box.x + box.w * (i % 2 ? .74 : .26), box.y + box.h * (i + .5) / n];
    const size = s.wide ? Math.min(box.w / n * .62, s.H * .32) : Math.min(s.W * .34, box.h / (grid ? 2 : n === 2 && !s.tall ? 1.6 : n) * (grid ? .66 : .92));
    c.save(); c.strokeStyle = s.place.ink; c.globalAlpha = .75; c.lineWidth = s.unit * .8; c.lineCap = 'round'; c.setLineDash([s.unit * .1, s.unit * 2.4]);
    for (let i = 0; i < n - 1; i++) {
      const p = ease.out(part(t, .7 + (i + .55) * gap, gap * .7)); if (!p) continue;
      const [x1, y1] = at(i), [x2, y2] = at(i + 1), mx = (x1 + x2) / 2, my = (y1 + y2) / 2 - (s.wide ? s.unit * 13 : 0);
      c.beginPath(); c.moveTo(x1, y1);
      for (let k = 1; k <= 24 * p; k++) { const q = k / 24; c.lineTo((1 - q) ** 2 * x1 + 2 * (1 - q) * q * mx + q * q * x2, (1 - q) ** 2 * y1 + 2 * (1 - q) * q * my + q * q * y2); }
      c.stroke();
    }
    c.restore();
    items.forEach((item, i) => {
      const local = t - .55 - i * gap, k = ease.back(part(local, 0, .55)), [x, y] = at(i);
      if (local <= 0) return;
      c.fillStyle = 'rgba(20,10,45,.16)'; c.beginPath(); c.arc(x, y + s.unit, size * .55 * k, 0, TAU); c.fill();
      c.fillStyle = [s.colors.second, s.colors.accent, s.colors.extra, '#ffffff'][i % 4]; c.beginPath(); c.arc(x, y, size * .55 * k, 0, TAU); c.fill();
      picture(c, item.picture, x, y + Math.sin(t * 2.2 + i * 1.3) * s.unit * .6, size * .84 * k, {turn: (1 - k) * .6 + Math.sin(t * 1.8 + i) * .03});
      const bx = x - size * .46, by = y - size * .4;
      c.fillStyle = '#ffffff'; c.beginPath(); c.arc(bx, by, s.unit * 4 * k, 0, TAU); c.fill();
      const digit = setText(c, String(i + 1), s.unit * 9, s.unit * 9, {max: s.unit * 5.4}); c.save(); c.globalAlpha = clamp(k); drawText(c, digit, bx - digit.width / 2, by - s.unit * 2.75, {color: '#1b1530'}); c.restore();
      burst(c, s, x, y, local - .12, size * .62, 10);
      tag(c, s, item.label, x, y + size * .47, s.wide ? box.w / n * .84 : s.W * .4, part(local, .2, .35), {size: s.wide ? 4 : 3.9});
    });
  },

  many(c, s, t) {
    const items = s.scene.things.slice(0, 6), n = items.length;
    const box = s.wide ? {x: s.W * .47, w: s.W * .48, y: s.H * .1, h: s.H * .78} : {x: s.W * .06, w: s.W * .88, y: s.H * (s.tall ? .36 : .33), h: s.H * (s.tall ? .54 : .62)};
    const cols = n <= 2 ? n : n === 4 && !s.wide ? 2 : s.wide || !s.tall ? (n === 4 ? 2 : 3) : 2, rows = Math.ceil(n / cols), pad = s.unit * 2.4;
    const w = (box.w - pad * (cols - 1)) / cols, h = Math.min((box.h - pad * (rows - 1)) / rows, w * 1.22), top = box.y + (box.h - rows * h - (rows - 1) * pad) / 2;
    items.forEach((item, i) => {
      const local = t - .5 - i * .2, k = ease.back(part(local, 0, .6)); if (local <= 0) return;
      const row = Math.floor(i / cols), inRow = Math.min(cols, n - row * cols), x = box.x + (box.w - inRow * w - (inRow - 1) * pad) / 2 + (i % cols) * (w + pad) + w / 2, y = top + row * (h + pad) + h / 2;
      const has = Boolean(item.label), label = has ? setText(c, item.label, w * .86, h * .26, {max: s.unit * 4.2, min: s.unit * 2.2, weight: 700, leading: 1.1}) : null;
      c.save(); c.translate(x, y + (1 - k) * s.H * .25); c.rotate((1 - k) * (i % 2 ? .5 : -.5) + Math.sin(t * 1.4 + i * 1.7) * .014 + (i % 2 ? .012 : -.014)); c.globalAlpha = clamp(part(local, 0, .2) * 1);
      c.fillStyle = 'rgba(20,10,45,.17)'; rounded(c, -w / 2, -h / 2 + s.unit, w, h, s.unit * 3); c.fill();
      c.fillStyle = '#ffffff'; rounded(c, -w / 2, -h / 2, w, h, s.unit * 3); c.fill();
      const art = h * (has ? .7 : 1); c.fillStyle = mix([s.colors.second, s.colors.accent, s.colors.extra][i % 3], '#ffffff', .62); rounded(c, -w / 2 + s.unit, -h / 2 + s.unit, w - s.unit * 2, art - s.unit * 2, s.unit * 2.2); c.fill();
      picture(c, item.picture, 0, -h / 2 + art / 2 - Math.abs(Math.sin(t * 2.1 + i)) * s.unit * .7, Math.min(w * .74, art * .84));
      if (label) drawText(c, label, -w * .43, -h / 2 + art + (h - art - label.height) / 2 - s.unit * .5, {color: '#1b1530', align: 'center', width: w * .86});
      c.restore();
    });
    heading(c, s, t, {from: .2, box: s.wide ? {x: s.W * .06, w: s.W * .37, y: s.H * .2, h: s.H * .5} : s.text});
  },

  number(c, s, t) {
    const {value, before = '', after = ''} = s.scene.number, all = names(s), p = ease.out(part(t, .3, Math.min(1.8, s.length * .45)));
    const cx = s.wide ? s.figure.x + s.figure.w / 2 : s.W / 2, cy = s.figure.y + s.figure.h * .48, R = Math.min(s.figure.w * .42, s.figure.h * .42);
    const decimals = (String(value).split('.')[1] || '').length, shown = before + (value * p).toLocaleString(/lakh|crore|₹/i.test(before + after) ? 'en-IN' : 'en-US', {minimumFractionDigits: decimals, maximumFractionDigits: decimals}) + (after.length <= 2 ? after : '');
    all.slice(0, 5).forEach((name, i, list) => {
      const a = i / list.length * TAU - .9 + t * .16, k = ease.back(part(t, .5 + i * .15, .6));
      picture(c, name, cx + Math.cos(a) * R * 1.24 * k, cy + Math.sin(a) * R * 1.08 * k, R * .6 * k, {turn: Math.sin(t * 1.7 + i) * .1});
    });
    const k = ease.back(part(t, .1, .6));
    c.fillStyle = 'rgba(20,10,45,.18)'; c.beginPath(); c.arc(cx, cy + s.unit * 1.2, R * .92 * k, 0, TAU); c.fill();
    c.fillStyle = '#ffffff'; c.beginPath(); c.arc(cx, cy, R * .92 * k, 0, TAU); c.fill();
    c.lineCap = 'round'; c.lineWidth = s.unit * 2.4; c.strokeStyle = mix(s.colors.accent, '#ffffff', .75); c.beginPath(); c.arc(cx, cy, R * .82 * k, 0, TAU); c.stroke();
    c.strokeStyle = s.colors.accent; c.beginPath(); c.arc(cx, cy, R * .82 * k, -Math.PI / 2, -Math.PI / 2 + TAU * p * (after === '%' ? clamp(value / 100) : 1)); c.stroke();
    const full = before + Number(value).toLocaleString('en-IN') + (after.length <= 2 ? after : ''), unitWord = after.length > 2 ? after : '';
    const size = setText(c, full.replace(/\s/g, '\u00a0'), R * 1.34, R * .8, {max: R * .62, min: R * .16}).size, set = {...setText(c, shown.replace(/\s/g, '\u00a0'), R * 3, R * 2, {max: size, min: size}), size};
    c.save(); c.globalAlpha = clamp(k);
    drawText(c, set, cx - R, cy - size * (unitWord ? .78 : .55), {color: '#1b1530', align: 'center', width: R * 2});
    if (unitWord) { const u = setText(c, unitWord, R * 1.2, R * .4, {max: R * .19, min: R * .08, weight: 700}); drawText(c, u, cx - R, cy + size * .34, {color: mix(s.colors.accent, '#1b1530', .35), align: 'center', width: R * 2}); }
    c.restore();
    burst(c, s, cx, cy, t - 1.9, R * 1.1, 20);
    heading(c, s, t, {from: .4});
  },

  hub(c, s, t) {
    const all = s.scene.things.filter(x => hasPicture(x.picture)), [main, ...rest] = all, cx = s.wide ? s.W * .68 : s.W / 2, cy = s.wide ? s.H * .5 : s.H * (s.tall ? .62 : .635);
    const R = Math.min(s.wide ? s.W * .24 : s.W * .35, s.H * (s.wide ? .34 : s.tall ? .24 : .25)), size = R * .82, n = rest.length;
    const pos = i => { const a = -Math.PI / 2 + (n === 2 ? .25 : 0) * TAU + i / Math.max(1, n) * TAU + Math.sin(t * .5) * .05; return [cx + Math.cos(a) * R * (s.wide || s.tall ? 1.05 : 1.2), cy + Math.sin(a) * R]; };
    rest.forEach((item, i) => {
      const p = ease.out(part(t, .8 + i * .3, .5)), [x, y] = pos(i); if (!p) return;
      c.strokeStyle = fade('#ffffff', .85); c.lineWidth = s.unit * .9; c.lineCap = 'round'; c.beginPath(); c.moveTo(cx, cy); c.lineTo(lerp(cx, x, p), lerp(cy, y, p)); c.stroke();
      if (p >= 1) for (const o of [0, .5]) { const q = (t * .7 + o + i * .13) % 1; c.fillStyle = i % 2 ? s.colors.second : s.colors.accent; c.beginPath(); c.arc(lerp(cx, x, q), lerp(cy, y, q), s.unit * 1.3, 0, TAU); c.fill(); }
    });
    const pulse = (t * .6) % 1; c.strokeStyle = fade('#ffffff', .6 * (1 - pulse)); c.lineWidth = s.unit * .7; c.beginPath(); c.arc(cx, cy, size * (.6 + pulse * .5), 0, TAU); c.stroke();
    if (main) {
      const k = ease.back(part(t, .2, .7));
      c.fillStyle = '#ffffff'; c.beginPath(); c.arc(cx, cy, size * .6 * k, 0, TAU); c.fill(); c.fillStyle = s.colors.second; c.beginPath(); c.arc(cx, cy, size * .54 * k, 0, TAU); c.fill();
      picture(c, main.picture, cx, cy, size * .86 * k, {turn: Math.sin(t * 1.6) * .04});
    }
    rest.forEach((item, i) => {
      const k = ease.back(part(t, 1.05 + i * .3, .5)), [x, y] = pos(i); if (!k) return;
      c.fillStyle = '#ffffff'; c.beginPath(); c.arc(x, y, size * .36 * k, 0, TAU); c.fill();
      picture(c, item.picture, x, y, size * .56 * k, {turn: Math.sin(t * 1.9 + i) * .06, plain: true});
      tag(c, s, item.label, x, y + size * .27, size * 1.15, part(t, 1.3 + i * .3, .35), {size: 3.1, fill: s.colors.accent, ink: light(s.colors.accent) > .55 ? '#1b1530' : '#ffffff'});
    });
    heading(c, s, t, {from: .25, box: s.wide ? {...s.text, w: s.W * .36, y: s.H * .22} : s.text});
  },

  /** A sentence that fills the screen a few words at a time. */
  words(c, s, t) {
    const words = s.scene.line.split(/\s+/).filter(Boolean), chunks = [], per = words.length > 9 ? 3 : 2;
    for (let i = 0; i < words.length;) { let k = per; if (words.length - i - k === 1) k++; chunks.push(words.slice(i, i + k).join(' ')); i += k; }
    const all = names(s), end = Math.min(s.length * .3, 1.7), beat = (s.length - end) / chunks.length, index = Math.floor(t / beat), tones = [s.colors.accent, s.colors.second, s.colors.extra];
    if (index >= chunks.length) {
      const local = t - chunks.length * beat; c.fillStyle = s.colors.deep; c.fillRect(0, 0, s.W, s.H); glow(c, s.W / 2, s.H / 2, Math.max(s.W, s.H) * .7, s.colors.extra, .55);
      all.slice(0, 3).forEach((name, i, list) => picture(c, name, s.W * (i + .5) / list.length, s.H * (s.tall ? .74 : .79) + Math.sin(t * 2 + i) * s.unit, Math.min(s.W / 4, s.H * .26) * ease.back(part(local, .1 + i * .1, .5))));
      heading(c, {...s, place: {...s.place, ink: '#ffffff', halo: 'rgba(0,0,0,.3)'}}, 9, {align: 'center', box: {x: s.W * .1, w: s.W * .8, y: s.H * (s.tall ? .24 : .16), h: s.H * (all.length ? .44 : .6)}, max: s.unit * 11.5, sub: ''});
      return;
    }
    const local = t - index * beat, tone = tones[index % 3], ink = light(tone) > .55 ? '#1b1530' : '#ffffff';
    c.fillStyle = tone; c.fillRect(0, 0, s.W, s.H);
    c.fillStyle = fade(ink, .07); c.save(); c.translate(s.W / 2, s.H / 2); c.rotate(index * .7 + local * .1); for (let i = 0; i < 12; i++) { c.beginPath(); c.moveTo(0, 0); c.arc(0, 0, s.W + s.H, i / 12 * TAU, (i + .5) / 12 * TAU); c.fill(); } c.restore();
    const name = all.length ? all[index % all.length] : null, box = name ? {y: s.H * .1, h: s.H * .42} : {y: s.H * .2, h: s.H * .6};
    const set = setText(c, chunks[index], s.W * .84, box.h, {max: s.unit * 25, leading: .98}), k = lerp(1.5, 1, ease.out(part(local, 0, .22))) * (1 + local * .03);
    c.save(); c.translate(s.W / 2, box.y + box.h / 2); c.scale(k, k); c.rotate((index % 2 ? 1 : -1) * .025); c.globalAlpha = clamp(part(local, 0, .12)); drawText(c, set, -s.W * .42, -set.height / 2, {color: ink, align: 'center', width: s.W * .84}); c.restore();
    if (name) picture(c, name, s.W / 2, s.H * .74, Math.min(s.W * .5, s.H * .4) * ease.back(part(local, .06, .4)), {turn: Math.sin(local * 3) * .06});
  },

  end(c, s, t) {
    const all = names(s), floor = s.place.ground + s.unit * 7, n = Math.min(all.length, s.wide ? 6 : 4), size = Math.min(s.W / (n + .4), s.H * .27);
    confetti(c, s, t);
    all.slice(0, n).forEach((name, i) => {
      const p = part(t, .35 + i * .12, .7); if (!p) return; const x = s.W * (i + .5) / n * .94 + s.W * .03, y = s.H * .78;
      if (s.place.floats) picture(c, name, x, y + Math.sin(t * 2 + i) * s.unit * 1.6, size * ease.back(p));
      else stand(c, name, x, floor, size, {lift: (1 - ease.bounce(p)) * s.H * .6 + (p >= 1 ? Math.abs(Math.sin(t * 3.2 + i * .8)) * s.unit * 2.6 : 0)});
    });
    const box = {x: s.W * .1, w: s.W * .8, y: s.H * (s.tall ? .16 : .1), h: s.H * (s.tall ? .22 : .27)}, set = setText(c, s.scene.line, box.w, box.h, {max: s.unit * 14});
    drawText(c, set, box.x, box.y + (s.tall ? 0 : (box.h - set.height) / 2), {t, from: .2, color: s.place.ink, strong: s.scene.strong, accent: s.colors.accent, align: 'center', width: box.w, shadow: s.place.halo});
    if (s.scene.words) {
      const p = part(t, 1, .6), k = ease.back(p), text = setText(c, s.scene.words, s.W * .7, s.H * .14, {max: s.unit * 5.4, min: s.unit * 3, weight: 700, leading: 1.15}), w = text.width + s.unit * 9, h = text.height + s.unit * 5, y = (s.tall ? box.y + set.height : box.y + box.h) + s.unit * 5;
      c.save(); c.translate(s.W / 2, y + h / 2); c.scale(k * (1 + Math.sin(t * 3) * .012), k * (1 + Math.sin(t * 3) * .012));
      c.fillStyle = 'rgba(20,10,45,.2)'; rounded(c, -w / 2, -h / 2 + s.unit, w, h, h / 2); c.fill(); c.fillStyle = s.colors.accent; rounded(c, -w / 2, -h / 2, w, h, h / 2); c.fill();
      drawText(c, text, -text.width / 2, -text.height / 2, {color: light(s.colors.accent) > .55 ? '#1b1530' : '#ffffff', align: 'center', width: text.width}); c.restore();
    }
  },
};

/** When things appear in a scene, so that the sound can follow them. */
export function moments(scene, length) {
  const n = scene.things.length, list = (count, from, gap) => Array.from({length: count}, (_, i) => from + i * gap);
  if (scene.kind === 'title') return list(Math.min(n, 6), .4, .17);
  if (scene.kind === 'story') return list(Math.min(n, 3), .5, .55);
  if (scene.kind === 'steps') return list(Math.min(n, 4), .65, Math.min(1, (length - 1.6) / Math.min(n, 4)));
  if (scene.kind === 'many') return list(Math.min(n, 6), .6, .2);
  if (scene.kind === 'hub') return [.4, ...list(Math.max(0, n - 1), 1.1, .3)];
  if (scene.kind === 'change') return [.35, length * .42 + .5];
  if (scene.kind === 'number') return [.3, 2];
  if (scene.kind === 'end') return [.5, 1.1];
  return [];
}
