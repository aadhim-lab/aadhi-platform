// The music is composed here, note by note, so it is free to use anywhere: there is no recording to license.
import {moments} from './video-scenes.jsx';

const RATE = 44100;
const hz = note => 440 * Math.pow(2, (note - 69) / 12);

// Chords as midi notes (one bar each), a melody scale, and which drums play on which sixteenth.
export const MOODS = {
  happy: {name: 'Happy', bpm: 112, chords: [[60, 64, 67], [67, 71, 74], [57, 60, 64], [65, 69, 72]], scale: [72, 74, 76, 79, 81, 84], kick: 'x...x...x...x...', snare: '....x.......x...', hat: '..x...x...x...x.', lead: 'pluck', busy: .55, bass: 'x..x..x.x..x..x.'},
  calm: {name: 'Calm', bpm: 80, chords: [[57, 60, 64, 67], [53, 57, 60, 64], [60, 64, 67, 71], [55, 59, 62, 64]], scale: [69, 72, 74, 76, 79], kick: '', snare: '', hat: '', lead: 'bell', busy: .3, bass: 'x...............', pad: .09},
  epic: {name: 'Epic', bpm: 92, chords: [[50, 57, 62, 65], [46, 53, 58, 62], [53, 57, 60, 65], [48, 55, 60, 64]], scale: [74, 77, 79, 81, 84], kick: 'x.....x.x.......', snare: '....x.......x..x', hat: 'x.x.x.x.x.x.x.x.', lead: 'brass', busy: .3, bass: 'x.x.x.x.x.x.x.x.', pad: .08},
  playful: {name: 'Playful', bpm: 126, chords: [[60, 64, 67], [57, 60, 64], [62, 65, 69], [67, 71, 74]], scale: [72, 76, 79, 81, 84, 88], kick: 'x.......x.......', snare: '....x.......x...', hat: '', lead: 'wood', busy: .7, bass: 'x...x...x...x...'},
  tech: {name: 'Modern', bpm: 118, chords: [[57, 64, 69, 72], [53, 60, 65, 69], [60, 64, 67, 72], [55, 62, 67, 71]], scale: [69, 72, 76, 79, 81], kick: 'x...x...x...x...', snare: '....x.......x...', hat: '..x...x...x...xx', lead: 'synth', busy: .8, bass: '..x...x...x...x.', pad: .05},
  festive: {name: 'Festive', bpm: 108, chords: [[62, 66, 69], [62, 67, 71], [57, 64, 69], [62, 66, 69]], scale: [74, 76, 78, 81, 83, 86], kick: 'x..x..x.x..x..x.', snare: '..x..x....x..x.x', hat: 'x.x.x.x.x.x.x.x.', lead: 'sitar', busy: .75, bass: 'x.......x.......', drone: 50},
};
export const beatOf = mood => 60 / (MOODS[mood] || MOODS.happy).bpm;

/** Plays the whole score into a buffer: music for the mood, plus a soft sound for every cut and every arrival. */
export async function compose(board, scenes, total) {
  const mood = MOODS[board.music] || MOODS.happy, off = new OfflineAudioContext(2, Math.ceil(total * RATE), RATE);
  const out = off.createDynamicsCompressor(); out.threshold.value = -16; out.ratio.value = 3.5; out.connect(off.destination);
  const music = off.createGain(); music.gain.setValueAtTime(0, 0); music.gain.linearRampToValueAtTime(.85, .15);
  music.gain.setValueAtTime(.85, Math.max(.2, total - 1.6)); music.gain.linearRampToValueAtTime(0, total - .05); music.connect(out);
  const effects = off.createGain(); effects.gain.value = .8; effects.connect(out);
  const echo = off.createDelay(1), back = off.createGain(), wet = off.createGain();
  echo.delayTime.value = beatOf(board.music) * .75; back.gain.value = .32; wet.gain.value = .28; echo.connect(back); back.connect(echo); echo.connect(wet); wet.connect(music);

  let r = 7; for (const ch of String(board.title || '')) r = (r * 31 + ch.codePointAt(0)) >>> 0;
  const rnd = () => { r = (r * 1664525 + 1013904223) >>> 0; return r / 4294967296; };
  const noise = off.createBuffer(1, RATE, RATE), data = noise.getChannelData(0); for (let i = 0; i < RATE; i++) data[i] = rnd() * 2 - 1;

  const tone = (type, freq, at, length, volume, to = music, {attack = .005, cut = 0, bend = 0, detune = 0} = {}) => {
    if (at >= total || at < 0) return;
    const osc = off.createOscillator(), amp = off.createGain(); osc.type = type; osc.detune.value = detune; osc.frequency.setValueAtTime(freq, at); if (bend) osc.frequency.exponentialRampToValueAtTime(bend, at + length);
    amp.gain.setValueAtTime(0, at); amp.gain.linearRampToValueAtTime(volume, at + attack); amp.gain.exponentialRampToValueAtTime(.0001, at + length);
    if (cut) { const f = off.createBiquadFilter(); f.type = 'lowpass'; f.frequency.setValueAtTime(cut, at); f.frequency.exponentialRampToValueAtTime(Math.max(200, cut * .25), at + length); osc.connect(f); f.connect(amp); } else osc.connect(amp);
    amp.connect(to); osc.start(at); osc.stop(at + length + .02);
  };
  const hiss = (at, length, volume, type, freq, to = music, slide = 0) => {
    if (at >= total || at < 0) return;
    const src = off.createBufferSource(), f = off.createBiquadFilter(), amp = off.createGain(); src.buffer = noise; src.loop = true; f.type = type; f.frequency.setValueAtTime(freq, at); f.Q.value = type === 'bandpass' ? 1.2 : .7;
    if (slide) { f.frequency.exponentialRampToValueAtTime(slide, at + length * .6); amp.gain.setValueAtTime(.0001, at); amp.gain.exponentialRampToValueAtTime(volume, at + length * .55); }
    else amp.gain.setValueAtTime(volume, at);
    amp.gain.exponentialRampToValueAtTime(.0001, at + length); src.connect(f); f.connect(amp); amp.connect(to); src.start(at, rnd() * .5); src.stop(at + length + .02);
  };
  const lead = {
    pluck: (n, at) => { tone('triangle', hz(n), at, .45, .17); tone('sine', hz(n + 12), at, .2, .05); tone('triangle', hz(n), at, .4, .06, echo); },
    bell: (n, at) => { tone('sine', hz(n), at, 1.8, .15); tone('sine', hz(n) * 2.76, at, .7, .03); tone('sine', hz(n), at, 1.4, .08, echo); },
    brass: (n, at) => { tone('sawtooth', hz(n - 12), at, .9, .08, music, {attack: .05, cut: 2200}); tone('sawtooth', hz(n - 12), at, .9, .07, music, {attack: .06, cut: 1800, detune: 9}); tone('triangle', hz(n), at, .8, .05, echo); },
    wood: (n, at) => { tone('sine', hz(n), at, .18, .22); tone('sine', hz(n) * 3.9, at, .05, .07); tone('sine', hz(n), at, .15, .06, echo); },
    synth: (n, at) => { tone('square', hz(n), at, .22, .05, music, {cut: 2600}); tone('sawtooth', hz(n), at, .2, .04, echo, {cut: 2400, detune: 7}); },
    sitar: (n, at) => { tone('sawtooth', hz(n) * 1.03, at, .7, .09, music, {cut: 4200, bend: hz(n)}); tone('triangle', hz(n), at, .8, .1); tone('sawtooth', hz(n + 12), at, .3, .02, echo, {cut: 5000}); },
  }[mood.lead];

  const beat = beatOf(board.music), step = beat / 4, bar = beat * 4, bars = Math.ceil(total / bar);
  const phrase = Array.from({length: 32}, (_, i) => rnd() < mood.busy * (i % 4 === 0 ? 1.3 : i % 2 === 0 ? .9 : .4) ? Math.floor(rnd() * mood.scale.length) : -1);
  for (let b = 0; b < bars; b++) {
    const at = b * bar, chord = mood.chords[b % 4], thin = b === 0, last = b === bars - 1;
    for (const n of chord) { tone('triangle', hz(n), at, bar * 1.02, mood.pad ? mood.pad * .7 : .035, music, {attack: .18}); if (mood.pad) tone('sawtooth', hz(n), at, bar * 1.02, mood.pad * .22, music, {attack: .4, cut: 900, detune: 6}); }
    if (mood.drone) { tone('sawtooth', hz(mood.drone), at, bar, .035, music, {attack: .1, cut: 700}); tone('sawtooth', hz(mood.drone + 7), at, bar, .02, music, {attack: .1, cut: 800}); }
    for (let i = 0; i < 16; i++) {
      const now = at + i * step;
      if (mood.kick[i] === 'x' && !(thin && i < 8)) { tone('sine', 150, now, .24, .5, music, {bend: 42}); }
      if (mood.snare[i] === 'x' && !thin && !last) { hiss(now, .14, mood.lead === 'sitar' ? .1 : .17, 'bandpass', mood.lead === 'sitar' ? 900 : 1900); tone('triangle', mood.lead === 'sitar' ? 260 : 190, now, .1, .14); }
      if (mood.hat[i] === 'x' && !thin) hiss(now, .045, .05, 'highpass', 8000);
      if (mood.bass[i] === 'x') tone('triangle', hz(chord[0] - (chord[0] > 55 ? 24 : 12)), now, mood.bass.replaceAll('.', '').length > 4 ? step * 1.9 : beat * 1.8, .26, music, {cut: 900});
      const pick = phrase[(b % 2) * 16 + i];
      if (pick >= 0 && !(thin && i < 4) && !(last && i > 8)) lead(mood.scale[(pick + (b % 4 === 3 ? 1 : 0)) % mood.scale.length], now);
    }
  }
  scenes.forEach((scene, i) => {
    if (i) hiss(scene.start - .12, .6, .16, 'bandpass', 500, effects, 4200);
    moments(scene, scene.length).forEach((m, k) => { const at = scene.start + m; tone('sine', 420 + k * 70, at, .13, .2, effects, {bend: 880 + k * 110}); });
    if (scene.kind === 'change') hiss(scene.start + scene.length * .42, .8, .2, 'bandpass', 700, effects, 6000);
    if (scene.kind === 'end') [0, 4, 7, 12].forEach((n, k) => tone('sine', hz(mood.scale[0] + n), scene.start + .35 + k * .07, 1.4, .09, effects));
  });
  return off.startRendering();
}
