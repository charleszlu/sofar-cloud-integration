from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Optional

MAX_SNIPPET_LENGTH = 500


@dataclass
class ErrorContext:
    endpoint: str
    trace_id: Optional[str] = None
    code: Optional[str] = None
    message: Optional[str] = None
    http_status: Optional[int] = None
    response_snippet: Optional[str] = None


def sanitize_response_snippet(raw: str) -> str:
    snippet = raw.strip().replace("\n", " ")
    replacements = {
        r'("appSecret"\s*:\s*")[^"]*(")': r'\1***REDACTED***\2',
        r'("password"\s*:\s*")[^"]*(")': r'\1***REDACTED***\2',
        r'("token"\s*:\s*")[^"]*(")': r'\1***REDACTED***\2',
        r'("refreshToken"\s*:\s*")[^"]*(")': r'\1***REDACTED***\2',
        r'(Authorization\s*[:=]\s*Bearer\s+)[^\s,;\"]+': r'\1***REDACTED***',
    }
    for pattern, replacement in replacements.items():
        snippet = re.sub(pattern, replacement, snippet, flags=re.IGNORECASE)
    if len(snippet) > MAX_SNIPPET_LENGTH:
        return f"{snippet[:MAX_SNIPPET_LENGTH]}..."
    return snippet


class SofarCloudError(Exception):
    def __init__(self, context: ErrorContext) -> None:
        self.context = context
        parts = [f"endpoint={context.endpoint}"]
        if context.http_status is not None:
            parts.append(f"http_status={context.http_status}")
        if context.code is not None:
            parts.append(f"code={context.code}")
        if context.trace_id:
            parts.append(f"trace_id={context.trace_id}")
        if context.message:
            parts.append(f"message={context.message}")
        if context.response_snippet:
            parts.append(f"response_snippet={context.response_snippet}")
        super().__init__(", ".join(parts))


class SofarCloudAPIError(SofarCloudError):
    pass


class SofarCloudAuthError(SofarCloudError):
    pass


class SofarCloudRateLimitError(SofarCloudError):
    pass
