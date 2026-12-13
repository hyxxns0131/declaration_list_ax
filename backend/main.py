"""Vercel 백엔드 시작점(vercel.json services.backend.entrypoint = "main:app", 12/13). 담당: KHS

실제 앱은 app/main.py다. 로컬 실행은 그대로: cd backend && uvicorn app.main:app --reload --port 8000
"""

from app.main import app

__all__ = ["app"]
