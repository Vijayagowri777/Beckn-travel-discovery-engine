from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    mongo_url:str
    db_name:str
    gateway_url:str
    bap_id:str
    bap_uri:str
    # How long select, init, confirm, status and cancel wait for the provider's callback.
    search_timeout_seconds:float = 3
    # Whole time budget for search providers; leaves room to stay under 3 seconds in total.
    search_window_seconds:float = 2.5
    # 0 turns the search cache off.
    search_cache_ttl_seconds:float = 60
    # "broadcast" asks every provider on every search. "hybrid" answers from the
    # offer index and re-checks a few providers first (FreshProbe). "index"
    # answers from the index alone.
    discovery_mode:Literal["broadcast", "index", "hybrid"] = "broadcast"
    index_refresh_seconds:float = 60
    index_max_age_seconds:float = 600
    probe_window_seconds:float = 1.0
    probe_budget:int = 5
    # Skip a provider when re-checking it has less expected benefit than this.
    probe_threshold:float = 0.01
    # A journey with no activity for this long counts as finished.
    journey_idle_minutes:int = 30
    journey_retention_days:int = 90
    transport_snapshot_ttl_seconds:int = 900
    session_lifetime_seconds:int = 604800
    trusted_origins:str = "http://localhost:3000,http://127.0.0.1:3000"
    
    # JWT settings
    jwt_secret: str = "your-secret-key-change-in-production"
    jwt_access_token_expire_minutes: int = 15
    jwt_refresh_token_expire_days: int = 7
    jwt_algorithm: str = "HS256"

    model_config = SettingsConfigDict(env_file=".env")

settings = Settings()
