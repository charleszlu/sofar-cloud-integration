from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional, Protocol

ACCESS_TOKEN_TTL_SECONDS = 30 * 24 * 60 * 60
REFRESH_TOKEN_TTL_SECONDS = 60 * 24 * 60 * 60

REFRESH_UNSUPPORTED_MESSAGE = (
    "OpenAPI does not document a refresh-token endpoint; "
    "credential-based re-authentication via POST /account/v2/token is the only "
    "supported renewal strategy until the vendor documents refresh-token flow."
)


@dataclass(frozen=True)
class TokenRecord:
    access_token: str
    refresh_token: str
    issued_at: float
    access_token_expires_at: float
    refresh_token_expires_at: float


class TokenStore(Protocol):
    def get(self) -> Optional[TokenRecord]:
        ...

    def set(self, record: TokenRecord) -> None:
        ...

    def clear(self) -> None:
        ...


class InMemoryTokenStore(TokenStore):
    def __init__(self) -> None:
        self._record: Optional[TokenRecord] = None

    def get(self) -> Optional[TokenRecord]:
        return self._record

    def set(self, record: TokenRecord) -> None:
        self._record = record

    def clear(self) -> None:
        self._record = None


class AuthSession:
    def __init__(
        self,
        *,
        token_store: Optional[TokenStore] = None,
        access_token_ttl_seconds: int = ACCESS_TOKEN_TTL_SECONDS,
        refresh_token_ttl_seconds: int = REFRESH_TOKEN_TTL_SECONDS,
        proactive_renewal_margin_seconds: int = 24 * 60 * 60,
    ) -> None:
        self._token_store = token_store or InMemoryTokenStore()
        self._access_token_ttl_seconds = access_token_ttl_seconds
        self._refresh_token_ttl_seconds = refresh_token_ttl_seconds
        self._proactive_renewal_margin_seconds = proactive_renewal_margin_seconds

    def __repr__(self) -> str:
        record = self._token_store.get()
        return (
            "AuthSession("
            f"token_present={record is not None}, "
            f"refresh_token_present={(record is not None and bool(record.refresh_token))}, "
            f"proactive_renewal_margin_seconds={self._proactive_renewal_margin_seconds}"
            ")"
        )

    def store_tokens(self, *, access_token: str, refresh_token: str, issued_at: float) -> TokenRecord:
        record = TokenRecord(
            access_token=access_token,
            refresh_token=refresh_token,
            issued_at=issued_at,
            access_token_expires_at=issued_at + self._access_token_ttl_seconds,
            refresh_token_expires_at=issued_at + self._refresh_token_ttl_seconds,
        )
        self._token_store.set(record)
        return record

    def get_record(self) -> Optional[TokenRecord]:
        return self._token_store.get()

    def get_access_token(self) -> Optional[str]:
        record = self._token_store.get()
        return record.access_token if record else None

    def get_refresh_token(self) -> Optional[str]:
        record = self._token_store.get()
        return record.refresh_token if record else None

    def should_reauthenticate(self, now: float) -> bool:
        record = self._token_store.get()
        if record is None:
            return True
        renew_at = record.access_token_expires_at - self._proactive_renewal_margin_seconds
        return now >= renew_at

    def refresh_by_refresh_token(self) -> None:
        raise NotImplementedError(REFRESH_UNSUPPORTED_MESSAGE)


def utc_now_timestamp() -> float:
    return datetime.now(tz=timezone.utc).timestamp()
