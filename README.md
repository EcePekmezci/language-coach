# Language Coach

<p align="center">
  <img src="assets/mascot-cutout.png" width="180" alt="Language Coach rocket-cat mascot">
</p>

<p align="center"><strong>A friendly, voice-first language coach for focused speaking practice.</strong></p>

Language Coach starts real conversations, guides a topic at your chosen level, gently corrects mistakes, and suggests more natural ways to speak. It is built as a local FastAPI application with a responsive vanilla JavaScript interface.

## Screenshots

| Choose a session | Track your momentum |
| --- | --- |
| ![Language and level selection](assets/screenshots/start-screen.png) | ![Progress dashboard](assets/screenshots/progress-dashboard.png) |

## Highlights

- Voice conversations powered by **GPT-Live 1.1** over WebRTC
- Six target languages: English, German, Spanish, French, Italian, and Portuguese
- Beginner, Intermediate, and Advanced coaching modes
- Live captions, coach voice controls, and manual recording control
- Natural corrections, concise explanations, and native-like phrasing tips
- End-of-session mistakes, level-aware flashcards, and saved vocabulary
- Daily speaking challenges, practice streaks, and a progress dashboard
- Responsive layout for desktop, tablet, and mobile

## Stack

- Python + FastAPI
- Plain HTML, CSS, and JavaScript
- OpenAI GPT-Live 1.1 for the live conversation
- OpenAI Responses API with Structured Outputs for learning summaries

## Run locally

```bash
git clone https://github.com/EcePekmezci/language-coach.git
cd language-coach

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Add OPENAI_API_KEY to .env

uvicorn main:app --reload
```

Open [http://localhost:8000](http://localhost:8000) in Chrome, choose a language and level, then start a session.

## Security

`OPENAI_API_KEY` is read only by the backend from `.env`. It is never committed, logged, or exposed to the browser. The application uses a server-owned WebRTC session setup for GPT-Live.

## Browser checks

Allow microphone access in Chrome, then verify microphone recording, coach audio, live captions, and the end-of-session summary in a real conversation.
