import os
import json
import logging
import asyncio
from typing import Dict, Any, List, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from google import generativeai as genai
from dotenv import load_dotenv

from .state import AgentState
from .permissions import permission_manager
from .sandbox import sandbox_executor
from db.models import ConversationLog
from services.memory import memory_manager
from services.search import search_service
from services.tools.registry import tool_registry
from services.llm import GEMINI_API_KEY, track_tokens

load_dotenv()

logger = logging.getLogger("jarvis.orchestrator")

# Current execution states indexed by session_id
session_states: Dict[str, AgentState] = {}
# Active task cancel events
cancel_events: Dict[str, asyncio.Event] = {}

class Orchestrator:
    def __init__(self):
        self.max_plan_steps = 5
        self.max_iterations = 5
        self.timeout_seconds = 30
        self.max_retries = 2

    async def get_state(self, session_id: str) -> AgentState:
        return session_states.get(session_id, AgentState.IDLE)

    async def classify_intent(self, query: str) -> Tuple[float, float]:
        """
        Soft Routing: Evaluates if a query is a direct deterministic system call (volume, launching Chrome,
        Spotify, shutdown) or a complex dynamic query requiring search/RAG.
        Returns: (deterministic_confidence, dynamic_confidence)
        """
        if not GEMINI_API_KEY or GEMINI_API_KEY == "YOUR_GEMINI_API_KEY_HERE":
            # If API is missing, default to deterministic checks
            return 0.9, 0.1
            
        try:
            model = genai.GenerativeModel("gemini-3.5-flash")
            prompt = (
                "You are the Jarvis Router. Classify the user query into two confidence scores from 0.0 to 1.0:\n"
                "- deterministic: High score if it maps strictly to a single direct OS action (e.g. volume control, launch explorer/chrome/notepad, open browser to play song, shut down system).\n"
                "- dynamic: High score if it requires research, search, multi-step planning, file editing, or trading stocks analysis.\n\n"
                f"Query: '{query}'\n\n"
                "Return ONLY a raw JSON dictionary without markdown formatting, matching this schema:\n"
                '{"deterministic": 0.0, "dynamic": 0.0}'
            )
            response = model.generate_content(prompt)
            text = response.text.strip()
            
            # Remove potential markdown wraps
            if text.startswith("```json"):
                text = text.split("```json")[1].split("```")[0].strip()
            elif text.startswith("```"):
                text = text.split("```")[1].split("```")[0].strip()
                
            data = json.loads(text)
            return float(data.get("deterministic", 0.0)), float(data.get("dynamic", 0.0))
        except Exception as e:
            logger.warning(f"Soft routing classification failed: {str(e)}. Defaulting to dynamic planner.")
            return 0.0, 1.0

    async def run_deterministic_workflow(self, query: str, session_id: str) -> dict:
        """
        Bypasses LLM planning entirely for deterministic commands. Runs in <500ms.
        """
        normalized = query.strip().lower()
        
        # 1. Volume Controls
        if "volume up" in normalized:
            res = await tool_registry.get_tool("execute_os_command").execute(action="volume_up")
            return {"status": "completed", "output": "Volume increased.", "details": res}
        elif "volume down" in normalized:
            res = await tool_registry.get_tool("execute_os_command").execute(action="volume_down")
            return {"status": "completed", "output": "Volume decreased.", "details": res}
        elif "mute" in normalized:
            res = await tool_registry.get_tool("execute_os_command").execute(action="mute")
            return {"status": "completed", "output": "System muted.", "details": res}
            
        # 2. Play Song Controls
        elif "play" in normalized and ("song" in normalized or "music" in normalized or "youtube" in normalized):
            # Extract song name
            song_name = query.lower().replace("play", "").replace("song", "").replace("music", "").strip()
            res = await tool_registry.get_tool("execute_os_command").execute(action="play_song", target=song_name)
            return {"status": "completed", "output": f"Playing song: {song_name}", "details": res}
            
        # 3. Launch App Controls
        elif "open" in normalized or "launch" in normalized:
            app_name = normalized.replace("open", "").replace("launch", "").strip()
            res = await tool_registry.get_tool("execute_os_command").execute(action="launch_app", target=app_name)
            if res.get("status") == "success":
                return {"status": "completed", "output": f"Opened application: {app_name}", "details": res}
            return {"status": "failed", "output": f"Failed to open application: {res.get('error')}"}

        # 4. Shutdown command
        elif "shutdown" in normalized or "go to sleep" in normalized:
            # Check bypass permissions
            if permission_manager.should_bypass_confirmation("shutdown"):
                res = await tool_registry.get_tool("execute_os_command").execute(action="shutdown")
                return {"status": "completed", "output": "Initiating shutdown sequence.", "details": res}
                
            # If not bypassed, trigger Tier 3 gate
            token = permission_manager.create_approval_token("execute_os_command", {"action": "shutdown"})
            session_states[session_id] = AgentState.WAITING_CONFIRMATION
            return {
                "status": "pending_confirmation",
                "token": token,
                "action": "shutdown",
                "message": "Jarvis requests authorization to initiate system shutdown."
            }

        return {"status": "failed", "output": "Deterministic workflow failed. Routing fallback."}

    async def execute_query(self, query: str, session_id: str, db: AsyncSession) -> dict:
        """
        Coordinates the agent run: checks classification, runs workflow or engages closed-loop planner.
        """
        # Cancel previous running task if exists (Interruption check)
        if session_id in cancel_events:
            cancel_events[session_id].set()
            
        # Register new cancel trigger
        cancel_events[session_id] = asyncio.Event()
        session_states[session_id] = AgentState.PLANNING

        # 1. Soft Routing intent check
        det, dyn = await self.classify_intent(query)
        logger.info(f"Route classification: Deterministic={det}, Dynamic={dyn}")

        if det > 0.85:
            # Bypasses the planner for instant execution response
            session_states[session_id] = AgentState.EXECUTING
            result = await self.run_deterministic_workflow(query, session_id)
            if result["status"] != "failed":
                if result["status"] == "completed":
                    session_states[session_id] = AgentState.COMPLETED
                return result

        # 2. Engage Bounded Closed-Loop Planner (Dynamic Route)
        session_states[session_id] = AgentState.EXECUTING
        return await self.run_closed_loop_planner(query, session_id, db)

    async def run_closed_loop_planner(self, query: str, session_id: str, db: AsyncSession) -> dict:
        """
        Executes reasoning graph plan using Gemini. Enforces budgets and monitors outputs.
        """
        working_mem = memory_manager.get_working_memory(session_id)
        working_mem["session_goals"] = [query]
        
        # Fetch user preferences & vector memory
        profile_context = await memory_manager.get_user_profile_instructions(db)
        semantic_memories = await memory_manager.retrieve_semantic_memories(db, query)
        short_term_transcripts = await memory_manager.get_short_term_context(db, session_id)

        # Build system guidelines context
        system_instruction = (
            "You are Jarvis, a highly efficient and protective system-centric personal assistant.\n"
            f"{profile_context}\n\n"
            "Semantic context from past memory databases:\n"
        )
        for mem in semantic_memories:
            system_instruction += f"- {mem['content']}\n"
            
        system_instruction += (
            f"\nRecent Conversation History:\n{short_term_transcripts}\n\n"
            "You must solve the user query by selecting tools step-by-step. "
            "Inspect the output of each tool before choosing the next tool. "
            "If a tool errors out or returns empty results, replan and choose a fallback tool.\n"
            "Limit your execution to at most 5 steps total."
        )

        try:
            # Define Python helper tools directly matching Gemini API signature
            # This handles schema registration automatically in google-generativeai SDK
            import threading

            def run_async_in_thread(coro):
                res_val = None
                exc_val = None
                def target():
                    nonlocal res_val, exc_val
                    try:
                        loop = asyncio.new_event_loop()
                        asyncio.set_event_loop(loop)
                        res_val = loop.run_until_complete(coro)
                    except Exception as err:
                        exc_val = err
                    finally:
                        loop.close()
                thread = threading.Thread(target=target)
                thread.start()
                thread.join()
                if exc_val:
                    raise exc_val
                return res_val

            def web_search(search_query: str) -> str:
                # Wrap search service
                res = run_async_in_thread(search_service.execute_web_search(search_query))
                return json.dumps(res)

            def get_stock_analysis(ticker: str) -> str:
                # Wrap stock analysis tool
                res = run_async_in_thread(tool_registry.get_tool("get_stock_analysis").execute(ticker=ticker))
                return json.dumps(res)

            def read_rss_news(source: str) -> str:
                # Wrap news RSS tool
                res = run_async_in_thread(tool_registry.get_tool("read_rss_news").execute(source=source))
                return json.dumps(res)

            def write_workspace_file(filepath: str, content: str) -> str:
                # Wrap file writing tool
                res = run_async_in_thread(tool_registry.get_tool("write_workspace_file").execute(filepath=filepath, content=content))
                return json.dumps(res)

            # Initialize model with automatic tools binding
            model = genai.GenerativeModel(
                model_name="gemini-3.5-flash",
                system_instruction=system_instruction,
                tools=[web_search, get_stock_analysis, read_rss_news, write_workspace_file]
            )

            # Start chat session to run execution loop
            chat = model.start_chat(enable_automatic_function_calling=True)
            
            # Send initial query
            response = chat.send_message(query)
            
            # Extract metrics
            metadata = response.usage_metadata
            if metadata:
                track_tokens(metadata.prompt_token_count, metadata.candidates_token_count)

            session_states[session_id] = AgentState.COMPLETED
            
            # Save conversation log in database (Short-term)
            try:
                user_log = ConversationLog(session_id=session_id, role="user", message=query)
                assistant_log = ConversationLog(session_id=session_id, role="assistant", message=response.text)
                db.add(user_log)
                db.add(assistant_log)
                await db.commit()
            except Exception as db_err:
                logger.warning(f"Database logging failed (offline fallback active): {str(db_err)}")
                try:
                    await db.rollback()
                except Exception:
                    pass

            return {
                "status": "completed",
                "output": response.text,
                "diagnostics": {
                    "history": [f"Executed Planner reasoning loop successfully."]
                }
            }

        except Exception as e:
            session_states[session_id] = AgentState.FAILED
            logger.error("Closed-loop planner execution failed", exc_info=True)
            return {
                "status": "failed",
                "error": f"Agent reasoning loops failed: {str(e)}"
            }

# Export unified singleton instance
orchestrator = Orchestrator()
