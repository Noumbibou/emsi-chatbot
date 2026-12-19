from typing import Any

import httpx

from config import SUPABASE_SERVICE_ROLE_KEY, SUPABASE_URL


class ConversationStoreError(RuntimeError):
    pass


class SupabaseConversationStore:
    def __init__(self) -> None:
        if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
            raise ConversationStoreError(
                "La persistance Supabase du backend n’est pas configurée."
            )
        self._url = f"{SUPABASE_URL}/rest/v1"
        self._headers = {
            "apikey": SUPABASE_SERVICE_ROLE_KEY,
            "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
            "Content-Type": "application/json",
        }

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        body: dict[str, Any] | list[dict[str, Any]] | None = None,
        prefer: str | None = None,
    ) -> Any:
        headers = dict(self._headers)
        if prefer:
            headers["Prefer"] = prefer
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.request(
                    method,
                    f"{self._url}/{path}",
                    headers=headers,
                    params=params,
                    json=body,
                )
        except httpx.HTTPError as error:
            raise ConversationStoreError(
                "La base de données des conversations est indisponible."
            ) from error
        if response.is_error:
            raise ConversationStoreError(
                f"La base de données des conversations a renvoyé "
                f"le statut {response.status_code}."
            )
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as error:
            raise ConversationStoreError(
                "Réponse invalide de la base de données des conversations."
            ) from error

    async def list_conversations(self, owner_id: str) -> list[dict[str, Any]]:
        return await self._request(
            "GET",
            "conversations",
            params={
                "select": "id,title,created_at,updated_at",
                "owner_id": f"eq.{owner_id}",
                "order": "updated_at.desc",
            },
        )

    async def create_conversation(self, owner_id: str) -> dict[str, Any]:
        rows = await self._request(
            "POST",
            "conversations",
            params={"select": "id,title,created_at,updated_at"},
            body={"owner_id": owner_id},
            prefer="return=representation",
        )
        if not isinstance(rows, list) or not rows:
            raise ConversationStoreError("La conversation n’a pas été créée.")
        return rows[0]

    async def get_conversation(
        self, owner_id: str, conversation_id: str
    ) -> dict[str, Any] | None:
        rows = await self._request(
            "GET",
            "conversations",
            params={
                "select": "id,title,created_at,updated_at",
                "id": f"eq.{conversation_id}",
                "owner_id": f"eq.{owner_id}",
                "limit": "1",
            },
        )
        return rows[0] if rows else None

    async def list_messages(
        self, owner_id: str, conversation_id: str, *, limit: int | None = None
    ) -> list[dict[str, Any]]:
        conversation = await self.get_conversation(owner_id, conversation_id)
        if conversation is None:
            raise LookupError("Conversation introuvable.")
        params = {
            "select": "id,role,content,metadata,created_at",
            "conversation_id": f"eq.{conversation_id}",
            "order": "created_at.asc,id.asc",
        }
        if limit is not None:
            params["order"] = "created_at.desc,id.desc"
            params["limit"] = str(limit)
        messages = await self._request(
            "GET",
            "chat_messages",
            params=params,
        )
        return list(reversed(messages)) if limit is not None else messages

    async def add_message(
        self,
        conversation_id: str,
        *,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await self._request(
            "POST",
            "chat_messages",
            body={
                "conversation_id": conversation_id,
                "role": role,
                "content": content,
                "metadata": metadata or {},
            },
            prefer="return=minimal",
        )

    async def set_title_if_new(
        self, owner_id: str, conversation_id: str, first_message: str
    ) -> None:
        title = " ".join(first_message.split())[:72] or "Nouvelle discussion"
        await self._request(
            "PATCH",
            "conversations",
            params={
                "id": f"eq.{conversation_id}",
                "owner_id": f"eq.{owner_id}",
                "title": "eq.Nouvelle discussion",
            },
            body={"title": title},
            prefer="return=minimal",
        )

    async def delete_conversation(self, owner_id: str, conversation_id: str) -> bool:
        conversation = await self.get_conversation(owner_id, conversation_id)
        if conversation is None:
            return False
        await self._request(
            "DELETE",
            "conversations",
            params={
                "id": f"eq.{conversation_id}",
                "owner_id": f"eq.{owner_id}",
            },
            prefer="return=minimal",
        )
        return True
