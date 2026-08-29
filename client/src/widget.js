import { PipecatClient, RTVIEvent } from '@pipecat-ai/client-js';
import { SmallWebRTCTransport } from '@pipecat-ai/small-webrtc-transport';

// Le widget et l'API tournent sur le même serveur Flask (server/app.py),
// donc un chemin relatif suffit — pas de config d'URL séparée par environnement.
const BOT_START_URL = '/api/offer';

const toggleBtn = document.getElementById('vw-toggle');
const panel = document.getElementById('vw-panel');
const avatar = document.getElementById('vw-avatar');
const statusLabel = document.getElementById('vw-status-label');
const statusTimer = document.getElementById('vw-status-timer');
const transcript = document.getElementById('vw-transcript');
const muteBtn = document.getElementById('vw-mute');
const hangupBtn = document.getElementById('vw-hangup');

let client = null;
let timerInterval = null;
let secondsElapsed = 0;

toggleBtn.addEventListener('click', () => {
  const isOpen = !panel.hidden;
  if (isOpen) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  if (!client) startCall();
});

muteBtn.addEventListener('click', () => {
  if (!client) return;
  const newState = !client.isMicEnabled;
  client.enableMic(newState);
  muteBtn.textContent = newState ? 'Couper le micro' : 'Réactiver le micro';
});

hangupBtn.addEventListener('click', () => {
  if (client) client.disconnect();
});

async function startCall() {
  setStatus('Connexion en cours…');

  try {
    const transport = new SmallWebRTCTransport({
      webrtcRequestParams: { endpoint: BOT_START_URL },
    });

    client = new PipecatClient({
      transport,
      enableMic: true,
      enableCam: false,
      callbacks: {
        onConnected: onCallStarted,
        onDisconnected: onCallEnded,
        onBotReady: () => setStatus('En appel'),
        onUserTranscript: (data) => {
          if (data.final) addTranscriptLine('user', data.text);
        },
        onBotTranscript: (data) => addTranscriptLine('agent', data.text),
        onError: (error) => {
          console.error('Erreur:', error);
          setStatus('Échec de connexion — réessaie');
        },
      },
    });

    // Joue l'audio du bot dès qu'un flux audio distant démarre
    client.on(RTVIEvent.TrackStarted, (track, participant) => {
      if (!participant?.local && track.kind === 'audio') {
        const audioEl = document.createElement('audio');
        audioEl.autoplay = true;
        audioEl.srcObject = new MediaStream([track]);
        document.body.appendChild(audioEl);
      }
    });

    // The endpoint is already wired into the transport above (webrtcRequestParams),
    // so a plain connect() goes straight to the WebRTC offer/answer exchange —
    // no extra "start bot" round trip needed for this local, single-server setup.
    await client.connect();
  } catch (err) {
    console.error(err);
    setStatus('Échec de connexion — réessaie');
    resetUI();
  }
}

function onCallStarted() {
  avatar.classList.add('is-live');
  startTimer();
  muteBtn.disabled = false;
  hangupBtn.disabled = false;
}

function onCallEnded() {
  resetUI();
}

function addTranscriptLine(role, text) {
  if (!text) return;
  const line = document.createElement('div');
  line.className = `vw-line vw-line-${role}`;
  line.textContent = text;
  transcript.appendChild(line);
  transcript.scrollTop = transcript.scrollHeight;
}

function setStatus(label) {
  statusLabel.textContent = label;
}

function startTimer() {
  secondsElapsed = 0;
  timerInterval = setInterval(() => {
    secondsElapsed += 1;
    const m = String(Math.floor(secondsElapsed / 60)).padStart(2, '0');
    const s = String(secondsElapsed % 60).padStart(2, '0');
    statusTimer.textContent = `${m}:${s}`;
  }, 1000);
}

function resetUI() {
  if (timerInterval) clearInterval(timerInterval);
  timerInterval = null;
  statusTimer.textContent = '00:00';
  avatar.classList.remove('is-live');
  muteBtn.disabled = true;
  hangupBtn.disabled = true;
  muteBtn.textContent = 'Couper le micro';
  setStatus('Prêt à appeler');
  client = null;
}
