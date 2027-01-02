import {TAU, canvas, fade, glow, lerp, light, mix, random, rounded} from './video-draw.jsx';

// The colour worlds. `day`, `sunset` and `night` are the sky from top to bottom; `deep` is what the land fades to.
export const LOOKS = {
  sunny: {name: 'Sunny', day: ['#4fb8f0', '#d9f3ff'], sunset: ['#ff7a59', '#ffd9a0'], night: ['#1b2560', '#4b5fb5'], deep: '#1f8a70', accent: '#ff5d3b', second: '#ffc933', extra: '#2f6fed'},
  coral: {name: 'Coral', day: ['#ff9a8b', '#ffe8d6'], sunset: ['#e8496a', '#ffc27a'], night: ['#2d1b4e', '#8a3f78'], deep: '#a02c5a', accent: '#5b2be0', second: '#ffd23f', extra: '#ff4d6d'},
  forest: {name: 'Forest', day: ['#9adfc0', '#f3fbe4'], sunset: ['#f2935c', '#fdeab5'], night: ['#0d2b33', '#2f6b5e'], deep: '#14532d', accent: '#e2571e', second: '#f7c948', extra: '#1d9a6c'},
  neon: {name: 'Neon night', day: ['#3a1c8c', '#b05cff'], sunset: ['#4a1a8c', '#ff5fa2'], night: ['#0b0a26', '#3b1d80'], deep: '#120b3a', accent: '#19e3c2', second: '#ff4fa3', extra: '#7c5cff'},
  royal: {name: 'Royal gold', day: ['#1d3a78', '#7fa4dc'], sunset: ['#2a2456', '#d98a4b'], night: ['#070d20', '#22386e'], deep: '#0a1430', accent: '#f5b82e', second: '#f7e3a8', extra: '#4b8df8'},
  candy: {name: 'Candy', day: ['#ffb3d9', '#fff0c9'], sunset: ['#b06bff', '#ffc4dd'], night: ['#33206b', '#a855c7'], deep: '#7a3fc0', accent: '#ff3d8b', second: '#45d6c4', extra: '#8b5cf6'},
};

const FAR = .3, MID = .55, NEAR = .82;

function ridge(c, P, H, base, height, seed, color, waves = [1, 2, 3, 5]) {
  const r = random(seed), parts = waves.map((n, i) => [n, r() * TAU, 1 / (i + 1.3)]), sum = parts.reduce((s, p) => s + p[2], 0);
  c.fillStyle = color; c.beginPath(); c.moveTo(0, H);
  for (let x = 0; x <= P; x += 6) c.lineTo(x, base - height * (.5 + .5 * parts.reduce((s, [n, o, a]) => s + Math.sin(x / P * TAU * n + o) * a, 0) / sum));
  c.lineTo(P, H); c.fill();
}

/** Draws something twice when it crosses the edge, so that the strip repeats without a seam. */
function around(c, P, x, reach, draw) {
  draw(x);
  if (x + reach > P) draw(x - P);
  if (x - reach < 0) draw(x + P);
}

function peaks(c, P, H, base, height, seed, color, snow) {
  const r = random(seed), count = 5;
  for (let i = 0; i < count; i++) {
    const w = P / count * (1.1 + r() * .7), h = height * (.55 + r() * .45), x = (i + .5) * P / count;
    around(c, P, x, w, at => {
      c.fillStyle = color; c.beginPath(); c.moveTo(at - w * .75, base); c.lineTo(at, base - h); c.lineTo(at + w * .75, base); c.fill();
      c.fillStyle = fade('#000000', .09); c.beginPath(); c.moveTo(at, base - h); c.lineTo(at + w * .75, base); c.lineTo(at + w * .12, base); c.lineTo(at - w * .06, base - h * .5); c.fill();
      if (snow) {
        c.fillStyle = snow; c.beginPath(); c.moveTo(at, base - h); c.lineTo(at + w * .2, base - h * .73); c.lineTo(at + w * .1, base - h * .77);
        c.lineTo(at + w * .02, base - h * .68); c.lineTo(at - w * .08, base - h * .78); c.lineTo(at - w * .2, base - h * .73); c.fill();
      }
    });
  }
  c.fillStyle = color; c.fillRect(0, base - 1, P, H - base + 1);
}

function towers(c, P, H, base, height, seed, color, windows, width) {
  const r = random(seed);
  for (let x = 0; x < P - 1;) {
    const w = Math.min(P - x, width * (.7 + r() * .8)), h = height * (.4 + r() * .6), top = base - h, kind = r();
    c.fillStyle = mix(color, '#ffffff', r() * .07);
    c.fillRect(x, top, w + 1, H - top);
    if (kind < .22) { c.beginPath(); c.moveTo(x, top); c.lineTo(x + w / 2, top - w * .4); c.lineTo(x + w, top); c.fill(); }
    else if (kind < .4) c.fillRect(x + w * .46, top - h * .16, w * .06, h * .16);
    else if (kind < .55) c.fillRect(x + w * .2, top - w * .12, w * .6, w * .13);
    if (windows) {
      const cols = Math.max(2, Math.round(w / (width * .24))), step = w / (cols + .6), size = step * .46;
      for (let row = 0; top + step * (row + .7) + size < base; row++) for (let k = 0; k < cols; k++) {
        if (r() < .3) continue;
        c.fillStyle = fade(windows, .35 + r() * .6);
        c.fillRect(x + step * (k + .55), top + step * (row + .7), size, size * 1.15);
      }
    }
    x += w;
  }
}

function tree(c, x, y, s, color, pine) {
  c.fillStyle = mix(color, '#2a1609', .45); c.fillRect(x - s * .035, y - s * .3, s * .07, s * .32);
  c.fillStyle = color;
  if (pine) for (let i = 0; i < 3; i++) { c.beginPath(); c.moveTo(x - s * (.27 - i * .06), y - s * (.16 + i * .24)); c.lineTo(x, y - s * (.58 + i * .21)); c.lineTo(x + s * (.27 - i * .06), y - s * (.16 + i * .24)); c.fill(); }
  else {
    for (const [dx, dy, r] of [[-.15, .45, .19], [.15, .46, .18], [0, .64, .23]]) { c.beginPath(); c.arc(x + s * dx, y - s * dy, s * r, 0, TAU); c.fill(); }
    c.fillStyle = fade('#ffffff', .13); c.beginPath(); c.arc(x - s * .07, y - s * .71, s * .11, 0, TAU); c.fill();
  }
}

function trees(c, P, line, size, seed, color, count, pine) {
  const r = random(seed);
  for (let i = 0; i < count; i++) {
    const s = size * (.7 + r() * .6), x = (i + .2 + r() * .6) * P / count, shade = mix(color, '#ffffff', r() * .1);
    around(c, P, x, s * .4, at => tree(c, at, line + size * .05 * r(), s, shade, pine));
  }
}

function home(c, x, y, s, wall, roof, lit) {
  c.fillStyle = wall; c.fillRect(x - s * .4, y - s * .5, s * .8, s * .52);
  c.fillStyle = roof; c.beginPath(); c.moveTo(x - s * .52, y - s * .48); c.lineTo(x, y - s * .9); c.lineTo(x + s * .52, y - s * .48); c.fill();
  c.fillStyle = mix(roof, '#000000', .25); c.fillRect(x - s * .1, y - s * .3, s * .2, s * .32);
  c.fillStyle = lit; c.fillRect(x - s * .31, y - s * .36, s * .14, s * .15); c.fillRect(x + s * .17, y - s * .36, s * .14, s * .15);
}

function cloud(c, x, y, s, color) {
  c.fillStyle = color; c.beginPath();
  for (const [dx, dy, r] of [[-.42, 0, .2], [-.15, -.13, .27], [.17, -.08, .24], [.43, .02, .18]]) { c.moveTo(x + s * dx + s * r, y + s * dy); c.arc(x + s * dx, y + s * dy, s * r, 0, TAU); }
  c.roundRect(x - s * .6, y - s * .03, s * 1.2, s * .23, s * .11); c.fill();
}

function stars(c, W, H, seed, count, color = '#ffffff') {
  const r = random(seed);
  for (let i = 0; i < count; i++) { c.fillStyle = fade(color, .25 + r() * .7); c.beginPath(); c.arc(r() * W, r() * H, (.0008 + r() * r() * .0022) * Math.max(W, H), 0, TAU); c.fill(); }
}

/**
 * Prepares a place: a still sky and strips of scenery that repeat sideways. The strips are painted once and only
 * moved afterwards, which keeps the preview smooth on a phone.
 */
export function place(name, time, look, W, H, seed, turned = false) {
  const colors = LOOKS[look] || LOOKS.sunny, [top, low] = colors[time] || colors.day, night = time === 'night';
  const P = Math.ceil(Math.max(W * 1.5, H * 1.5)), ground = H * .84, big = Math.min(W, H), unit = big / 100;
  const land = depth => mix(low, night ? mix(colors.deep, '#050414', .45) : colors.deep, depth);
  const sky = canvas(W, H), s = sky.getContext('2d');
  const strips = [], strip = (speed, paint) => { const el = canvas(P, H); paint(el.getContext('2d')); strips.push({el, speed}); };
  const floor = (color, line = ground) => strip(1, c => {
    c.fillStyle = color; c.fillRect(0, line, P, H - line);
    c.fillStyle = fade('#ffffff', .16); c.fillRect(0, line, P, unit * .5);
  });
  const paintSky = (a = top, b = low) => {
    const g = s.createLinearGradient(0, 0, 0, ground); g.addColorStop(0, a); g.addColorStop(1, b);
    s.fillStyle = g; s.fillRect(0, 0, W, H);
  };
  // Sun, moon and window keep to the side of the figures, away from the lettering.
  const upright = H > W * .9, heaven = () => {
    const x = upright ? .8 : turned ? .2 : .84, y = upright ? .42 : .2;
    if (night) { stars(s, W, H * .7, seed + 5, 130); glow(s, W * x, H * y, unit * 34, '#fff6d8', .3); s.fillStyle = '#fff3cf'; s.beginPath(); s.arc(W * x, H * y, unit * 7.5, 0, TAU); s.fill(); s.fillStyle = fade('#d9c793', .5); s.beginPath(); s.arc(W * x + unit * 2, H * y - unit * 1.5, unit * 1.5, 0, TAU); s.arc(W * x - unit * 2.6, H * y + unit * 2, unit * 1.1, 0, TAU); s.fill(); }
    else { const high = time === 'sunset' ? .52 : y; glow(s, W * x, H * high, unit * 60, '#fff2c4', .75); s.fillStyle = time === 'sunset' ? '#fff0c2' : '#fffbe6'; s.beginPath(); s.arc(W * x, H * high, unit * (time === 'sunset' ? 13 : 9), 0, TAU); s.fill(); }
  };
  const clouds = (count = 4, alpha = .55) => strip(.12, c => {
    const r = random(seed + 9);
    for (let i = 0; i < count; i++) { const size = unit * (14 + r() * 18), x = (i + r() * .7) * P / count, y = H * (upright ? .3 + r() * .24 : .06 + r() * .36); around(c, P, x, size, at => cloud(c, at, y, size, fade(night ? mix(low, '#ffffff', .15) : '#ffffff', alpha * (night ? .3 : 1)))); }
  });
  const lit = night || time === 'sunset' ? '#ffd86b' : mix(low, '#ffffff', .6);
  const lawn = land(NEAR);
  let water = null, wall = false;

  if (name === 'city') {
    paintSky(); heaven(); clouds(3);
    strip(.25, c => towers(c, P, H, ground, H * .4, seed + 1, land(FAR * .8), null, unit * 13));
    strip(.5, c => towers(c, P, H, ground, H * .27, seed + 2, land(MID), lit, unit * 16));
    strip(.8, c => trees(c, P, ground + unit, unit * 14, seed + 3, land(.72), 7));
    floor(lawn);
    strip(1, c => { c.fillStyle = fade('#ffffff', .5); for (let i = 0; i < 12; i++) c.fillRect(i * P / 12, lerp(ground, H, .55), P / 24, unit * .9); });
  } else if (name === 'village') {
    paintSky(); heaven(); clouds();
    strip(.25, c => ridge(c, P, H, ground - unit * 12, unit * 24, seed, land(FAR)));
    strip(.5, c => {
      ridge(c, P, H, ground, unit * 14, seed + 1, land(MID));
      const r = random(seed + 4);
      for (let i = 0; i < 5; i++) { const x = (i + .3 + r() * .4) * P / 5, size = unit * (15 + r() * 6); around(c, P, x, size, at => home(c, at, ground, size, mix(low, '#ffffff', .55), [colors.accent, colors.extra, colors.second][i % 3], night ? '#ffd86b' : land(MID))); }
      trees(c, P, ground + unit, unit * 17, seed + 6, land(.7), 6);
    });
    floor(lawn);
  } else if (name === 'nature') {
    paintSky(); heaven(); clouds();
    strip(.2, c => ridge(c, P, H, ground - unit * 14, unit * 26, seed, land(.2)));
    strip(.4, c => ridge(c, P, H, ground - unit * 5, unit * 20, seed + 1, land(.42)));
    strip(.7, c => { ridge(c, P, H, ground + unit, unit * 10, seed + 2, land(.62)); trees(c, P, ground + unit, unit * 21, seed + 3, land(.7), 6); });
    floor(lawn);
  } else if (name === 'forest') {
    paintSky(); heaven();
    strip(.2, c => { ridge(c, P, H, ground - unit * 6, unit * 12, seed, land(.25)); trees(c, P, ground - unit * 8, unit * 34, seed + 1, land(.28), 16, true); c.fillStyle = land(.28); c.fillRect(0, ground - unit * 9, P, H); });
    strip(.5, c => { trees(c, P, ground - unit * 2, unit * 38, seed + 2, land(.5), 11, true); c.fillStyle = land(.5); c.fillRect(0, ground - unit * 3, P, H); });
    strip(.8, c => trees(c, P, ground + unit, unit * 26, seed + 3, land(.72), 5));
    floor(lawn);
  } else if (name === 'mountains') {
    paintSky(); heaven(); clouds();
    strip(.18, c => peaks(c, P, H, ground, unit * 48, seed, land(.32), mix(low, '#ffffff', .75)));
    strip(.4, c => peaks(c, P, H, ground, unit * 28, seed + 1, land(.52), null));
    strip(.7, c => trees(c, P, ground + unit, unit * 17, seed + 2, land(.7), 10, true));
    floor(lawn);
  } else if (name === 'sea') {
    paintSky(); heaven(); clouds();
    const line = H * .6;
    strip(.1, c => ridge(c, P, H * .605, line, unit * 9, seed, land(.25), [1, 3, 4]));
    water = {line, tones: [mix(low, colors.extra, .45), mix(low, colors.extra, .68), mix(colors.extra, colors.deep, .25), mix(colors.extra, colors.deep, .55)]};
  } else if (name === 'underwater') {
    paintSky(mix(colors.extra, '#ffffff', .45), mix(colors.extra, '#04102e', .55));
    for (let i = 0; i < 5; i++) { s.fillStyle = 'rgba(255,255,255,.07)'; s.beginPath(); s.moveTo(W * (.1 + i * .2), 0); s.lineTo(W * (.19 + i * .2), 0); s.lineTo(W * (.12 + i * .22), H); s.lineTo(W * (-.08 + i * .22), H); s.fill(); }
    const bed = d => mix(mix(colors.extra, '#04102e', .55), mix(colors.deep, '#04102e', .5), d);
    strip(.3, c => ridge(c, P, H, ground, unit * 18, seed, bed(.4)));
    strip(.8, c => { const r = random(seed + 2); c.lineCap = 'round'; for (let i = 0; i < 16; i++) { const x = r() * P, h = unit * (10 + r() * 18); c.strokeStyle = mix(colors.second, bed(.6), .35 + r() * .4); c.lineWidth = unit * 1.6; around(c, P, x, unit * 6, at => { c.beginPath(); c.moveTo(at, ground + unit * 2); c.bezierCurveTo(at - unit * 4, ground - h * .4, at + unit * 4, ground - h * .7, at, ground - h); c.stroke(); }); } });
    floor(mix(colors.second, bed(.8), .55));
  } else if (name === 'desert') {
    const sand = night ? mix(colors.second, colors.night[0], .62) : colors.second;
    paintSky(); heaven();
    strip(.2, c => ridge(c, P, H, ground - unit * 6, unit * 20, seed, mix(low, sand, .55), [1, 2]));
    strip(.5, c => ridge(c, P, H, ground, unit * 14, seed + 1, mix(low, mix(sand, colors.accent, .15), .85), [1, 2, 3]));
    floor(mix(sand, colors.accent, .3));
  } else if (name === 'space') {
    const dark = mix(colors.night[0], '#04030f', .5);
    paintSky(dark, colors.night[1]); stars(s, W, H, seed, 260);
    glow(s, W * .2, H * .3, big * .7, colors.extra, .35); glow(s, W * .85, H * .6, big * .6, colors.second, .22);
    strip(.15, c => { const r = unit * 15, x = P * .66, y = H * .27; c.fillStyle = mix(colors.accent, dark, .25); c.beginPath(); c.arc(x, y, r, 0, TAU); c.fill(); c.save(); c.clip(); c.fillStyle = fade('#ffffff', .16); c.fillRect(x - r, y - r * .55, r * 2, r * .25); c.fillRect(x - r, y + r * .1, r * 2, r * .16); c.fillStyle = fade('#000000', .28); c.beginPath(); c.arc(x + r * .5, y + r * .4, r * 1.25, 0, TAU); c.fill(); c.restore(); c.strokeStyle = fade(colors.second, .85); c.lineWidth = unit * 1.1; c.beginPath(); c.ellipse(x, y, r * 1.7, r * .42, -.3, -.35, Math.PI + .35); c.stroke(); });
    strip(1, c => { const moon = mix(colors.night[1], '#ffffff', .5); ridge(c, P, H, ground + unit * 2, unit * 5, seed + 2, moon, [1, 2, 3]); const r = random(seed + 3); for (let i = 0; i < 9; i++) { const x = r() * P, y = lerp(ground + unit * 5, H, r()), w = unit * (3 + r() * 6); c.fillStyle = mix(moon, '#1c1440', .18); around(c, P, x, w, at => { c.beginPath(); c.ellipse(at, y, w, w * .3, 0, 0, TAU); c.fill(); }); } });
  } else if (name === 'sky') {
    paintSky(); heaven(); clouds(5);
    strip(.5, c => { const r = random(seed + 2); for (let i = 0; i < 4; i++) { const size = unit * (30 + r() * 18), x = (i + r() * .6) * P / 4; around(c, P, x, size, at => cloud(c, at, H * (.62 + r() * .1), size, fade('#ffffff', night ? .18 : .7))); } });
    strip(1, c => { const r = random(seed + 3); for (let i = 0; i < 7; i++) { const size = unit * (48 + r() * 14), x = i * P / 7; around(c, P, x, size, at => cloud(c, at, ground + unit * 14, size, night ? mix(low, '#ffffff', .2) : '#ffffff')); } c.fillStyle = night ? mix(low, '#ffffff', .2) : '#ffffff'; c.fillRect(0, ground + unit * 14, P, H); });
  } else if (name === 'room' || name === 'office' || name === 'shop') {
    wall = true;
    const paper = night ? mix(colors.night[1], '#120c26', .35) : mix(low, colors[time][0], .22), wood = mix(colors.deep, paper, .35);
    paintSky(paper, mix(paper, '#ffffff', night ? .08 : .3));
    for (let x = 0; x < W; x += unit * 9) { s.fillStyle = fade('#ffffff', .1); s.fillRect(x, 0, unit * 4.5, ground); }
    strip(.45, c => {
      const pane = (x, y, w, h) => { c.fillStyle = '#ffffff'; rounded(c, x - unit * 1.4, y - unit * 1.4, w + unit * 2.8, h + unit * 2.8, unit * 1.6); c.fill(); const g = c.createLinearGradient(0, y, 0, y + h); g.addColorStop(0, top); g.addColorStop(1, mix(low, '#ffffff', night ? 0 : .3)); c.fillStyle = g; c.fillRect(x, y, w, h); c.save(); c.beginPath(); c.rect(x, y, w, h); c.clip(); c.translate(x, 0); if (name === 'office') towers(c, w, y + h, y + h, h * .7, seed + 1, land(.45), lit, unit * 9); else ridge(c, w, y + h, y + h, h * .5, seed + 1, land(.5), [1, 2]); c.restore(); c.fillStyle = '#ffffff'; c.fillRect(x + w / 2 - unit * .5, y, unit, h); };
      const shelf = (x, y, w) => { const r = random(seed + 7); c.fillStyle = mix(paper, wood, .35); c.fillRect(x, y, w, unit * 1.6); for (let at = x + unit * 2; at < x + w - unit * 6;) { const bw = unit * (2.4 + r() * 3), bh = unit * (7 + r() * 5); c.fillStyle = mix(paper, [colors.accent, colors.second, colors.extra, '#ffffff'][Math.floor(r() * 4)], .3); rounded(c, at, y - bh, bw, bh, unit * .6); c.fill(); at += bw + unit * (.5 + r() * 2); } };
      if (name === 'shop') { shelf(P * .04, H * .44, P * .36); shelf(P * .04, H * .6, P * .36); shelf(P * .52, H * .44, P * .4); shelf(P * .52, H * .6, P * .4); }
      else { pane(P * (turned ? .03 : .5), H * (upright ? .38 : .2), P * (name === 'office' ? .27 : .2), H * (upright ? .2 : .36)); shelf(P * (turned ? .38 : .06), H * .64, P * .22); if (name === 'room') { c.fillStyle = '#ffffff'; c.fillRect(P * .86, H * .36, unit * 17, unit * 21); c.fillStyle = colors.second; c.fillRect(P * .86 + unit * 1.5, H * .36 + unit * 1.5, unit * 14, unit * 18); c.fillStyle = colors.accent; c.beginPath(); c.arc(P * .86 + unit * 8.5, H * .36 + unit * 10, unit * 4, 0, TAU); c.fill(); } }
      c.fillStyle = mix(paper, '#ffffff', .55); c.fillRect(0, ground - unit * 2.6, P, unit * 2.6);
    });
    floor(wood);
    if (name === 'shop') strip(.45, c => { const w = P / 24, h = H * .075; for (let i = 0; i < 24; i++) { c.fillStyle = i % 2 ? '#ffffff' : colors.accent; c.fillRect(i * w, 0, w + 1, h); c.beginPath(); c.arc((i + .5) * w, h, w / 2, 0, Math.PI); c.fill(); } });
  } else if (name === 'stage') {
    wall = true;
    const dark = mix(colors.night[0], '#0a0618', .35);
    paintSky(dark, colors.night[1]);
    for (const [x, lean, tone] of [[.2, .2, colors.second], [.5, 0, '#ffffff'], [.8, -.2, colors.accent]]) { const g = s.createLinearGradient(0, 0, 0, ground); g.addColorStop(0, fade(tone, .5)); g.addColorStop(1, fade(tone, .04)); s.fillStyle = g; s.beginPath(); s.moveTo(W * x - unit * 2, 0); s.lineTo(W * x + unit * 2, 0); s.lineTo(W * (x + lean) + unit * 26, ground); s.lineTo(W * (x + lean) - unit * 26, ground); s.fill(); }
    s.fillStyle = mix(colors.deep, dark, .45); s.fillRect(0, ground, W, H - ground); s.fillStyle = fade(colors.second, .7); s.fillRect(0, ground, W, unit * .6);
    const cloth = mix(colors.accent, dark, .35), w = W * .1;
    for (const side of [0, 1]) for (let i = 0; i < 4; i++) { s.fillStyle = mix(cloth, '#000000', i % 2 * .22); s.beginPath(); const x = side ? W - (i + 1) * w / 3.2 : i * w / 3.2; s.roundRect(x, -unit * 4, w / 3 + 1, ground + unit * 7 - i * unit * 3, unit * 2); s.fill(); }
  } else { // shapes
    wall = true;
    paintSky(top, low);
    const g = s.createLinearGradient(0, 0, W, H); g.addColorStop(0, top); g.addColorStop(1, low); s.fillStyle = g; s.fillRect(0, 0, W, H);
    const r = random(seed);
    strip(.15, c => { for (let i = 0; i < 7; i++) { const x = r() * P, y = r() * H, size = unit * (14 + r() * 26); c.fillStyle = fade([colors.accent, colors.second, colors.extra, '#ffffff'][i % 4], .16); around(c, P, x, size, at => { c.beginPath(); c.arc(at, y, size, 0, TAU); c.fill(); }); } });
    strip(.4, c => { c.lineCap = 'round'; for (let i = 0; i < 16; i++) { const x = r() * P, y = r() * H, size = unit * (1.4 + r() * 2.4), kind = i % 4, turn = r() * TAU; c.fillStyle = c.strokeStyle = fade([colors.accent, colors.second, '#ffffff', colors.extra][i % 4], .6); c.lineWidth = unit * .8; around(c, P, x, size * 2, at => { c.save(); c.translate(at, y); c.rotate(turn); c.beginPath(); if (kind === 0) { c.arc(0, 0, size, 0, TAU); c.fill(); } else if (kind === 1) { c.moveTo(-size, size); c.lineTo(0, -size); c.lineTo(size, size); c.closePath(); c.stroke(); } else if (kind === 2) { c.moveTo(-size, 0); c.lineTo(size, 0); c.moveTo(0, -size); c.lineTo(0, size); c.stroke(); } else { c.rect(-size * .8, -size * .8, size * 1.6, size * 1.6); c.stroke(); } c.restore(); }); } });
  }

  // Lettering sits on the upper part of the picture, so its colour follows what is really painted there.
  const tone = s.getImageData(Math.floor(W * (upright ? .3 : turned ? .72 : .28)), Math.floor(H * .22), 1, 1).data;
  const behind = '#' + [...tone].slice(0, 3).map(v => v.toString(16).padStart(2, '0')).join('');
  const dark = light(behind) < .62;
  return {
    name, ground: name === 'sea' ? H * .72 : ground, colors, unit, wall, floats: name === 'space' || name === 'underwater' || name === 'sky',
    ink: dark ? '#ffffff' : mix(colors.deep, '#120a26', .62), halo: dark ? 'rgba(10,5,35,.45)' : 'rgba(255,255,255,.65)',
    /** `scroll` is how far the ground has moved, in pixels. */
    draw(c, t, scroll) {
      c.drawImage(sky, 0, 0);
      for (const {el, speed} of strips) {
        const x = -((((scroll * speed) % P) + P) % P);
        c.drawImage(el, x, 0); if (x + P < W) c.drawImage(el, x + P, 0);
      }
      if (water) waves(c, t, scroll, water, W, H, unit, 0, 2);
      if (name === 'underwater') bubbles(c, t, W, H, unit, seed);
      if (name === 'space') { const p = (t * .35 + (seed % 7) / 7) % 1; if (p < .25) { c.strokeStyle = fade('#ffffff', 1 - p * 4); c.lineWidth = unit * .4; const x = W * (.2 + p * 1.6), y = H * (.08 + p * .5); c.beginPath(); c.moveTo(x, y); c.lineTo(x - unit * 11, y - unit * 4); c.stroke(); } }
    },
    /** What passes in front of the figures. */
    front(c, t, scroll) { if (water) waves(c, t, scroll, water, W, H, unit, 2, 4); },
  };
}

function waves(c, t, scroll, water, W, H, unit, from, to) {
  for (let i = from; i < to; i++) {
    const base = lerp(water.line, H, i * .24), speed = .3 + i * .25;
    c.fillStyle = water.tones[i]; c.beginPath(); c.moveTo(0, H);
    for (let x = 0; x <= W + 12; x += 12) c.lineTo(x, base + Math.sin((x + scroll * speed) / (unit * (7 + i * 2)) + t * (1.1 + i * .3)) * unit * (.5 + i * .35));
    c.lineTo(W, H); c.fill();
  }
}

function bubbles(c, t, W, H, unit, seed) {
  const r = random(seed + 40);
  c.strokeStyle = 'rgba(255,255,255,.55)'; c.lineWidth = unit * .3;
  for (let i = 0; i < 14; i++) { const x = r() * W, speed = .05 + r() * .09, y = H * (1.05 - ((r() + t * speed) % 1.1)), size = unit * (.6 + r() * 1.8); c.beginPath(); c.arc(x + Math.sin(t * 2 + i) * unit, y, size, 0, TAU); c.stroke(); }
}
export const PLACES = ['city', 'village', 'nature', 'forest', 'mountains', 'sea', 'underwater', 'desert', 'space', 'sky', 'room', 'office', 'shop', 'stage', 'shapes'];
