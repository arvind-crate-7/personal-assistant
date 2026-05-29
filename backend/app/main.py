import os
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from contextlib import asynccontextmanager

from db.database import init_db, get_db
from services.redis_cache import redis_cache
from core.orchestrator import orchestrator, session_states
from core.state import AgentState
from core.permissions import permission_manager
from services.tools.registry import tool_registry
from services.llm import get_token_diagnostics

# Configure Logger logs
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("jarvis.main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Handles startup database bootstrapping and cache handshakes.
    """
    logger.info("Initializing Jarvis local server...")
    try:
        # Initialize SQLite/Postgres schemas and vector extension
        await init_db()
        # Initialize Redis client connection
        await redis_cache.connect()
    except Exception as e:
        logger.error(f"Startup bootstrap failures: {str(e)}")
    yield
    logger.info("Stopping Jarvis local server...")

app = FastAPI(
    title="Jarvis Personal Assistant Core",
    description="Production-Grade System-Centric Agent Server",
    lifespan=lifespan
)

# Enable CORS for local react client dashboard accesses
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # Allow mobile / desktop connections
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ChatQuery(BaseModel):
    message: str
    session_id: str

class ConfirmAction(BaseModel):
    token: str
    approve: bool
    always_allow: bool = False

@app.get("/api/state")
async def get_agent_state(session_id: str):
    """
    State Sync Disconnect Endpoint. Allows client HUD to restore its status
    view state after a WebSocket dropout.
    """
    state = await orchestrator.get_state(session_id)
    return {"session_id": session_id, "state": state}

@app.post("/api/chat")
async def chat_endpoint(query: ChatQuery, db: AsyncSession = Depends(get_db)):
    """
    REST chat endpoint to send requests synchronously.
    """
    try:
        res = await orchestrator.execute_query(query.message, query.session_id, db)
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/confirm")
async def confirm_action_endpoint(payload: ConfirmAction, db: AsyncSession = Depends(get_db)):
    """
    REST endpoint to approve or deny Tier 3 high-risk actions.
    Claims confirmation token and resumes execution safely.
    """
    try:
        token = payload.token
        approve = payload.approve
        
        if not approve:
            # Revert token and set state back to IDLE
            if token in permission_manager.pending_approvals:
                del permission_manager.pending_approvals[token]
            return {"status": "rejected", "message": "Action aborted by user."}

        # Claim the pending tool parameters
        action_data = permission_manager.verify_and_claim_token(token)
        tool_name = action_data["tool_name"]
        params = action_data["params"]
        
        # If user checked 'always allow', register bypass check
        if payload.always_allow and tool_name == "execute_os_command":
            cmd_action = params.get("action", "")
            if cmd_action:
                permission_manager.register_bypass_action(cmd_action)

        # Run the tool
        tool = tool_registry.get_tool(tool_name)
        if not tool:
            raise HTTPException(status_code=400, detail="Tool not found in registry.")

        result = await tool.execute(**params)
        return {"status": "success", "output": result}

    except KeyError:
        raise HTTPException(status_code=400, detail="Invalid, claimed, or expired approval token.")
    except Exception as e:
        logger.error(f"Action execution error on confirmation: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/diagnostics")
async def get_diagnostics():
    """
    Observability Endpoint. Returns active diagnostics metric logs.
    """
    metrics = get_token_diagnostics()
    return {
        "status": "active",
        "tokens": metrics,
        "active_sessions": list(session_states.keys())
    }

# Track active WebSocket connections
class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}

    async def connect(self, session_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[session_id] = websocket

    def disconnect(self, session_id: str):
        if session_id in self.active_connections:
            del self.active_connections[session_id]

    async def send_json(self, session_id: str, message: dict):
        if session_id in self.active_connections:
            await self.active_connections[session_id].send_json(message)

manager = ConnectionManager()

@app.websocket("/ws/chat/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str, db: AsyncSession = Depends(get_db)):
    """
    WebSocket connection endpoint allowing real-time chat input, streaming
    state broadcasts, and pending permissions checks directly to HUD.
    """
    await manager.connect(session_id, websocket)
    logger.info(f"WebSocket client connected: {session_id}")
    
    # Broadcast initial IDLE state
    await manager.send_json(session_id, {"type": "state", "state": AgentState.IDLE})

    try:
        while True:
            # Await client query
            data = await websocket.receive_json()
            user_msg = data.get("message", "")
            
            if not user_msg:
                continue

            # Update state to planning and broadcast
            await manager.send_json(session_id, {"type": "state", "state": AgentState.PLANNING})
            
            # Execute query using orchestrator core
            res = await orchestrator.execute_query(user_msg, session_id, db)
            
            # Check response outcomes
            if res.get("status") == "pending_confirmation":
                # High-risk action suspended. Send verification alert token to screen client.
                await manager.send_json(session_id, {
                    "type": "state",
                    "state": AgentState.WAITING_CONFIRMATION,
                    "token": res.get("token"),
                    "action": res.get("action"),
                    "message": res.get("message")
                })
            elif res.get("status") == "completed":
                # Task finished successfully. Send text result and diagnostic info.
                await manager.send_json(session_id, {
                    "type": "response",
                    "state": AgentState.COMPLETED,
                    "output": res.get("output"),
                    "diagnostics": res.get("diagnostics", {})
                })
                # Set back to IDLE
                await manager.send_json(session_id, {"type": "state", "state": AgentState.IDLE})
            else:
                # Failed result
                await manager.send_json(session_id, {
                    "type": "error",
                    "state": AgentState.FAILED,
                    "error": res.get("error", "An unknown error occurred during execution.")
                })
                await manager.send_json(session_id, {"type": "state", "state": AgentState.IDLE})

    except WebSocketDisconnect:
        manager.disconnect(session_id)
        logger.info(f"WebSocket client disconnected: {session_id}")
    except Exception as e:
        logger.error(f"WebSocket execution error: {str(e)}")
        manager.disconnect(session_id)

# Mount the static frontend UI dashboard at the root URL
app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")

