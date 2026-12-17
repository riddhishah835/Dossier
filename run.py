#!/usr/bin/env python
"""
Entry point for the Dossier RAG application.
Run with: python run.py
Or: uvicorn run:app --reload
"""

import uvicorn
from app.main import app

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )