import os
import sys
import logging
import webbrowser
from typing import Dict, Any
from .base import BaseTool
from core.sandbox import sandbox_executor

logger = logging.getLogger("jarvis.tools.os")

class OSControlTool(BaseTool):
    @property
    def name(self) -> str:
        return "execute_os_command"

    @property
    def description(self) -> str:
        return (
            "Automates local OS actions on Windows: adjusting volume, "
            "playing songs via browser, launching apps (Chrome, VS Code), "
            "or shutting down the computer safely."
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["volume_up", "volume_down", "mute", "play_song", "launch_app", "shutdown"],
                    "description": "The OS automation action to perform."
                },
                "target": {
                    "type": "string",
                    "description": "Specific app name (e.g. 'chrome', 'vscode') or song title to play."
                }
            },
            "required": ["action"]
        }

    async def execute(self, **kwargs) -> Dict[str, Any]:
        action = kwargs.get("action", "").strip().lower()
        target = kwargs.get("target", "").strip()

        if action == "play_song":
            if not target:
                return {"status": "failed", "error": "No song title provided."}
            try:
                # Open default web browser searching for the song on YouTube
                search_query = f"https://www.youtube.com/results?search_query={target}"
                webbrowser.open(search_query)
                return {
                    "status": "success",
                    "message": f"Opened default browser to play: '{target}' on YouTube."
                }
            except Exception as e:
                return {"status": "failed", "error": f"Failed to play song: {str(e)}"}

        elif action == "launch_app":
            if not target:
                return {"status": "failed", "error": "No application target provided."}
            
            # Map application short names to paths
            app_map = {
                "chrome": "start chrome",
                "vscode": "code .",
                "notepad": "notepad",
                "explorer": "explorer ."
            }
            
            normalized_target = target.lower().replace(" ", "")
            if normalized_target in app_map:
                cmd = app_map[normalized_target]
                result = sandbox_executor.safe_execute_shell(cmd)
                return result
            else:
                return {
                    "status": "failed",
                    "error": f"Application '{target}' is not in the safe allowlisted applications index."
                }

        elif action in ["volume_up", "volume_down", "mute"]:
            # Volume control via Windows PowerShell commands safely
            vol_cmd = ""
            if action == "volume_up":
                vol_cmd = "powershell -Command (New-Object -ComObject WScript.Shell).SendKeys([char]175)"
            elif action == "volume_down":
                vol_cmd = "powershell -Command (New-Object -ComObject WScript.Shell).SendKeys([char]174)"
            elif action == "mute":
                vol_cmd = "powershell -Command (New-Object -ComObject WScript.Shell).SendKeys([char]173)"

            if vol_cmd:
                result = sandbox_executor.safe_execute_shell(vol_cmd)
                return result

        elif action == "shutdown":
            # This is a Tier 3 action. Shutdown PC with a 15-second grace window.
            try:
                # Executes shutdown command on Windows OS safely
                logger.warning("Initiating local OS shutdown command...")
                # Note: Windows cmd for shutdown is: shutdown /s /t 15
                os.system("shutdown /s /t 15")
                return {
                    "status": "success",
                    "message": "Shutdown signal dispatched. System will shut down in 15 seconds. Run 'shutdown /a' to abort."
                }
            except Exception as e:
                return {"status": "failed", "error": f"Failed to initiate shutdown: {str(e)}"}

        return {"status": "failed", "error": f"Unknown OS automation action: {action}"}
