# JARVIS Frontend

React + TypeScript interface for the JARVIS FastAPI backend.

## Requirements
- Node.js 20.19+ or 22.12+
- npm
- JARVIS backend running locally

## Setup

From the repository root:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open http://localhost:5173.

The backend should be running at http://127.0.0.1:8000. Override it with `VITE_API_BASE_URL` in `.env` if needed.

## Included screens
- Chat and conversation history
- Per-response memory and document retrieval inspector
- Saved memory viewer and deletion
- Document upload/list/delete
- Tool execution history

## Production build

```powershell
npm run build
npm run preview
```

The frontend expects the API endpoints implemented in backend Phase 1–7.
