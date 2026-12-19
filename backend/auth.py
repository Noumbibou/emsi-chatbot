from dataclasses import dataclass

import httpx
from fastapi import HTTPException, Request

from config import SUPABASE_ANON_KEY, SUPABASE_URL


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    email: str | None = None


async def require_authenticated_user(request: Request) -> AuthenticatedUser:
    authorization = request.headers.get("authorization", "")
    scheme, _, access_token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not access_token.strip():
        raise HTTPException(status_code=401, detail="Authentification requise.")
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise HTTPException(
            status_code=503,
            detail="L’authentification du backend n’est pas configurée.",
        )

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                f"{SUPABASE_URL}/auth/v1/user",
                headers={
                    "apikey": SUPABASE_ANON_KEY,
                    "Authorization": f"Bearer {access_token}",
                },
            )
    except httpx.HTTPError as error:
        raise HTTPException(
            status_code=503,
            detail="Le service d’authentification est indisponible.",
        ) from error

    if response.status_code in (401, 403):
        raise HTTPException(status_code=401, detail="Session invalide ou expirée.")
    if response.is_error:
        raise HTTPException(
            status_code=503,
            detail="Le service d’authentification a renvoyé une erreur.",
        )

    try:
        user_data = response.json()
    except ValueError as error:
        raise HTTPException(
            status_code=503,
            detail="Réponse d’authentification invalide.",
        ) from error
    if not isinstance(user_data, dict):
        raise HTTPException(
            status_code=503,
            detail="Réponse d’authentification invalide.",
        )
    user_id = user_data.get("id")
    if not isinstance(user_id, str) or not user_id:
        raise HTTPException(status_code=503, detail="Identifiant utilisateur invalide.")
    email = user_data.get("email")
    return AuthenticatedUser(id=user_id, email=email if isinstance(email, str) else None)
