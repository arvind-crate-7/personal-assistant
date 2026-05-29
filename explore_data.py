import sys
import os
import asyncio
from sqlalchemy import select

# Add backend/app to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "backend", "app")))

from db.database import async_session
from db.models import ConversationLog, UserProfile, SemanticMemory

async def print_data():
    print("==================================================")
    print("          JARVIS DATABASE DUMP SERVICE            ")
    print("==================================================")
    
    async with async_session() as session:
        # 1. User Profiles
        try:
            print("\n--- 1. USER PROFILE FACT RECORDS ---")
            result = await session.execute(select(UserProfile))
            profiles = result.scalars().all()
            if not profiles:
                print("No user profiles or persistent preferences stored.")
            for p in profiles:
                print(f"Key: '{p.key}' | Value: '{p.value}' | Importance: {p.importance} (Updated: {p.updated_at})")
        except Exception as e:
            print(f"Failed to query UserProfiles: {e}")

        # 2. Conversation Logs
        try:
            print("\n--- 2. EPISODIC CONVERSATION LOGS ---")
            result = await session.execute(select(ConversationLog).order_by(ConversationLog.timestamp))
            logs = result.scalars().all()
            if not logs:
                print("No episodic conversation log history found.")
            for log in logs:
                print(f"[{log.timestamp}] {log.role.upper()}: {log.message}")
        except Exception as e:
            print(f"Failed to query ConversationLogs: {e}")

        # 3. Semantic Vector Memories
        try:
            print("\n--- 3. SEMANTIC MEMORIES (pgvector) ---")
            result = await session.execute(select(SemanticMemory))
            memories = result.scalars().all()
            if not memories:
                print("No semantic vector database memories found.")
            for m in memories:
                # Truncate vector presentation to keep output clean
                vector_str = str(m.embedding)[:40] + "..." if m.embedding else "None"
                print(f"[{m.created_at}] Score: {m.importance_score} | Tags: {m.metadata_tags}\nContent: \"{m.content}\"\nEmbedding Vector: {vector_str}")
        except Exception as e:
            print(f"Failed to query SemanticMemories: {e}")

if __name__ == "__main__":
    try:
        asyncio.run(print_data())
    except Exception as e:
        print(f"Global error running script: {e}")
