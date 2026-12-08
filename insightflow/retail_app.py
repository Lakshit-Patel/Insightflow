"""Standalone dashboard API; Gemini credentials are not required."""
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pathlib import Path
from .retail import dashboard
from .config import DATABASE_PATH
app=FastAPI(title="InsightFlow Retail")
@app.get("/",response_class=HTMLResponse)
def home():
    return (Path(__file__).parent/"retail_dashboard.html").read_text(encoding="utf-8")
@app.get("/api/retail")
def metrics(start: str="2016-01-01",end: str="2019-01-01",state: str=""):
    try: return dashboard(db=DATABASE_PATH,start=start,end=end,state=state)
    except ValueError as e: raise HTTPException(400,detail=str(e))
