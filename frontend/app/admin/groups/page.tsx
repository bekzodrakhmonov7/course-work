"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { useAuth } from "@/components/auth-provider";
import { WikiLayout, WikiTopbar } from "@/components/wiki-layout";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { Table, Thead, Tbody, Tr, Th, Td } from "@/components/ui/table";
import {
  listGroups,
  createGroup,
  updateGroup,
  deleteGroup,
  type GroupPublic,
  type GroupCreatePayload,
  type GroupUpdatePayload,
} from "@/lib/api";

export default function AdminGroupsPage() {
  const router = useRouter();
  const { token, user } = useAuth();
  const [groups, setGroups] = useState<GroupPublic[]>([]);
  const [loading, setLoading] = useState(true);
  const [createOpen, setCreateOpen] = useState(false);
  const [editingGroup, setEditingGroup] = useState<GroupPublic | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    loadGroups();
  }, [token]);

  async function loadGroups() {
    if (!token) return;
    setLoading(true);
    try {
      const data = await listGroups(token);
      setGroups(data);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }

  async function handleDelete(groupId: string) {
    if (!token) return;
    try {
      await deleteGroup(groupId, token);
      setGroups((prev) => prev.filter((g) => g.id !== groupId));
    } catch {
      // ignore
    } finally {
      setDeletingId(null);
    }
  }

  if (!user) return null;
  if (!user.is_superuser) {
    router.push("/dashboard");
    return null;
  }

  return (
    <WikiLayout>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Admin", href: "/admin/users" },
          { label: "Groups" },
        ]}
        actions={
          <Button
            onClick={() => setCreateOpen(true)}
            className="gap-1.5"
            size="sm"
          >
            <Icon name="group_add" className="text-[18px]" />
            Create Group
          </Button>
        }
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6">
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Groups</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              Create groups to grant shared hub access
            </p>
          </div>

          {loading ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : groups.length === 0 ? (
            <EmptyState onCreate={() => setCreateOpen(true)} />
          ) : (
            <Table>
              <Thead>
                <Tr>
                  <Th>Name</Th>
                  <Th>Description</Th>
                  <Th>Created</Th>
                  <Th className="w-40 text-right">Actions</Th>
                </Tr>
              </Thead>
              <Tbody>
                {groups.map((group) => (
                  <Tr key={group.id}>
                    <Td>
                      <Link
                        href={`/admin/groups/${group.id}`}
                        className="text-sm font-medium text-[#0B1C30] hover:text-[#2563EB] hover:underline"
                      >
                        {group.name}
                      </Link>
                    </Td>
                    <Td className="max-w-xs truncate text-[#434655]">
                      {group.description || (
                        <span className="italic text-[#737686]">
                          No description
                        </span>
                      )}
                    </Td>
                    <Td className="text-[#737686]">
                      {formatDate(group.created_at)}
                    </Td>
                    <Td className="text-right">
                      {deletingId === group.id ? (
                        <div className="flex items-center justify-end gap-2">
                          <span className="text-[13px] text-[#434655]">
                            Delete this group?
                          </span>
                          <button
                            onClick={() => handleDelete(group.id)}
                            className="text-[13px] font-medium text-[#BA1A1A] hover:underline"
                          >
                            Yes, delete
                          </button>
                          <button
                            onClick={() => setDeletingId(null)}
                            className="text-[13px] font-medium text-[#737686] hover:text-[#0B1C30]"
                          >
                            No
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-center justify-end gap-1">
                          <Link
                            href={`/admin/groups/${group.id}`}
                            className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#737686] transition-colors hover:bg-[#F1F4FF] hover:text-[#2563EB]"
                            title="Manage members"
                          >
                            <Icon name="group" className="text-[18px]" />
                          </Link>
                          <button
                            onClick={() => setEditingGroup(group)}
                            className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#737686] transition-colors hover:bg-[#F1F4FF] hover:text-[#2563EB]"
                            title="Edit group"
                          >
                            <Icon name="edit" className="text-[18px]" />
                          </button>
                          <button
                            onClick={() => setDeletingId(group.id)}
                            className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#737686] transition-colors hover:bg-[#FFDAD6] hover:text-[#BA1A1A]"
                            title="Delete group"
                          >
                            <Icon name="delete" className="text-[18px]" />
                          </button>
                        </div>
                      )}
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )}
        </div>
      </main>

      <GroupModal
        mode="create"
        isOpen={createOpen}
        onClose={() => setCreateOpen(false)}
        onSaved={(group) => {
          setGroups((prev) => [group, ...prev]);
          setCreateOpen(false);
        }}
        token={token}
      />

      <GroupModal
        mode="edit"
        group={editingGroup}
        isOpen={!!editingGroup}
        onClose={() => setEditingGroup(null)}
        onSaved={(group) => {
          setGroups((prev) =>
            prev.map((g) => (g.id === group.id ? group : g))
          );
          setEditingGroup(null);
        }}
        token={token}
      />
    </WikiLayout>
  );
}

function GroupModal({
  mode,
  group,
  isOpen,
  onClose,
  onSaved,
  token,
}: {
  mode: "create" | "edit";
  group?: GroupPublic | null;
  isOpen: boolean;
  onClose: () => void;
  onSaved: (group: GroupPublic) => void;
  token: string | null;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (isOpen && group) {
      setName(group.name);
      setDescription(group.description || "");
    } else if (isOpen && mode === "create") {
      setName("");
      setDescription("");
    }
    setError("");
  }, [isOpen, group, mode]);

  async function handleSubmit() {
    if (!token || !name.trim()) return;
    setSubmitting(true);
    setError("");
    try {
      const payload = {
        name: name.trim(),
        description: description.trim() || null,
      };
      const saved =
        mode === "create"
          ? await createGroup(payload as GroupCreatePayload, token)
          : await updateGroup(group!.id, payload as GroupUpdatePayload, token);
      onSaved(saved);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save group");
    } finally {
      setSubmitting(false);
    }
  }

  function handleClose() {
    if (submitting) return;
    setError("");
    onClose();
  }

  return (
    <Modal
      isOpen={isOpen}
      onClose={handleClose}
      title={mode === "create" ? "Create Group" : "Edit Group"}
    >
      <div className="space-y-4">
        {error && (
          <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-2.5 text-sm text-[#BA1A1A]">
            <Icon name="error" className="mt-0.5 shrink-0 text-[18px]" />
            <span>{error}</span>
          </div>
        )}
        <Input
          label="Name"
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          autoFocus
        />
        <Input
          label="Description (optional)"
          type="text"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
        <div className="flex items-center gap-3 pt-2">
          <Button
            onClick={handleSubmit}
            disabled={submitting || !name.trim()}
            className="flex-1"
          >
            {submitting ? (
              <span className="flex items-center justify-center gap-2">
                <Spinner className="h-4 w-4 border-white" />
                Saving...
              </span>
            ) : (
              "Save"
            )}
          </Button>
          <Button
            variant="secondary"
            onClick={handleClose}
            disabled={submitting}
          >
            Cancel
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function EmptyState({ onCreate }: { onCreate: () => void }) {
  return (
    <div className="rounded-lg border border-[#C3C6D7] bg-white py-12 text-center">
      <Icon
        name="group_off"
        className="mx-auto mb-3 text-[40px] text-[#737686]"
      />
      <p className="text-sm text-[#737686]">
        No groups yet. Create one to grant shared hub access.
      </p>
      <Button onClick={onCreate} className="mt-4" size="sm">
        Create Group
      </Button>
    </div>
  );
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}
