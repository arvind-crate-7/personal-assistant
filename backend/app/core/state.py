from enum import Enum

class AgentState(str, Enum):
    """
    Explicit lifecycle states for the Jarvis Orchestrator.
    Used to keep client UI and execution tracking in sync.
    """
    IDLE = "IDLE"
    PLANNING = "PLANNING"
    EXECUTING = "EXECUTING"
    WAITING_CONFIRMATION = "WAITING_CONFIRMATION"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
