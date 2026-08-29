# Agent vocal CV — pipeline temps réel entièrement personnalisé

Un agent vocal qui parle en direct avec les visiteurs de ton site, construit
avec ton propre pipeline (pas une plateforme clé en main) :

```
Micro du visiteur → Deepgram (STT streaming, darija par défaut)
                  → Agent LangGraph (LLM, avec ton CV en contexte)
                  → Piper (TTS local, voix simple, aucune clé API)
```

Le "cerveau" (LLM) est un agent **LangGraph**, pas un simple appel à un
provider. Le modèle qui l'alimente se choisit avec `LLM_PROVIDER` : **Google
AI Studio / Gemini** (par défaut) ou **Anthropic Claude** — les deux restent
branchés pour pouvoir comparer.

Le tout orchestré par **Pipecat**, un framework open-source fait
spécifiquement pour ça : il gère le streaming audio bidirectionnel, la
détection de tour de parole (VAD), les interruptions, et la latence — les
parties les plus difficiles à coder soi-même.

## Architecture

```
Navigateur (widget html/css)  <-- WebRTC peer-to-peer -->  Serveur Flask (app.py)
                                                                    |
                                                              bot.py (pipeline)
                                                                    |
                                                  +-----------------+-----------------+
                                                  |                 |                 |
                                              Deepgram        Agent LangGraph        Piper
                                               (STT)         (Gemini / Claude)   (TTS, local)
```

Un seul serveur Python (`server/app.py`, Flask) sert le widget (HTML/CSS/JS,
aucun build Node) **et** l'endpoint de signalisation WebRTC. Une fois la
connexion établie, l'audio circule directement en peer-to-peer entre le
navigateur et le pipeline Pipecat (`server/bot.py`) — donc la latence reste
basse. Tes clés API (Deepgram, Google/Anthropic) restent uniquement sur le
serveur ; la synthèse vocale (Piper) tourne en local, sans clé ni service
externe.

## Structure du projet

```
├── server/
│   ├── app.py                   # Serveur Flask : sert le widget + l'endpoint WebRTC (/api/offer)
│   ├── bot.py                   # Le pipeline Pipecat : STT → LLM → TTS
│   ├── langgraph_agent.py       # Construit l'agent LangGraph (Gemini ou Claude)
│   ├── langgraph_llm_service.py # Branche l'agent LangGraph dans le pipeline Pipecat
│   ├── cv_context.py            # ✏️ Ton CV — le seul fichier à personnaliser côté serveur
│   ├── .env.example             # Clés API à configurer
│   └── pyproject.toml
└── client/                      # Statique — HTML/CSS/JS, aucun build, servi tel quel par Flask
    ├── widget.html               # Le widget à intégrer sur ton vrai site
    └── src/
        ├── widget.js              # Logique du widget (bouton d'appel, transcription, minuteur)
        └── widget.css             # Design du widget
```

## 1. Prérequis

- Python 3.11+ et [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Pas besoin de Node — le widget est du HTML/CSS/JS statique, servi
  directement par Flask.
- Des clés API :
  - [Deepgram](https://console.deepgram.com/signup) — reconnaissance vocale
  - [Google AI Studio](https://aistudio.google.com/apikey) — le modèle de langage (Gemini), utilisé par défaut par l'agent LangGraph
  - [Anthropic](https://console.anthropic.com/) — alternative à Google pour l'agent LangGraph (`LLM_PROVIDER=anthropic`)
- Pas de clé pour la synthèse vocale : **Piper** tourne en local et télécharge
  son modèle de voix (~60 Mo) tout seul au premier lancement.

## 2. Configurer et lancer

```bash
cd server
uv sync
cp .env.example .env
```

Ouvre `.env` et remplis tes clés API.

Ouvre `cv_context.py` et remplace les `[placeholders]` par tes vraies
informations (nom, expérience, compétences, contact). C'est le seul fichier
à éditer pour changer ce que l'agent sait de toi.

Lance le serveur Flask (widget **et** endpoint WebRTC, sur le même port) :

```bash
uv run app.py
```

Ouvre http://localhost:7860 — c'est directement le widget (bouton d'appel
flottant, avatar animé, transcription, minuteur), prêt à être intégré sur
ton vrai site : copie `client/widget.html`, `client/src/widget.js` et
`client/src/widget.css` (le `<div id="voice-widget">`, le CSS, le script)
dans ton site existant, en gardant l'import map de `widget.html` (elle
charge le SDK Pipecat depuis un CDN — aucun build requis).

**Astuce debug** : `uv run bot.py -t webrtc` lance le pipeline seul avec
l'interface de test intégrée de Pipecat (logs d'événements bruts) — utile
pour isoler un problème de pipeline sans passer par le widget.

## 3. Déployer en production

Le serveur (`server/app.py`) doit tourner en continu quelque part — Fly.io,
Render, un VPS, ou tout hébergeur qui lance une app Flask.

- Configure `DEEPGRAM_API_KEY` et `GOOGLE_API_KEY` (ou `ANTHROPIC_API_KEY`
  selon `LLM_PROVIDER`) comme variables d'environnement — jamais en dur dans
  le code. Piper n'a pas besoin de clé, mais assure-toi que `server/piper_voices/`
  (le modèle de voix téléchargé) est présent ou accessible en écriture sur
  l'hébergeur.
- Lance `app.py` derrière un serveur WSGI de prod (ex. gunicorn) plutôt que
  le serveur de dev Flask.

## 4. Contrôler les coûts

- Une coupure automatique après 5 minutes est déjà activée
  (`MAX_CALL_SECONDS` dans `.env`) — ajuste selon tes besoins, ou mets 0
  pour désactiver.
- Deepgram et Google/Anthropic facturent à l'usage — surveille tes tableaux
  de bord respectifs. Piper (TTS) est local et gratuit, aucun coût récurrent.
- Envisage une limite de fréquence par IP sur ton serveur si le trafic
  devient un souci.

## 5. Personnaliser

- **Le CV / comportement de l'agent** : `server/cv_context.py`
- **La langue reconnue à l'oral** : `STT_LANGUAGE` dans `server/.env`
  (`ar-MA` = darija par défaut ; voir les codes supportés par Deepgram nova-3)
- **La voix Piper** : `PIPER_VOICE` dans `server/.env`
  ([liste des voix](https://github.com/rhasspy/piper/blob/master/VOICES.md))
- **Le modèle qui alimente l'agent LangGraph** : `LLM_PROVIDER` (`google` ou
  `anthropic`), `GOOGLE_MODEL` / `ANTHROPIC_MODEL` dans `server/.env`
- **L'agent LangGraph lui-même** (ajouter des tools, des étapes) :
  `server/langgraph_agent.py`
- **Le design du widget** : `client/src/widget.css`

## Pour aller plus loin

- [Documentation Pipecat](https://docs.pipecat.ai/)
- [Exemples Pipecat](https://github.com/pipecat-ai/pipecat-examples)
- `AGENTS.md` / `CLAUDE.md` à la racine du projet — générés par le CLI
  Pipecat, utiles si tu continues ce projet avec un assistant de code.
