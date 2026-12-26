"""The JavaScript of the interview call. ``script(voice, ...)`` joins the talk, which is the same for every voice, with one
ear and mouth. Each of those gives: ready() (called while the button is being pressed, so the browser lets sound play),
speak(answer, next), listen(heard), hush() (stop both) and end().

When something is missing, a microphone or a connection, the typed form still works, so nobody is locked out.
"""


def script(voice: str, lang: str, started: bool) -> str:
    part = {"browser": _BROWSER, "sarvam": _SARVAM}[voice]
    return (_TALK.replace("/*VOICE*/", part).replace("LANG", lang).replace("STARTED", "true" if started else "false"))


_TALK = """
<script>
(() => {
  const form = document.getElementById('f'), go = document.getElementById('go'), box = document.getElementById('box');
  const said = document.getElementById('said'), note = document.getElementById('note');
  let begun = STARTED, busy = false, typing = false;
  /*VOICE*/
  if (!voice) { note.textContent = 'Voice does not work in this browser, so please type.'; return; }

  function turn(a) {
    note.textContent = 'Speaking';
    voice.speak(a, () => hear(0));
  }
  function hear(silent) {
    if (typing) return;
    note.textContent = 'Listening';
    voice.listen(words => words ? send(words) : silent < 1 ? hear(silent + 1) : pause('Paused. Press Continue when you are ready.'));
  }
  function pause(why) { voice.hush(); go.disabled = false; go.textContent = 'Continue'; note.textContent = why; }
  async function send(words) {
    if (busy) return;
    busy = true; typing = false; go.disabled = true; go.textContent = 'Continue'; note.textContent = 'Thinking';
    try {
      const r = await fetch(location.href, {method: 'POST', headers: {Accept: 'application/json'}, body: new URLSearchParams({said: words})});
      const a = await r.json(); busy = false;
      if (a.problem || !a.text) { box.value = words; typing = !!words; go.disabled = false; go.textContent = words ? 'Send' : 'Continue';
        note.textContent = a.problem || 'Something went wrong. Please try again.'; return; }
      said.textContent = a.text; begun = true; box.closest('p').hidden = false;
      if (a.open) turn(a); else { form.remove(); note.textContent = ''; voice.speak(a, voice.end); }
    } catch (e) { busy = false; pause('The connection dropped. Press Continue to try again.'); }
  }
  box.addEventListener('input', () => {  // typing always wins over the voice
    if (!typing) voice.hush();
    typing = !!box.value.trim(); go.disabled = false; go.textContent = typing ? 'Send' : 'Continue';
    note.textContent = '';
  });
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    if (busy) return;
    const words = box.value.trim(); box.value = '';
    go.disabled = true;
    if (!await voice.ready()) note.textContent = 'The microphone is off, so please type.';
    send(words);  // with no words, this only fetches the question that is waiting
  });
  if (begun) go.textContent = 'Continue';
})();
</script>"""


_BROWSER = """
  const Ear = window.SpeechRecognition || window.webkitSpeechRecognition;
  let ear = null, off = false, round = 0;
  const voice = Ear && window.speechSynthesis && {
    ready: async () => true,
    speak(a, next) {
      const mine = ++round, on = () => { if (mine === round) next(); };
      const u = new SpeechSynthesisUtterance(a.text);
      u.lang = 'LANG'; u.onend = on; u.onerror = on;
      speechSynthesis.cancel(); speechSynthesis.speak(u);
    },
    listen(heard) {
      const mine = ++round; let words = '', quiet;
      if (off) return pause('The microphone is off, so please type.');
      ear = new Ear(); ear.lang = 'LANG'; ear.continuous = true; ear.interimResults = true;
      ear.onresult = ev => {
        words = Array.from(ev.results, r => r[0].transcript).join(' ');
        note.textContent = words; clearTimeout(quiet); quiet = setTimeout(() => ear.stop(), 2000);
      };
      ear.onerror = ev => { off = off || ev.error === 'not-allowed'; };
      ear.onend = () => {
        clearTimeout(quiet);
        if (mine === round) off ? pause('The microphone is off, so please type.') : heard(words.trim());
      };
      ear.start();
    },
    hush() { round++; speechSynthesis.cancel(); if (ear) ear.stop(); },
    end() {},
  };
"""


# Records only while listening, cuts the sound at pauses, and sends each piece as it is ready, so most of a long answer
# is already text when the person stops talking.
_SARVAM = """
  const RATE = 16000, FRAME = 0.05;             // samples a second; seconds of sound looked at together
  const PAUSE = 0.7, DONE = 2.5, LONGEST = 25;  // seconds: end of a piece, end of the answer, longest piece
  let ctx = null, mic = null, playing = null, frame = null, round = 0, room = 0.005;
  let over = '';  // why listening is over for good, once the server says so; the questions are still read out
  const voice = window.AudioWorkletNode && navigator.mediaDevices && {
    async ready() {
      try {
        ctx = ctx || new AudioContext();
        await ctx.resume();
        if (mic || over) return true;
        mic = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true}});
        const code = `registerProcessor('tap', class extends AudioWorkletProcessor {
          process(i) { if (i[0][0]) this.port.postMessage(i[0][0].slice()); return true; } })`;
        await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([code], {type: 'text/javascript'})));
        const tap = new AudioWorkletNode(ctx, 'tap', {numberOfOutputs: 0});
        let held = [], size = 0;
        tap.port.onmessage = ev => {
          if (!frame) { held = []; size = 0; return; }
          held.push(ev.data); size += ev.data.length;
          if (size >= ctx.sampleRate * FRAME) { const f = slower(held, size); held = []; size = 0; frame(f); }
        };
        ctx.createMediaStreamSource(mic).connect(tap);
        return true;
      } catch (e) { if (mic) mic.getTracks().forEach(t => t.stop()); mic = null; return false; }
    },
    async speak(a, next) {
      const mine = ++round, on = () => { if (mine === round) next(); };
      try {
        if (!a.audio) return on();  // the question is on the screen
        const sound = await ctx.decodeAudioData(Uint8Array.from(atob(a.audio), c => c.charCodeAt(0)).buffer);
        if (mine !== round) return;
        playing = ctx.createBufferSource(); playing.buffer = sound; playing.connect(ctx.destination);
        playing.onended = on; playing.start();
      } catch (e) { on(); }
    },
    listen(heard) {
      if (over) return pause(over);
      if (!mic) return pause('The microphone is off, so please type.');
      const mine = ++round, texts = [];
      let before = [], piece = [], talk = 0, quiet = 0, waited = 0, spoke = false;
      const cut = () => { if (talk >= 0.15) { spoke = true; texts.push(hearPiece(piece)); } piece = []; talk = 0; };
      const finish = async () => {
        frame = null; note.textContent = 'Thinking';
        const all = await Promise.all(texts);
        if (mine !== round) return;
        if (all.includes(null)) {  // keep what was understood, and let the person finish it by hand
          box.value = all.filter(Boolean).join(' '); typing = !!box.value;
          if (over) mic.getTracks().forEach(t => t.stop());
          pause(over ? over : typing ? 'I missed part of that. Please complete it below, or clear it and press Continue.' : 'I could not hear that. Press Continue to try again, or type.');
          if (typing) go.textContent = 'Send';
        } else heard(all.filter(Boolean).join(' '));
      };
      frame = f => {
        if (mine !== round) return;
        const loud = Math.sqrt(f.reduce((s, x) => s + x * x, 0) / f.length);
        const voiced = loud > Math.max(0.01, room * 3);
        room = loud < room ? loud : room + (loud - room) * (voiced ? 0.002 : 0.05);  // how loud the room is
        waited += FRAME;
        if (voiced) { if (!piece.length) { piece = before; before = []; } piece.push(f); talk += FRAME; quiet = 0; }
        else {
          quiet += FRAME;
          if (piece.length) piece.push(f); else before = [...before.slice(-5), f];  // keep the start of the first word
        }
        if (piece.length && (quiet >= PAUSE || piece.length * FRAME >= LONGEST)) cut();
        if (spoke ? quiet >= DONE : waited >= 15 && !piece.length) finish();
      };
    },
    hush() { round++; frame = null; if (playing) { playing.onended = null; playing.stop(); playing = null; } },
    end() { frame = null; if (mic) mic.getTracks().forEach(t => t.stop()); mic = null; if (ctx) ctx.close(); ctx = null; },
  };
  function slower(parts, size) {  // the microphone's speed -> RATE, by averaging
    const all = new Float32Array(size); let at = 0;
    for (const p of parts) { all.set(p, at); at += p.length; }
    const step = ctx.sampleRate / RATE, out = new Float32Array(Math.floor(size / step));
    for (let i = 0; i < out.length; i++) {
      const a = Math.floor(i * step), z = Math.max(a + 1, Math.floor((i + 1) * step)); let sum = 0;
      for (let j = a; j < z; j++) sum += all[j];
      out[i] = sum / (z - a);
    }
    return out;
  }
  function wav(frames) {
    const n = frames.reduce((s, f) => s + f.length, 0), v = new DataView(new ArrayBuffer(44 + n * 2));
    const word = (at, s) => [...s].forEach((c, i) => v.setUint8(at + i, c.charCodeAt(0)));
    word(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); word(8, 'WAVEfmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
    v.setUint16(22, 1, true); v.setUint32(24, RATE, true); v.setUint32(28, RATE * 2, true); v.setUint16(32, 2, true);
    v.setUint16(34, 16, true); word(36, 'data'); v.setUint32(40, n * 2, true);
    let at = 44;
    for (const f of frames) for (const x of f) { v.setInt16(at, Math.max(-1, Math.min(1, x)) * 32767, true); at += 2; }
    return v.buffer;
  }
  async function hearPiece(frames) {  // its words, or null if it could not be understood after two tries
    const body = wav(frames);
    for (let i = 0; i < 2; i++) {
      try {
        const r = await fetch(location.href, {method: 'POST', headers: {Accept: 'application/json', 'Content-Type': 'audio/wav'}, body});
        const a = await r.json();
        if (r.ok) return typeof a.heard === 'string' && a.heard.trim() ? a.heard : null;
        if (r.status === 422) return null;
        if (r.status === 429) { over = a.problem; return null; }
      } catch (e) { /* try once more */ }
      await new Promise(ok => setTimeout(ok, 500));
    }
    return null;
  }
"""
