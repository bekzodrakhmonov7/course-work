"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter, useParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { WikiLayout, WikiTopbar } from "@/components/wiki-layout";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { Table, Thead, Tbody, Tr, Th, Td } from "@/components/ui/table";
import {
  fetchGroup, // note: backend has GET /groups/{id}
  listGroupMembers,
  addGroupMember,
  removeGroupMember,
  listUsers,
  type GroupPublic,
  type GroupMemberPublic,
  type UserPublic,
} from "@/lib/api";

export default function GroupDetailPage() {
  const router = useRouter();
  const params = useParams();
  const groupId = params.groupId as string;
  const { token, user } = useAuth();

  const [group, setGroup] = useState<GroupPublic | null>(null);
  const [members, setMembers] = useState<GroupMemberPublic[]>([]);
  const [users, setUsers] = useState<UserPublic[]>([]);
  const [loading, setLoading] = useState(true);
  const [addOpen, setAddOpen] = useState(false);
  const [deletingUserId, setDeletingUserId] = useState<string | null>(null);

  useEffect(() => {
    if (!token || !groupId) return;
    loadAll();
  }, [token, groupId]);

  async function loadAll() {
    if (!token || !groupId) return;
    setLoading(true);
    try {
      const [groupData, membersData, usersData] = await Promise.all([
        fetchGroup(groupId, token),
        listGroupMembers(groupId, token),
        listUsers(token),
      ]);
      setGroup(groupData);
      setMembers(membersData);
      setUsers(usersData);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }

  const userMap = useMemo(() => {
    const map = new Map<string, UserPublic>();
    users.forEach((u) => map.set(u.id, u));
    return map;
  }, [users]);

  async function handleAdd(userId: string) {
    if (!token || !groupId) return;
    try {
      const added = await addGroupMember(groupId, { user_id: userId }, token);
      setMembers((prev) => [...prev, added]);
      setAddOpen(false);
    } catch {
      // ignore
    }
  }

  async function handleRemove(userId: string) {
    if (!token || !groupId) return;
    try {
      await removeGroupMember(groupId, userId, token);
      setMembers((prev) => prev.filter((m) => m.user_id !== userId));
    } catch {
      // ignore
    } finally {
      setDeletingUserId(null);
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
          { label: "Groups", href: "/admin/groups" },
          { label: group?.name || "..." },
        ]}
        actions={
          <Button
            onClick={() => setAddOpen(true)}
            className="gap-1.5"
            size="sm"
          >
            <Icon name="person_add" className="text-[18px]" />
            Add Member
          </Button>
        }
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-4xl">
          {loading || !group ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : (
            <>
              <div className="mb-6">
                <h1 className="text-2xl font-semibold text-[#0B1C30]">
                  {group.name}
                </h1>
                {group.description ? (
                  <p className="mt-1 text-[13px] text-[#737686]">
                    {group.description}
                  </p>
                ) : (
                  <p className="mt-1 text-[13px] italic text-[#737686]">
                    No description
                  </p>
                )}
              </div>

              {members.length === 0 ? (
                <div className="rounded-lg border border-[#C3C6D7] bg-white py-12 text-center">
                  <Icon
                    name="group_off"
                    className="mx-auto mb-3 text-[40px] text-[#737686]"
                  />
                  <p className="text-sm text-[#737686]">
                    No members in this group yet.
                  </p>
                  <Button
                    onClick={() => setAddOpen(true)}
                    className="mt-4"
                    size="sm"
                  >
                    Add Member
                  </Button>
                </div>
              ) : (
                <Table>
                  <Thead>
                    <Tr>
                      <Th>User</Th>
                      <Th>Email</Th>
                      <Th>Added</Th>
                      <Th className="w-20 text-right">Action</Th>
                    </Tr>
                  </Thead>
                  <Tbody>
                    {members.map((member) => {
                      const u = userMap.get(member.user_id);
                      return (
                        <Tr key={member.user_id}>
                          <Td className="text-sm font-medium text-[#0B1C30]">
                            {u?.full_name || "(no name)"}
                          </Td>
                          <Td className="text-[#434655]">
                            {u?.email || member.user_id}
                          </Td>
                          <Td className="text-[#737686]">
                            {formatDate(member.created_at)}
                          </Td>
                          <Td className="text-right">
                            {deletingUserId === member.user_id ? (
                              <div className="flex items-center justify-end gap-2">
                                <span className="text-[13px] text-[#434655]">
                                  Remove?
                                </span>
                                <button
                                  onClick={() => handleRemove(member.user_id)}
                                  className="text-[13px] font-medium text-[#BA1A1A] hover:underline"
                                >
                                  Yes
                                </button>
                                <button
                                  onClick={() => setDeletingUserId(null)}
                                  className="text-[13px] font-medium text-[#737686] hover:text-[#0B1C30]"
                                >
                                  No
                                </button>
                              </div>
                            ) : (
                              <button
                                onClick={() =>
                                  setDeletingUserId(member.user_id)
                                }
                                className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#737686] transition-colors hover:bg-[#FFDAD6] hover:text-[#BA1A1A]"
                                title="Remove member"
                              >
                                <Icon name="delete" className="text-[18px]" />
                              </button>
                            )}
                          </Td>
                        </Tr>
                      );
                    })}
                  </Tbody>
                </Table>
              )}
            </>
          )}
        </div>
      </main>

      <AddMemberModal
        isOpen={addOpen}
        onClose={() => setAddOpen(false)}
        onAdd={handleAdd}
        users={users}
        existingUserIds={new Set(members.map((m) => m.user_id))}
      />
    </WikiLayout>
  );
}

function AddMemberModal({
  isOpen,
  onClose,
  onAdd,
  users,
  existingUserIds,
}: {
  isOpen: boolean;
  onClose: () => void;
  onAdd: (userId: string) => void;
  users: UserPublic[];
  existingUserIds: Set<string>;
}) {
  const [selectedUserId, setSelectedUserId] = useState("");

  const options = users
    .filter((u) => !existingUserIds.has(u.id))
    .map((u) => ({
      value: u.id,
      label: `${u.full_name || "(no name)"} (${u.email})`,
    }));

  useEffect(() => {
    if (isOpen) setSelectedUserId("");
  }, [isOpen]);

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Add Member">
      <div className="space-y-5">
        <Select
          label="User"
          placeholder="Select a user"
          options={options}
          value={selectedUserId}
          onChange={(e) => setSelectedUserId(e.target.value)}
        />
        {options.length === 0 && (
          <p className="text-sm text-[#737686]">
            All users are already in this group.
          </p>
        )}
        <div className="flex items-center gap-3 pt-2">
          <Button
            onClick={() => selectedUserId && onAdd(selectedUserId)}
            disabled={!selectedUserId}
            className="flex-1"
          >
            Add Member
          </Button>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}
