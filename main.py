import os
import json
import logging
from fastapi import FastAPI, BackgroundTasks, WebSocket, WebSocketDisconnect, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from models import LoanApplication, WebSocketMessage, MessageType
from band_client import BandClient
from llm_engine import LLMEngine
from orchestrator import WorkflowOrchestrator

# Setup structured console telemetry logs
logging.basicConfig(level=logging.INFO, format='[%(asctime)s] [%(name)s] [%(levelname)s] %(message)s')
logger = logging.getLogger("MAIN_ENTRY")

app = FastAPI(title="Band Multi-Agent Workflow Core Matrix Engine")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# Find the absolute directory where this main.py file is saved locally
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Point directly to platform environment variables
llm = LLMEngine(api_key=os.getenv("GROQ_API_KEY", "mock_key"))
band = BandClient(api_key=os.getenv("BAND_DEVELOPER_KEY", None))
base_url=os.getenv("BAND_PLATFORM_BASE_URL", "https://api.band.ai")
orchestrator = WorkflowOrchestrator(llm, band)

active_sockets = []

async def live_websocket_forwarder(msg: WebSocketMessage):
    payload = json.dumps(msg.model_dump(), default=str)
    for ws in active_sockets:
        try:
            await ws.send_text(payload)
        except Exception:
            pass

orchestrator.register_ws_callback(live_websocket_forwarder)

class QueryPayload(BaseModel): 
    message: str

class DecisionPayload(BaseModel): 
    decision: str
    notes: str

@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=204)

@app.post("/api/applications")
async def process_application(application: LoanApplication, background_tasks: BackgroundTasks):
    background_tasks.add_task(orchestrator.start_workflow, application)
    generated_room = f"loan-{application.applicant_id[:8]}"
    return {"workflow_id": generated_room, "band_room_id": generated_room, "status": "processing"}

@app.post("/api/applications/{room_id}/underwriter")
async def query_cluster(room_id: str, payload: QueryPayload):
    ans = await orchestrator.handle_underwriter_message(room_id, payload.message)
    return {"response": ans, "band_message_id": "inline-msg"}

@app.post("/api/applications/{room_id}/decision")
async def wrap_decision(room_id: str, payload: DecisionPayload):
    dossier = await orchestrator.finalize_decision(room_id, payload.decision, payload.notes)
    return dossier

@app.websocket("/ws")
async def channel_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_sockets.append(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        active_sockets.remove(websocket)

@app.get("/", response_class=HTMLResponse)
async def view_portal():
    # Dynamically locate the UI dashboard relative to this file's folder position
    ui_path = os.path.join(BASE_DIR, "ui", "index.html")
    try:
        with open(ui_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read(), status_code=200)
    except FileNotFoundError:
        return HTMLResponse(
            content=f"<h3>UI Dashboard file not found. System searched at: <code>{ui_path}</code></h3>", 
            status_code=404
        )