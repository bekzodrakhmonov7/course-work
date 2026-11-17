# Course Work Wiki

A Confluence-like knowledge base: people organise pages into hubs, keep every edit as a version, attach files, and ask a chat assistant questions grounded in hub content.

## Language

### Content

**Hub**:
A named space that owns a set of pages and a list of members. The unit of access control.
_Avoid_: project, space, workspace

**Archived hub**:
A hub a system administrator has retired. Its members still read it; nobody changes it and no question is answered from it. Archiving is final.
_Avoid_: closed hub, deleted hub, inactive hub

**Page**:
A document inside a hub, with a title and rich-text content. Viewers see its current version, editors and hub administrators its newest one, always under its current title. Deleting a page makes it a deleted page, with its versions and attachments.
_Avoid_: article, document, note

**Child page**:
A page placed under another page of the same hub, its parent page. Deleting a page deletes its child pages with it, and restoring it brings them back.
_Avoid_: subpage, nested page

**Deleted page**:
A page taken out of view, out of search and out of answers, but restorable for a limited time: by any hub administrator, or by the editor who deleted it. Restoring undoes that one deletion, child pages that went with it included; a page whose parent is still deleted comes back at the top of the hub. After the time runs out it is gone for good.
_Avoid_: trashed page, archived page, removed page

**Version**:
An immutable snapshot of a page's content, numbered per page, with its author, time and change summary. The title is not part of it: renaming a page creates no version, and neither does moving it or a save that leaves the content as it was. Restoring a version creates a new version with the old content rather than rewriting history. The newest version is the last one saved that was not rejected.
_Avoid_: revision, history entry

**Current version**:
The version of a page or an attachment that answers come from and that viewers see. A new version becomes current only once its indexing is complete, at one moment; until then the previous one stays current. A version that never became current (skipped or rejected) is shown only to editors and hub administrators.
_Avoid_: latest version, live version, published version

**Index status**:
How far a version has come on its way to being answerable: queued, indexing, done, failed, held by the scan, rejected, skipped (overtaken by a newer version before it became current), or not searchable. Shown to editors and hub administrators only.
_Avoid_: indexing state, job status, sync status

**Flagged version**:
A version in which the content scan found text that looks like instructions aimed at the assistant. It is held until a hub administrator approves it, and then becomes current as usual, or rejects it, and then it never becomes current.
_Avoid_: quarantined version, suspicious content, blocked upload

**Change summary**:
A short note on what a version changed, written by the editor who saved it or left empty. The wiki writes it itself for a page's first version and for a restore.
_Avoid_: commit message, edit note, comment

**Table of contents**:
The list of a page's headings shown beside its content, each linking to that heading in the page as currently shown.
_Avoid_: outline, TOC sidebar, "on this page" (that is the UI label)

**Attachment**:
A file uploaded to a page, under a name that is unique on that page regardless of letter case. Uploading a file of the same name again adds a new attachment version rather than a second attachment. Only members of the hub reach its bytes, and only while they are members; documents always arrive as downloads, and images are also shown inside the page. Deleting an attachment removes it with all its versions for good.
_Avoid_: upload, file, asset

**Attachment version**:
One uploaded file of an attachment, numbered per attachment, with its uploader and time. Never changed and never deleted on its own. Viewers list and download the versions that have been current, editors and hub administrators all of them; answers come from the current one.
_Avoid_: revision, file version, replacement

**Attachment reference**:
The stable pointer to an attachment stored inside page content. It names the attachment, not a version, so the page always shows or links the current version.
_Avoid_: placeholder (that is the empty-editor hint), virtual URL, attachment link, signed link

**Unavailable attachment**:
An attachment reference whose attachment no longer belongs to the page being shown, for example because it was deleted or the reference was pasted from another page.
_Avoid_: broken attachment, missing file, failed attachment

**Attachment type**:
The kind of content an attachment holds, such as a PDF or a PNG image, told by the file name's extension and checked against the content. The wiki accepts a fixed list of attachment types, each with its own size limit: 10 MB for an image, 50 MB for any other type. Some types are searchable, their text becoming passages; the others, such as images and legacy Word documents, are only kept, downloaded or shown.
_Avoid_: file type, MIME type, format

### Search

**Passage**:
A stretch of text taken from a page or an attachment, short enough to be found and quoted on its own.
_Avoid_: chunk, fragment, snippet

**Search index**:
The searchable record of every hub's content, kept as passages. It follows the content: saving a page or adding an attachment updates it, and deleting either removes their passages. An attachment of a type that is not searchable, such as an image or a legacy Word document, contributes no passages.
_Avoid_: vector store, RAG index, embeddings

**Word search**:
The part of the search that finds passages sharing words with the question, beside the search by closeness of meaning. A word matches when it is spelled the same or, in English and Lithuanian, is another form of the same word; no word is ignored. It works the same in every hub and has no setting.
_Avoid_: keyword search, full-text search, lexical search, language rules setting

### Chat

**Answer**:
The assistant's message in reply to a user message. It may still be arriving.
_Avoid_: response, completion, reply

**Chat Session**:
A conversation with the assistant inside exactly one hub, visible only to the person who started it and only while they are a member of that hub. Holds an ordered list of messages and the sources each answer cited.
_Avoid_: thread, conversation, chat

**Exchange**:
A question in a chat session together with its answer. A follow-up question is understood in the light of the last few exchanges.
_Avoid_: turn, round

**Message**:
One contribution to a chat session, written either by the user or by the assistant. It is the owner's copy of the conversation, separate from the question record the organisation keeps.
_Avoid_: turn, prompt, entry

**Question record**:
The organisation's account of one question: who asked, in which hub, what was found, what was answered, by which model, how long it took and how it ended. Kept for a set period whatever the asker does with their chat session, and never changed.
_Avoid_: log, audit entry, history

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
A user whose global role is `admin`. May create hubs, send invitations and manage users. System administrators are peers: any of them may deactivate another or take the role away, and none may do either to themselves.
_Avoid_: admin (unqualified), administrator (unqualified), global admin, superadmin, owner

**Invitation**:
An offer of an account that a system administrator sends to an email address, naming the global role the new user will have. The person accepts it once, within a limited time, by choosing their name and password, and only then becomes a user. A system administrator may revoke it or send it again, which voids the one sent before; an address has at most one pending invitation.
_Avoid_: invite, registration, sign-up, activation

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

**Hub directory**:
The one list of all hubs that every system administrator sees: each hub's name, description, whether it is archived, and whether it has an active hub administrator. It shows nothing of a hub's content and nothing of who its members are.
_Avoid_: hub list (that is what a member sees), hub admin panel

**Session**:
A signed-in user's authenticated state in the browser, backed by a token. Ends on sign-out or when the server stops accepting the token.
_Avoid_: login, auth state, token (when you mean the whole signed-in state)
