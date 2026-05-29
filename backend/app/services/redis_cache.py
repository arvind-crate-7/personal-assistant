import os
import json
import logging
from redis.asyncio import Redis, ConnectionError as RedisConnectionError
from dotenv import load_dotenv

load_dotenv()

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

logger = logging.getLogger("jarvis.redis")

class RedisCache:
    def __init__(self):
        self.client = None
        self.is_connected = False

    async def connect(self):
        """
        Connects to the Redis container. Gracefully fails and sets is_connected to False
        if the container is unreachable.
        """
        try:
            self.client = Redis.from_url(REDIS_URL, decode_responses=True)
            # Test connection
            await self.client.ping()
            self.is_connected = True
            logger.info("Connected to Redis successfully.")
        except (RedisConnectionError, Exception) as e:
            self.is_connected = False
            logger.warning(f"Redis is unavailable: {str(e)}. Operating in cache-bypass mode.")

    async def get(self, key: str):
        """
        Retrieves a cached value. Falls back to None if Redis is offline.
        """
        if not self.is_connected or not self.client:
            return None
        try:
            val = await self.client.get(f"jarvis:cache:{key}")
            if val:
                return json.loads(val)
        except Exception as e:
            logger.error(f"Redis get error: {str(e)}")
        return None

    async def set(self, key: str, value, expire_seconds: int = 3600):
        """
        Saves a value in cache with a default expiration. Bypass failover if offline.
        """
        if not self.is_connected or not self.client:
            return False
        try:
            serialized = json.dumps(value)
            await self.client.set(f"jarvis:cache:{key}", serialized, ex=expire_seconds)
            return True
        except Exception as e:
            logger.error(f"Redis set error: {str(e)}")
        return False

    async def delete(self, key: str):
        """
        Deletes a cached value.
        """
        if not self.is_connected or not self.client:
            return False
        try:
            await self.client.delete(f"jarvis:cache:{key}")
            return True
        except Exception as e:
            logger.error(f"Redis delete error: {str(e)}")
        return False

# Export unified singleton instance
redis_cache = RedisCache()
