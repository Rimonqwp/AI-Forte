/**
     * ============================================================================
     * 1. WEB AUDIO SYNTHESIZER, NORMAL ATTACK SFX, ADAPTIVE BGM & PITCH DETECTOR
     * ============================================================================
     */
    class SoundEngine {
      constructor() {
        this.ctx = null;
        this.bgmPlaying = false;
        this.bgmTimer = null;
        this.bgmStep = 0;

        this.micStream = null;
        this.analyser = null;
        this.micBuffer = null;
        this.micActive = false;

        this.chromaticNotes = [
          { id: 'Do',   solfege: 'Do',   pitch: 'C4',  isBlack: false, staffStep: 0, freq: 261.63, tab: 'A-3', stringIdx: 4, fret: 3 },
          { id: 'Do#',  solfege: 'Do#',  pitch: 'C#4', isBlack: true,  staffStep: 0, freq: 277.18, tab: 'A-4', stringIdx: 4, fret: 4 },
          { id: 'Re',   solfege: 'Re',   pitch: 'D4',  isBlack: false, staffStep: 1, freq: 293.66, tab: 'D-0', stringIdx: 3, fret: 0 },
          { id: 'Re#',  solfege: 'Re#',  pitch: 'D#4', isBlack: true,  staffStep: 1, freq: 311.13, tab: 'D-1', stringIdx: 3, fret: 1 },
          { id: 'Mi',   solfege: 'Mi',   pitch: 'E4',  isBlack: false, staffStep: 2, freq: 329.63, tab: 'D-2', stringIdx: 3, fret: 2 },
          { id: 'Fa',   solfege: 'Fa',   pitch: 'F4',  isBlack: false, staffStep: 3, freq: 349.23, tab: 'D-3', stringIdx: 3, fret: 3 },
          { id: 'Fa#',  solfege: 'Fa#',  pitch: 'F#4', isBlack: true,  staffStep: 3, freq: 369.99, tab: 'D-4', stringIdx: 3, fret: 4 },
          { id: 'Sol',  solfege: 'Sol',  pitch: 'G4',  isBlack: false, staffStep: 4, freq: 392.00, tab: 'G-0', stringIdx: 2, fret: 0 },
          { id: 'Sol#', solfege: 'Sol#', pitch: 'G#4', isBlack: true,  staffStep: 4, freq: 415.30, tab: 'G-1', stringIdx: 2, fret: 1 },
          { id: 'La',   solfege: 'La',   pitch: 'A4',  isBlack: false, staffStep: 5, freq: 440.00, tab: 'G-2', stringIdx: 2, fret: 2 },
          { id: 'La#',  solfege: 'La#',  pitch: 'A#4', isBlack: true,  staffStep: 5, freq: 466.16, tab: 'G-3', stringIdx: 2, fret: 3 },
          { id: 'Si',   solfege: 'Si',   pitch: 'B4',  isBlack: false, staffStep: 6, freq: 493.88, tab: 'B-0', stringIdx: 1, fret: 0 }
        ];
        this.whiteNotes = this.chromaticNotes.filter(n => !n.isBlack);
      }

      init() {
        if (!this.ctx) {
          const AudioContext = window.AudioContext || window.webkitAudioContext;
          this.ctx = new AudioContext();
        }
        if (this.ctx.state === 'suspended') this.ctx.resume();
      }

      getNoteById(id) {
        if (id === "Do'") return { id: "Do'", solfege: "Do'", pitch: 'C5', freq: 523.25, tab: 'B-1', stringIdx: 1, fret: 1, staffStep: 7 };
        return this.chromaticNotes.find(n => n.id === id);
      }

      playNote(freq, instrument = 'piano', duration = 0.85, delay = 0) {
        this.init();
        const now = this.ctx.currentTime + delay;

        if (instrument === 'piano') {
          const masterGain = this.ctx.createGain();
          masterGain.connect(this.ctx.destination);
          masterGain.gain.setValueAtTime(0.001, now);
          masterGain.gain.linearRampToValueAtTime(0.36, now + 0.015);
          masterGain.gain.exponentialRampToValueAtTime(0.13, now + 0.35);
          masterGain.gain.exponentialRampToValueAtTime(0.0008, now + duration);

          [
            { ratio: 1, type: 'triangle', weight: 0.65 },
            { ratio: 2, type: 'sine',     weight: 0.25 },
            { ratio: 3, type: 'sine',     weight: 0.10 }
          ].forEach(h => {
            const osc = this.ctx.createOscillator();
            const hGain = this.ctx.createGain();
            osc.type = h.type;
            osc.frequency.setValueAtTime(freq * h.ratio, now);
            hGain.gain.setValueAtTime(h.weight, now);
            osc.connect(hGain);
            hGain.connect(masterGain);
            osc.start(now);
            osc.stop(now + duration + 0.05);
          });
        } else if (instrument === 'organ') {
          const masterGain = this.ctx.createGain();
          masterGain.connect(this.ctx.destination);
          masterGain.gain.setValueAtTime(0.001, now);
          masterGain.gain.linearRampToValueAtTime(0.26, now + 0.05);
          masterGain.gain.exponentialRampToValueAtTime(0.001, now + duration * 1.15);

          [0.5, 1, 2].forEach((ratio, idx) => {
            const osc = this.ctx.createOscillator();
            const g = this.ctx.createGain();
            osc.type = idx === 1 ? 'sawtooth' : 'triangle';
            osc.frequency.setValueAtTime(freq * ratio, now);
            g.gain.setValueAtTime(idx === 1 ? 0.28 : 0.38, now);
            osc.connect(g);
            g.connect(masterGain);
            osc.start(now);
            osc.stop(now + duration * 1.2);
          });
        } else {
          const masterGain = this.ctx.createGain();
          const filter = this.ctx.createBiquadFilter();
          filter.type = 'lowpass';
          filter.frequency.setValueAtTime(freq * 6.5, now);
          filter.frequency.exponentialRampToValueAtTime(freq * 1.4, now + 0.45);
          filter.Q.setValueAtTime(2.5, now);

          masterGain.gain.setValueAtTime(0.001, now);
          masterGain.gain.linearRampToValueAtTime(0.35, now + 0.02);
          masterGain.gain.exponentialRampToValueAtTime(0.12, now + 0.4);
          masterGain.gain.exponentialRampToValueAtTime(0.0008, now + duration * 1.1);

          const osc1 = this.ctx.createOscillator();
          const osc2 = this.ctx.createOscillator();
          osc1.type = 'sawtooth';
          osc2.type = 'triangle';
          osc1.frequency.setValueAtTime(freq, now);
          osc2.frequency.setValueAtTime(freq * 1.003, now);

          osc1.connect(filter);
          osc2.connect(filter);
          filter.connect(masterGain);
          masterGain.connect(this.ctx.destination);

          osc1.start(now);
          osc2.start(now);
          osc1.stop(now + duration * 1.15);
          osc2.stop(now + duration * 1.15);
        }
      }

      playNormalAttackSFX(comboStep = 1, instrument = 'piano') {
        this.init();
        if (comboStep === 1) {
          this.playNote(329.63, instrument, 0.32, 0);
        } else if (comboStep === 2) {
          this.playNote(415.30, instrument, 0.36, 0);
          this.playNote(493.88, instrument, 0.36, 0.05);
        } else {
          this.playNote(659.25, instrument, 0.55, 0);
          this.playNote(830.61, instrument, 0.55, 0.04);
          this.playNote(987.77, instrument, 0.65, 0.08);
        }
      }

      playParrySFX(perfect = true) {
        this.init();
        if (perfect) {
          [523.25, 783.99, 1046.50, 1318.51].forEach((f, i) => this.playNote(f, 'piano', 0.55, i * 0.035));
        } else {
          this.playNote(392.00, 'piano', 0.4, 0);
          this.playNote(523.25, 'piano', 0.4, 0.05);
        }
      }

      playEncounterClimaxSFX() {
        this.init();
        [261.63, 392.00, 523.25, 659.25, 783.99, 1046.50].forEach((f, i) => {
          this.playNote(f, i % 2 === 0 ? 'piano' : 'guitar', 0.65, i * 0.055);
        });
      }

      playSequence(noteIds, instrument = 'piano', gap = 0.48) {
        noteIds.forEach((id, idx) => {
          const noteObj = this.getNoteById(id);
          if (noteObj) this.playNote(noteObj.freq, instrument, 0.8, idx * gap);
        });
      }

      playChord(rootFreq, quality = 'major', instrument = 'piano') {
        const third = quality === 'major' ? rootFreq * Math.pow(2, 4 / 12) : rootFreq * Math.pow(2, 3 / 12);
        const fifth = rootFreq * Math.pow(2, 7 / 12);
        [rootFreq, third, fifth].forEach((f, i) => this.playNote(f, instrument, 0.95, i * 0.04));
      }

      playSuccessSFX() {
        this.init();
        [523.25, 659.25, 783.99, 1046.50].forEach((f, i) => this.playNote(f, 'piano', 0.48, i * 0.06));
      }

      playForgeSFX() {
        this.init();
        this.playNote(880, 'piano', 0.3, 0);
        this.playNote(1174.66, 'piano', 0.5, 0.12);
        this.playNote(1318.51, 'piano', 0.7, 0.24);
      }

      playErrorSFX() {
        this.init();
        this.playNote(220, 'guitar', 0.3, 0);
        this.playNote(196, 'guitar', 0.4, 0.15);
      }

      playUltimateSFX(ultId, customData = null) {
        this.init();
        if (ultId === 1) [261.63, 329.63, 392.00, 523.25, 659.25, 783.99].forEach((f, i) => this.playNote(f, 'guitar', 0.7, i * 0.05));
        else if (ultId === 2) { this.playChord(261.63, 'major', 'piano'); setTimeout(() => this.playChord(392.00, 'major', 'piano'), 220); }
        else if (ultId === 3) [1046.50, 987.77, 783.99, 659.25, 523.25, 261.63, 130.81].forEach((f, i) => this.playNote(f, 'piano', 0.9, i * 0.065));
        else if (ultId === 4) [164.81, 246.94, 329.63, 493.88, 659.25, 783.99, 987.77].forEach((f, i) => this.playNote(f, 'guitar', 0.85, i * 0.055));
        else if (ultId === 5) {
          [[261.63, 329.63, 392.00, 523.25], [349.23, 440.00, 523.25, 698.46], [392.00, 493.88, 587.33, 783.99], [523.25, 659.25, 783.99, 1046.50]]
            .forEach((chord, step) => chord.forEach(f => this.playNote(f, 'piano', 1.1, step * 0.24)));
        } else if (ultId === 6 && customData) {
          this.playSequence(customData.notes, customData.instrument, 0.22);
        }
      }

      async startMicrophone() {
        this.init();
        if (this.micActive && this.micStream) return true;
        try {
          if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return false;
          this.micStream = await navigator.mediaDevices.getUserMedia({
            audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false }
          });
          const source = this.ctx.createMediaStreamSource(this.micStream);
          this.analyser = this.ctx.createAnalyser();
          this.analyser.fftSize = 2048;
          source.connect(this.analyser);
          this.micBuffer = new Float32Array(this.analyser.fftSize);
          this.micActive = true;
          return true;
        } catch (err) {
          this.micActive = false;
          return false;
        }
      }

      stopMicrophone() {
        this.micActive = false;
        if (this.micStream) {
          this.micStream.getTracks().forEach(t => t.stop());
          this.micStream = null;
        }
        this.analyser = null;
      }

      detectPitch() {
        if (!this.micActive || !this.analyser) return null;
        this.analyser.getFloatTimeDomainData(this.micBuffer);
        const buf = this.micBuffer;
        const SIZE = buf.length;
        let rms = 0;
        for (let i = 0; i < SIZE; i++) rms += buf[i] * buf[i];
        rms = Math.sqrt(rms / SIZE);
        if (rms < 0.015) return { freq: -1, rms, noteName: '--', midi: -1, cents: 0 };

        let r1 = 0, r2 = SIZE - 1;
        const thres = 0.2;
        for (let i = 0; i < SIZE / 2; i++) if (Math.abs(buf[i]) < thres) { r1 = i; break; }
        for (let i = 1; i < SIZE / 2; i++) if (Math.abs(buf[SIZE - i]) < thres) { r2 = SIZE - i; break; }

        const trimmed = buf.slice(r1, r2);
        const trimSize = trimmed.length;
        if (trimSize < 32) return { freq: -1, rms, noteName: '--', midi: -1, cents: 0 };

        const c = new Float32Array(trimSize);
        for (let i = 0; i < trimSize; i++) {
          for (let j = 0; j < trimSize - i; j++) c[i] += trimmed[j] * trimmed[j + i];
        }

        let d = 0;
        while (d < trimSize - 1 && c[d] > c[d + 1]) d++;
        let maxval = -1, maxpos = -1;
        for (let i = d; i < trimSize; i++) {
          if (c[i] > maxval) { maxval = c[i]; maxpos = i; }
        }
        if (maxpos <= 0) return { freq: -1, rms, noteName: '--', midi: -1, cents: 0 };

        let T0 = maxpos;
        if (maxpos > 0 && maxpos < trimSize - 1) {
          const x1 = c[maxpos - 1], x2 = c[maxpos], x3 = c[maxpos + 1];
          const a = (x1 + x3 - 2 * x2) / 2;
          const b = (x3 - x1) / 2;
          if (a) T0 = T0 - b / (2 * a);
        }

        const freq = this.ctx.sampleRate / T0;
        if (freq < 75 || freq > 1400) return { freq: -1, rms, noteName: '--', midi: -1, cents: 0 };

        const exactMidi = 12 * (Math.log(freq / 440) / Math.log(2)) + 69;
        const midi = Math.round(exactMidi);
        const cents = Math.round((exactMidi - midi) * 100);
        const noteNames = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
        const noteName = noteNames[(midi % 12 + 12) % 12] + (Math.floor(midi / 12) - 1);
        return { freq, rms, noteName, midi, cents };
      }

      toggleBGM() {
        this.init();
        this.bgmPlaying = !this.bgmPlaying;
        if (this.bgmPlaying) {
          const biomeScales = {
            ch1: [293.66, 349.23, 440.00, 523.25, 493.88, 440.00, 349.23, 329.63],
            ch2: [220.00, 261.63, 311.13, 329.63, 415.30, 440.00, 415.30, 329.63],
            ch3: [261.63, 392.00, 493.88, 587.33, 659.25, 587.33, 493.88, 392.00]
          };
          this.bgmStep = 0;
          this.bgmTimer = setInterval(() => {
            if (!this.bgmPlaying) return;
            const scale = biomeScales[gameState.currentBiome] || biomeScales.ch1;
            const inBattle = gameState.currentChallenge && gameState.currentChallenge.mode === 'monster';
            const freq = scale[this.bgmStep % scale.length];
            const now = this.ctx.currentTime;

            const osc = this.ctx.createOscillator();
            const gain = this.ctx.createGain();
            osc.type = inBattle ? 'sawtooth' : 'triangle';
            osc.frequency.setValueAtTime(freq, now);
            gain.gain.setValueAtTime(0.001, now);
            gain.gain.linearRampToValueAtTime(inBattle ? 0.025 : 0.03, now + 0.03);
            gain.gain.exponentialRampToValueAtTime(0.0005, now + 0.38);
            osc.connect(gain);
            gain.connect(this.ctx.destination);
            osc.start(now);
            osc.stop(now + 0.4);

            if (this.bgmStep % 4 === 0) {
              const bass = this.ctx.createOscillator();
              const bGain = this.ctx.createGain();
              bass.type = 'sine';
              bass.frequency.setValueAtTime(scale[0] * 0.5, now);
              bGain.gain.setValueAtTime(0.045, now);
              bGain.gain.exponentialRampToValueAtTime(0.001, now + 0.8);
              bass.connect(bGain);
              bGain.connect(this.ctx.destination);
              bass.start(now);
              bass.stop(now + 0.85);
            }
            this.bgmStep++;
          }, 360);
        } else {
          clearInterval(this.bgmTimer);
        }
        return this.bgmPlaying;
      }
    }

    const sound = new SoundEngine();
