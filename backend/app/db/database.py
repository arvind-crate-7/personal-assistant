import os
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import declarative_base
from sqlalchemy import text
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://jarvis_user:jarvis_password@localhost:5432/jarvis_db")

# Create asynchronous database engine
engine = create_async_engine(DATABASE_URL, echo=False)

# Sessionmaker for async sessions
async_session = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False
)

Base = declarative_base()

async def init_db():
    """
    Bootstraps the PostgreSQL database. Enables pgvector extension if not exists,
    and creates SQLAlchemy model tables.
    """
    async with engine.begin() as conn:
        # Boostrap pgvector extension on startup
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        
        # Create all tables defined in models.py
        await conn.run_sync(Base.metadata.create_all)

async def get_db():
    """
    Dependency helper providing an async database session session.
    """
    async with async_session() as session:
        yield session
