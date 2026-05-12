from datetime import datetime, timezone
from typing import Any, Dict
from pymongo import MongoClient, ASCENDING
from pymongo.collection import Collection
from config import settings

class MongoStore:
    def __init__(self) -> None:
        self.client = MongoClient(settings.mongo_uri)
        self.db = self.client[settings.mongo_db]
        self.collection: Collection = self.db[settings.mongo_collection]
        self.collection.create_index([("ad_id", ASCENDING)], unique=True)
        self.collection.create_index([("url", ASCENDING)])
        self.collection.create_index([("scraped_at", ASCENDING)])

    def exists(self, ad_id: str) -> bool:
        if not ad_id:
            return False
        return self.collection.count_documents({"ad_id": ad_id}, limit=1) > 0

    def upsert_ad(self, ad: Dict[str, Any]) -> bool:
        now = datetime.now(timezone.utc)
        ad.setdefault("scraped_at", now)
        ad["updated_at"] = now
        result = self.collection.update_one(
            {"ad_id": ad.get("ad_id")},
            {"$set": ad, "$setOnInsert": {"created_at": now}},
            upsert=True,
        )
        return bool(result.upserted_id)
