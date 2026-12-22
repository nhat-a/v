(() => {
  const root = document.documentElement;
  const flashlight = document.getElementById("flashlight");
  const eyes = document.getElementById("eyes-in-dark");
  const message = document.getElementById("glitch-message");
  const audioButton = document.getElementById("audio-toggle");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  function moveLight(event) {
    root.style.setProperty("--light-x", `${event.clientX}px`);
    root.style.setProperty("--light-y", `${event.clientY}px`);
  }
  if (window.matchMedia("(pointer: fine)").matches && flashlight) {
    window.addEventListener("pointermove", moveLight, { passive: true });
    window.addEventListener("pointerleave", () => {
      root.style.setProperty("--light-x", "50vw");
      root.style.setProperty("--light-y", "50vh");
    }, { passive: true });
  }

  function scheduleGlitch() {
    if (reducedMotion.matches || !message || !eyes) return;
    window.setTimeout(() => {
      message.textContent = "IT BUILT THESE RUINS FOR YOU";
      message.classList.add("visible");
      eyes.classList.add("visible");
      document.body.classList.add("glitch-active");
      window.setTimeout(() => {
        message.classList.remove("visible");
        eyes.classList.remove("visible");
        document.body.classList.remove("glitch-active");
        scheduleGlitch();
      }, 1100);
    }, 15000 + Math.random() * 5000);
  }
  scheduleGlitch();

  let audioContext;
  let masterGain;
  let audioEnabled = false;
  let lastUiClickAt = 0;

  function createAudioBed() {
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (!AudioContext) throw new Error("Web Audio API is not supported by this browser.");
    audioContext = new AudioContext();
    masterGain = audioContext.createGain();
    masterGain.gain.value = 0;
    masterGain.connect(audioContext.destination);

    const hum = audioContext.createOscillator();
    const humGain = audioContext.createGain();
    hum.type = "sine";
    hum.frequency.value = 43;
    humGain.gain.value = 0.035;
    hum.connect(humGain);
    humGain.connect(masterGain);
    hum.start();

    const frameCount = audioContext.sampleRate * 2;
    const noiseBuffer = audioContext.createBuffer(1, frameCount, audioContext.sampleRate);
    const channel = noiseBuffer.getChannelData(0);
    for (let i = 0; i < frameCount; i += 1) channel[i] = (Math.random() * 2 - 1) * 0.36;
    const noise = audioContext.createBufferSource();
    const filter = audioContext.createBiquadFilter();
    const noiseGain = audioContext.createGain();
    noise.buffer = noiseBuffer;
    noise.loop = true;
    filter.type = "lowpass";
    filter.frequency.value = 560;
    noiseGain.gain.value = 0.035;
    noise.connect(filter);
    filter.connect(noiseGain);
    noiseGain.connect(masterGain);
    noise.start();
  }

  async function toggleAudio() {
    try {
      if (!audioContext) createAudioBed();
      if (audioEnabled) {
        audioEnabled = false;
        masterGain.gain.setTargetAtTime(0, audioContext.currentTime, .08);
        audioButton.setAttribute("aria-pressed", "false");
        audioButton.lastChild.textContent = " ENABLE AUDIO";
        return;
      }
      await audioContext.resume();
      audioEnabled = true;
      masterGain.gain.setTargetAtTime(.8, audioContext.currentTime, .18);
      audioButton.setAttribute("aria-pressed", "true");
      audioButton.lastChild.textContent = " AUDIO ENABLED";
    } catch (error) {
      audioEnabled = false;
      audioButton.setAttribute("aria-pressed", "false");
      console.warn("[Anomaly Collection] Audio could not be enabled:", error);
    }
  }

  function playClick() {
    if (!audioEnabled || !audioContext || audioContext.state !== "running") return;
    const now = audioContext.currentTime;
    if (now - lastUiClickAt < .12) return;
    lastUiClickAt = now;
    const oscillator = audioContext.createOscillator();
    const gain = audioContext.createGain();
    oscillator.type = "square";
    oscillator.frequency.setValueAtTime(550, now);
    oscillator.frequency.exponentialRampToValueAtTime(125, now + .06);
    gain.gain.setValueAtTime(.025, now);
    gain.gain.exponentialRampToValueAtTime(.001, now + .07);
    oscillator.connect(gain);
    gain.connect(masterGain);
    oscillator.start(now);
    oscillator.stop(now + .075);
  }

  if (audioButton) audioButton.addEventListener("click", toggleAudio);
  document.querySelectorAll("a, button").forEach((control) => {
    control.addEventListener("pointerenter", playClick);
    control.addEventListener("focus", playClick);
  });

  const trailerId = (root.dataset.youtubeTrailer || "").trim();
  const trailerFrame = document.getElementById("trailer-frame");
  const noSignal = document.getElementById("no-signal");
  if (/^[\w-]{11}$/.test(trailerId) && trailerFrame && noSignal) {
    trailerFrame.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(trailerId)}?rel=0`;
    trailerFrame.hidden = false;
    noSignal.hidden = true;
  }

  // The markup keeps the requested relative link; Pages serves /docs as site root.
  document.querySelectorAll("[data-download-link], #download-link").forEach((link) => {
    link.href = "The_Anomaly_Collection.mcaddon";
  });
})();
