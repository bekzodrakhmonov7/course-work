# Course Work Wiki

A Confluence-like knowledge base: people organise pages into hubs, keep every edit as a version, attach files, and ask a chat assistant questions grounded in hub content.

## Language

### Content

**Hub**:
A named space that owns a set of pages and a list of members. The unit of access control. A system administrator creates it and names its first hub administrator in the same act; a hub is never created without one.
_Avoid_: project, space, workspace

**Archived hub**:
A hub a system administrator has retired. Its members still read it; nobody changes its pages or attachments and no question is answered from it. Its hub administrators still decide who its members are. Any system administrator may bring it back, and then it is a hub like any other again.
_Avoid_: closed hub, deleted hub, inactive hub

**Hub without its embedding model**:
A hub whose embedding model is unavailable, because its cloud provider is switched off. Its members still read and change it, but no question is taken in it and new versions wait to be indexed, the versions before them staying current and searchable; it ends on its own when the model is available again. Its passages are never rebuilt by another model.
_Avoid_: hub under maintenance, locked hub, reindexing hub, paused hub

**Page**:
A document inside a hub, with a title and rich-text content. Viewers see its current version, editors and hub administrators its newest one, always under its current title. Any editor edits any page of the hub, but moves and deletes only a page they created themselves; a hub administrator moves and deletes any. Deleting a page makes it a deleted page, with its versions and attachments.
_Avoid_: article, document, note

**Child page**:
A page placed under another page of the same hub, its parent page. Deleting a page deletes its child pages with it, whoever created them, and restoring it brings them back.
_Avoid_: subpage, nested page

**Page tree**:
The pages of a hub arranged by parent page: child pages under their parent, the pages of one level in alphabetical order of title. Moving a page changes only which page it stands under, and takes its child pages along. A viewer sees a page whose parent has no current version yet at the top of the hub.
_Avoid_: hierarchy, page list (that is the hub's recently changed pages), navigation

**Deleted page**:
A page taken out of view, out of search and out of answers, but restorable for a limited time: by any hub administrator, or by the editor who created it, unless it was a hub administrator who deleted it. Whoever may restore it may first read it as it was; nobody else sees it at all. Restoring brings the page back with everything under it that was deleted with it and is still deleted, whoever created that; a page whose parent is still deleted comes back at the top of the hub. After the time runs out it is gone for good; the time is one for the whole wiki, set by a system administrator, a change of it leaves pages already deleted as they were, and it keeps running while the hub is archived, though nothing is restored there.
_Avoid_: trashed page, archived page, removed page

**Version**:
An immutable snapshot of a page's content, numbered per page, with its author, time and change summary. The title is not part of it: renaming a page creates no version, and neither does moving it or a save that leaves the content as it was. Restoring a version creates a new version with the old content rather than rewriting history. The newest version is the last one saved that was not rejected.
_Avoid_: revision, history entry

**Current version**:
The version of a page or an attachment that answers come from and that viewers see. A new version becomes current only once its indexing is complete, at one moment; until then the previous one stays current. A version that never became current (skipped or rejected) is shown only to editors and hub administrators.
_Avoid_: latest version, live version, published version

**Index status**:
How far a version has come on its way to being answerable: queued, indexing, done, failed, held by the scan, rejected, skipped (overtaken by a newer version before it became current), or not searchable. Failed means the content itself cannot be indexed, such as a damaged file. While it is the wiki's own means that fail, the version stays queued or indexing, marked as delayed, and the wiki keeps trying without limit. Shown to editors and hub administrators only.
_Avoid_: indexing state, job status, sync status

**Flagged version**:
A version in which the content scan found text that looks like instructions aimed at the assistant. It is held until a hub administrator approves it, and then becomes current as usual, or rejects it, with a note to the editor if they wish, and then it never becomes current. Either is decided for the version as a whole. An approval is remembered for the fragments it covered: a later version of the same page or attachment is held only for fragments not yet approved there.
_Avoid_: quarantined version, suspicious content, blocked upload

**Content scan**:
The check a new version's text passes before the version can become current, looking for text that looks like instructions aimed at the assistant. It has two parts: a fixed list of patterns, the same in every hub, and a judgement by the hub's scan's model. A version whose scan could not be made waits; it is never made current unscanned.
_Avoid_: moderation, filter, guardrail, injection check

**Malware scan**:
The check every attachment's bytes pass before the wiki stores them, hands them over or reads them for the search index: a scanner of known malware, run by the installation itself on its own server, so that no file leaves the organisation to be scanned. A file the scanner flags is refused, and so is one it gives no verdict on, because it cannot be reached or the file passes its limits; neither is ever taken for clean. An attachment stored before the scan existed, or brought back by a restore, is scanned before it is first handed over. It tells malware that is already known, by signatures the installation keeps current; it has nothing to do with the content scan, which reads text for instructions aimed at the assistant.
_Avoid_: antivirus check, virus scan, content scan (that is the other one), quarantine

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
The kind of content an attachment holds, such as a PDF or a PNG image, told by the file name's extension and checked against the content. The wiki accepts a fixed list of attachment types, and one size limit holds for all of them: a wiki-wide setting, 25 MB to start with. A Word, Excel or PowerPoint file is also held to a second wiki-wide setting, 100 MB to start with, for what its archive declares it unpacks to. Some types are searchable, their text becoming passages; the others, such as images and legacy Word documents, are only kept, downloaded or shown.
_Avoid_: file type, MIME type, format

### Search

**Passage**:
A stretch of text taken from a page or an attachment, short enough to be found on its own. It holds content only: the page's title is not in it and is not given to the assistant. Its sentences, cut by the same rules in every language, are what an answer quotes.
_Avoid_: chunk, fragment, snippet

**Search index**:
The searchable record of every hub's content, kept as passages. It follows the content: saving a page or adding an attachment updates it, and deleting either takes their passages out of search. An attachment of a type that is not searchable, such as an image or a legacy Word document, contributes no passages.
_Avoid_: vector store, RAG index, embeddings

**Word search**:
The part of the search that finds passages sharing words with the question, beside the search by closeness of meaning. A word is an unbroken run of letters and digits; anything else only separates words, so a code such as INV-2024 is two words. A word matches only when it is spelled the same, ignoring case and the marks on Latin letters: another form of the word is a different word, and no word is ignored. A passage is found when it holds any word of the question that is not common in the hub, and a word rare in the hub counts for more than a less rare one. A word is common in a hub when more than 20 of its passages hold it and they are more than a fifth of the hub's passages; such a word finds nothing by itself. It looks at the text of passages only, so not at a page's title or a file's name. It follows no rules of any language, works the same in every hub and has no setting.
_Avoid_: keyword search, full-text search, lexical search, language rules, language rules setting

**Relevance limit**:
How well the best sentence of the passages found must fit a question, as the reranking model judges, before the question ends "not found" without the assistant being asked. One number for the reranking model, entered by a system administrator from a measurement on prepared questions. It is applied to the first question of a chat session only.
_Avoid_: closeness limit (the earlier limit by closeness of meaning, which it replaces), similarity threshold, score cutoff, minimum score

### Models

**Provider**:
A service that runs models for the wiki, registered by a system administrator on the administration page with its models and with its location declared: an on-premises provider or a cloud provider. Its kind and location never change once registered; its address and access key may. A provider or model is never removed while a hub uses it; a cloud provider is switched off instead, and while it is off no hub uses its models. Registering a model does not fetch it onto the provider.
_Avoid_: vendor, backend, gateway, LLM provider, runtime

**On-premises provider**:
A provider the organisation declares to run on its own infrastructure; the location is declared, never guessed from the provider's name or address. Its models are permitted in every hub, and it cannot be switched off. One of its answering models and one of its embedding models are the installation's defaults, which a hub starts with and returns to.
_Avoid_: local provider, self-hosted provider, Ollama (that is one kind of provider)

**Installation's default**:
The answering model and the embedding model of an on-premises provider that the system administrator names as the installation's defaults. A hub's answering model is either the installation's default, which the hub then follows when the default is changed, or a model its hub administrator chose by name, which stays when the default is changed, even if it is the default at the moment of choosing. Every hub keeps the embedding model it was created with: when the default embedding model is changed, the hubs that followed it keep the former one by name, and only hubs created afterwards start with the new one.
_Avoid_: fallback model, base model, unset model, pinned model

**Cloud provider**:
A provider run outside the organisation's infrastructure, by another company. Registering one is the system administrator's statement that the organisation may send it text; the wiki records no agreement for it. Its models are permitted only in hubs whose model policy is "any configured provider".
_Avoid_: external provider, remote provider, third-party API, a company's name

**Model policy**:
A hub's rule of which providers may receive its text, "local only" (on-premises providers only, the starting value) or "any configured provider", set by the system administrator when creating the hub and never changed afterwards. It governs every model the hub uses: answering, embedding and the scan's model. A model is permitted in a hub when its provider is switched on and is either on-premises or the hub's policy is "any configured provider"; a model not permitted is never used, and no other provider stands in for it.
_Avoid_: AI policy, privacy mode, data residency, provider policy

**Answering model**:
The model that writes a hub's answers, one for the whole hub, chosen by its hub administrator among the models its model policy permits; the person asking does not choose. A change takes effect with the next question.
_Avoid_: generation model, chat model, LLM, the assistant (that is what the members talk to)

**Embedding model**:
The model that turns a hub's passages and questions into the form the search by closeness of meaning compares. The system administrator sets it when creating the hub, among the models its model policy permits, and it never changes afterwards. A question is compared only with passages made by the hub's own embedding model.
_Avoid_: indexing model, vectoriser, encoder

**Reranking model**:
The model that judges how well each sentence of the passages found fits a question, choosing the sentences the answering model may quote: the best ten by default, each given with its neighbours, the sentences next to it in its passage, two to each side by default, which are given for their place and not for their score. One for the whole installation, always at an on-premises provider and named by the operator; hubs do not choose it. Without it no question is answered.
_Avoid_: reranker, cross-encoder, relevance model

**Checking model**:
The model that judges whether a sentence of an answer follows from the quotes it names. One for the whole installation, always at an on-premises provider and named by the operator; hubs do not choose it. Its limit is set by a system administrator. Without it an answer shows its quotes alone.
_Avoid_: verifier, NLI model, judge, fact checker

**Scan's model**:
The model that judges a hub's passages for the content scan: always the hub's answering model.
_Avoid_: moderation model, classifier, guard model

### Chat

**Assistant**:
What a member of a hub talks to in a chat session: the search of the hub's content, the choice of the sentences given, the answering model and the checks of its answer, taken together. It is no model itself; the answering model is one part of it.
_Avoid_: agent, chatbot, bot

**Answer**:
The assistant's message in reply to a user message: its verified sentences, each with the quotes it names, and the quotes of its removed sentences standing alone. It arrives a sentence at a time, each shown only once checked.
_Avoid_: response, completion, reply

**Quote number**:
The number by which a sentence of an answer names a quote it is taken from, in square brackets after the sentence; one sentence names at most three. The sentences given for one question, chosen and neighbours alike, are numbered from one in the order of reading, grouped by page or attachment and then by passage, so a number holds for that question's answer alone and is the same to the answering model, to the asker and in the question record; a number that matches no sentence given names nothing and is an invented quote number. A sentence of the answer naming no quote is never shown.
_Avoid_: passage number (the earlier way an answer named whole passages), citation, footnote, reference

**Quote**:
A sentence of a passage shown to the asker word for word as it stands in the documentation, as evidence for an answer, under the sentence of the answer that names it. Its words are never the answering model's own. Quotes are shown open; the asker may fold them.
_Avoid_: citation, excerpt, snippet, evidence, highlight

**Invented quote number**:
A number in square brackets in an answer, outside code, that matches no sentence given for its question. It names nothing, and a sentence of the answer naming nothing else is not shown. The question record keeps it.
_Avoid_: invented passage number, unsupported citation, invalid reference, hallucinated citation

**Verified sentence**:
A sentence of an answer, written by the answering model, that names at least one quote and passes the check against the quotes it names: every number in it stands in them as written, and the checking model finds that it follows from them. Only verified sentences of an answer are shown.
_Avoid_: checked claim, supported statement, grounded sentence

**Removed sentence**:
A sentence of an answer that names a quote but fails the check. Its words are never shown; its quotes stay in its place, standing alone, with a small note that a sentence was removed as not confirmed by the documentation. The question record keeps it with why it failed. A sentence that computes or gives an example, saying a number its quotes do not, is removed.
_Avoid_: rejected sentence, hallucination, filtered sentence

**Grounded answer**:
An answer that shows at least one quote. Every answer the asker sees is grounded: one that would show no quote ends "not found" instead. An answer given before answers showed quotes is grounded when it names at least one passage by the earlier passage number.
_Avoid_: cited answer, verified answer, supported answer

**Model label**:
The line under an answer naming the answering model that wrote it, by its name and its provider's, and whether the question left the organisation: it stayed on an on-premises provider or was sent to a cloud provider. It is kept with the answer when the answer is written and never changed, so a later change of the hub's answering model, or a provider switched off, leaves the labels of earlier answers as they were. The question left the organisation if the hub's embedding model, which searched for it, or the answering model runs at a cloud provider. A "not found" sentence no model was asked for names no model but says where the question went, one the answering model decided has its label, and an answer given before answers were labelled has none. An answer cut short or failed has the label as far as the question went, shown but not kept, as the answer is not; an error before any word says only where the question went.
_Avoid_: model badge, provenance, attribution

**Chat Session**:
A conversation with the assistant inside exactly one hub, visible only to the person who started it and only while they are a member of that hub. Its answers come from that hub alone. Holds an ordered list of messages and the sources each answer named. It has a title, taken from its first question until its owner renames it; renaming leaves it where it stood in the owner's list. While the hub is archived or without its embedding model it takes no new question, but its owner still reads it and may rename or delete it.
_Avoid_: thread, conversation, chat

**Exchange**:
A question in a chat session together with the answer stored after it, an answer ending "not found" included; a question that got no answer is no exchange and is never given to the answering model again. With each question the answering model receives the last three exchanges of its chat session, a wiki-wide setting, their answers as their verified sentences without quotes or quote numbers, and never the whole session, so a later question is understood in the light of those three alone.
_Avoid_: turn, round

**Follow-up question**:
A question of a chat session that cannot be understood without the exchanges before it. It is a word for what an asker means and for a category of questions: the wiki cannot tell one from any other later question, a question after the first of its chat session.
_Avoid_: follow-up used for any later question; clarification; continuation

**Message**:
One contribution to a chat session, written either by the user or by the assistant. It is the owner's copy of the conversation, separate from the question record the organisation keeps.
_Avoid_: turn, prompt, entry

**Not found**:
The way an exchange ends when the hub's content does not answer the question: either nothing found there relates to it, no sentence reaching the relevance limit, or what was found relates to it but the answer quotes none of it. The wiki decides it, never the answering model's own words. The asker sees one fixed sentence naming the hub, the same in both cases and without sources; the question record keeps which of the two it was. A hub with no content ends every question this way. A question answered in part is answered, not "not found"; a request about an earlier answer of the same chat session is met from that answer.
_Avoid_: no answer, no results, refusal, fallback, unanswered

**Question record**:
The organisation's account of one question: who asked, in which hub and chat session, what was found, what was answered, which quotes the answer showed, which sentences were removed and why, which invented quote numbers it held, how well the sentences found fitted the question, with which wording of the instructions to the answering model, by which provider and model, how long the search took, how long until the first words and how long in all, how much text went to the model and came back, and how it ended. Made for every question, whatever its end: answered; unsupported, an answer that arrived whole holding an invented quote number; not found; failed, the model not answering in time included; or stopped by the asker. An answer shown to the asker in full has its record, and the record says so, whatever happens to the connection afterwards. What was found is kept as the versions the passages came from, not as a copy of their text. Kept for a set period, one for the whole wiki and set by a system administrator, whatever the asker does with their chat session, and never changed. A hub's administrators read its records and export them, with the day each was asked but no time of day, never who asked nor in which chat session; its editors see only its questions that ended "not found", as the gap report; a system administrator sees the text of no question, only how many questions each person asked, and their export of a person's data holds none of that person's question records or chat sessions, which the person alone exports. Nobody sees in the wiki who asked a question beside its text.
_Avoid_: log, audit entry, history

**Gap report**:
The gaps of a hub, shown to its editors and hub administrators alike, the gap asked most often first and, between equals, the one asked most recently. It shows nobody who asked and no time of day. It is made from the question records as they are, so a question leaves it when its record's period ends.
_Avoid_: not found questions, unanswered questions, question analytics, question log

**Gap**:
One line of the gap report: the questions of a hub that ended "not found" and read the same once letter case, spacing, the marks on Latin letters and punctuation at either end are set aside. It shows the question, how many times it was asked (each asking counts, not each person), the day it was last asked, and which of the two ways of "not found" that last time ended. Differently worded questions are different gaps. Nothing marks a gap as dealt with: once the documentation answers it, it stops growing.
_Avoid_: unanswered question, missing topic, report entry

**AI notice**:
What a user is told before their first question anywhere in the wiki: that answers are written by an AI from the hub's pages and may be wrong, so that before acting on something important they open the source or ask a person; that each question and its answer are kept as a question record for the set period, even if they delete the chat session; who sees those records: the hub's administrators its questions and answers, its editors the questions that went unanswered, and system administrators only how many questions each person asked and how many tokens they used, their name shown beside no question in the wiki; that the records serve the documentation, never the judging of employees; and that nothing personal belongs in a question. The user acknowledges it once, for the whole wiki; until then they may read but not ask. Acknowledging is being informed, not consenting. The same text holds for everyone and nobody changes it. Whenever its text changes, the period included, everyone acknowledges it again before their next question; changes to the documentation never ask for that.
_Avoid_: disclaimer, consent, terms, privacy policy, banner

**Source**:
A passage an answer quotes, shown with its quote under the answer's sentence together with the title its page or attachment had when the answer was given; a passage given to the assistant that the answer does not quote is no source of it. Two passages of one page or attachment are two sources. It is kept with the answer as it was: its text and the version it came from, both shown when it is pointed at, and marked once that version is no longer the current one. It leads to its page as it is today, the page an attachment belongs to for an attachment; once its page or attachment is deleted it leads nowhere and says so, but its text stays readable with the answer.
_Avoid_: citation, reference, chunk

### People and access

**User**:
Someone with an account. Has exactly one global role.
_Avoid_: account, principal

**Global role**:
A user's standing across the whole wiki: `user` or `admin`. A system administrator may change another user's global role, never their own.
_Avoid_: role (unqualified), system role, permission

**System administrator**:
A user whose global role is `admin`. May create hubs, archive them and bring them back, send invitations, manage users, and see the providers and switch a cloud provider off and on. The global role gives nothing inside a hub: a system administrator reads, changes and asks only in the hubs they are a member of, by their hub role there. System administrators are peers: any of them may deactivate another or take the role away, and none may do either to themselves.
_Avoid_: admin (unqualified), administrator (unqualified), global admin, superadmin, owner

**Invitation**:
An offer of an account that a system administrator sends to an email address, naming the global role the new user will have. The person accepts it once, within the invitation's lifetime, by choosing their name and password, and only then becomes a user. A system administrator may revoke it or send it again, which voids the one sent before; an address has at most one pending invitation.
_Avoid_: invite, registration, sign-up, activation

**Deactivated user**:
A user who may no longer sign in. Keeps the account, the global role and every hub membership, so reactivating restores all of them.
_Avoid_: disabled user, blocked user, banned user, deleted user

**Lockout**:
The temporary closing of sign-in for an email address after several failed sign-ins in a row, a wrong code in two-step sign-in counting the same as a wrong password, whether or not the address belongs to a user. It ends on its own after a short time, or sooner through an unlock link. It touches nothing else: the account, the global role, the hub memberships and the sessions already open stay as they were.
_Avoid_: blocked user, locked account, locked user, suspension, ban

**Email link**:
A single-use link that reaches a person only by email: the wiki never shows it and keeps only a hash of its token. An unlock link and a reset link are email links of a user, one of each at a time: a new one voids the one before, and none is sent within the link interval (a wiki-wide setting, a minute until set) of the last. An invitation is one too, held by the invitation rather than by a user. An email link that has expired, was used or replaced, or whose user is no longer active, is refused with one answer, whatever the reason.
_Avoid_: magic link, token link, one-time link

**Unlock link**:
A single-use link emailed to a user at their own request during a lockout of their address. Opening it ends the lockout and nothing more: it does not sign the person in and does not change the password.
_Avoid_: reset link (that one sets a new password), activation link, magic link

**Reset link**:
A single-use link emailed to a user who asked to reset their forgotten password. Opening it lets them choose a new password, and ends a lockout of their address; it does not sign them in. Asking again replaces it, at most once per link interval.
_Avoid_: unlock link (that one only ends a lockout), password link, magic link

**Link lifetime**:
For how long an invitation or a reset link works once sent: one lifetime for each, for the whole wiki, set by a system administrator in whole hours. A link keeps the expiry it was sent with, so a change holds only for links sent after it, an invitation sent again included.
_Avoid_: link TTL, token expiry, validity period

**Member**:
A user who has been given a hub role in a specific hub. A hub administrator of that hub may remove a member, themselves included. Removing takes the access away and erases nothing: the versions the person saved keep their name, and their chat sessions there come back if they are made a member again, with whatever hub role they are given then.
_Avoid_: participant, collaborator; for removing: kick, delete member, revoke access, leave

**Hub role**:
What a member may do inside one hub: `viewer`, `editor`, or `hub administrator`. Every member, whatever their hub role, may read the hub and ask questions in it; someone who is not a member may do neither, whatever their global role.
_Avoid_: role (unqualified), membership level, permission

**Hub administrator**:
The hub role that may change membership and settings of that hub. A hub's last active hub administrator keeps the role, and stays a member, until another is named. If a hub is left with none, because its only one was deactivated, a system administrator may name a new one, themselves included, and in no other case. Always say "hub administrator" or "system administrator"; bare "administrator" or "admin" is ambiguous.
_Avoid_: admin, administrator (unqualified), hub admin, owner

**Hub directory**:
The one list of all hubs that every system administrator sees: each hub's name, description, model policy, embedding model, whether it is archived, and whether it has an active hub administrator. It is where a hub is archived and brought back. It shows nothing of a hub's content and nothing of who its members are.
_Avoid_: hub list (that is what a member sees), hub admin panel

**Indexing overview**:
What every system administrator sees of indexing across the wiki: for each hub, how many versions are waiting, how many are delayed and why, how far a rebuild of the search index has come, and whether the hub is without its embedding model. Like the hub directory, it shows nothing of a hub's content: no titles and no text.
_Avoid_: indexing dashboard, job monitor, queue view

**Session**:
A signed-in user's authenticated state in one browser: a record the server keeps, and a token the browser holds in a cookie no script reads. Ends after an idle time without use or a lifetime after sign-in, wiki-wide settings (30 minutes and 12 hours until set, the lifetime never above 7 days) that an open session follows from its next request, on sign-out, and in every browser of the user when their password is changed or reset or they are deactivated; the browser that changed the password gets a new one. Only the wiki's own pages may change data with it.
_Avoid_: login, auth state, token (when you mean the whole signed-in state)

**Two-step sign-in**:
Signing in with the password and then a code from the user's authenticator. A user who has an authenticator always signs in this way. Nothing sent by email is ever the second step.
_Avoid_: 2FA, MFA, OTP, TOTP (as the name of the feature), two-factor authentication

**Two-step sign-in requirement**:
The one wiki-wide choice, made by any system administrator, of whether two-step sign-in is `required` of every user or `optional`. While it is required, a user without an authenticator can do nothing after the password but set one up, and nobody may turn their own off. While it is optional, each user decides for themselves.
_Avoid_: 2FA policy, MFA policy, enforcement

**Authenticator**:
The app on a user's own device that gives the codes for two-step sign-in, once the user has tied it to their account by entering a first code. A user has at most one. The user may move it to another device or, where two-step sign-in is optional, turn it off, proving both the password and a code; a system administrator may reset another user's, never their own.
_Avoid_: device, token, second factor, Google Authenticator (it is one such app among many)

**Recovery code**:
One of a set of single-use codes a user receives when setting up their authenticator, each accepted once in place of a code from it. Using one leaves the authenticator as it was. The user may ask for a new set, which voids the old one; resetting the authenticator voids them too.
_Avoid_: backup code, emergency code, one-time password

**Remembered browser**:
A browser in which a user, having just entered a code from their authenticator, chose not to be asked for a code again for a limited time. It spares the code only, never the password. The time is set by a system administrator, who may also switch remembering off, and it is not extended by signing in. All of a user's remembered browsers are forgotten when their password is changed or reset, when their authenticator is moved, turned off or reset, when they are deactivated, or when they ask.
_Avoid_: trusted device, trusted browser, remembered device

**Data key**:
One of the numbered keys the wiki encrypts what it stores with, kept in a secret file of their own, away from the data and from every backup. The newest, the highest number, encrypts; each encrypted value names the key that reads it and is tied to its place (an authenticator's user, an attachment file's path), so it is not read anywhere else. The API and the worker do not start without them. The operator adds a newer key and re-encrypts what is stored to it; an older key is deleted only once nothing uses it.
_Avoid_: the wiki's secret, master key, encryption key, JWT secret

### Oversight and limits

**Wiki-wide setting**:
A value for the whole wiki, not for a hub, that a system administrator sets on the administration page while the wiki runs, taking effect without a restart. Whatever the wiki can apply to itself while running is one: periods, link lifetimes, two-step sign-in, sessions, mail, limits and quotas, lockout, the password rule, indexing and the assistant's settings. Until one is set it has its default, and a change of one is a security event. A secret among them is never shown again once set.
_Avoid_: installation setting, configuration, preference

**Setting of the installation**:
A value the operator sets on the server, outside the wiki, for what the wiki needs before it can read its own database or what lies outside it: the database accounts, the data keys, the wiki's address, the containers and their limits. Never on the administration page.
_Avoid_: configuration, environment, wiki-wide setting

**Security event**:
The wiki's record of one act that matters to its security: a sign-in or a failed one, a lockout, an unlock or reset link sent or used, a change of two-step sign-in, an invitation, a change of an account, a role, a hub, a membership, a provider, a model, a period or a link lifetime, a flag or a decision of the content scan, a file flagged or left without a verdict by the malware scan, a refusal of access in a hub, a request refused for want of a session, of the role of a system administrator or of being the person asked about, or for what it names not being found where its address looks (whether it exists elsewhere or nowhere), a refusal by a limit, an error of a provider, the reading or export of a hub's question records, an export of a person's own data, a pseudonymisation of an account, a download of an attachment (an image shown in a page is not one), a data key added and the stored data re-encrypted. It names the kind of act, who acted (the email given, for someone without an account, or the operator, for an act on the server that no user of the wiki made), what it was about, the hub, how it ended (succeeded, failed or refused), the network address and the time, with a few short values of its kind; never a question, an answer or any text a user wrote. Kept with the act it records, or on its own when the act was refused; never changed or removed. System administrators read them; reading them is not itself one. Where the installation names a log destination, each is also sent there.
_Avoid_: audit log, log entry, audit event, activity

**Usage**:
How much the assistant is used, per hub and per person, over a period: the questions asked and the tokens that went in and out, counted from the question records, those of deleted chat sessions and removed members included. System administrators read it, as numbers and names, never a question or an answer.
_Avoid_: statistics, analytics, metrics, consumption, usage counter

**Daily token quota**:
How many tokens, in and out, one person may use a day across hubs, a wiki-wide setting. The day is the UTC day; past the quota a person's questions are refused until the next UTC midnight. A question still running counts once its record is written.
_Avoid_: credit, budget (that is the hub's); the person is told of "today's allowance"

**Daily token budget**:
How many tokens, in and out, all the members of one hub may use together a day, a wiki-wide setting, counted like the daily token quota. Past it every question in the hub is refused until the next UTC midnight, whoever asks.
_Avoid_: quota (that is the person's), hub limit, cap

**Questions per minute**:
How many questions one person may post in the last 60 seconds, across hubs, a wiki-wide setting. A question past it is refused until a minute after the oldest of those counted; a refused question is not counted.
_Avoid_: rate limit (unqualified, that is also the limit per network address), throttle

**Longest question**:
How many characters a question may have, a wiki-wide setting. The question box counts the characters near it and stops at it; the server refuses a longer question with the same sentence, giving its length.
_Avoid_: question length limit, max length, character limit

### The installation

**Backup**:
One file holding the wiki's database and its attachment files, taken one after the other while the wiki runs, encrypted to a public key whose private half only the operator holds, away from the server. It is made without being asked anything, so it can be scheduled, and never unencrypted; it never holds the data keys. A restore brings the database and the attachments back together, and needs the private key and the data keys of the installation the backup came from, saying so when the data keys do not fit. Where backups are kept, and for how long, is the organisation's choice.
_Avoid_: dump, snapshot, export (that is a person's own data, or a hub's question records)

**Log destination**:
The organisation's own log system, on another machine than the wiki's, that an installation names to have its logs sent to as they are made: every security event, by the worker, and every line of the process logs, by the log shipper. They go by syslog over TLS; the wiki checks the destination's certificate and proves itself with its own. What has arrived there, nobody who breaks into the wiki can rewrite; searching it and alerting on it are done there. An installation that names none keeps its logs on its own server only.
_Avoid_: SIEM, log server, collector, remote log, audit sink

**Log shipper**:
The container of an installation that sends the process logs to the log destination. It runs only where a log destination is named, reads the files Docker keeps the containers' output in, and reaches no container of the wiki.
_Avoid_: log agent, forwarder, log collector, sidecar

**Process log**:
What the containers of an installation write as they run, line by line: the API's and the worker's application log, and the output of the reverse proxy, the web client, the database and the model services. Kept by Docker on the server, and sent to the log destination where one is named. A security event writes a line there too, but the event itself is the record.
_Avoid_: application log (that is the API's and the worker's part of it), system log, container log

**Operator**:
The person who runs the installation on the server: sets it up, starts and upgrades it, makes and restores backups, and adds data keys and re-encrypts what is stored. Not a user of the wiki, and has no account in it; an act of theirs that is a security event names the operator, not a user.
_Avoid_: system administrator (that is a user of the wiki), admin, ops, sysadmin
