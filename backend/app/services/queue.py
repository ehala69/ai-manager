import json
import logging
from typing import Any

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class QueueService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._redis: Redis | None = None

    @property
    def redis(self) -> Redis:
        if self._redis is None:
            self._redis = Redis.from_url(self.settings.redis_url, decode_responses=True)
        return self._redis

    def enqueue(self, queue: str, payload: dict[str, Any]) -> bool:
        try:
            self.redis.rpush(queue, json.dumps(payload, ensure_ascii=False))
            return True
        except RedisError as exc:
            logger.warning("queue_unavailable queue=%s error=%s", queue, exc)
            return False

    def dequeue(self, queue: str, timeout: int = 5) -> dict[str, Any] | None:
        try:
            item = self.redis.blpop(queue, timeout=timeout)
        except RedisError as exc:
            logger.warning("queue_dequeue_failed queue=%s error=%s", queue, exc)
            return None
        if not item:
            return None
        _, raw = item
        return json.loads(raw)

    def ping(self) -> bool:
        try:
            return bool(self.redis.ping())
        except RedisError:
            return False


queue_service = QueueService()
