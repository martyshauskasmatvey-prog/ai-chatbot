@echo off
setlocal
set ROOT=%~dp0
start "ai-chatbot-api" cmd /k "cd /d \"%ROOT%backend\" && (if not exist .venv python -m venv .venv) && call .venv\Scripts\activate && pip install -r requirements.txt && python -m app.run --api"
start "ai-chatbot-web" cmd /k "cd /d \"%ROOT%frontend\" && npm install && npm run dev"
echo Started:
echo   API: http://127.0.0.1:8000/docs
echo   Web: http://127.0.0.1:5173
echo (Two terminal windows were opened.)
