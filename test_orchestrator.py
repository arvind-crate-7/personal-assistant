import sys
import os
import asyncio

# Add backend/app to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "backend", "app")))

from core.orchestrator import orchestrator
from db.database import async_session

async def test():
    print("Testing orchestrator execute_query...")
    async with async_session() as db:
        try:
            res = await orchestrator.execute_query("hi Jarvis how are you", "test_session", db)
            print("Orchestrator result:", res)
        except Exception as e:
            import traceback
            traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test())
