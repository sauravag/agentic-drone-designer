"""ISR-Forge web API: a localhost FastAPI back end over the design engine. Never imports streamlit.

Run it (one worker: the design queue lives in this process):

    python -m uvicorn src.api.app:app --host 127.0.0.1 --port 8000 --workers 1
"""
