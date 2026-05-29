import uuid
import logging
from typing import Set, Dict

logger = logging.getLogger("jarvis.permissions")

class PermissionManager:
    def __init__(self):
        # Allowlisted Tier 3 actions configured for bypass ("Always allow" check)
        self.approved_bypass_actions: Set[str] = set()
        
        # Pending approval tokens database mapping token -> command payload
        self.pending_approvals: Dict[str, dict] = {}

    def classify_action(self, tool_name: str, params: dict) -> int:
        """
        Classifies tool execution actions into security tiers:
        - Tier 1 (Safe): Search, stock market research, RSS news.
        - Tier 2 (Medium): File writes, code editing (within workspace).
        - Tier 3 (High-Risk): OS shutdown, browser execution, shell script run.
        """
        if tool_name in ["web_search", "get_stock_analysis", "read_rss_news"]:
            return 1
        elif tool_name in ["write_workspace_file", "edit_workspace_file"]:
            return 2
        elif tool_name in ["shutdown_pc", "run_terminal_command", "play_song_automation"]:
            return 3
        return 3 # Default to safe default (High-Risk) for unknown tools

    def should_bypass_confirmation(self, command_str: str) -> bool:
        """
        Checks if the user has opted to "always allow" this specific command.
        """
        # Strip whitespaces and lower case for clean parsing match
        normalized = command_str.strip().lower()
        return normalized in self.approved_bypass_actions

    def register_bypass_action(self, command_str: str):
        """
        Registers a command string to skip confirmation gates in the future.
        """
        normalized = command_str.strip().lower()
        self.approved_bypass_actions.add(normalized)
        logger.info(f"Command bypass registered: '{normalized}' is now allowlisted.")

    def create_approval_token(self, tool_name: str, params: dict) -> str:
        """
        Creates a single-use token mapping to a suspended Tier 3 task execution.
        """
        token = f"SYS-APP-{uuid.uuid4().hex[:6].upper()}"
        self.pending_approvals[token] = {
            "tool_name": tool_name,
            "params": params,
            "timestamp": uuid.uuid4().time # Unique tracker
        }
        return token

    def verify_and_claim_token(self, token: str) -> dict:
        """
        Validates approval token and consumes it (single-use constraint).
        Returns the command execution payload if valid, otherwise raises KeyError.
        """
        if token in self.pending_approvals:
            # Consume and delete token immediately (prevent reuse attacks)
            return self.pending_approvals.pop(token)
        raise KeyError("Invalid or expired verification approval token.")

# Export unified singleton instance
permission_manager = PermissionManager()
