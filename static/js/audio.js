/* MEI audio engine: a small Web Audio synth + sequencer.
   No samples or external libraries: every sound is synthesised, so it works offline.
   Graph: voice -> track gain -> EQ (low shelf, peak, high shelf) -> [dry + reverb] -> compressor -> master */
const Engine = (() => {
  let ctx = null, nodes = null, noiseBuf = null;
  const trackGains = new Map();
  let playing = false, startTime = 0, lengthBeats = 16, bpm = 100, timer = null, events = [], nextIdx = 0, loopN = 0, loop = true;
  let onStop = null;

  function makeNoise(c) {
    const b = c.createBuffer(1, c.sampleRate * 2, c.sampleRate);
    const d = b.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    return b;
  }
  function makeIR(c, seconds = 2.4) {
    const len = c.sampleRate * seconds, b = c.createBuffer(2, len, c.sampleRate);
    for (let ch = 0; ch < 2; ch++) {
      const d = b.getChannelData(ch);
      for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3);
    }
    return b;
  }
  function buildGraph(c, fx) {
    const low = c.createBiquadFilter(); low.type = 'lowshelf'; low.frequency.value = 200; low.gain.value = fx.low;
    const mid = c.createBiquadFilter(); mid.type = 'peaking'; mid.frequency.value = 1000; mid.Q.value = 0.8; mid.gain.value = fx.mid;
    const high = c.createBiquadFilter(); high.type = 'highshelf'; high.frequency.value = 4500; high.gain.value = fx.high;
    const dry = c.createGain(), wet = c.createGain(), conv = c.createConvolver();
    conv.buffer = makeIR(c);
    dry.gain.value = 1; wet.gain.value = fx.reverb * 0.9;
    const comp = c.createDynamicsCompressor(); comp.threshold.value = -14; comp.ratio.value = 3;
    const master = c.createGain(); master.gain.value = fx.master;
    low.connect(mid); mid.connect(high); high.connect(dry); high.connect(conv); conv.connect(wet);
    dry.connect(comp); wet.connect(comp); comp.connect(master); master.connect(c.destination);
    return { input: low, low, mid, high, wet, master };
  }
  const fx = { low: 0, mid: 0, high: 0, reverb: 0.2, master: 0.8 };

  function ensure() {
    if (!ctx) {
      ctx = new (window.AudioContext || window.webkitAudioContext)();
      noiseBuf = makeNoise(ctx);
      nodes = buildGraph(ctx, fx);
    }
    if (ctx.state === 'suspended') ctx.resume();
    return ctx;
  }
  function setFx(k, v) {
    fx[k] = v;
    if (!nodes) return;
    if (k === 'reverb') nodes.wet.gain.value = v * 0.9;
    else if (k === 'master') nodes.master.gain.value = v;
    else nodes[k].gain.value = v;
  }

  const mtof = p => 440 * Math.pow(2, (p - 69) / 12);

  function voiceType(track) {
    if (track.is_drum) return 'drum';
    const p = track.program | 0, role = track.role;
    if (role === 'pad') return 'pad';
    if (role === 'bass' || (p >= 32 && p <= 39)) return 'bass';
    if (p <= 7) return 'keys';
    if (p <= 15) return 'bell';
    if (p <= 23) return 'organ';
    if (p <= 31) return 'pluck';
    if (p <= 55) return 'pad';
    if (p <= 87) return 'lead';
    return 'pad';
  }

  // ---------- pitched voices ----------
  function playNote(c, out, type, pitch, t, dur, vel) {
    const f = mtof(pitch), v = Math.pow(vel / 127, 1.4) * 0.28;
    const g = c.createGain(); g.connect(out);
    const end = t + dur;
    const osc = (wave, freq, detune = 0) => { const o = c.createOscillator(); o.type = wave; o.frequency.value = freq; o.detune.value = detune; return o; };
    let srcs = [], filt = null;
    if (type === 'keys') {
      const a = osc('triangle', f), b = osc('sine', f * 2), bg = c.createGain(); bg.gain.value = 0.3;
      filt = c.createBiquadFilter(); filt.type = 'lowpass'; filt.frequency.setValueAtTime(Math.min(8000, f * 8), t); filt.frequency.exponentialRampToValueAtTime(Math.max(300, f * 2), t + 1.2);
      a.connect(filt); b.connect(bg); bg.connect(filt); filt.connect(g); srcs = [a, b];
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(v * 1.2, t + 0.005); g.gain.exponentialRampToValueAtTime(v * 0.35, t + 0.6);
      g.gain.setValueAtTime(v * 0.35, Math.max(t + 0.6, end)); g.gain.exponentialRampToValueAtTime(0.0001, Math.max(t + 0.6, end) + 0.25);
    } else if (type === 'pad') {
      const a = osc('sawtooth', f, -9), b = osc('sawtooth', f, 9);
      filt = c.createBiquadFilter(); filt.type = 'lowpass'; filt.frequency.value = 1400; filt.Q.value = 0.5;
      a.connect(filt); b.connect(filt); filt.connect(g); srcs = [a, b];
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(v * 0.45, t + 0.35); g.gain.setValueAtTime(v * 0.45, end); g.gain.linearRampToValueAtTime(0.0001, end + 0.6);
    } else if (type === 'bass') {
      const a = osc('sawtooth', f), b = osc('sine', f / 2), bg = c.createGain(); bg.gain.value = 0.8;
      filt = c.createBiquadFilter(); filt.type = 'lowpass'; filt.frequency.setValueAtTime(900, t); filt.frequency.exponentialRampToValueAtTime(260, t + 0.25); filt.Q.value = 4;
      a.connect(filt); b.connect(bg); bg.connect(filt); filt.connect(g); srcs = [a, b];
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(v * 1.5, t + 0.008); g.gain.setValueAtTime(v * 1.2, end - 0.02 > t ? end - 0.02 : t + 0.01); g.gain.linearRampToValueAtTime(0.0001, end + 0.06);
    } else if (type === 'bell') {
      const a = osc('sine', f), b = osc('sine', f * 3.01), bg = c.createGain(); bg.gain.value = 0.25;
      a.connect(g); b.connect(bg); bg.connect(g); srcs = [a, b];
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(v, t + 0.003); g.gain.exponentialRampToValueAtTime(0.0001, t + Math.max(0.8, dur + 0.5));
    } else if (type === 'organ') {
      [1, 2, 3, 4].forEach((h, i) => { const o = osc('sine', f * h), og = c.createGain(); og.gain.value = [0.6, 0.35, 0.2, 0.12][i]; o.connect(og); og.connect(g); srcs.push(o); });
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(v * 0.6, t + 0.01); g.gain.setValueAtTime(v * 0.6, end); g.gain.linearRampToValueAtTime(0.0001, end + 0.05);
    } else if (type === 'pluck') {
      const a = osc('triangle', f), b = osc('square', f, 4), bg = c.createGain(); bg.gain.value = 0.12;
      filt = c.createBiquadFilter(); filt.type = 'lowpass'; filt.frequency.setValueAtTime(5000, t); filt.frequency.exponentialRampToValueAtTime(500, t + 0.3);
      a.connect(filt); b.connect(bg); bg.connect(filt); filt.connect(g); srcs = [a, b];
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(v * 1.1, t + 0.003); g.gain.exponentialRampToValueAtTime(0.0001, t + Math.min(1.4, dur + 0.5));
    } else { // lead
      const a = osc('sawtooth', f), b = osc('square', f, 7), bg = c.createGain(); bg.gain.value = 0.4;
      const lfo = osc('sine', 5.5), lg = c.createGain(); lg.gain.value = 6; lfo.connect(lg); lg.connect(a.detune); lg.connect(b.detune);
      filt = c.createBiquadFilter(); filt.type = 'lowpass'; filt.frequency.value = 2600; filt.Q.value = 2;
      a.connect(filt); b.connect(bg); bg.connect(filt); filt.connect(g); srcs = [a, b, lfo];
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(v * 0.55, t + 0.02); g.gain.setValueAtTime(v * 0.5, end); g.gain.linearRampToValueAtTime(0.0001, end + 0.12);
    }
    const stopAt = end + 1.6;
    srcs.forEach(s => { s.start(t); s.stop(stopAt); });
  }

  // ---------- drums (GM note numbers) ----------
  function noise(c, t, dur, filterType, freq, q = 1) {
    const s = c.createBufferSource(); s.buffer = noiseBuf || (noiseBuf = makeNoise(c));
    const f = c.createBiquadFilter(); f.type = filterType; f.frequency.value = freq; f.Q.value = q;
    s.connect(f); s.start(t); s.stop(t + dur + 0.05);
    return f;
  }
  function env(c, out, t, peak, decay) {
    const g = c.createGain(); g.gain.setValueAtTime(peak, t); g.gain.exponentialRampToValueAtTime(0.0001, t + decay); g.connect(out); return g;
  }
  function playDrum(c, out, pitch, t, vel, kit) {
    const v = Math.pow(vel / 127, 1.2) * 0.9;
    const is808 = kit === 25, isElec = kit === 24 || kit === 25, brush = kit === 40 || kit === 32;
    if (pitch === 35 || pitch === 36) {
      const o = c.createOscillator(); o.type = 'sine';
      const decay = is808 ? 0.9 : (isElec ? 0.35 : 0.28);
      o.frequency.setValueAtTime(is808 ? 120 : 150, t); o.frequency.exponentialRampToValueAtTime(is808 ? 42 : 48, t + (is808 ? 0.25 : 0.12));
      o.connect(env(c, out, t, v * 1.3, decay)); o.start(t); o.stop(t + decay + 0.05);
      if (!is808) noise(c, t, 0.02, 'highpass', 3000).connect(env(c, out, t, v * 0.2, 0.02));
    } else if (pitch === 38 || pitch === 40) {
      if (brush) { noise(c, t, 0.35, 'bandpass', 3500, 0.7).connect(env(c, out, t, v * 0.5, 0.3)); return; }
      noise(c, t, 0.25, 'highpass', isElec ? 1800 : 1200).connect(env(c, out, t, v * 0.7, isElec ? 0.16 : 0.2));
      const o = c.createOscillator(); o.type = 'triangle'; o.frequency.setValueAtTime(220, t); o.frequency.exponentialRampToValueAtTime(160, t + 0.08);
      o.connect(env(c, out, t, v * 0.5, 0.1)); o.start(t); o.stop(t + 0.15);
    } else if (pitch === 37) {
      const o = c.createOscillator(); o.type = 'square'; o.frequency.value = 1700;
      const f = c.createBiquadFilter(); f.type = 'bandpass'; f.frequency.value = 1700; f.Q.value = 6;
      o.connect(f); f.connect(env(c, out, t, v * 0.5, 0.04)); o.start(t); o.stop(t + 0.06);
    } else if (pitch === 39) {
      [0, 0.012, 0.024].forEach(d => noise(c, t + d, 0.1, 'bandpass', 1500, 1.2).connect(env(c, out, t + d, v * 0.6, d === 0.024 ? 0.18 : 0.02)));
    } else if (pitch === 42 || pitch === 44) {
      noise(c, t, 0.08, 'highpass', 8000).connect(env(c, out, t, v * 0.35, pitch === 44 ? 0.05 : 0.06));
    } else if (pitch === 46) {
      noise(c, t, 0.45, 'highpass', 7000).connect(env(c, out, t, v * 0.3, 0.4));
    } else if (pitch === 49 || pitch === 57) {
      noise(c, t, 1.6, 'highpass', 5000).connect(env(c, out, t, v * 0.35, 1.5));
    } else if (pitch === 51 || pitch === 59 || pitch === 53) {
      noise(c, t, 0.5, 'bandpass', 9000, 0.8).connect(env(c, out, t, v * 0.25, 0.45));
      const o = c.createOscillator(); o.type = 'sine'; o.frequency.value = pitch === 53 ? 3200 : 5200; o.connect(env(c, out, t, v * 0.05, 0.5)); o.start(t); o.stop(t + 0.55);
    } else if (pitch >= 41 && pitch <= 50) {
      const base = 80 + (pitch - 41) * 18, o = c.createOscillator(); o.type = 'sine';
      o.frequency.setValueAtTime(base * 1.6, t); o.frequency.exponentialRampToValueAtTime(base, t + 0.15);
      o.connect(env(c, out, t, v * 0.9, 0.35)); o.start(t); o.stop(t + 0.4);
    } else if (pitch === 56) {
      const o = c.createOscillator(); o.type = 'square'; o.frequency.value = 800; o.connect(env(c, out, t, v * 0.2, 0.15)); o.start(t); o.stop(t + 0.2);
    } else {
      noise(c, t, 0.08, 'highpass', 6000).connect(env(c, out, t, v * 0.25, 0.07));
    }
  }

  function trackOut(c, graph, id, gainMap, gainVal) {
    let g = gainMap.get(id);
    if (!g) { g = c.createGain(); g.connect(graph.input); gainMap.set(id, g); }
    g.gain.value = gainVal;
    return g;
  }

  function buildEvents(tracks, transpose) {
    const evs = [];
    tracks.forEach(t => {
      const type = voiceType(t);
      const notes = t.compareBefore && t.original ? t.original : t.notes;
      notes.forEach(n => evs.push({ id: t.id, type, kit: t.program, s: n.s, d: n.d, v: n.v, p: t.is_drum ? n.p : n.p + transpose }));
    });
    evs.sort((a, b) => a.s - b.s);
    return evs;
  }

  // ---------- transport ----------
  function play(tracks, opts) {
    const c = ensure();
    stop(true);
    bpm = opts.bpm; loop = opts.loop; lengthBeats = opts.lengthBeats; onStop = opts.onStop;
    events = buildEvents(tracks, opts.transpose || 0);
    if (!events.length) return;
    tracks.forEach(t => trackOut(c, nodes, t.id, trackGains, opts.gainFor(t)));
    startTime = c.currentTime + 0.08; nextIdx = 0; loopN = 0; playing = true;
    const spb = 60 / bpm;
    timer = setInterval(() => {
      const horizon = c.currentTime + 0.2;
      while (true) {
        if (nextIdx >= events.length) {
          if (loop) { nextIdx = 0; loopN++; }
          else break;
        }
        const e = events[nextIdx];
        const t = startTime + (loopN * lengthBeats + e.s) * spb;
        if (t > horizon) break;
        if (e.s < lengthBeats && t >= c.currentTime - 0.01) {
          const out = trackGains.get(e.id);
          if (out) {
            if (e.type === 'drum') playDrum(c, out, e.p, t, e.v, e.kit);
            else playNote(c, out, e.type, e.p, t, Math.max(0.05, e.d * spb), e.v);
          }
        }
        nextIdx++;
        if (!events.length) break;
      }
      if (!loop && c.currentTime > startTime + lengthBeats * spb + 0.3) stop();
    }, 25);
  }
  function stop(silent) {
    if (timer) clearInterval(timer);
    timer = null;
    const was = playing;
    playing = false;
    trackGains.forEach(g => { try { g.disconnect(); } catch (e) {} });
    trackGains.clear();
    if (was && !silent && onStop) onStop();
  }
  function position() {
    if (!playing || !ctx) return null;
    const beats = (ctx.currentTime - startTime) * bpm / 60;
    if (beats < 0) return 0;
    return loop ? beats % lengthBeats : Math.min(beats, lengthBeats);
  }
  function setTrackGain(id, v) { const g = trackGains.get(id); if (g) g.gain.value = v; }

  // short preview of a chord / single note (piano picker, chord chips)
  function preview(pitches, dur = 0.9) {
    const c = ensure();
    const g = c.createGain(); g.gain.value = 0.9; g.connect(nodes.input);
    pitches.forEach((p, i) => playNote(c, g, 'keys', p, c.currentTime + 0.02 + i * 0.012, dur, 90));
  }

  // ---------- offline render to WAV ----------
  async function renderWav(tracks, opts) {
    const spb = 60 / opts.bpm, seconds = opts.lengthBeats * spb + 2.5, sr = 44100;
    const oc = new OfflineAudioContext(2, Math.ceil(seconds * sr), sr);
    const savedNoise = noiseBuf; noiseBuf = makeNoise(oc);
    const graph = buildGraph(oc, fx);
    const gains = new Map();
    tracks.forEach(t => trackOut(oc, graph, t.id, gains, opts.gainFor(t)));
    buildEvents(tracks, opts.transpose || 0).forEach(e => {
      if (e.s >= opts.lengthBeats) return;
      const t = 0.05 + e.s * spb, out = gains.get(e.id);
      if (e.type === 'drum') playDrum(oc, out, e.p, t, e.v, e.kit);
      else playNote(oc, out, e.type, e.p, t, Math.max(0.05, e.d * spb), e.v);
    });
    const buf = await oc.startRendering();
    noiseBuf = savedNoise;
    return wavBlob(buf);
  }
  function wavBlob(buf) {
    const ch = buf.numberOfChannels, len = buf.length, sr = buf.sampleRate;
    const data = new DataView(new ArrayBuffer(44 + len * ch * 2));
    const ws = (o, s) => [...s].forEach((c, i) => data.setUint8(o + i, c.charCodeAt(0)));
    ws(0, 'RIFF'); data.setUint32(4, 36 + len * ch * 2, true); ws(8, 'WAVE'); ws(12, 'fmt ');
    data.setUint32(16, 16, true); data.setUint16(20, 1, true); data.setUint16(22, ch, true); data.setUint32(24, sr, true);
    data.setUint32(28, sr * ch * 2, true); data.setUint16(32, ch * 2, true); data.setUint16(34, 16, true); ws(36, 'data'); data.setUint32(40, len * ch * 2, true);
    const chans = [...Array(ch)].map((_, i) => buf.getChannelData(i));
    let peak = 0; chans.forEach(d => { for (let i = 0; i < len; i++) peak = Math.max(peak, Math.abs(d[i])); });
    const norm = peak > 0.98 ? 0.98 / peak : 1;
    let o = 44;
    for (let i = 0; i < len; i++) for (let c = 0; c < ch; c++) { const s = Math.max(-1, Math.min(1, chans[c][i] * norm)); data.setInt16(o, s * 0x7fff, true); o += 2; }
    return new Blob([data], { type: 'audio/wav' });
  }

  return { ensure, play, stop, position, setTrackGain, setFx, preview, renderWav, isPlaying: () => playing };
})();
