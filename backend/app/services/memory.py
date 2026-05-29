import datetime
import math
import logging
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession
from pgvector.sqlalchemy import Vector
from db.models import ConversationLog, UserProfile, SemanticMemory
from .llm import get_embedding

logger = logging.getLogger("jarvis.memory")

class MemoryManager:
    def __init__(self):
        # Working Memory (Transient in-memory session store)
        self.working_memories = {}

    def get_working_memory(self, session_id: str) -> dict:
        """
        Retrieves transient working memory for a specific user session.
        Creates it if it does not exist.
        """
        if session_id not in self.working_memories:
            self.working_memories[session_id] = {
                "active_task": None,
                "sub_tasks": [],
                "completed_tasks": [],
                "temporary_results": {},
                "session_goals": []
            }
        return self.working_memories[session_id]

    def clear_working_memory(self, session_id: str):
        """
        Discards the session's transient working memory.
        """
        if session_id in self.working_memories:
            del self.working_memories[session_id]

    async def get_short_term_context(self, db: AsyncSession, session_id: str, limit: int = 10) -> str:
        """
        Fetches the recent sliding window conversation turns from the database.
        Returns a formatted chat transcript block.
        """
        try:
            stmt = (
                select(ConversationLog)
                .where(ConversationLog.session_id == session_id)
                .order_by(desc(ConversationLog.timestamp))
                .limit(limit)
            )
            result = await db.execute(stmt)
            logs = result.scalars().all()
            
            # Since we fetched descending order, reverse it to restore chronology
            logs.reverse()
            
            formatted = []
            for log in logs:
                role = "User" if log.role == "user" else "Jarvis"
                formatted.append(f"{role}: {log.message}")
            return "\n".join(formatted)
        except Exception as e:
            logger.error(f"Error fetching short-term context: {str(e)}")
            return ""

    async def get_user_profile_instructions(self, db: AsyncSession) -> str:
        """
        Retrieves long-term user preferences (e.g. name, response style)
        and compiles them into a system instruction block.
        """
        try:
            stmt = select(UserProfile).where(UserProfile.importance == "persistent")
            result = await db.execute(stmt)
            profiles = result.scalars().all()
            
            if not profiles:
                return "User Profile: No persistent preferences stored yet."
                
            formatted = ["User Preferences & Profile Facts:"]
            for p in profiles:
                formatted.append(f"- {p.key}: {p.value}")
            return "\n".join(formatted)
        except Exception as e:
            logger.error(f"Error fetching user profile: {str(e)}")
            return "User Profile: Error loading preferences."

    async def save_profile_fact(self, db: AsyncSession, key: str, value: str, importance: str = "persistent"):
        """
        Saves or updates a user preference.
        """
        try:
            stmt = select(UserProfile).where(UserProfile.key == key)
            result = await db.execute(stmt)
            pref = result.scalars().first()
            
            if pref:
                pref.value = value
                pref.importance = importance
            else:
                pref = UserProfile(key=key, value=value, importance=importance)
                db.add(pref)
            await db.commit()
            return True
        except Exception as e:
            logger.error(f"Error saving profile preference: {str(e)}")
            return False

    async def save_semantic_memory(self, db: AsyncSession, content: str, importance_score: float = 0.1, tags: dict = None):
        """
        Saves a text entry alongside its calculated vector embedding to Postgres.
        """
        try:
            embedding = await get_embedding(content)
            memory_entry = SemanticMemory(
                content=content,
                embedding=embedding,
                importance_score=importance_score,
                metadata_tags=tags
            )
            db.add(memory_entry)
            await db.commit()
            logger.info("Saved semantic vector memory successfully.")
            return True
        except Exception as e:
            logger.error(f"Error saving semantic memory: {str(e)}")
            return False

    async def retrieve_semantic_memories(self, db: AsyncSession, query_str: str, limit: int = 5) -> list[dict]:
        """
        Performs vector search in PostgreSQL using pgvector, calculates
        weighted scores, and filters using a >0.72 relevance threshold.
        Score = (0.5 * Cosine Similarity) + (0.35 * Recency Weight) + (0.15 * Importance Score)
        """
        try:
            query_vector = await get_embedding(query_str)
            
            # 1. Fetch top 30 entries by vector similarity first (efficient database filter)
            cosine_similarity = (1 - SemanticMemory.embedding.cosine_distance(query_vector)).label("similarity")
            stmt = (
                select(SemanticMemory, cosine_similarity)
                .order_by(desc(cosine_similarity))
                .limit(30)
            )
            result = await db.execute(stmt)
            matches = result.all()
            
            scored_memories = []
            now = datetime.datetime.utcnow()
            
            for item, similarity in matches:
                # 2. Bounded Recency Decay calculations: e^(-0.05 * delta_days)
                delta_days = (now - item.created_at).days
                recency_weight = math.exp(-0.05 * max(0, delta_days)) # Bounded [0, 1]
                
                # 3. Bounded Importance Score: database column in [0.0, 1.0]
                importance = max(0.0, min(1.0, item.importance_score))
                
                # 4. Calculate weighted score
                score = (0.50 * similarity) + (0.35 * recency_weight) + (0.15 * importance)
                
                if score > 0.72:
                    scored_memories.append({
                        "content": item.content,
                        "score": score,
                        "metadata": item.metadata_tags
                    })
            
            # Sort by score descending and limit results
            scored_memories.sort(key=lambda x: x["score"], reverse=True)
            return scored_memories[:limit]
        except Exception as e:
            logger.error(f"Error retrieving semantic memories: {str(e)}")
            return []

# Export singleton instance
memory_manager = MemoryManager()
