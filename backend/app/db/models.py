import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, Float, JSON
from pgvector.sqlalchemy import Vector
from .database import Base

class ConversationLog(Base):
    """
    Episodic memory database logging conversation entries between the user and Jarvis.
    """
    __tablename__ = "conversation_logs"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(100), index=True, nullable=False)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow, index=True)
    role = Column(String(50), nullable=False) # 'user' or 'assistant'
    message = Column(Text, nullable=False)

class UserProfile(Base):
    """
    Long-term persistent memory storing preferences and key-value details about the user.
    """
    __tablename__ = "user_profiles"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(255), unique=True, index=True, nullable=False)
    value = Column(Text, nullable=False)
    importance = Column(String(50), default="persistent") # 'persistent' or 'temporary'
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

class SemanticMemory(Base):
    """
    Semantic memory repository mapping text entries to high-dimensional pgvector float arrays.
    Used for document lookup and history keyword searches.
    """
    __tablename__ = "semantic_memories"

    id = Column(Integer, primary_key=True, index=True)
    content = Column(Text, nullable=False)
    embedding = Column(Vector(768), nullable=False) # 768 dimensions for Gemini text-embedding-004
    created_at = Column(DateTime, default=datetime.datetime.utcnow, index=True)
    importance_score = Column(Float, default=0.1) # 1.0 for core facts, 0.1 for general logs
    metadata_tags = Column(JSON, nullable=True) # e.g. {"category": "stocks", "symbol": "AAPL"}
