"""Bearer-token authentication for /v1 routes.

One shared key is enough for a local project and a single-user deployment.
It is not a multi-tenant identity system. Health checks stay unauthenticated
so a process manager can probe them without the key.
"""

from __future__ import annotations

import secrets


def bearer_matches(header: str, expected: str) -> bool:
    scheme, separator, token = header.partition(" ")
    if separator != " " or scheme.lower() != "bearer" or not token:
        return False
    return secrets.compare_digest(token, expected)
