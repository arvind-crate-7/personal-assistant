import sys
import os
import asyncio
import json

# Add backend/app to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "backend", "app")))

from services.search import search_service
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

async def main():
    print("Testing run_async_in_thread with web_search...")
    # Since Tavily might not find results or fallback is used, let's run a search
    try:
        res = run_async_in_thread(search_service.execute_web_search("weather in Delhi"))
        print("Search result snippet:", json.dumps(res)[:200])
    except Exception as e:
        print("Error during test:", e)

if __name__ == "__main__":
    asyncio.run(main())
