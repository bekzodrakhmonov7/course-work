---
status: accepted; signed links superseded by 0004
date: 2026-11-10
---

# Attachment bytes live on local disk; the wiki signs its own links

The wiki left Supabase so that it runs from a clone with nothing but the Postgres started by docker compose: no external account, key or network. Supabase Storage was the only Supabase service the code called, so the bytes of attachments needed a new home. They now live in a directory on the backend's disk (`WIKI_ATTACHMENTS_DIR`), one file per attachment at `{hub_id}/{page_id}/{attachment_id}`, and the wiki issues and checks signed links itself instead of asking a storage service for them.

Storage is reduced to storing, reading and erasing bytes. The attachments module issues a signed link (it names an attachment and an expiry, signed with a key derived from `WIKI_JWT_SECRET_KEY` under its own purpose label) and an unauthenticated route serves the bytes for a link that verifies. The link is a path relative to the API root; the frontend's API client prefixes its base URL, so the browser loads it from the wiki's own origin through the `/api` proxy.

## Considered options

- **`bytea` in Postgres.** One store, one dump, and the row and its bytes commit together. Rejected because files of up to 50 MB would inflate every dump and pass through the write-ahead log on every upload, and because a value read from a column arrives whole, while a file in a directory can later be streamed without moving the bytes. Backend memory is not the reason: the disk implementation also reads a file whole today. All this for a consistency gain the existing rule (bytes are stored before the row and erased after it) already covers well enough.
- **MinIO or another S3-compatible container.** Native presigned URLs, closest to what Supabase Storage did. Rejected: a second service and its credentials, to do what a small module does.
- **Self-hosted Supabase Storage.** Keeps the old client unchanged. Rejected: it moves the hosting without removing the dependency, and brings several containers with it.
- **Chosen: a directory on disk, links signed by the wiki.**

## Consequences

- Attachments are now served from the wiki's own origin, the one whose `localStorage` holds the session token. A signed link therefore serves images only, always with `X-Content-Type-Options: nosniff`; every other attachment type travels only through the authenticated download route with `Content-Disposition: attachment`. Accepting an attachment type a browser executes (SVG, HTML) would turn an upload into script running as the reader, so the exclusion of those types in `ATTACHMENT_TYPES` is now load-bearing.
- A database dump no longer contains everything: a backup is the dump plus the attachments directory.
- The filename is not part of the path on disk. It lives only in the attachment's row, so no filename can be illegal for the filesystem.
- A signed link to a deleted attachment stops working at once, because the link names the attachment and not a path. A browser that already fetched the image may keep showing it from its own cache until the link would have expired; the server no longer serves it.
- Changing `WIKI_JWT_SECRET_KEY` ends every session and also invalidates every outstanding signed link (at most an hour's worth).
- The bytes are on one machine. Running the backend on more than one machine would need a shared directory or a return to an object store; the `Storage` seam is where that would plug in.
