from abc import ABC, abstractmethod
from typing import Dict, Any

class BaseTool(ABC):
    """
    Abstract Base Class for all Jarvis tools. Enforces schema definition
    and type checking.
    """
    @property
    @abstractmethod
    def name(self) -> str:
        """Name of the tool (must match function calling definitions)."""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """Detailed description of the tool parameters and capabilities."""
        pass

    @property
    @abstractmethod
    def parameters(self) -> Dict[str, Any]:
        """JSON Schema matching tool parameters for Gemini function schemas."""
        pass

    @abstractmethod
    async def execute(self, **kwargs) -> Any:
        """
        Executes the tool asynchronously.
        """
        pass
