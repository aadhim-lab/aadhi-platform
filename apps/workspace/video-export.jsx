import {AudioBufferSource, BufferTarget, CanvasSource, Mp4OutputFormat, Output, WebMOutputFormat, canEncodeAudio, canEncodeVideo} from 'mediabunny';
import {canvas} from './video-draw.jsx';

const stopped = () => new DOMException('Stopped', 'AbortError');

/** Saves the video as a file, faster than it plays where the browser can, else by recording it while it plays. */
export async function save(video, W, H, fps, {onProgress = () => {}, signal} = {}) {
  const el = canvas(W, H), c = el.getContext('2d', {alpha: false}), sound = await video.music();
  const plan = await choose(W, H);
  if (!plan) return record(video, el, c, sound, fps, onProgress, signal);
  const output = new Output({format: plan.mp4 ? new Mp4OutputFormat({fastStart: 'in-memory'}) : new WebMOutputFormat(), target: new BufferTarget()});
  const frames = new CanvasSource(el, {codec: plan.video, bitrate: BITRATE, keyFrameInterval: 2}), audio = new AudioBufferSource({codec: plan.audio, bitrate: 160_000});
  output.addVideoTrack(frames, {frameRate: fps}); output.addAudioTrack(audio);
  await output.start();
  try {
    await audio.add(sound); audio.close();
    const count = Math.round(video.total * fps);
    let rest = performance.now();
    for (let i = 0; i < count; i++) {
      if (signal?.aborted) throw stopped();
      video.draw(c, i / fps);
      await frames.add(i / fps, 1 / fps);
      // Let the page breathe, so that its buttons keep working while the file is made.
      if (performance.now() - rest > 60) { onProgress(i / count); await new Promise(done => setTimeout(done)); rest = performance.now(); }
    }
    frames.close();
    await output.finalize();
  } catch (error) { if (output.state !== 'finalized') await output.cancel().catch(() => {}); throw error; }
  onProgress(1);
  return new File([output.target.buffer], 'video.' + (plan.mp4 ? 'mp4' : 'webm'), {type: plan.mp4 ? 'video/mp4' : 'video/webm'});
}
const BITRATE = 6_000_000;

async function choose(width, height) {
  if (typeof VideoEncoder === 'undefined' || typeof AudioEncoder === 'undefined') return null;
  const video = codec => canEncodeVideo(codec, {width, height, bitrate: BITRATE}).catch(() => false), audio = codec => canEncodeAudio(codec, {numberOfChannels: 2, sampleRate: 44100, bitrate: 160_000}).catch(() => false);
  const aac = await audio('aac'), opus = await audio('opus');
  if (await video('avc') && (aac || opus)) return {mp4: true, video: 'avc', audio: aac ? 'aac' : 'opus'};
  for (const codec of ['vp9', 'vp8']) if (opus && await video(codec)) return {mp4: false, video: codec, audio: 'opus'};
  return null;
}

async function record(video, el, c, sound, fps, onProgress, signal) {
  const type = ['video/mp4', 'video/webm;codecs=vp9,opus', 'video/webm'].find(t => globalThis.MediaRecorder?.isTypeSupported(t));
  if (!type || !el.captureStream) throw new Error('This browser cannot save videos. Open this page in the latest Chrome, Edge or Safari and try again.');
  const player = new AudioContext(), to = player.createMediaStreamDestination(), source = player.createBufferSource();
  source.buffer = sound; source.connect(to);
  await player.resume();
  video.draw(c, 0);
  const recorder = new MediaRecorder(new MediaStream([...el.captureStream(fps).getVideoTracks(), ...to.stream.getAudioTracks()]), {mimeType: type, videoBitsPerSecond: BITRATE}), parts = [];
  recorder.ondataavailable = e => { if (e.data.size) parts.push(e.data); };
  const finished = new Promise((done, fail) => { recorder.onstop = done; recorder.onerror = () => fail(new Error('The video could not be saved. Try again.')); });
  recorder.start(1000); source.start();
  const from = player.currentTime;
  try {
    await new Promise((done, fail) => {
      const next = () => {
        if (signal?.aborted) return fail(stopped());
        const t = player.currentTime - from; if (t >= video.total) return done();
        video.draw(c, t); onProgress(t / video.total); requestAnimationFrame(next);
      };
      next();
    });
    recorder.stop(); await finished;
  } finally { if (recorder.state !== 'inactive') recorder.stop(); player.close(); }
  onProgress(1);
  const mp4 = type.startsWith('video/mp4');
  return new File(parts, 'video.' + (mp4 ? 'mp4' : 'webm'), {type: mp4 ? 'video/mp4' : 'video/webm'});
}
