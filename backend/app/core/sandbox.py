import os
import shlex
import shutil
import subprocess
import logging
from typing import List, Dict

logger = logging.getLogger("jarvis.sandbox")

class SandboxExecutor:
    def __init__(self, workspace_dir: str = "./workspace", backup_dir: str = "./backups"):
        self.workspace_dir = os.path.abspath(workspace_dir)
        self.backup_dir = os.path.abspath(backup_dir)
        
        # Ensure directories exist
        os.makedirs(self.workspace_dir, exist_ok=True)
        os.makedirs(self.backup_dir, exist_ok=True)

        # Rigidly allowlisted base binaries for system safety
        self.allowed_commands = {
            "git", "python", "pip", "echo", "mkdir", 
            "explorer", "ping", "tasklist", "cmd", "powershell"
        }

    def safe_execute_shell(self, user_command: str) -> Dict[str, str]:
        """
        Sanitizes command parameters and executes them without shell=True to avoid injection.
        """
        try:
            tokens: List[str] = shlex.split(user_command)
        except ValueError as e:
            return {"status": "failed", "error": f"Invalid shell syntax: {str(e)}"}

        if not tokens:
            return {"status": "failed", "error": "Empty command"}

        base_binary = tokens[0]

        # Enforce Allowlist check
        if base_binary not in self.allowed_commands:
            return {
                "status": "failed",
                "error": f"Command '{base_binary}' is barred by Tier 3 Security Boundaries."
            }

        # Subprocess execution using shell=False, mapping to workspace directory
        try:
            result = subprocess.run(
                tokens,
                cwd=self.workspace_dir,
                capture_output=True,
                text=True,
                timeout=30, # MAX_RUNTIME constraint
            )
            if result.returncode == 0:
                return {"status": "success", "stdout": result.stdout}
            else:
                return {"status": "failed", "error": result.stderr or result.stdout}
        except subprocess.TimeoutExpired:
            return {"status": "failed", "error": "Execution timed out (MAX_RUNTIME=30s)"}
        except Exception as e:
            return {"status": "failed", "error": str(e)}

    def create_file_backup(self, filepath: str) -> bool:
        """
        Tier 2 Pre-execution snapshot. Saves a copy of the target file in backup_dir
        before any writing or modification occurs.
        """
        try:
            absolute_path = os.path.abspath(os.path.join(self.workspace_dir, filepath))
            
            # Enforce path sandboxing
            if not absolute_path.startswith(self.workspace_dir):
                logger.warning(f"Backup failed: Path {filepath} lies outside sandbox workspace.")
                return False

            if os.path.exists(absolute_path):
                rel_path = os.path.relpath(absolute_path, self.workspace_dir)
                backup_target = os.path.join(self.backup_dir, rel_path)
                os.makedirs(os.path.dirname(backup_target), exist_ok=True)
                shutil.copy2(absolute_path, backup_target)
                logger.info(f"Snapshot created: {filepath} backed up successfully.")
                return True
        except Exception as e:
            logger.error(f"Failed to create file backup: {str(e)}")
        return False

    def rollback_file(self, filepath: str) -> bool:
        """
        Restores a file from its latest snapshot in the backup directory.
        """
        try:
            absolute_path = os.path.abspath(os.path.join(self.workspace_dir, filepath))
            
            # Enforce path sandboxing
            if not absolute_path.startswith(self.workspace_dir):
                logger.warning(f"Rollback failed: Path {filepath} lies outside sandbox workspace.")
                return False

            rel_path = os.path.relpath(absolute_path, self.workspace_dir)
            backup_source = os.path.join(self.backup_dir, rel_path)

            if os.path.exists(backup_source):
                shutil.copy2(backup_source, absolute_path)
                logger.info(f"Rollback completed: {filepath} successfully reverted.")
                return True
            else:
                logger.warning(f"No backup snapshot found for {filepath}.")
        except Exception as e:
            logger.error(f"Rollback execution failed: {str(e)}")
        return False

# Export unified instance pointing to default paths
sandbox_executor = SandboxExecutor()
