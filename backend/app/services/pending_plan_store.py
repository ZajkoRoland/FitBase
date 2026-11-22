# Az AI edző által javasolt, de még el nem mentett tervmódosítások szerveroldali tárolója.
# A "mentsd" típusú kéréseknél a szerver kizárólag a SAJÁT maga által tárolt javaslatot alkalmazza,
import threading
import time
import uuid

from app.schemas import PlanModification

# A javaslat ennyi ideig érvényes (másodperc); utána a felhasználónak újra kell kérnie
PENDING_PLAN_TTL_SECONDS = 30 * 60


class PendingPlanStore:
    def __init__(self, ttl_seconds: int = PENDING_PLAN_TTL_SECONDS) -> None:
        self._ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._items: dict[uuid.UUID, tuple[float, dict]] = {}

    def save(self, user_id: uuid.UUID, modification: PlanModification) -> None:
        # Másolatot tárolunk, hogy a későbbi módosítások ne hassanak a mentett javaslatra
        expires_at = time.monotonic() + self._ttl_seconds
        with self._lock:
            self._items[user_id] = (expires_at, modification.model_dump())

    def pop(self, user_id: uuid.UUID) -> PlanModification | None:
        # Kiveszi és visszaadja a felhasználó érvényes javaslatát (egyszer használatos)
        with self._lock:
            item = self._items.pop(user_id, None)
        if item is None:
            return None
        expires_at, payload = item
        if expires_at <= time.monotonic():
            return None
        return PlanModification(**payload)

    def has_pending(self, user_id: uuid.UUID) -> bool:
        with self._lock:
            item = self._items.get(user_id)
            if item is None:
                return False
            if item[0] <= time.monotonic():
                self._items.pop(user_id, None)
                return False
            return True

    def clear(self, user_id: uuid.UUID) -> None:
        with self._lock:
            self._items.pop(user_id, None)

    def reset(self) -> None:
        with self._lock:
            self._items.clear()


pending_plan_store = PendingPlanStore()
