from motor.motor_asyncio import AsyncIOMotorClient

from .config import settings

client = AsyncIOMotorClient(settings.mongodb_uri)
db = client[settings.mongodb_db]

users_collection = db["users"]
batches_collection = db["batches"]


async def init_db() -> None:
    """Create indexes. Safe to call repeatedly."""
    await users_collection.create_index("email", unique=True)
    await batches_collection.create_index("user_id")
    await batches_collection.create_index([("user_id", 1), ("created_at", -1)])
