"""Supabase-only storage service for file attachments."""

from urllib.parse import quote

import httpx

from course_work.config import get_settings


def _encode_object_path(path: str) -> str:
    """Percent-encode each segment of a storage path for safe URL interpolation.

    Supabase Storage decodes %2F to / in URL paths, so a filename containing
    %2F would create unexpected subdirectories. Encoding each segment with
    safe="" ensures characters like %, /, #, ? are sent as their encoded
    equivalents, preventing path manipulation via crafted filenames.
    """
    return "/".join(quote(segment, safe="") for segment in path.split("/"))


class StorageService:
    def __init__(self):
        settings = get_settings()
        self.supabase_url = settings.supabase_url
        self.supabase_key = settings.supabase_key
        self.bucket = settings.supabase_bucket

        if not self.supabase_url or not self.supabase_key:
            raise ValueError(
                "WIKI_SUPABASE_URL and WIKI_SUPABASE_KEY must be set. "
                "File attachments are stored exclusively in Supabase Storage."
            )

        # Normalize URL (strip trailing slash)
        self.supabase_url = self.supabase_url.rstrip("/")
        self._bucket_ready = False

    async def initialize_bucket(self) -> None:
        """Create the Supabase storage bucket if it does not exist.

        Asks Supabase once per process: after the bucket is seen or created,
        later calls return at once. A failed attempt is retried on the next call.
        """
        if self._bucket_ready:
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
                self._bucket_ready = True  # already exists
                return

            # Try to create bucket
            create_url = f"{self.supabase_url}/storage/v1/bucket"
            body = {
                "id": self.bucket,
                "name": self.bucket,
                "public": False,
                "file_size_limit": 52428800,  # 50MB
            }
            created = await client.post(create_url, headers=headers, json=body)
            self._bucket_ready = created.is_success

    async def upload_file(self, path: str, content: bytes, content_type: str) -> str:
        """Uploads a file to Supabase Storage and returns the storage path."""
        await self.initialize_bucket()
        encoded_path = _encode_object_path(path)
        url = f"{self.supabase_url}/storage/v1/object/{self.bucket}/{encoded_path}"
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
                    raise RuntimeError(
                        f"Failed to upload file to Supabase Storage: {resp.status_code} {resp.text}"
                    )
        return path

    async def download_file(self, path: str) -> bytes:
        """Downloads a file from Supabase Storage and returns the raw bytes."""
        encoded_path = _encode_object_path(path)
        url = f"{self.supabase_url}/storage/v1/object/{self.bucket}/{encoded_path}"
        headers = {
            "Authorization": f"Bearer {self.supabase_key}",
            "apikey": self.supabase_key,
        }
        async with httpx.AsyncClient() as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(
                    f"Failed to download file from Supabase Storage: {resp.status_code} {resp.text}"
                )
            return resp.content

    async def delete_file(self, path: str) -> None:
        """Deletes a file from Supabase Storage.

        Raises RuntimeError if Supabase refuses. A file that is already gone
        ("Object not found") counts as deleted; a missing bucket does not.
        """
        encoded_path = _encode_object_path(path)
        url = f"{self.supabase_url}/storage/v1/object/{self.bucket}/{encoded_path}"
        headers = {
            "Authorization": f"Bearer {self.supabase_key}",
            "apikey": self.supabase_key,
        }
        async with httpx.AsyncClient() as client:
            resp = await client.delete(url, headers=headers)
            if resp.is_success or "object not found" in resp.text.lower():
                return
            raise RuntimeError(
                f"Failed to delete file from Supabase Storage: {resp.status_code} {resp.text}"
            )

    async def generate_signed_url(self, path: str, expires_in: int = 900) -> str:
        """Generates a signed URL for temporary access to download a file."""
        encoded_path = _encode_object_path(path)
        url = f"{self.supabase_url}/storage/v1/object/sign/{self.bucket}/{encoded_path}"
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
                signed_path = data.get("signedURL") or data.get("signedUrl")
                if signed_path and signed_path.startswith("/"):
                    return f"{self.supabase_url}{signed_path}"
                return signed_path
            else:
                raise RuntimeError(
                    f"Failed to generate signed URL from Supabase: {resp.status_code} {resp.text}"
                )


_storage_service = None


def get_storage_service() -> StorageService:
    global _storage_service
    if _storage_service is None:
        _storage_service = StorageService()
    return _storage_service
