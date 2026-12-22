#!/usr/bin/env python
"""
Entry point for the Dossier RAG application.
Run with: python run.py
Or: uvicorn run:app --reload
"""

import uvicorn
from app.core.config import settings
from app.core.security import check_bind_is_safe
from app.main import app

if __name__ == "__main__":
    check_bind_is_safe(settings.api_host)
    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=True,
    )