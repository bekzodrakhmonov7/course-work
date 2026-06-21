"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Icon } from "@/components/ui/icon";
import { Spinner } from "@/components/ui/spinner";
import {
  createComment,
  deleteComment,
  listComments,
  updateComment,
  type CommentPublic,
} from "@/lib/api";

interface PageCommentsProps {
  hubId: string;
  pageId: string;
  token: string;
  currentUserId: string | null;
  canModerate?: boolean;
}

interface CommentNode extends CommentPublic {
  children: CommentNode[];
}

function buildTree(flat: CommentPublic[]): CommentNode[] {
  const byId = new Map<string, CommentNode>();
  flat.forEach((c) => byId.set(c.id, { ...c, children: [] }));
  const roots: CommentNode[] = [];
  byId.forEach((node) => {
    if (node.parent_comment_id && byId.has(node.parent_comment_id)) {
      byId.get(node.parent_comment_id)!.children.push(node);
    } else {
      roots.push(node);
    }
  });
  return roots;
}

function timeAgo(dateStr: string): string {
  const diff = Date.now() - new Date(dateStr).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  return new Date(dateStr).toLocaleDateString();
}

function initials(name: string | null, email: string | null): string {
  const source = name || email || "?";
  const parts = source.split(/[\s@._-]+/).filter(Boolean);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return source.slice(0, 2).toUpperCase();
}

export function PageComments({
  hubId,
  pageId,
  token,
  currentUserId,
  canModerate,
}: PageCommentsProps) {
  const [comments, setComments] = useState<CommentPublic[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [composerBody, setComposerBody] = useState("");
  const [composerOpen, setComposerOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const list = await listComments(hubId, pageId, token);
      setComments(list);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load comments");
    } finally {
      setLoading(false);
    }
  }, [hubId, pageId, token]);

  useEffect(() => {
    setLoading(true);
    refresh();
  }, [refresh]);

  const tree = useMemo(() => buildTree(comments), [comments]);

  const handleCreate = async (body: string, parentId: string | null) => {
    setSubmitting(true);
    try {
      const created = await createComment(
        hubId,
        pageId,
        { body, parent_comment_id: parentId },
        token
      );
      setComments((prev) => [...prev, created]);
      return created;
    } catch (err) {
      throw err instanceof Error ? err : new Error("Failed to post comment");
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpdate = async (commentId: string, body: string) => {
    const updated = await updateComment(
      hubId,
      pageId,
      commentId,
      { body },
      token
    );
    setComments((prev) =>
      prev.map((c) => (c.id === commentId ? updated : c))
    );
  };

  const handleDelete = async (commentId: string) => {
    await deleteComment(hubId, pageId, commentId, token);
    // Remove the comment and all its descendants from local state.
    setComments((prev) => {
      const toRemove = new Set<string>([commentId]);
      let changed = true;
      while (changed) {
        changed = false;
        prev.forEach((c) => {
          if (
            c.parent_comment_id &&
            toRemove.has(c.parent_comment_id) &&
            !toRemove.has(c.id)
          ) {
            toRemove.add(c.id);
            changed = true;
          }
        });
      }
      return prev.filter((c) => !toRemove.has(c.id));
    });
  };

  const handleSubmitTopLevel = async () => {
    const body = composerBody.trim();
    if (!body) return;
    try {
      await handleCreate(body, null);
      setComposerBody("");
      setComposerOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to post comment");
    }
  };

  if (loading) {
    return (
      <section className="mt-10 pt-5 border-t border-[#C3C6D7]">
        <h2 className="text-base font-semibold text-[#0B1C30] mb-4">Comments</h2>
        <div className="flex items-center justify-center py-6">
          <Spinner />
        </div>
      </section>
    );
  }

  return (
    <section className="mt-10 pt-5 border-t border-[#C3C6D7]">
      <h2 className="text-base font-semibold text-[#0B1C30] mb-4">
        Comments {comments.length > 0 && `(${comments.length})`}
      </h2>

      {error && (
        <div className="mb-4 rounded-lg border border-[#DC2626]/30 bg-[#DC2626]/5 px-3 py-2 text-sm text-[#DC2626]">
          {error}
        </div>
      )}

      {/* Top-level composer */}
      <div className="mb-5">
        {composerOpen ? (
          <>
            <textarea
              value={composerBody}
              onChange={(e) => setComposerBody(e.target.value)}
              placeholder="Write a comment… (Markdown supported)"
              rows={2}
              autoFocus
              className="w-full rounded-lg border border-[#C3C6D7] bg-white px-3 py-2 text-sm text-[#0B1C30] placeholder:text-[#737686] focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20 transition-colors resize-y"
            />
            <div className="mt-2 flex justify-end gap-2">
              <button
                onClick={() => {
                  setComposerOpen(false);
                  setComposerBody("");
                }}
                disabled={submitting}
                className="inline-flex items-center justify-center rounded-md px-3 py-1.5 text-[13px] font-medium text-[#737686] hover:bg-[#F1F4FF] transition-colors disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                onClick={handleSubmitTopLevel}
                disabled={!composerBody.trim() || submitting}
                className="inline-flex items-center justify-center rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[#1D4ED8] active:scale-[0.98] transition-all disabled:cursor-not-allowed disabled:opacity-50"
              >
                {submitting ? "Posting…" : "Comment"}
              </button>
            </div>
          </>
        ) : (
          <button
            onClick={() => setComposerOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[#1D4ED8] active:scale-[0.98] transition-all"
          >
            <Icon name="add_comment" className="text-[16px]" />
            Comment
          </button>
        )}
      </div>

      {tree.length === 0 ? (
        <p className="text-sm text-[#737686] italic py-4">
          No comments yet. Start the conversation.
        </p>
      ) : (
        <div className="space-y-3">
          {tree.map((node) => (
            <CommentItem
              key={node.id}
              node={node}
              depth={0}
              currentUserId={currentUserId}
              canModerate={canModerate}
              submitting={submitting}
              onCreateReply={handleCreate}
              onUpdate={handleUpdate}
              onDelete={handleDelete}
            />
          ))}
        </div>
      )}
    </section>
  );
}

interface CommentItemProps {
  node: CommentNode;
  depth: number;
  currentUserId: string | null;
  canModerate?: boolean;
  submitting: boolean;
  onCreateReply: (body: string, parentId: string) => Promise<CommentPublic>;
  onUpdate: (commentId: string, body: string) => Promise<void>;
  onDelete: (commentId: string) => Promise<void>;
}

function CommentItem({
  node,
  depth,
  currentUserId,
  canModerate,
  submitting,
  onCreateReply,
  onUpdate,
  onDelete,
}: CommentItemProps) {
  const isOwn = currentUserId !== null && node.created_by_id === currentUserId;
  const [replyOpen, setReplyOpen] = useState(false);
  const [replyBody, setReplyBody] = useState("");
  const [editing, setEditing] = useState(false);
  const [editBody, setEditBody] = useState(node.body);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState("");

  const displayName = node.created_by?.full_name || node.created_by?.email || "Unknown";
  const edited = node.updated_at !== node.created_at;

  const submitReply = async () => {
    const body = replyBody.trim();
    if (!body) return;
    setBusy(true);
    setError("");
    try {
      await onCreateReply(body, node.id);
      setReplyBody("");
      setReplyOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reply");
    } finally {
      setBusy(false);
    }
  };

  const saveEdit = async () => {
    const body = editBody.trim();
    if (!body || body === node.body) {
      setEditing(false);
      return;
    }
    setBusy(true);
    setError("");
    try {
      await onUpdate(node.id, body);
      setEditing(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update");
    } finally {
      setBusy(false);
    }
  };

  const confirmAndDelete = async () => {
    setBusy(true);
    setError("");
    try {
      await onDelete(node.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete");
      setConfirmDelete(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={depth > 0 ? "pl-4 border-l border-[#C3C6D7]" : ""}>
      <div className="py-2">
        <div className="flex items-center gap-2 mb-1.5">
          <div className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#F1F4FF] text-xs font-semibold text-[#2563EB]">
            {initials(node.created_by?.full_name ?? null, node.created_by?.email ?? null)}
          </div>
          <span className="text-[13px] font-medium text-[#0B1C30]">{displayName}</span>
          <span className="text-xs text-[#737686]">{timeAgo(node.created_at)}</span>
          {edited && (
            <span className="text-xs text-[#737686] italic">(edited)</span>
          )}
        </div>

        {editing ? (
          <div className="mb-2">
            <textarea
              value={editBody}
              onChange={(e) => setEditBody(e.target.value)}
              rows={2}
              autoFocus
              className="w-full rounded-lg border border-[#C3C6D7] bg-white px-3 py-2 text-sm text-[#0B1C30] focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20 transition-colors resize-y"
            />
            <div className="mt-2 flex items-center gap-2">
              <button
                onClick={saveEdit}
                disabled={busy || !editBody.trim()}
                className="rounded-md bg-[#2563EB] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#1D4ED8] disabled:opacity-50 transition-colors"
              >
                Save
              </button>
              <button
                onClick={() => {
                  setEditing(false);
                  setEditBody(node.body);
                }}
                disabled={busy}
                className="rounded-md px-3 py-1.5 text-xs font-medium text-[#737686] hover:bg-[#F1F4FF] transition-colors"
              >
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <div className="comment-body text-sm text-[#0B1C30] ml-7">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>
              {node.body}
            </ReactMarkdown>
          </div>
        )}

        {error && (
          <div className="ml-7 mt-1.5 text-xs text-[#DC2626]">{error}</div>
        )}

        {/* Actions */}
        {!editing && (
          <div className="ml-7 mt-1.5 flex items-center gap-3">
            {depth < 2 && (
              <button
                onClick={() => {
                  setReplyOpen((v) => !v);
                  setReplyBody("");
                }}
                className="inline-flex items-center gap-1 text-xs font-medium text-[#737686] hover:text-[#2563EB] transition-colors"
              >
                <Icon name="reply" className="text-[14px]" />
                Reply
              </button>
            )}
            {isOwn && (
              <button
                onClick={() => {
                  setEditing(true);
                  setEditBody(node.body);
                }}
                className="inline-flex items-center gap-1 text-xs font-medium text-[#737686] hover:text-[#2563EB] transition-colors"
              >
                <Icon name="edit" className="text-[14px]" />
                Edit
              </button>
            )}
            {(isOwn || canModerate) && (
              <>
                {confirmDelete ? (
                  <>
                    <span className="text-xs text-[#737686]">Delete?</span>
                    <button
                      onClick={confirmAndDelete}
                      disabled={busy}
                      className="text-xs font-medium text-[#DC2626] hover:underline"
                    >
                      Yes
                    </button>
                    <button
                      onClick={() => setConfirmDelete(false)}
                      disabled={busy}
                      className="text-xs font-medium text-[#737686] hover:underline"
                    >
                      No
                    </button>
                  </>
                ) : (
                  <button
                    onClick={() => setConfirmDelete(true)}
                    className="inline-flex items-center gap-1 text-xs font-medium text-[#737686] hover:text-[#DC2626] transition-colors"
                  >
                    <Icon name="delete" className="text-[14px]" />
                    Delete
                  </button>
                )}
              </>
            )}
          </div>
        )}

        {/* Reply composer */}
        {replyOpen && (
          <div className="ml-7 mt-2">
            <textarea
              value={replyBody}
              onChange={(e) => setReplyBody(e.target.value)}
              placeholder={`Reply to ${displayName}…`}
              rows={2}
              autoFocus
              className="w-full rounded-lg border border-[#C3C6D7] bg-white px-3 py-2 text-sm text-[#0B1C30] placeholder:text-[#737686] focus:border-[#2563EB] focus:outline-none focus:ring-2 focus:ring-[#2563EB]/20 transition-colors resize-y"
            />
            <div className="mt-2 flex items-center gap-2">
              <button
                onClick={submitReply}
                disabled={busy || !replyBody.trim()}
                className="rounded-md bg-[#2563EB] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#1D4ED8] disabled:opacity-50 transition-colors"
              >
                {busy ? "Posting…" : "Reply"}
              </button>
              <button
                onClick={() => {
                  setReplyOpen(false);
                  setReplyBody("");
                }}
                disabled={busy}
                className="rounded-md px-3 py-1.5 text-xs font-medium text-[#737686] hover:bg-[#F1F4FF] transition-colors"
              >
                Cancel
              </button>
            </div>
          </div>
        )}
      </div>

      {node.children.length > 0 && (
        <div className="mt-1 space-y-1">
          {node.children.map((child) => (
            <CommentItem
              key={child.id}
              node={child}
              depth={depth + 1}
              currentUserId={currentUserId}
              canModerate={canModerate}
              submitting={submitting}
              onCreateReply={onCreateReply}
              onUpdate={onUpdate}
              onDelete={onDelete}
            />
          ))}
        </div>
      )}
    </div>
  );
}
