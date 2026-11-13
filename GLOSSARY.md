# Course Work Wiki

A Confluence-like knowledge base: people organise pages into hubs, keep every edit as a version, attach files, and ask a chat assistant questions grounded in hub content.

## Language

### Content

**Hub**:
A named space that owns a set of pages and a list of members. The unit of access control.
_Avoid_: project, space, workspace

**Page**:
A document inside a hub, authored as rich text. The visible page is always its latest version. Deleting a page removes its versions and attachments.
_Avoid_: article, document, note

**Child page**:
A page placed under another page of the same hub, its parent page. Deleting a page deletes its child pages with it.
_Avoid_: subpage, nested page

**Version**:
An immutable snapshot of a page's title and content, numbered per page. A save that changes neither title nor content creates no version, and neither does moving the page. Restoring a version creates a new version rather than rewriting history.
_Avoid_: revision, history entry

**Table of contents**:
The list of a page's headings shown beside its content, each linking to that heading in the page as currently shown.
_Avoid_: outline, TOC sidebar, "on this page" (that is the UI label)

**Attachment**:
A file uploaded to a page and referenced from its content. Readers reach it through a short-lived signed link, never a permanent URL.
_Avoid_: upload, file, asset

**Attachment reference**:
The stable pointer to an attachment stored inside page content. It never expires and is exchanged for a signed link only when the page is shown.
_Avoid_: placeholder (that is the empty-editor hint), virtual URL, attachment link

**Signed link**:
A short-lived URL that lets the current reader fetch one attachment's bytes. Obtained from an attachment reference and discarded when it expires.
_Avoid_: signed URL, download URL, public URL

**Unavailable attachment**:
An attachment reference whose attachment no longer belongs to the page being shown, for example because it was deleted or the reference was pasted from another page.
_Avoid_: broken attachment, missing file, failed attachment

**Attachment type**:
The kind of content an attachment holds, such as a PDF or a PNG image. The wiki accepts a fixed list of attachment types, each with its own size limit.
_Avoid_: file type, MIME type, format

### Search

**Passage**:
A stretch of text taken from a page or an attachment, short enough to be found and quoted on its own.
_Avoid_: chunk, fragment, snippet

**Search index**:
The searchable record of every hub's content, kept as passages. It follows the content: saving a page or adding an attachment updates it, and deleting either removes their passages. An attachment with no readable text, such as an image or a legacy Word document, contributes no passages.
_Avoid_: vector store, RAG index, embeddings

### Chat

**Answer**:
The assistant's message in reply to a user message. It may still be arriving.
_Avoid_: response, completion, reply

**Chat Session**:
A conversation with the assistant, optionally scoped to one hub. Holds an ordered list of messages and the sources each answer cited.
_Avoid_: thread, conversation, chat

**Message**:
One turn in a chat session, written either by the user or by the assistant.
_Avoid_: turn, prompt, entry

**Source**:
A passage the assistant drew on for an answer.
_Avoid_: citation, reference, chunk

### People and access

**User**:
Someone with an account. Has exactly one global role.
_Avoid_: account, principal

**Global role**:
A user's standing across the whole wiki: `user` or `admin`. A system administrator may change another user's global role, never their own.
_Avoid_: role (unqualified), system role, permission

**System administrator**:
A user whose global role is `admin`. May create hubs and manage users. System administrators are peers: any of them may deactivate another or take the role away, and none may do either to themselves.
_Avoid_: admin (unqualified), administrator (unqualified), global admin, superadmin, owner

**Deactivated user**:
A user who may no longer sign in. Keeps the account, the global role and every hub membership, so reactivating restores all of them.
_Avoid_: disabled user, blocked user, banned user, deleted user

**Member**:
A user who has been given a hub role in a specific hub.
_Avoid_: participant, collaborator

**Hub role**:
What a member may do inside one hub: `viewer`, `editor`, or `hub administrator`. System administrators act as hub administrator everywhere without being members.
_Avoid_: role (unqualified), membership level, permission

**Hub administrator**:
The hub role that may change membership and settings of that hub. Always say "hub administrator" or "system administrator"; bare "administrator" or "admin" is ambiguous.
_Avoid_: admin, administrator (unqualified), hub admin, owner

**Session**:
A signed-in user's authenticated state in the browser, backed by a token. Ends on sign-out or when the server stops accepting the token.
_Avoid_: login, auth state, token (when you mean the whole signed-in state)
