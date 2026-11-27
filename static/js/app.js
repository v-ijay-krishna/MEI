/* MEI UI. Plain JS, no framework, so every piece is easy to follow. */
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const el = (tag, attrs = {}, html = '') => { const e = document.createElement(tag); Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, v)); e.innerHTML = html; return e; };
const md = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
const NOTE = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'];
const ROLE_COLORS = { drums: '#f472b6', bass: '#fbbf24', chords: '#7c5cff', pad: '#60a5fa', arp: '#34d399', melody: '#22d3ee', other: '#a3a3a3' };
const ROLE_INFO = {
  drums: ['🥁 Drums', 'The beat: kick, snare, hi-hats'],
  bass: ['🎸 Bass', 'Low notes that follow the chord roots'],
  chords: ['🎹 Chords', 'The harmony, played with smooth voicings'],
  pad: ['🌫 Pad', 'Soft background layer that holds the chords'],
  arp: ['✨ Arpeggio', 'Chord notes played one after another'],
  melody: ['🎵 Melody', 'A tune that fits the key and the chords'],
};

const S = {
  meta: null, bpb: 4, progression: [], chordsForStudio: [], key: null, keyTuple: null,
  tracks: [], selected: null, transpose: 0, kit: 'auto', drumSeed: 7, gridBar: 0, view: 'roll',
  mixer: {}, uid: 1, bpmSource: null, pianoKeys: new Set(), lastPanel: 'chords',
};

// ---------------- helpers ----------------
function toast(msg, ok = false) {
  const t = $('#toast'); t.textContent = msg; t.className = 'toast' + (ok ? ' ok' : '');
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.add('hidden'), ok ? 2500 : 6000);
}
function loading(on, text = 'Working…') { $('#loading').classList.toggle('hidden', !on); $('#loadingText').textContent = text; }
async function api(path, body) {
  const r = await fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
  if (!r.ok) { let d = 'Something went wrong'; try { d = (await r.json()).detail || d; } catch (e) {} throw new Error(typeof d === 'string' ? d : JSON.stringify(d)); }
  return r.json();
}
async function upload(path, file) {
  const fd = new FormData(); fd.append('file', file);
  const r = await fetch(path, { method: 'POST', body: fd });
  if (!r.ok) { let d = 'Upload failed'; try { d = (await r.json()).detail || d; } catch (e) {} throw new Error(d); }
  return r.json();
}
async function sampleFile(name) { const r = await fetch('samples/' + name); const b = await r.blob(); return new File([b], name); }
async function download(path, body, filename) {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error('Export failed');
  saveBlob(await r.blob(), filename);
}
function saveBlob(blob, filename) { const a = el('a', { href: URL.createObjectURL(blob), download: filename }); document.body.appendChild(a); a.click(); a.remove(); }
function explain(lines, title) {
  if (!lines || !lines.length) return;
  $('#explainBox').classList.remove('hidden');
  $('#explainBox .explain-head').textContent = '💡 ' + (title || 'What I did, and why');
  $('#explainList').innerHTML = lines.map(l => `<li>${md(l)}</li>`).join('');
}
function bpm() { return Math.max(40, Math.min(220, +$('#studioBpm').value || 100)); }
function setBpm(v) { v = Math.round(v * 10) / 10; $('#bpm').value = v; $('#studioBpm').value = v; }
function wireDrop(zone, input, onFile) {
  zone.addEventListener('click', () => input.click());
  input.addEventListener('change', () => input.files[0] && onFile(input.files[0]));
  zone.addEventListener('dragover', e => { e.preventDefault(); zone.classList.add('over'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('over'));
  zone.addEventListener('drop', e => { e.preventDefault(); zone.classList.remove('over'); e.dataTransfer.files[0] && onFile(e.dataTransfer.files[0]); });
}
function chordPitches(name) {
  // tiny client-side voicing for previews: root position around middle C
  const m = name.match(/^([A-G][#b]?)(.*?)(?:\/([A-G][#b]?))?$/); if (!m) return [60, 64, 67];
  const fl = { Db: 'C#', 'D#': 'Eb', Gb: 'F#', 'G#': 'Ab', 'A#': 'Bb' };
  const root = NOTE.indexOf(fl[m[1]] || m[1]);
  const Q = { '': [0, 4, 7], m: [0, 3, 7], 7: [0, 4, 7, 10], maj7: [0, 4, 7, 11], m7: [0, 3, 7, 10], dim: [0, 3, 6], aug: [0, 4, 8], sus2: [0, 2, 7], sus4: [0, 5, 7], m7b5: [0, 3, 6, 10], dim7: [0, 3, 6, 9], 6: [0, 4, 7, 9], m6: [0, 3, 7, 9], add9: [0, 4, 7, 14], 9: [0, 4, 7, 10, 14], maj9: [0, 4, 7, 11, 14], m9: [0, 3, 7, 10, 14], 5: [0, 7] };
  const iv = Q[m[2]] || Q[''];
  const base = 48 + root + (root > 5 ? 0 : 12);
  const ps = iv.map(i => base + i);
  if (m[3]) ps.unshift(36 + NOTE.indexOf(fl[m[3]] || m[3]));
  return ps;
}

// ---------------- panels ----------------
function showPanel(name) {
  S.lastPanel = name;
  $$('.start-card').forEach(c => c.classList.toggle('active', c.dataset.panel === name));
  ['chords', 'project', 'audio'].forEach(p => $('#panel-' + p).classList.toggle('hidden', p !== name));
}
$$('.start-card').forEach(c => c.addEventListener('click', () => showPanel(c.dataset.panel)));
$$('#chordModeSeg .seg-btn').forEach(b => b.addEventListener('click', () => {
  $$('#chordModeSeg .seg-btn').forEach(x => x.classList.toggle('active', x === b));
  ['upload', 'piano', 'type'].forEach(m => $('#mode-' + m).classList.toggle('hidden', m !== b.dataset.mode));
}));
$('#btnGuide').onclick = () => $('#guide').classList.remove('hidden');
$('#guideClose').onclick = () => $('#guide').classList.add('hidden');
$('#guide').addEventListener('click', e => { if (e.target.id === 'guide') $('#guide').classList.add('hidden'); });

// ---------------- tempo ----------------
$('#bpm').addEventListener('change', () => { setBpm(+$('#bpm').value); S.bpmSource = 'you typed it'; });
$('#studioBpm').addEventListener('change', () => { setBpm(bpm()); S.bpmSource = 'you set it in the Studio'; restartIfPlaying(); });
$('#bpb').addEventListener('change', () => { S.bpb = +$('#bpb').value; syncProgression(); });
let taps = [];
$('#btnTap').onclick = () => {
  const now = performance.now(); taps = taps.filter(t => now - t < 2500); taps.push(now);
  if (taps.length >= 3) {
    const iv = taps.slice(1).map((t, i) => t - taps[i]); const avg = iv.reduce((a, b) => a + b) / iv.length;
    setBpm(Math.round(60000 / avg)); S.bpmSource = 'you tapped it'; $('#btnTap').textContent = `👆 ${Math.round(60000 / avg)} BPM`;
  } else $('#btnTap').textContent = `👆 tap ${3 - taps.length} more`;
};

// ---------------- progression ----------------
function renderProgression() {
  const box = $('#progChips'); box.innerHTML = '';
  if (!S.progression.length) { box.innerHTML = '<span class="muted">Add chords using one of the options above.</span>'; $('#progInfo').textContent = '(no chords yet)'; return; }
  S.progression.forEach((c, i) => {
    const bars = c.beats / S.bpb;
    const chip = el('div', { class: 'chord-chip', 'data-tip': 'Click to hear this chord' }, `<b>${c.name}</b><span class="len">${bars >= 1 ? bars + ' bar' + (bars > 1 ? 's' : '') : c.beats + ' beats'}</span><span class="x" title="Remove">✕</span>`);
    chip.onclick = e => {
      if (e.target.classList.contains('x')) { S.progression.splice(i, 1); syncProgression(); return; }
      Engine.preview(chordPitches(c.name));
    };
    box.appendChild(chip);
  });
  const totalBars = S.progression.reduce((a, c) => a + c.beats, 0) / S.bpb;
  $('#progInfo').textContent = `${S.progression.length} chords · ${totalBars} bars` + (S.key ? ` · key: ${S.key}` : '');
}
async function syncProgression(keepSourceTracks = false) {
  renderProgression();
  if (!S.progression.length) { S.chordsForStudio = []; removeRole('chords'); renderStudio(); return; }
  const text = S.progression.map(c => `${c.name}:${c.beats}`).join(' ');
  try {
    const r = await api('/api/chords/parse', { text, beats_per_bar: S.bpb });
    S.chordsForStudio = r.chords; S.key = r.key; S.keyTuple = r.key_tuple;
    if (!keepSourceTracks) upsertTracks([{ ...r.track, name: 'Chords (your progression)' }], { replaceRoles: ['chords'] });
    renderProgression(); renderStudio();
  } catch (e) { toast(e.message); }
}
$('#btnClearProg').onclick = () => { S.progression = []; syncProgression(); };
$('#btnPlayChords').onclick = () => {
  const t = S.tracks.filter(t => t.role === 'chords');
  if (!t.length) return toast('Add some chords first.');
  Engine.play(t, { bpm: bpm(), loop: false, lengthBeats: songLength(), transpose: S.transpose, gainFor: () => 0.9, onStop: () => {} });
};

// typed chords
$('#btnParseChords').onclick = async () => {
  const text = $('#chordText').value.trim(); if (!text) return toast('Type some chords first, e.g. C G Am F');
  try {
    const r = await api('/api/chords/parse', { text, beats_per_bar: S.bpb });
    S.progression = r.chords.map(c => ({ name: c.name, beats: c.dur }));
    await syncProgression();
    explain([`Read **${r.chords.length} chords**: ${r.chords.map(c => c.name).join(' → ')}.`, `They most likely belong to **${r.key}**.`, 'Next: describe the drums below and press **Generate drums**.'], 'Chords loaded');
  } catch (e) { toast(e.message); }
};
$$('[data-chords]').forEach(b => b.onclick = () => { $('#chordText').value = b.dataset.chords; $('#btnParseChords').click(); });

// uploaded chord MIDI
async function loadChordMidi(file) {
  loading(true, 'Reading your MIDI…');
  try {
    const r = await upload('/api/chords/from-midi', file);
    setBpm(r.bpm); S.bpmSource = 'from your MIDI file'; S.bpb = r.beats_per_bar; $('#bpb').value = String(r.beats_per_bar);
    S.progression = r.chords.map(c => ({ name: c.name, beats: c.dur }));
    resetStudio();
    upsertTracks(r.source_tracks.map(t => ({ ...t, name: t.name + ' (your file)', fromUser: true, role: t.is_drum ? 'drums' : (t.role === 'melody' ? 'melody' : 'chords') })), {});
    await syncProgression(true);
    explain(r.explain.concat([`Key: **${r.key}**.`, 'Next: describe the drums and press **Generate drums**.']), 'Chord MIDI loaded');
  } catch (e) { toast(e.message); } finally { loading(false); }
}
wireDrop($('#dropMidi'), $('#fileMidi'), loadChordMidi);
$$('[data-sample-midi]').forEach(b => b.onclick = async () => loadChordMidi(await sampleFile(b.dataset.sampleMidi)));

// ---------------- piano picker ----------------
function buildPiano() {
  const piano = $('#piano'); piano.innerHTML = '';
  const start = 48, end = 72; // C3..C5
  const whites = []; for (let p = start; p <= end; p++) if (![1, 3, 6, 8, 10].includes(p % 12)) whites.push(p);
  whites.forEach(p => {
    const k = el('div', { class: 'wkey', 'data-p': p }, p % 12 === 0 ? 'C' + (Math.floor(p / 12) - 1) : '');
    piano.appendChild(k);
  });
  const w = 100 / whites.length;
  for (let p = start; p <= end; p++) {
    if ([1, 3, 6, 8, 10].includes(p % 12)) {
      const idx = whites.indexOf(p - 1);
      const k = el('div', { class: 'bkey', 'data-p': p }); k.style.left = `calc(${(idx + 1) * w}% - 2.1%)`;
      piano.appendChild(k);
    }
  }
  piano.querySelectorAll('[data-p]').forEach(k => k.addEventListener('mousedown', () => {
    const p = +k.dataset.p;
    if (S.pianoKeys.has(p)) S.pianoKeys.delete(p); else { S.pianoKeys.add(p); Engine.preview([p], 0.5); }
    k.classList.toggle('on', S.pianoKeys.has(p)); namePianoChord();
  }));
}
let nameReq = 0;
async function namePianoChord() {
  const ps = [...S.pianoKeys]; const id = ++nameReq;
  if (!ps.length) { $('#pianoChordName').textContent = '-'; return; }
  if (ps.length < 2) { $('#pianoChordName').textContent = NOTE[ps[0] % 12] + ' (add more notes)'; return; }
  const r = await api('/api/chords/name', { pitches: ps });
  if (id === nameReq) $('#pianoChordName').textContent = r.name;
}
$('#btnClearPiano').onclick = () => { S.pianoKeys.clear(); if (typeof midiHeld !== 'undefined') midiHeld.clear(); $$('#piano [data-p]').forEach(k => k.classList.remove('on')); namePianoChord(); };
async function addPianoChord(fromMidi) {
  if (S.pianoKeys.size < 2) return toast('Click at least 2 piano keys to make a chord (3 is typical).');
  const ps = [...S.pianoKeys].sort((a, b) => a - b);
  const r = await api('/api/chords/name', { pitches: ps });
  S.progression.push({ name: r.name, beats: +$('#pianoBars').value * (S.bpb / 4) });
  if (!fromMidi) Engine.preview(ps);
  $('#btnClearPiano').click(); syncProgression();
  if (fromMidi) toast(`Added ${r.name}`, true);
}
$('#btnAddPianoChord').onclick = () => addPianoChord(false);

// ---------------- live MIDI keyboard (Web MIDI API, Chrome/Edge) ----------------
// Hold notes -> they light up on the on-screen piano and the chord is named live.
// The last chord stays selected after you let go, so "+ Add chord" (or auto-add) can grab it.
const midiHeld = new Set();
const foldToPiano = p => { while (p < 48) p += 12; while (p > 72) p -= 12; return p; };
function renderPianoKeys() {
  const shown = new Set([...S.pianoKeys].map(foldToPiano));
  $$('#piano [data-p]').forEach(k => k.classList.toggle('on', shown.has(+k.dataset.p)));
}
function midiStatus(text, on) { const s = $('#midiStatus'); s.textContent = text; s.classList.toggle('on', !!on); }
function onMidiMessage(e) {
  const [st, note, vel] = e.data, cmd = st & 0xf0;
  if (cmd === 0x90 && vel > 0) {                       // note on
    if (!midiHeld.size) S.pianoKeys.clear();             // a new chord starts when you press after letting go
    midiHeld.add(note); S.pianoKeys.add(note);
    Engine.preview([note], 0.6);
    renderPianoKeys(); namePianoChord();
    const ms = $('#midiStatus'); ms.classList.add('hit'); setTimeout(() => ms.classList.remove('hit'), 120);
  } else if (cmd === 0x80 || (cmd === 0x90 && vel === 0)) { // note off
    midiHeld.delete(note);
    if (!midiHeld.size && S.pianoKeys.size >= 2 && $('#midiAutoAdd').checked) addPianoChord(true);
  }
}
function wireMidiInputs(access) {
  const names = [];
  access.inputs.forEach(inp => { inp.onmidimessage = onMidiMessage; names.push(inp.name); });
  if (names.length) midiStatus('🟢 Connected: ' + names.join(', ') + '. Play a chord!', true);
  else midiStatus('No MIDI keyboard found. Plug one in (USB) and it will connect automatically.', false);
}
$('#btnMidi').onclick = async () => {
  Engine.ensure();
  if (!navigator.requestMIDIAccess) return midiStatus('This browser has no MIDI support. Please use Chrome or Edge.', false);
  try {
    const access = await navigator.requestMIDIAccess();
    wireMidiInputs(access);
    access.onstatechange = () => wireMidiInputs(access);
    $('#btnMidi').textContent = '🎛 MIDI on';
  } catch (err) { midiStatus('MIDI access was blocked. Allow MIDI for this site in the browser and try again.', false); }
};
async function renderDiatonic() {
  const key = $('#pianoKey').value, mode = $('#pianoMode').value;
  const r = await api(`/api/diatonic?key=${encodeURIComponent(key)}&mode=${mode}`);
  const roman = mode === 'major' ? ['I', 'ii', 'iii', 'IV', 'V', 'vi', 'vii°'] : ['i', 'ii°', 'III', 'iv', 'v', 'VI', 'VII'];
  const box = $('#diatonicBtns'); box.innerHTML = '';
  r.chords.forEach((c, i) => {
    const b = el('button', { class: 'ghost dia', 'data-tip': `Chord ${roman[i]} of ${r.key}. Click to add 1 bar.` }, `<b>${c}</b><small>${roman[i]}</small>`);
    b.onclick = () => { S.progression.push({ name: c, beats: S.bpb }); Engine.preview(chordPitches(c)); syncProgression(); };
    box.appendChild(b);
  });
}
NOTE.forEach(n => $('#pianoKey').appendChild(el('option', { value: n }, n)));
$('#pianoKey').onchange = renderDiatonic; $('#pianoMode').onchange = renderDiatonic;

// ---------------- drums ----------------
function renderKits() {
  const box = $('#kitCards'); box.innerHTML = '';
  [{ id: 'auto', label: '✨ Auto (match style)' }, ...S.meta.kits].forEach(k => {
    const b = el('button', { class: 'kit-card' + (S.kit === k.id ? ' active' : '') }, k.label);
    b.onclick = () => { S.kit = k.id; renderKits(); };
    box.appendChild(b);
  });
  const pc = $('#promptChips'); pc.innerHTML = '<span class="muted small-text" style="margin:0">Ideas:</span>';
  S.meta.example_prompts.forEach(p => { const b = el('button', { class: 'chip' }, p); b.onclick = () => { $('#drumPrompt').value = p; }; pc.appendChild(b); });
}
async function genDrums(newSeed) {
  if (!S.chordsForStudio.length) return toast('Add chords first (step 2), so the drums can follow them.');
  if (newSeed) S.drumSeed = Math.floor(Math.random() * 1e6);
  loading(true, 'Writing drums…');
  try {
    const userBpm = S.bpmSource ? (+$('#bpm').value || null) : null;
    const r = await api('/api/drums', { bpm_source: S.bpmSource || '', chords: S.chordsForStudio, prompt: $('#drumPrompt').value, bpm: userBpm, kit: S.kit === 'auto' ? null : S.kit, beats_per_bar: S.bpb, seed: S.drumSeed });
    setBpm(r.bpm);
    upsertTracks([r.track], { replaceRoles: ['drums'] });
    S.selected = S.tracks.find(t => t.role === 'drums').id;
    showView('grid'); S.gridBar = 0;
    renderStudio();
    explain(r.explain.concat(['Look at the **Drum grid** below to see every hit, and click squares to change it. Want bass or a melody too? Use **Add more parts** below.']), 'Drums generated');
    showChordsMoreParts();
    $('#studio').scrollIntoView({ behavior: 'smooth' });
    Engine.stop(); setTimeout(togglePlay, 300);
  } catch (e) { toast(e.message); } finally { loading(false); }
}
$('#btnGenDrums').onclick = () => genDrums(false);
$('#btnVariation').onclick = () => genDrums(true);

// ---------------- generator (project + audio + "add more parts") ----------------
function generatorBox(container, ctxFn, preselect, title) {
  container.innerHTML = '';
  container.classList.remove('hidden');
  const box = el('div', { class: 'gen-box' });
  box.innerHTML = `<h2 class="step-title" style="margin-top:0"><span class="step-num">${title && title.startsWith('Add') ? '+' : '3'}</span> ${title || 'What do you want me to make?'}</h2>
    <div class="muted">Tick the parts you want. Each one comes out as its own MIDI track (a "stem"). Pick a sound for each.</div>
    <div class="role-cards"></div>
    <div class="row gap wrap">
      <div class="field grow"><label data-tip="Style words change the rhythm of every part: e.g. 'house' gives off-beat bass, 'jazz' gives walking bass and swing drums.">Style prompt ⓘ</label>
        <input type="text" class="gen-prompt" placeholder="e.g. lofi hip hop, chill"></div>
      <div class="field"><label>Drum kit</label><select class="gen-kit"></select></div>
    </div>
    <div class="row gap"><button class="primary big gen-go">⚡ Generate stems</button><button class="ghost gen-var" data-tip="Same settings, new random choices">🎲 Variation</button></div>`;
  const cards = box.querySelector('.role-cards');
  Object.entries(ROLE_INFO).forEach(([role, [label, desc]]) => {
    const on = preselect.includes(role);
    const opts = role === 'drums' ? '' : `<select data-inst="${role}">${(S.meta.instruments[role] || []).map(i => `<option>${i}</option>`).join('')}</select>`;
    const c = el('div', { class: 'role-card' + (on ? ' on' : '') }, `<label><input type="checkbox" data-role="${role}" ${on ? 'checked' : ''}> ${label}</label><div class="rdesc">${desc}</div>${opts}`);
    c.querySelector('input').addEventListener('change', e => c.classList.toggle('on', e.target.checked));
    cards.appendChild(c);
  });
  const kitSel = box.querySelector('.gen-kit');
  [{ id: '', label: 'Auto' }, ...S.meta.kits].forEach(k => kitSel.appendChild(el('option', { value: k.id }, k.label)));
  const ctx0 = ctxFn();
  box.querySelector('.gen-prompt').value = ctx0.prompt || '';
  let seed = 11;
  const go = async () => {
    const c = ctxFn();
    const roles = [...cards.querySelectorAll('[data-role]:checked')].map(i => i.dataset.role);
    if (!roles.length) return toast('Tick at least one part to generate.');
    const instruments = {}; cards.querySelectorAll('[data-inst]').forEach(s => instruments[s.dataset.inst] = s.value);
    loading(true, 'Writing your stems…');
    try {
      const r = await api('/api/stems', { chords: c.chords, key: c.keyTuple, bpm: c.bpm, roles, prompt: box.querySelector('.gen-prompt').value, instruments, kit: kitSel.value || null, beats_per_bar: c.bpb || 4, seed });
      setBpm(c.bpm);
      upsertTracks(r.tracks, { replaceRoles: roles });
      renderStudio();
      explain(r.explain.concat(['Everything is now in the **Studio** below. Press ▶ to listen, then humanise, mix and export.']), 'Stems generated');
      $('#studio').scrollIntoView({ behavior: 'smooth' });
      Engine.stop(); setTimeout(togglePlay, 300);
    } catch (e) { toast(e.message); } finally { loading(false); }
  };
  box.querySelector('.gen-go').onclick = go;
  box.querySelector('.gen-var').onclick = () => { seed = Math.floor(Math.random() * 1e6); go(); };
  container.appendChild(box);
}
function showChordsMoreParts() {
  let c = $('#chordsMore');
  if (!c) { c = el('div', { id: 'chordsMore' }); $('#panel-chords').appendChild(c); }
  generatorBox(c, () => ({ chords: S.chordsForStudio, keyTuple: S.keyTuple, bpm: bpm(), bpb: S.bpb, prompt: $('#drumPrompt').value }), ['bass'], 'Add more parts (optional)');
  c.querySelector('[data-role="drums"]').closest('.role-card').classList.add('hidden');
  c.querySelector('[data-role="chords"]').closest('.role-card').querySelector('input').checked = false;
}

// ---------------- project ----------------
async function loadProject(file) {
  loading(true, 'Reading your project…');
  try {
    const r = await upload('/api/project/load', file);
    S.project = r; setBpm(r.bpm); S.bpb = r.beats_per_bar;
    S.chordsForStudio = r.chords; S.key = r.key; S.keyTuple = r.key_tuple;
    resetStudio();
    if (r.tracks.length) upsertTracks(r.tracks.map(t => ({ ...t, name: t.name + ' (yours)', fromUser: true })), {});
    else { const ct = await api('/api/chords/parse', { text: r.chords.map(c => `${c.name}:${c.dur}`).join(' '), beats_per_bar: r.beats_per_bar }); upsertTracks([{ ...ct.track, name: 'Chords (from project)' }], {}); }
    const sum = $('#projectSummary'); sum.classList.remove('hidden');
    sum.innerHTML = `<div class="stats">
        <div class="stat"><div class="k">Project</div><div class="v">${md(r.name)}</div></div>
        <div class="stat"><div class="k">Key</div><div class="v">${r.key}</div></div>
        <div class="stat"><div class="k">Tempo</div><div class="v">${r.bpm} BPM</div></div>
        <div class="stat"><div class="k">Length</div><div class="v">${Math.round(r.chords.reduce((a, c) => a + c.dur, 0) / r.beats_per_bar)} bars</div></div>
        <div class="stat"><div class="k">Existing tracks</div><div class="v">${r.tracks.length || 'none'}</div></div></div>
      ${r.sections.length ? `<div class="muted">Sections: ${r.sections.map(s => `<span class="chip">${md(s.name)}</span>`).join(' ')}</div>` : ''}
      <div class="chips-line">${r.chords.map(c => `<div class="chord-chip"><b>${c.name}</b><span class="len">${c.dur / r.beats_per_bar} bar</span></div>`).join('')}</div>`;
    generatorBox($('#projectGen'), () => ({ chords: S.project.chords, keyTuple: S.project.key_tuple, bpm: bpm(), bpb: S.project.beats_per_bar, prompt: S.project.prompt }), r.suggested_roles);
    renderStudio();
    explain(r.explain.concat(['Next: choose which parts to generate and press **Generate stems**.']), 'Project loaded');
  } catch (e) { toast(e.message); } finally { loading(false); }
}
wireDrop($('#dropProject'), $('#fileProject'), loadProject);
$$('[data-sample-project]').forEach(b => b.onclick = async () => loadProject(await sampleFile(b.dataset.sampleProject)));

// ---------------- audio ----------------
let audioURL = null;
async function loadAudio(file, truth) {
  loading(true, 'Listening to your audio… (10–30 s)');
  try {
    const r = await upload('/api/audio/chords', file);
    S.audio = r; setBpm(r.bpm); S.bpb = 4;
    S.chordsForStudio = r.chords; S.key = r.key; S.keyTuple = r.key_tuple;
    resetStudio();
    if (r.track) upsertTracks([r.track], {});
    if (audioURL) URL.revokeObjectURL(audioURL);
    audioURL = URL.createObjectURL(file);
    const box = $('#audioResult'); box.classList.remove('hidden');
    const dur = r.duration;
    const segs = r.timeline.map(s => {
      const hue = s.name === 'N' ? 0 : (NOTE.indexOf(s.name.replace(/m$/, '')) * 30) % 360;
      return `<div class="tl-seg" data-t="${s.start_sec}" title="${s.name}: ${s.start_sec}s–${s.end_sec}s (confidence ${Math.round(s.confidence * 100)}%)" style="left:${s.start_sec / dur * 100}%;width:${(s.end_sec - s.start_sec) / dur * 100}%;background:${s.name === 'N' ? '#2a2f3d' : `hsl(${hue} 55% ${s.name.endsWith('m') ? 32 : 42}%)`}">${s.name === 'N' ? '' : s.name}</div>`;
    }).join('');
    box.innerHTML = `<div class="summary">
      <div class="stats">
        <div class="stat"><div class="k">Key</div><div class="v">${r.key}</div></div>
        <div class="stat"><div class="k">Tempo</div><div class="v">${r.bpm} BPM</div></div>
        <div class="stat"><div class="k">Length</div><div class="v">${r.duration}s</div></div>
        <div class="stat"><div class="k">Chord changes</div><div class="v">${r.chords.length}</div></div></div>
      <b>Chord timeline</b> <span class="muted">(press play, and the current chord lights up. Click a chord to jump there.)</span>
      <audio id="audioPlayer" controls src="${audioURL}"></audio>
      <div class="timeline" id="audioTimeline">${segs}<div class="tl-head" id="tlHead"></div></div>
      <div class="bars"><b>Dominant chords</b> <span class="muted">(how much of the song each chord takes up)</span>
        ${r.dominant.map(d => `<div class="bar-row"><span class="bn">${d.name}</span><div class="bt"><div class="bf" style="width:${d.share * 100}%"></div></div><span class="muted">${Math.round(d.share * 100)}%</span></div>`).join('')}</div>
      ${truth ? `<div class="truth">✅ <b>Answer key for this test clip:</b> ${truth}. <span class="muted">(7th chords are detected as their basic major/minor triad.)</span></div>` : ''}
    </div>`;
    const player = $('#audioPlayer'), head = $('#tlHead');
    player.addEventListener('timeupdate', () => {
      head.style.left = (player.currentTime / dur * 100) + '%';
      $$('#audioTimeline .tl-seg').forEach(s => { const a = +s.dataset.t; const seg = r.timeline.find(x => x.start_sec === a); s.classList.toggle('active', player.currentTime >= a && player.currentTime < seg.end_sec); });
    });
    $$('#audioTimeline .tl-seg').forEach(s => s.onclick = () => { player.currentTime = +s.dataset.t; player.play(); });
    generatorBox($('#audioGen'), () => ({ chords: S.audio.chords, keyTuple: S.audio.key_tuple, bpm: bpm(), bpb: 4, prompt: '' }), ['drums', 'bass', 'melody'], 'Make new parts from these chords');
    renderStudio();
    explain(r.explain.concat(['The detected chords are already in the **Studio** as a chord track. Tick parts below to build on them.']), 'Chords found in your audio');
  } catch (e) { toast(e.message); } finally { loading(false); }
}
wireDrop($('#dropAudio'), $('#fileAudio'), f => loadAudio(f));
$$('[data-sample-audio]').forEach(b => b.onclick = async () => loadAudio(await sampleFile(b.dataset.sampleAudio), b.dataset.truth));

// ---------------- tracks / studio ----------------
function upsertTracks(newTracks, { replaceRoles = [] }) {
  if (replaceRoles.length) S.tracks = S.tracks.filter(t => t.fromUser || !replaceRoles.includes(t.role));
  newTracks.forEach(t => {
    const id = S.uid++;
    S.tracks.push({ ...t, id, color: ROLE_COLORS[t.role] || ROLE_COLORS.other });
    S.mixer[id] = { vol: t.role === 'pad' ? 0.6 : 0.85, mute: false, solo: false };
  });
  restartIfPlaying();
}
function resetStudio() {
  Engine.stop(); $('#btnPlay').textContent = '▶'; $('#btnPlay').classList.remove('on');
  S.tracks = []; S.mixer = {}; S.selected = null; S.gridBar = 0; $('#cmpState').textContent = 'After';
}
function removeRole(role) { S.tracks = S.tracks.filter(t => t.role !== role); }
function songLength() {
  let end = 0;
  S.tracks.forEach(t => t.notes.forEach(n => end = Math.max(end, n.s + n.d * 0.5)));
  S.chordsForStudio.forEach(c => end = Math.max(end, c.start + c.dur));
  return Math.max(S.bpb, Math.ceil((end - 0.01) / S.bpb) * S.bpb);
}
function gainFor(t) {
  const anySolo = S.tracks.some(x => S.mixer[x.id]?.solo);
  const m = S.mixer[t.id] || { vol: 0.8 };
  if (m.mute || (anySolo && !m.solo)) return 0;
  return m.vol;
}
function renderStudio() {
  $('#studioEmpty').classList.toggle('hidden', S.tracks.length > 0);
  const list = $('#trackList'); list.innerHTML = '';
  if (!S.tracks.length) list.innerHTML = '<div class="muted">No tracks yet. Start at step 1. Each part you make (chords, drums, bass…) shows up here.</div>';
  S.tracks.forEach(t => {
    const m = S.mixer[t.id];
    const row = el('div', { class: 'track' + (S.selected === t.id ? ' sel' : '') });
    row.innerHTML = `<div class="track-top"><span class="swatch" style="background:${t.color}"></span>
      <span class="tname" title="${md(t.name)}">${md(t.name)}</span>
      ${t.humanized ? '<span class="badge" title="This track has been humanised">human</span>' : ''}
      <button class="tbtn ${m.mute ? 'on-m' : ''}" data-act="m" title="Mute: silence this track">M</button>
      <button class="tbtn ${m.solo ? 'on-s' : ''}" data-act="s" title="Solo: hear only this track">S</button>
      <button class="tbtn" data-act="dl" title="Download this track as MIDI">⬇</button>
      <button class="tbtn" data-act="x" title="Remove track">✕</button></div>
      <div class="track-bottom"><span>${t.notes.length} notes</span><span>vol</span><input type="range" min="0" max="1" step="0.01" value="${m.vol}" data-act="v"></div>`;
    row.addEventListener('click', e => {
      const act = e.target.dataset.act;
      if (act === 'm') { m.mute = !m.mute; applyGains(); renderStudio(); }
      else if (act === 's') { m.solo = !m.solo; applyGains(); renderStudio(); }
      else if (act === 'x') { S.tracks = S.tracks.filter(x => x !== t); restartIfPlaying(); renderStudio(); }
      else if (act === 'dl') download('/api/export/midi', { tracks: [exportTrack(t)], bpm: bpm(), beats_per_bar: S.bpb, transpose: S.transpose, filename: t.name }, t.name.replace(/[^\w-]+/g, '_') + '.mid').catch(err => toast(err.message));
      else if (act !== 'v') { S.selected = S.selected === t.id ? null : t.id; if (t.is_drum) showView('grid'); renderStudio(); }
    });
    row.querySelector('[data-act=v]').addEventListener('input', e => { m.vol = +e.target.value; applyGains(); });
    list.appendChild(row);
  });
  const hs = $('#hTarget'); const prev = hs.value; hs.innerHTML = '<option value="all">All tracks</option>' + S.tracks.map(t => `<option value="${t.id}">${md(t.name)}</option>`).join('');
  if ([...hs.options].some(o => o.value === prev)) hs.value = prev;
  drawRoll(); renderGrid();
}
function applyGains() { S.tracks.forEach(t => Engine.setTrackGain(t.id, gainFor(t))); }
function exportTrack(t) { return { name: t.name, role: t.role, program: t.program, is_drum: t.is_drum, notes: t.compareBefore && t.original ? t.original : t.notes }; }

// transport
function togglePlay() {
  if (Engine.isPlaying()) { Engine.stop(); $('#btnPlay').textContent = '▶'; $('#btnPlay').classList.remove('on'); return; }
  if (!S.tracks.length) return toast('Nothing to play yet. Make some chords or drums first.');
  Engine.play(S.tracks, { bpm: bpm(), loop: $('#loop').checked, lengthBeats: songLength(), transpose: S.transpose, gainFor,
    onStop: () => { $('#btnPlay').textContent = '▶'; $('#btnPlay').classList.remove('on'); } });
  $('#btnPlay').textContent = '■'; $('#btnPlay').classList.add('on');
  requestAnimationFrame(tick);
}
function restartIfPlaying() { if (Engine.isPlaying()) { Engine.stop(true); togglePlay(); } }
$('#btnPlay').onclick = togglePlay;
$('#loop').onchange = restartIfPlaying;
document.addEventListener('keydown', e => { if (e.code === 'Space' && !['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON'].includes(document.activeElement.tagName)) { e.preventDefault(); togglePlay(); } });
function tick() {
  const pos = Engine.position();
  if (pos === null) { drawRoll(); highlightGridStep(-1); return; }
  const bar = Math.floor(pos / S.bpb), beat = Math.floor(pos % S.bpb);
  $('#posLabel').textContent = `Bar ${bar + 1} · Beat ${beat + 1}`;
  drawRoll(pos);
  highlightGridStep(bar === S.gridBar ? Math.floor((pos % S.bpb) * 4) : -1);
  requestAnimationFrame(tick);
}
$('#trUp').onclick = () => { S.transpose = Math.min(12, S.transpose + 1); $('#trVal').textContent = (S.transpose > 0 ? '+' : '') + S.transpose; restartIfPlaying(); drawRoll(); };
$('#trDown').onclick = () => { S.transpose = Math.max(-12, S.transpose - 1); $('#trVal').textContent = (S.transpose > 0 ? '+' : '') + S.transpose; restartIfPlaying(); drawRoll(); };
$('#masterVol').oninput = e => Engine.setFx('master', +e.target.value);

// ---------------- piano roll ----------------
function drawRoll(pos) {
  const cv = $('#roll'); if (!cv || S.view !== 'roll') return;
  const dpr = window.devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
  if (cv.width !== W * dpr || cv.height !== H * dpr) { cv.width = W * dpr; cv.height = H * dpr; }
  const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const pitched = S.tracks.filter(t => !t.is_drum);
  const len = songLength(), top = 26, left = 34;
  let lo = 127, hi = 0;
  pitched.forEach(t => (t.compareBefore && t.original ? t.original : t.notes).forEach(n => { lo = Math.min(lo, n.p + S.transpose); hi = Math.max(hi, n.p + S.transpose); }));
  if (lo > hi) { lo = 48; hi = 72; }
  lo -= 2; hi += 2;
  const ph = (H - top) / (hi - lo + 1), px = (W - left) / len;
  // rows (black keys darker)
  for (let p = lo; p <= hi; p++) {
    const y = top + (hi - p) * ph;
    g.fillStyle = [1, 3, 6, 8, 10].includes(((p % 12) + 12) % 12) ? '#0a0c12' : '#10131b'; g.fillRect(left, y, W - left, ph);
    if (p % 12 === 0) { g.fillStyle = '#6b7280'; g.font = '10px sans-serif'; g.fillText('C' + (Math.floor(p / 12) - 1), 4, y + ph - 1); g.fillStyle = '#1f2433'; g.fillRect(left, y + ph - 1, W - left, 1); }
  }
  // grid
  for (let b = 0; b <= len; b++) {
    const x = left + b * px;
    g.fillStyle = b % S.bpb === 0 ? '#2b3245' : '#181c27'; g.fillRect(x, top, 1, H - top);
    if (b % S.bpb === 0 && b < len) { g.fillStyle = '#6b7280'; g.font = '10px sans-serif'; g.fillText(String(b / S.bpb + 1), x + 3, top + 11); }
  }
  // chord labels
  g.font = 'bold 12px sans-serif';
  S.chordsForStudio.forEach((c, i) => {
    const x = left + c.start * px, w = c.dur * px;
    g.fillStyle = i % 2 ? '#1a1f2c' : '#20263a'; g.fillRect(x, 0, w - 1, top - 4);
    g.fillStyle = '#e7eaf2';
    const name = S.transpose ? transposeName(c.name, S.transpose) : c.name;
    if (w > 18) g.fillText(name, x + 5, 15);
  });
  // notes
  pitched.forEach(t => {
    const selPitched = S.tracks.some(x => x.id === S.selected && !x.is_drum);
    const dim = (selPitched && S.selected !== t.id) || gainFor(t) === 0;
    const notes = t.compareBefore && t.original ? t.original : t.notes;
    notes.forEach(n => {
      const x = left + n.s * px, y = top + (hi - (n.p + S.transpose)) * ph, w = Math.max(2, n.d * px - 1);
      g.globalAlpha = (dim ? 0.18 : 0.45 + 0.55 * n.v / 127);
      g.fillStyle = t.color; g.fillRect(x, y + 0.5, w, Math.max(2, ph - 1));
    });
  });
  g.globalAlpha = 1;
  if (!pitched.length) { g.fillStyle = '#6b7280'; g.font = '13px sans-serif'; g.fillText(S.tracks.length ? 'Only drums here. Open the Drum grid tab.' : 'Nothing yet. Your notes will show up here.', left + 12, top + 40); }
  if (pos != null) { g.fillStyle = '#ffffff'; g.fillRect(left + pos * px, 0, 2, H); }
}
function transposeName(name, k) {
  return name.replace(/([A-G][#b]?)/g, m => { const fl = { Db: 'C#', 'D#': 'Eb', Gb: 'F#', 'G#': 'Ab', 'A#': 'Bb' }; const i = NOTE.indexOf(fl[m] || m); return i < 0 ? m : NOTE[(i + k + 120) % 12]; });
}
window.addEventListener('resize', () => drawRoll());

// ---------------- drum grid ----------------
const LANES = [
  [49, 'Crash', 'big splash: marks a new section'], [51, 'Ride', 'steady ringing cymbal'], [46, 'Open hi-hat', 'longer "tsss"'],
  [42, 'Hi-hat', 'short "ts": keeps time'], [44, 'Hat pedal', 'foot-closed hi-hat'], [39, 'Clap', 'hand clap'],
  [38, 'Snare', 'the "crack" (usually beats 2 & 4)'], [37, 'Rim click', 'soft "tick"'],
  [50, 'High tom', 'used in fills'], [47, 'Mid tom', 'used in fills'], [45, 'Low tom', 'used in fills'], [36, 'Kick', 'the "boom" (bass drum)'],
];
function drumTrack() { const sel = S.tracks.find(t => t.id === S.selected && t.is_drum); return sel || S.tracks.find(t => t.is_drum); }
function renderGrid() {
  const grid = $('#drumGrid'); if (!grid) return;
  const t = drumTrack();
  if (!t) { grid.style.gridTemplateColumns = '1fr'; grid.innerHTML = '<div class="muted">No drums yet. Generate drums in step 3, or tick "Drums" in a stem generator.</div>'; $('#gridBarLabel').textContent = 'Bar -'; return; }
  const steps = S.bpb * 4, bars = Math.max(1, Math.ceil(songLength() / S.bpb));
  S.gridBar = Math.min(S.gridBar, bars - 1);
  $('#gridBarLabel').textContent = `Bar ${S.gridBar + 1} of ${bars}`;
  const used = new Set(t.notes.map(n => n.p));
  const lanes = LANES.filter(([p]) => used.has(p) || [36, 38, 42, 46, 49].includes(p));
  grid.style.gridTemplateColumns = `140px repeat(${steps}, minmax(18px, 1fr))`;
  const barStart = S.gridBar * S.bpb;
  const cells = {};
  t.notes.forEach(n => {
    const st = Math.round((n.s - barStart) * 4);
    if (st >= 0 && st < steps) { const k = n.p + ':' + st; cells[k] = Math.max(cells[k] || 0, n.v); }
  });
  let html = '<div></div>';
  for (let s = 0; s < steps; s++) html += `<div class="dg-head ${s % 4 === 0 ? 'beat' : ''}">${s % 4 === 0 ? s / 4 + 1 : ['', 'e', '&', 'a'][s % 4]}</div>`;
  lanes.forEach(([p, name, desc]) => {
    html += `<div class="dg-label" data-tip="${desc}">${name}<small>${desc.split(':')[0]}</small></div>`;
    for (let s = 0; s < steps; s++) {
      const v = cells[p + ':' + s];
      const style = v ? `background:rgba(${p === 36 ? '244,114,182' : p === 38 || p === 39 ? '124,92,255' : '34,211,238'},${0.25 + 0.75 * v / 127});border-color:transparent` : '';
      html += `<div class="dg-cell ${s % 4 === 0 ? 'beatcol' : ''}" data-p="${p}" data-s="${s}" style="${style}" title="${name}, beat ${Math.floor(s / 4) + 1}${v ? ', loudness ' + v : ''}"></div>`;
    }
  });
  grid.innerHTML = html;
  grid.querySelectorAll('.dg-cell').forEach(c => c.onclick = () => toggleDrum(t, +c.dataset.p, +c.dataset.s));
}
function toggleDrum(t, p, s) {
  const bars = $('#gridAllBars').checked ? [...Array(Math.ceil(songLength() / S.bpb)).keys()] : [S.gridBar];
  const cur = S.gridBar * S.bpb;
  const exists = t.notes.some(n => n.p === p && Math.round((n.s - cur) * 4) === s);
  bars.forEach(b => {
    const bs = b * S.bpb;
    t.notes = t.notes.filter(n => !(n.p === p && Math.round((n.s - bs) * 4) === s));
    if (!exists) t.notes.push({ p, s: bs + s / 4, d: 0.25, v: s % 4 === 0 ? 105 : 85 });
  });
  t.notes.sort((a, b) => a.s - b.s);
  if (!exists) Engine.preview && playDrumPreview(p);
  restartIfPlaying(); renderGrid();
}
function playDrumPreview(p) { const t = drumTrack(); if (!Engine.isPlaying()) Engine.play([{ ...t, id: -1, notes: [{ p, s: 0, d: 0.25, v: 100 }] }], { bpm: 120, loop: false, lengthBeats: 1, transpose: 0, gainFor: () => 0.9 }); }
function highlightGridStep(step) {
  $$('#drumGrid .dg-cell.now').forEach(c => c.classList.remove('now'));
  if (step >= 0 && S.view === 'grid') $$(`#drumGrid .dg-cell[data-s="${step}"]`).forEach(c => c.classList.add('now'));
}
$('#gridPrev').onclick = () => { S.gridBar = Math.max(0, S.gridBar - 1); renderGrid(); };
$('#gridNext').onclick = () => { S.gridBar = S.gridBar + 1; renderGrid(); };
function showView(v) {
  S.view = v;
  $$('.views .seg-btn').forEach(b => b.classList.toggle('active', b.dataset.view === v));
  $('#view-roll').classList.toggle('hidden', v !== 'roll'); $('#view-grid').classList.toggle('hidden', v !== 'grid');
  if (v === 'roll') drawRoll(); else renderGrid();
}
$$('.views .seg-btn').forEach(b => b.onclick = () => showView(b.dataset.view));

// ---------------- humanise ----------------
const hv = (id, fmt) => { const i = $('#' + id); const upd = () => $('#' + id + 'V').textContent = fmt(+i.value); i.oninput = upd; upd(); };
hv('hTiming', v => v + ' ms'); hv('hVel', v => '±' + v); hv('hSwing', v => v + '%'); hv('hAcc', v => v + '%');
$('#btnHumanize').onclick = async () => {
  const target = $('#hTarget').value;
  const tracks = S.tracks.filter(t => target === 'all' || String(t.id) === target);
  if (!tracks.length) return toast('Nothing to humanise yet.');
  try {
    const r = await api('/api/humanize', {
      tracks: tracks.map(t => ({ ...exportTrack(t), notes: t.original || t.notes })), bpm: bpm(),
      timing_ms: +$('#hTiming').value, velocity: +$('#hVel').value, swing: +$('#hSwing').value / 100, swing_grid: 0.25,
      feel: $('#hFeel').value, accents: +$('#hAcc').value / 100, seed: Math.floor(Math.random() * 1e6),
    });
    r.tracks.forEach((nt, i) => { const t = tracks[i]; if (!t.original) t.original = t.notes; t.notes = nt.notes; t.humanized = true; t.compareBefore = false; });
    $('#cmpState').textContent = 'After';
    restartIfPlaying(); renderStudio();
    explain(r.explain.concat(['Humanising always starts from the original notes, so you can apply it again with new settings. Use **A/B** to compare, or **Undo**.']), 'Humanised');
  } catch (e) { toast(e.message); }
};
$('#btnCompare').onclick = () => {
  const hs = S.tracks.filter(t => t.humanized); if (!hs.length) return toast('Apply humanise first, then compare.');
  const before = !hs[0].compareBefore; hs.forEach(t => t.compareBefore = before);
  $('#cmpState').textContent = before ? 'Before' : 'After';
  restartIfPlaying(); drawRoll(); renderGrid();
};
$('#btnUndoH').onclick = () => {
  S.tracks.forEach(t => { if (t.original) { t.notes = t.original; delete t.original; t.humanized = false; t.compareBefore = false; } });
  $('#cmpState').textContent = 'After'; restartIfPlaying(); renderStudio(); toast('Humanise undone.', true);
};

// ---------------- EQ / reverb ----------------
[['eqLow', 'low', v => v + ' dB'], ['eqMid', 'mid', v => v + ' dB'], ['eqHigh', 'high', v => v + ' dB'], ['rev', 'reverb', v => v + '%']].forEach(([id, k, f]) => {
  $('#' + id).addEventListener('input', e => { const v = +e.target.value; $('#' + id + 'V').textContent = f(v); Engine.setFx(k, k === 'reverb' ? v / 100 : v); });
});

// ---------------- export ----------------
$('#btnExportMidi').onclick = () => { if (!S.tracks.length) return toast('Nothing to export yet.'); download('/api/export/midi', { tracks: S.tracks.map(exportTrack), bpm: bpm(), beats_per_bar: S.bpb, transpose: S.transpose, filename: 'mei_song' }, 'mei_song.mid').then(() => toast('MIDI downloaded.', true)).catch(e => toast(e.message)); };
$('#btnExportZip').onclick = () => { if (!S.tracks.length) return toast('Nothing to export yet.'); download('/api/export/zip', { tracks: S.tracks.map(exportTrack), bpm: bpm(), beats_per_bar: S.bpb, transpose: S.transpose, filename: 'mei' }, 'mei_stems.zip').then(() => toast('Stems downloaded.', true)).catch(e => toast(e.message)); };
$('#btnExportWav').onclick = async () => {
  if (!S.tracks.length) return toast('Nothing to export yet.');
  loading(true, 'Rendering audio…');
  try { const blob = await Engine.renderWav(S.tracks, { bpm: bpm(), lengthBeats: songLength(), transpose: S.transpose, gainFor }); saveBlob(blob, 'mei_mix.wav'); toast('WAV downloaded.', true); }
  catch (e) { toast('Audio render failed: ' + e.message); } finally { loading(false); }
};

// ---------------- init ----------------
(async function init() {
  try { S.meta = await api('/api/meta'); } catch (e) { toast('Could not reach the server. Is it running?'); return; }
  if (S.meta.max_audio_seconds < 240) $('#audioLimit').textContent = `The first ${Math.round(S.meta.max_audio_seconds)} seconds are analysed.`;
  renderKits(); buildPiano(); renderDiatonic(); renderProgression(); renderStudio();
  if (!localStorage.getItem('mei_seen_guide')) { $('#guide').classList.remove('hidden'); try { localStorage.setItem('mei_seen_guide', '1'); } catch (e) {} }
})();
