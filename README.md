# GapFinder AI

## Live deployment

- Frontend: https://frontend-eosin-one-oo5uk9tg4y.vercel.app
- Backend API: https://gapfinder-ai-api-t260.onrender.com
- API documentation: https://gapfinder-ai-api-t260.onrender.com/docs

## Run the application

Open two PowerShell terminals.

### Backend

```powershell
cd C:\Users\user\OneDrive\Desktop\GapFinder-AI\backend
..\.venv\Scripts\Activate.ps1
uvicorn main:app --host 127.0.0.1 --port 8001
```

Swagger: `http://127.0.0.1:8001/docs`

### Frontend

```powershell
cd C:\Users\user\OneDrive\Desktop\GapFinder-AI\frontend
python -m http.server 5173
```

Open `http://127.0.0.1:5173`.

## Demo account

- Email: `student@demo.com`
- Password: `demo123`

Configure `GEMINI_API_KEY` in `backend/.env`. `GEMINI_MODEL` is optional.
