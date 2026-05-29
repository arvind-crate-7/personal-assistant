import sys
import os

# Add backend/app to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "backend", "app")))

from fastapi.testclient import TestClient
from main import app

def test_websocket():
    client = TestClient(app)
    print("Connecting to websocket...")
    with client.websocket_connect("/ws/chat/test_session_ws") as websocket:
        print("Connected! Initial state:")
        data = websocket.receive_json()
        print(data)
        
        print("Sending message requesting search...")
        websocket.send_json({"message": "search the web for today's weather in Mumbai"})
        
        # Receive planning state
        data = websocket.receive_json()
        print("Received response:", data)
        
        # Receive result or error
        data = websocket.receive_json()
        print("Received response:", data)

if __name__ == "__main__":
    try:
        test_websocket()
    except Exception as e:
        import traceback
        traceback.print_exc()
