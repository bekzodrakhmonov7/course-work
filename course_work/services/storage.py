import os
import uuid
from datetime import datetime, timedelta, UTC
from pathlib import Path
import httpx
import jwt

from course_work.config import get_settings


class StorageService:
    def __init__(self):
        settings = get_settings()
        self.backend = settings.storage_backend.lower()
        self.secret_key = settings.jwt_secret_key
        
        if self.backend == "supabase":
            self.supabase_url = settings.supabase_url
            self.supabase_key = settings.supabase_key
            self.bucket = settings.supabase_bucket
            
            if not self.supabase_url or not self.supabase_key:
                raise ValueError("SUPABASE_URL and SUPABASE_KEY must be set when using Supabase storage backend.")
            
            # Normalize URL (strip trailing slash)
            self.supabase_url = self.supabase_url.rstrip("/")
        else:
            self.local_dir = Path(settings.local_storage_dir)
            self.local_dir.mkdir(parents=True, exist_ok=True)

    async def initialize_bucket(self) -> None:
        """Attempts to create the Supabase storage bucket if it does not exist."""
        if self.backend != "supabase":
            return
            
        async with httpx.AsyncClient() as client:
            headers = {
                "Authorization": f"Bearer {self.supabase_key}",
                "apikey": self.supabase_key,
                "Content-Type": "application/json",
            }
            # Try to get bucket first
            url = f"{self.supabase_url}/storage/v1/bucket/{self.bucket}"
            resp = await client.get(url, headers=headers)
            if resp.status_code == 200:
                return  # already exists
                
            # Try to create bucket
            create_url = f"{self.supabase_url}/storage/v1/bucket"
            body = {
                "id": self.bucket,
                "name": self.bucket,
                "public": False,
                "file_size_limit": 52428800,  # 50MB
            }
            await client.post(create_url, headers=headers, json=body)

    async def upload_file(self, path: str, content: bytes, content_type: str) -> str:
        """Uploads a file to the configured storage backend and returns the storage path."""
        if self.backend == "supabase":
            await self.initialize_bucket()
            url = f"{self.supabase_url}/storage/v1/object/{self.bucket}/{path}"
            headers = {
                "Authorization": f"Bearer {self.supabase_key}",
                "apikey": self.supabase_key,
                "Content-Type": content_type,
            }
            async with httpx.AsyncClient() as client:
                resp = await client.post(url, headers=headers, content=content)
                if resp.status_code != 200:
                    # If it failed due to already existing, we can try PUT
                    if resp.status_code == 400 and "already exists" in resp.text:
                        resp = await client.put(url, headers=headers, content=content)
                    
                    if resp.status_code != 200:
                        raise RuntimeError(f"Failed to upload file to Supabase Storage: {resp.status_code} {resp.text}")
            return path
        else:
            dest = self.local_dir / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
            return path

    async def delete_file(self, path: str) -> None:
        """Deletes a file from the configured storage backend."""
        if self.backend == "supabase":
            url = f"{self.supabase_url}/storage/v1/object/{self.bucket}/{path}"
            headers = {
                "Authorization": f"Bearer {self.supabase_key}",
                "apikey": self.supabase_key,
            }
            async with httpx.AsyncClient() as client:
                await client.delete(url, headers=headers)
        else:
            dest = self.local_dir / path
            if dest.exists():
                dest.unlink()
            # Remove now-empty parent directories up to (but not including) the root.
            parent = dest.parent
            while parent != self.local_dir and parent.exists():
                try:
                    parent.rmdir()
                except OSError:
                    # Directory not empty (or other error); stop cleaning up.
                    break
                parent = parent.parent

    def generate_signed_download_token(self, attachment_id: uuid.UUID, expires_in: int) -> str:
        """Generates a secure signed JWT token for downloading a local attachment."""
        payload = {
            "attachment_id": str(attachment_id),
            "exp": datetime.now(UTC) + timedelta(seconds=expires_in),
        }
        return jwt.encode(payload, self.secret_key, algorithm="HS256")

    def verify_signed_download_token(self, token: str) -> uuid.UUID:
        """Verifies a local signed JWT token and returns the attachment ID."""
        try:
            payload = jwt.decode(token, self.secret_key, algorithms=["HS256"])
            return uuid.UUID(payload["attachment_id"])
        except (jwt.ExpiredSignatureError, jwt.InvalidTokenError, ValueError) as e:
            raise ValueError("Invalid or expired download token.") from e

    async def generate_signed_url(self, path: str, attachment_id: uuid.UUID, expires_in: int = 900) -> str:
        """Generates a signed URL for temporary access to download a file."""
        if self.backend == "supabase":
            url = f"{self.supabase_url}/storage/v1/object/sign/{self.bucket}/{path}"
            headers = {
                "Authorization": f"Bearer {self.supabase_key}",
                "apikey": self.supabase_key,
                "Content-Type": "application/json",
            }
            body = {"expiresIn": expires_in}
            async with httpx.AsyncClient() as client:
                resp = await client.post(url, headers=headers, json=body)
                if resp.status_code == 200:
                    data = resp.json()
                    # Response can contain a relative path or full path.
                    # Supabase returns {"signedURL": "/storage/v1/object/sign/..."} or similar.
                    # We prefix with the base Supabase URL if it's relative.
                    signed_path = data.get("signedURL") or data.get("signedUrl")
                    if signed_path and signed_path.startswith("/"):
                        return f"{self.supabase_url}{signed_path}"
                    return signed_path
                else:
                    raise RuntimeError(f"Failed to generate signed URL from Supabase: {resp.status_code} {resp.text}")
        else:
            token = self.generate_signed_download_token(attachment_id, expires_in)
            return f"/attachments/signed-download?token={token}"


_storage_service = None


def get_storage_service() -> StorageService:
    global _storage_service
    if _storage_service is None:
        _storage_service = StorageService()
    return _storage_service
