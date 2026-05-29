import os
import logging
from typing import Dict, Any, List
from .base import BaseTool
from .stocks import StockAnalysisTool
from .news import NewsTool
from .os_control import OSControlTool
from core.sandbox import sandbox_executor

logger = logging.getLogger("jarvis.tools.registry")

class FileWriteTool(BaseTool):
    """
    Safe file writing tool restricted to the workspace.
    """
    @property
    def name(self) -> str:
        return "write_workspace_file"

    @property
    def description(self) -> str:
        return (
            "Creates or updates a file inside the local workspace folder with specific text content."
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "filepath": {
                    "type": "string",
                    "description": "Relative file path inside workspace (e.g. 'notes.txt')."
                },
                "content": {
                    "type": "string",
                    "description": "The exact text content to write to the file."
                }
            },
            "required": ["filepath", "content"]
        }

    async def execute(self, **kwargs) -> Dict[str, Any]:
        filepath = kwargs.get("filepath", "").strip()
        content = kwargs.get("content", "")
        if not filepath:
            return {"status": "failed", "error": "No file path provided."}

        # Safe backup snapshot before file edit (Tier 2 execution)
        sandbox_executor.create_file_backup(filepath)

        try:
            target_path = os.path.abspath(os.path.join(sandbox_executor.workspace_dir, filepath))
            if not target_path.startswith(sandbox_executor.workspace_dir):
                return {"status": "failed", "error": "Access Denied: Path outside workspace bounds."}

            with open(target_path, "w", encoding="utf-8") as f:
                f.write(content)
            
            return {
                "status": "success",
                "message": f"Successfully wrote content to file: '{filepath}'."
            }
        except Exception as e:
            return {"status": "failed", "error": f"File writing failed: {str(e)}"}

class ToolRegistry:
    def __init__(self):
        self.tools: Dict[str, BaseTool] = {}
        self.register(StockAnalysisTool())
        self.register(NewsTool())
        self.register(OSControlTool())
        self.register(FileWriteTool())

    def register(self, tool: BaseTool):
        self.tools[tool.name] = tool
        logger.info(f"Registered tool: '{tool.name}'")

    def get_tool(self, name: str) -> BaseTool:
        return self.tools.get(name)

    def list_tools_schema(self) -> List[Dict[str, Any]]:
        """
        Formats schemas of all registered tools for the Gemini function definitions.
        """
        schemas = []
        for name, tool in self.tools.items():
            schemas.append({
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters
            })
        return schemas

# Export unified singleton instance
tool_registry = ToolRegistry()
