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
  fetchHub,
  listHubMembers,
  assignHubMember,
  listHubGroupPermissions,
  assignHubGroupPermission,
  revokeHubGroupPermission,
  listUsers,
  listGroups,
  type HubPublic,
  type HubMembershipPublic,
  type HubGroupPermissionPublic,
  type UserPublic,
  type GroupPublic,
} from "@/lib/api";

const ROLE_OPTIONS = [
  { value: "viewer", label: "Viewer" },
  { value: "editor", label: "Editor" },
  { value: "admin", label: "Admin" },
];

export default function HubSettingsPage() {
  const router = useRouter();
  const params = useParams();
  const hubId = params.hubId as string;
  const { token, user } = useAuth();

  const [hub, setHub] = useState<HubPublic | null>(null);
  const [members, setMembers] = useState<HubMembershipPublic[]>([]);
  const [permissions, setPermissions] = useState<HubGroupPermissionPublic[]>(
    []
  );
  const [users, setUsers] = useState<UserPublic[]>([]);
  const [groups, setGroups] = useState<GroupPublic[]>([]);
  const [loading, setLoading] = useState(true);
  const [isAdmin, setIsAdmin] = useState(false);
  const [assignOpen, setAssignOpen] = useState(false);
  const [grantOpen, setGrantOpen] = useState(false);
  const [revokingGroupId, setRevokingGroupId] = useState<string | null>(null);

  useEffect(() => {
    if (!token || !hubId) return;
    loadAll();
  }, [token, hubId]);

  async function loadAll() {
    if (!token || !hubId) return;
    setLoading(true);
    try {
      const [hubData, membersData, permsData, usersData, groupsData] =
        await Promise.all([
          fetchHub(hubId, token),
          listHubMembers(hubId, token),
          listHubGroupPermissions(hubId, token),
          listUsers(token),
          listGroups(token),
        ]);
      setHub(hubData);
      setMembers(membersData);
      setPermissions(permsData);
      setUsers(usersData);
      setGroups(groupsData);

      const currentMembership = membersData.find((m) => m.user_id === user?.id);
      setIsAdmin(
        !!user?.is_superuser || currentMembership?.role === "admin"
      );
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const currentMembership = members.find((m) => m.user_id === user?.id);
    setIsAdmin(!!user?.is_superuser || currentMembership?.role === "admin");
  }, [members, user]);

  const userMap = useMemo(() => {
    const map = new Map<string, UserPublic>();
    users.forEach((u) => map.set(u.id, u));
    return map;
  }, [users]);

  const groupMap = useMemo(() => {
    const map = new Map<string, GroupPublic>();
    groups.forEach((g) => map.set(g.id, g));
    return map;
  }, [groups]);

  async function handleAssign(userId: string, role: string) {
    if (!token || !hubId) return;
    try {
      const assigned = await assignHubMember(
        hubId,
        { user_id: userId, role: role as "viewer" | "editor" | "admin" },
        token
      );
      setMembers((prev) => {
        const filtered = prev.filter((m) => m.user_id !== assigned.user_id);
        return [...filtered, assigned];
      });
      setAssignOpen(false);
    } catch {
      // ignore
    }
  }

  async function handleGrant(groupId: string, role: string) {
    if (!token || !hubId) return;
    try {
      const granted = await assignHubGroupPermission(
        hubId,
        { group_id: groupId, role: role as "viewer" | "editor" | "admin" },
        token
      );
      setPermissions((prev) => {
        const filtered = prev.filter((p) => p.group_id !== granted.group_id);
        return [...filtered, granted];
      });
      setGrantOpen(false);
    } catch {
      // ignore
    }
  }

  async function handleRevoke(groupId: string) {
    if (!token || !hubId) return;
    try {
      await revokeHubGroupPermission(hubId, groupId, token);
      setPermissions((prev) => prev.filter((p) => p.group_id !== groupId));
    } catch {
      // ignore
    } finally {
      setRevokingGroupId(null);
    }
  }

  if (!user) return null;
  if (!loading && !isAdmin) {
    router.push(`/hubs/${hubId}`);
    return null;
  }

  return (
    <WikiLayout hubId={hubId}>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: hub?.name || "...", href: `/hubs/${hubId}` },
          { label: "Settings" },
        ]}
        actions={
          <Button
            variant="ghost"
            size="sm"
            onClick={() => router.push(`/hubs/${hubId}`)}
            className="gap-1.5"
          >
            <Icon name="arrow_back" className="text-[18px]" />
            Back to hub
          </Button>
        }
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-5xl space-y-6">
          {loading || !hub ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : (
            <>
              <div>
                <h1 className="text-2xl font-semibold text-[#0B1C30]">
                  Hub Settings
                </h1>
                <p className="mt-1 text-[13px] text-[#737686]">{hub.name}</p>
              </div>

              {/* Members */}
              <section className="rounded-lg border border-[#C3C6D7] bg-white p-5">
                <div className="mb-4 flex items-center justify-between">
                  <h2 className="text-xl font-semibold text-[#0B1C30]">
                    Members
                  </h2>
                  <Button
                    onClick={() => setAssignOpen(true)}
                    size="sm"
                    className="gap-1.5"
                  >
                    <Icon name="person_add" className="text-[18px]" />
                    Assign role
                  </Button>
                </div>
                {members.length === 0 ? (
                  <p className="text-[13px] text-[#737686]">
                    No members yet. Assign a role to add someone.
                  </p>
                ) : (
                  <Table>
                    <Thead>
                      <Tr>
                        <Th>User</Th>
                        <Th>Role</Th>
                        <Th>Assigned</Th>
                      </Tr>
                    </Thead>
                    <Tbody>
                      {members.map((member) => {
                        const u = userMap.get(member.user_id);
                        return (
                          <Tr key={member.user_id}>
                            <Td className="text-sm font-medium text-[#0B1C30]">
                              {u?.full_name || "(no name)"}
                              <div className="text-[12px] font-normal text-[#737686]">
                                {u?.email || member.user_id}
                              </div>
                            </Td>
                            <Td>
                              <RoleBadge role={member.role} />
                            </Td>
                            <Td className="text-[#737686]">
                              {formatDate(member.updated_at)}
                            </Td>
                          </Tr>
                        );
                      })}
                    </Tbody>
                  </Table>
                )}
              </section>

              {/* Group Permissions */}
              <section className="rounded-lg border border-[#C3C6D7] bg-white p-5">
                <div className="mb-2 flex items-center justify-between">
                  <h2 className="text-xl font-semibold text-[#0B1C30]">
                    Group Permissions
                  </h2>
                  <Button
                    onClick={() => setGrantOpen(true)}
                    size="sm"
                    className="gap-1.5"
                  >
                    <Icon name="group_add" className="text-[18px]" />
                    Grant group access
                  </Button>
                </div>
                <p className="mb-4 text-[13px] text-[#737686]">
                  Grant a group a role on this hub; all group members inherit
                  it.
                </p>
                {permissions.length === 0 ? (
                  <p className="text-[13px] text-[#737686]">
                    No group permissions granted.
                  </p>
                ) : (
                  <Table>
                    <Thead>
                      <Tr>
                        <Th>Group</Th>
                        <Th>Role</Th>
                        <Th>Granted</Th>
                        <Th className="w-24 text-right">Action</Th>
                      </Tr>
                    </Thead>
                    <Tbody>
                      {permissions.map((perm) => {
                        const g = groupMap.get(perm.group_id);
                        return (
                          <Tr key={perm.group_id}>
                            <Td className="text-sm font-medium text-[#0B1C30]">
                              {g?.name || perm.group_id}
                            </Td>
                            <Td>
                              <RoleBadge role={perm.role} />
                            </Td>
                            <Td className="text-[#737686]">
                              {formatDate(perm.updated_at)}
                            </Td>
                            <Td className="text-right">
                              {revokingGroupId === perm.group_id ? (
                                <div className="flex items-center justify-end gap-2">
                                  <span className="text-[13px] text-[#434655]">
                                    Revoke?
                                  </span>
                                  <button
                                    onClick={() =>
                                      handleRevoke(perm.group_id)
                                    }
                                    className="text-[13px] font-medium text-[#BA1A1A] hover:underline"
                                  >
                                    Yes
                                  </button>
                                  <button
                                    onClick={() => setRevokingGroupId(null)}
                                    className="text-[13px] font-medium text-[#737686] hover:text-[#0B1C30]"
                                  >
                                    No
                                  </button>
                                </div>
                              ) : (
                                <button
                                  onClick={() =>
                                    setRevokingGroupId(perm.group_id)
                                  }
                                  className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#737686] transition-colors hover:bg-[#FFDAD6] hover:text-[#BA1A1A]"
                                  title="Revoke"
                                >
                                  <Icon
                                    name="delete"
                                    className="text-[18px]"
                                  />
                                </button>
                              )}
                            </Td>
                          </Tr>
                        );
                      })}
                    </Tbody>
                  </Table>
                )}
              </section>


            </>
          )}
        </div>
      </main>

      <AssignRoleModal
        isOpen={assignOpen}
        onClose={() => setAssignOpen(false)}
        onAssign={handleAssign}
        users={users}
      />

      <GrantPermissionModal
        isOpen={grantOpen}
        onClose={() => setGrantOpen(false)}
        onGrant={handleGrant}
        groups={groups}
      />
    </WikiLayout>
  );
}

function AssignRoleModal({
  isOpen,
  onClose,
  onAssign,
  users,
}: {
  isOpen: boolean;
  onClose: () => void;
  onAssign: (userId: string, role: string) => void;
  users: UserPublic[];
}) {
  const [userId, setUserId] = useState("");
  const [role, setRole] = useState("viewer");

  useEffect(() => {
    if (isOpen) {
      setUserId("");
      setRole("viewer");
    }
  }, [isOpen]);

  const options = users.map((u) => ({
    value: u.id,
    label: `${u.full_name || "(no name)"} (${u.email})`,
  }));

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Assign role">
      <div className="space-y-4">
        <Select
          label="User"
          placeholder="Select a user"
          options={options}
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
        />
        <Select
          label="Role"
          options={ROLE_OPTIONS}
          value={role}
          onChange={(e) => setRole(e.target.value)}
        />
        <p className="flex items-start gap-1.5 text-[13px] text-[#737686]">
          <Icon name="info" className="mt-0.5 text-[16px]" />
          Assigning an existing member changes their role.
        </p>
        <div className="flex items-center gap-3 pt-2">
          <Button
            onClick={() => userId && onAssign(userId, role)}
            disabled={!userId}
            className="flex-1"
          >
            Assign
          </Button>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function GrantPermissionModal({
  isOpen,
  onClose,
  onGrant,
  groups,
}: {
  isOpen: boolean;
  onClose: () => void;
  onGrant: (groupId: string, role: string) => void;
  groups: GroupPublic[];
}) {
  const [groupId, setGroupId] = useState("");
  const [role, setRole] = useState("viewer");

  useEffect(() => {
    if (isOpen) {
      setGroupId("");
      setRole("viewer");
    }
  }, [isOpen]);

  const options = groups.map((g) => ({
    value: g.id,
    label: g.name,
  }));

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Grant group access">
      <div className="space-y-4">
        <Select
          label="Group"
          placeholder="Select a group"
          options={options}
          value={groupId}
          onChange={(e) => setGroupId(e.target.value)}
        />
        <Select
          label="Role"
          options={ROLE_OPTIONS}
          value={role}
          onChange={(e) => setRole(e.target.value)}
        />
        <div className="flex items-center gap-3 pt-2">
          <Button
            onClick={() => groupId && onGrant(groupId, role)}
            disabled={!groupId}
            className="flex-1"
          >
            Grant
          </Button>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function RoleBadge({ role }: { role: "viewer" | "editor" | "admin" }) {
  const styles = {
    admin: "bg-[#2563EB] text-white",
    editor: "bg-[#3E3FCC] text-white",
    viewer: "bg-[#EFF4FF] text-[#434655]",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[12px] font-semibold ${styles[role]}`}
    >
      {role.charAt(0).toUpperCase() + role.slice(1)}
    </span>
  );
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}


