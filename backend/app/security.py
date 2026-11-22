# Jelszóhashelés, JWT token kezelés és hitelesítési kérésszám-korlátozás (Rate Limiting)

import hashlib
import hmac
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import status

from app.config import get_settings
from app.errors import AppError

_argon2 = PasswordHasher()

# Előre kiszámított hash az időzítéses támadások (timing attack) megelőzésére
_DUMMY_HASH = _argon2.hash("timing-attack-dummy-password")


def hash_password(password: str) -> str:
    return _argon2.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    # Jelszó ellenőrzése argon2 vagy bcrypt alapján
    if not password_hash:
        return False
    if password_hash.startswith("$2"):
        try:
            return bcrypt.checkpw(password.encode(), password_hash.encode())
        except ValueError:
            return False
    try:
        return _argon2.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def burn_password_check(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


def password_needs_rehash(password_hash: str | None) -> bool:
    if not password_hash:
        return False
    if password_hash.startswith("$2"):
        return True
    return _argon2.check_needs_rehash(password_hash)


def create_access_token(user_id: uuid.UUID) -> tuple[str, int]:
    settings = get_settings()
    expires_in = settings.access_token_expire_minutes * 60
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, expires_in


def decode_access_token(token: str) -> uuid.UUID | None:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "type"]},
        )
    except jwt.PyJWTError:
        return None
    if payload.get("type") != "access":
        return None
    try:
        return uuid.UUID(payload["sub"])
    except ValueError:
        return None


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    # A refresh tokenek nagy entrópiájú véletlen karakterláncok, így a gyors hash megfelelő
    return hashlib.sha256(token.encode()).hexdigest()


def refresh_token_expiry() -> datetime:
    return datetime.now(UTC) + timedelta(days=get_settings().refresh_token_expire_days)


def generate_reset_code() -> str:
    # 6 jegyű ellenőrző kód generálása
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_reset_code(code: str) -> str:
    return hashlib.sha256(code.strip().encode()).hexdigest()


def reset_code_expiry() -> datetime:
    # A visszaállító kód 15 percig érvényes
    return datetime.now(UTC) + timedelta(minutes=15)


def verify_reset_code_hash(candidate_code: str, expected_hash: str) -> bool:
    # Időzítéses támadás (timing attack) ellen védett hash-összehasonlítás
    candidate_hash = hash_reset_code(candidate_code)
    return hmac.compare_digest(candidate_hash, expected_hash)


MAX_RESET_CODE_ATTEMPTS = 5
MAX_FAILED_LOGIN_ATTEMPTS_PER_EMAIL = 5
MAX_FAILED_LOGIN_ATTEMPTS_PER_IP = 15
AUTH_LOCKOUT_WINDOW_SECONDS = 900  # 15 perc

COACH_CHAT_MAX_PER_MINUTE = 10
COACH_CHAT_MAX_PER_DAY = 200
COACH_MINUTE_WINDOW_SECONDS = 60
COACH_DAY_WINDOW_SECONDS = 86_400


def extract_client_ip(request: Any | None) -> str:
    if request is None:
        return "unknown"
    headers = getattr(request, "headers", None)
    if headers:
        forwarded_for = headers.get("x-forwarded-for")
        if forwarded_for:
            first_ip = forwarded_for.split(",")[0].strip()
            if first_ip:
                return first_ip
    client = getattr(request, "client", None)
    if client and getattr(client, "host", None):
        return str(client.host)
    return "unknown"


class AuthRateLimiter:
    # Csúszóablakos kérésszám és próbálkozáskorlátozó IP-cím és e-mail alapján

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, bucket: deque[float], now: float, window_seconds: int) -> None:
        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def check_rate_limit(
        self,
        scope: str,
        key: str,
        max_requests: int,
        window_seconds: int = AUTH_LOCKOUT_WINDOW_SECONDS,
    ) -> None:
        if not key or key == "unknown":
            return
        bucket_key = f"rl:{scope}:{key.lower().strip()}"
        now = time.monotonic()
        with self._lock:
            bucket = self._buckets[bucket_key]
            self._prune(bucket, now, window_seconds)
            if len(bucket) >= max_requests:
                raise AppError(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "rate_limit_exceeded",
                    "Too many requests. Please wait a few minutes before trying again.",
                )
            bucket.append(now)

    def check_login_allowed(
        self,
        email: str,
        client_ip: str = "unknown",
        window_seconds: int = AUTH_LOCKOUT_WINDOW_SECONDS,
    ) -> None:
        now = time.monotonic()
        email_key = f"login_fail:email:{email.lower().strip()}"
        ip_key = f"login_fail:ip:{client_ip.lower().strip()}"
        with self._lock:
            email_bucket = self._buckets[email_key]
            self._prune(email_bucket, now, window_seconds)
            if len(email_bucket) >= MAX_FAILED_LOGIN_ATTEMPTS_PER_EMAIL:
                raise AppError(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "too_many_login_attempts",
                    "Too many failed login attempts for this account. Please try again in 15 minutes.",
                )

            if client_ip and client_ip != "unknown":
                ip_bucket = self._buckets[ip_key]
                self._prune(ip_bucket, now, window_seconds)
                if len(ip_bucket) >= MAX_FAILED_LOGIN_ATTEMPTS_PER_IP:
                    raise AppError(
                        status.HTTP_429_TOO_MANY_REQUESTS,
                        "too_many_login_attempts",
                        "Too many failed login attempts from this IP address. Please try again in 15 minutes.",
                    )

    def record_failed_login(self, email: str, client_ip: str = "unknown") -> None:
        now = time.monotonic()
        email_key = f"login_fail:email:{email.lower().strip()}"
        with self._lock:
            self._buckets[email_key].append(now)
            if client_ip and client_ip != "unknown":
                ip_key = f"login_fail:ip:{client_ip.lower().strip()}"
                self._buckets[ip_key].append(now)

    def clear_failed_logins(self, email: str) -> None:
        email_key = f"login_fail:email:{email.lower().strip()}"
        with self._lock:
            self._buckets.pop(email_key, None)

    def check_coach_chat_quota(
        self,
        user_id: uuid.UUID,
        language: str | None = None,
    ) -> None:
        # Felhasználónkénti AI-csevegési kvóta (percenként max. 10, naponta max. 200 üzenet)
        uid_str = str(user_id)
        min_key = f"coach_min:{uid_str}"
        day_key = f"coach_day:{uid_str}"
        now = time.monotonic()

        with self._lock:
            min_bucket = self._buckets[min_key]
            day_bucket = self._buckets[day_key]
            self._prune(min_bucket, now, COACH_MINUTE_WINDOW_SECONDS)
            self._prune(day_bucket, now, COACH_DAY_WINDOW_SECONDS)

            if len(min_bucket) >= COACH_CHAT_MAX_PER_MINUTE:
                msg = (
                    f"Túl sok üzenetet küldtél rövid idő alatt (maximum {COACH_CHAT_MAX_PER_MINUTE} üzenet / perc). "
                    "Kérlek, várj néhány másodpercet!"
                    if language != "en"
                    else f"You are sending messages too quickly (max {COACH_CHAT_MAX_PER_MINUTE} messages per minute). "
                    "Please wait a moment!"
                )
                raise AppError(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "coach_rate_limit_minute",
                    msg,
                )

            if len(day_bucket) >= COACH_CHAT_MAX_PER_DAY:
                msg = (
                    f"Elérted a napi AI-edző üzenetkorlátot ({COACH_CHAT_MAX_PER_DAY} üzenet / nap). "
                    "Holnap újra folytathatjuk!"
                    if language != "en"
                    else f"You have reached the daily AI Coach message limit ({COACH_CHAT_MAX_PER_DAY} messages per day). "
                    "Please try again tomorrow!"
                )
                raise AppError(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    "coach_rate_limit_daily",
                    msg,
                )

            min_bucket.append(now)
            day_bucket.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


auth_rate_limiter = AuthRateLimiter()
