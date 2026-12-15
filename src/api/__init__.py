"""ISR-Forge web API: a localhost FastAPI back end over the design engine. Never imports streamlit.

Run it (one process: the design queue lives in it; `src.api.server` makes Ctrl-C end open job streams):

    python -m src.api.server --host 127.0.0.1 --port 8000
"""
