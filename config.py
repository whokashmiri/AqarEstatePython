import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default

def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default

def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}

@dataclass(frozen=True)
class Settings:
    phone: str = os.getenv("AQAR_PHONE", "")
    mongo_uri: str = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    mongo_db: str = os.getenv("MONGO_DB", "ElectronDB")
    mongo_collection: str = os.getenv("MONGO_COLLECTION", "AqarEstate")
    start_url: str = os.getenv("START_URL", "https://sa.aqar.fm/عقارات/1")
    login_url: str = os.getenv("LOGIN_URL", "https://sa.aqar.fm/login")
    concurrent_ads: int = _int("CONCURRENT_ADS", 3)
    page_delay_min: float = _float("PAGE_DELAY_MIN", 2.0)
    page_delay_max: float = _float("PAGE_DELAY_MAX", 5.0)
    ad_delay_min: float = _float("AD_DELAY_MIN", 2.0)
    ad_delay_max: float = _float("AD_DELAY_MAX", 6.0)
    login_wait_seconds: int = _int("LOGIN_WAIT_SECONDS", 30)
    sleep_hours: float = _float("SLEEP_HOURS", 24.0)
    stop_after_existing_streak: int = _int("STOP_AFTER_EXISTING_STREAK", 10)
    headless: bool = _bool("HEADLESS", False)

settings = Settings()
