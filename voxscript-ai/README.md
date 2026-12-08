# VoxScript AI

> Real-Time Multilingual Speech-to-Text SaaS Platform

VoxScript AI lets users speak naturally in English, Hindi, or mixed Hinglish and see their words transcribed live. Transcriptions are saved per user, fully searchable, and editable.

---

## Features

- Real-time multilingual transcription (English / Hindi / Hinglish)
- Partial and final transcript events via WebSocket
- JWT-authenticated user accounts
- Full CRUD transcription history with search, filter, and pagination
- Dashboard with live statistics
- Responsive SaaS UI (dark navy + violet palette)

## Technology Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Next.js 14, TypeScript, Tailwind CSS, shadcn/ui, Zustand, TanStack Query |
| Backend | Python 3.12, FastAPI, Pydantic v2, Motor (async MongoDB) |
| Database | MongoDB Atlas |
| AI | Google Gemini Live API |
| Auth | JWT, Argon2 password hashing |
| Deployment | Vercel (frontend), Render (backend), MongoDB Atlas (DB) |

## Architecture

```
Browser
  │  REST (HTTPS)          WebSocket (WSS)
  ▼                              ▼
Next.js ──────────────────► FastAPI
                                 │
                    ┌────────────┴────────────┐
                    │                         │
               MongoDB Atlas          Gemini Live API
               (Motor async)          (audio → transcript)
```

## Quick Start

### Prerequisites

- Python 3.12+
- Node.js 20+
- MongoDB Atlas cluster (free tier works)
- Google Gemini API key

### Backend

```bash
cd backend
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env          # fill in values
uvicorn main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
cp .env.local.example .env.local   # fill in values
npm run dev
```

## Environment Variables

### Backend (`backend/.env`)

| Variable | Description |
|----------|-------------|
| `MONGODB_URL` | MongoDB Atlas connection string |
| `MONGODB_DB_NAME` | Database name (default: `voxscript`) |
| `JWT_SECRET_KEY` | Random 32+ character secret |
| `JWT_ALGORITHM` | `HS256` |
| `JWT_EXPIRE_MINUTES` | Access token lifetime (default: `60`) |
| `GEMINI_API_KEY` | Google AI Studio API key |
| `CORS_ORIGINS` | Comma-separated allowed origins |
| `ENVIRONMENT` | `development` or `production` |

### Frontend (`frontend/.env.local`)

| Variable | Description |
|----------|-------------|
| `NEXT_PUBLIC_API_URL` | Backend base URL (e.g. `http://localhost:8000`) |
| `NEXT_PUBLIC_WS_URL` | WebSocket base URL (e.g. `ws://localhost:8000`) |

## MongoDB Atlas Setup

1. Create a free cluster at [mongodb.com/atlas](https://mongodb.com/atlas).
2. Create a database user with read/write access.
3. Allow your IP (or `0.0.0.0/0` for Render).
4. Copy the connection string into `MONGODB_URL`.

## Gemini API Setup

1. Visit [aistudio.google.com](https://aistudio.google.com) and generate an API key.
2. Add it as `GEMINI_API_KEY` in `backend/.env`.

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/auth/register` | Register a new user |
| POST | `/api/auth/login` | Log in, receive JWT |
| GET | `/api/auth/me` | Current user profile |
| POST | `/api/transcriptions` | Save a transcription |
| GET | `/api/transcriptions` | List user transcriptions |
| GET | `/api/transcriptions/{id}` | Get single transcription |
| PUT | `/api/transcriptions/{id}` | Update transcription |
| DELETE | `/api/transcriptions/{id}` | Delete transcription |
| GET | `/api/dashboard/stats` | Dashboard statistics |
| GET | `/health` | Health check |
| WS | `/ws/transcribe` | Live audio stream |

Full interactive docs: `http://localhost:8000/docs`

## Deployment

### Render (Backend)

1. Connect your GitHub repo.
2. Set build command: `pip install -r requirements.txt`
3. Set start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
4. Add all environment variables from `.env.example`.

### Vercel (Frontend)

1. Import the `frontend/` folder.
2. Set `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_WS_URL` to your Render URL.

## Security Considerations

- Passwords hashed with Argon2id.
- JWTs signed with HS256; short expiry + refresh pattern.
- API keys live exclusively on the backend.
- Audio streams are forwarded to Gemini and not stored permanently.
- Transcription content is stored in MongoDB Atlas (encryption at rest enabled on M10+ clusters; free-tier clusters use volume-level encryption on AWS).
- Audio is processed by Google's Gemini API — review Google's [data usage policy](https://ai.google.dev/gemini-api/terms) for compliance requirements.

## Future Improvements

- Refresh token rotation
- Speaker diarization
- Export to PDF / DOCX
- Team workspaces
- Custom vocabulary
- Whisper self-hosted fallback
- MySQL migration via SQLAlchemy repositories
