"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter, useParams } from "next/navigation";
import { useApi, useAuth } from "@/components/auth-provider";
import { WikiLayout, WikiTopbar } from "@/components/wiki-layout";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Table, Thead, Tbody, Tr, Th, Td } from "@/components/ui/table";
import {
  ApiError,
  describeError,
  type HubPublic,
  type HubMembershipPublic,
  type UserPublic,
} from "@/lib/api";
import { formatDate } from "@/lib/utils";

const ROLE_OPTIONS = [
  { value: "viewer", label: "Viewer" },
  { value: "editor", label: "Editor" },
  { value: "admin", label: "Admin" },
];

export default function HubSettingsPage() {
  const router = useRouter();
  const params = useParams();
  const hubId = params.hubId as string;
  const { user } = useAuth();
  const api = useApi();

  const [hub, setHub] = useState<HubPublic | null>(null);
  const [members, setMembers] = useState<HubMembershipPublic[]>([]);
  const [users, setUsers] = useState<UserPublic[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<ApiError | null>(null);
  const [isAdmin, setIsAdmin] = useState(false);
  const [assignOpen, setAssignOpen] = useState(false);

  useEffect(() => {
    if (!api || !hubId) return;
    loadAll();
  }, [api, hubId]);

  async function loadAll() {
    if (!api || !hubId) return;
    setLoading(true);
    setLoadError(null);
    try {
      const [hubData, membersData, usersData] = await Promise.all([
        api.hubs.get(hubId),
        api.hubs.listMembers(hubId),
        api.users.list(),
      ]);
      setHub(hubData);
      setMembers(membersData);
      setUsers(usersData);

      const currentMembership = membersData.find((m) => m.user_id === user?.id);
      setIsAdmin(
        user?.role !== "user" || currentMembership?.role === "admin"
      );
    } catch (err) {
      setLoadError(
        err instanceof ApiError ? err : new ApiError(describeError(err, "Failed to load hub settings"), 0, "unknown")
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const currentMembership = members.find((m) => m.user_id === user?.id);
    setIsAdmin(user?.role !== "user" || currentMembership?.role === "admin");
  }, [members, user]);

  const userMap = useMemo(() => {
    const map = new Map<string, UserPublic>();
    users.forEach((u) => map.set(u.id, u));
    return map;
  }, [users]);

  async function handleAssign(userId: string, role: string) {
    if (!api || !hubId) return;
    try {
      const assigned = await api.hubs.assignMember(hubId, {
        user_id: userId,
        role: role as "viewer" | "editor" | "admin",
      });
      setMembers((prev) => {
        const filtered = prev.filter((m) => m.user_id !== assigned.user_id);
        return [...filtered, assigned];
      });
      setAssignOpen(false);
    } catch {
      // ignore
    }
  }

  if (!user) return null;
  if (!loading && !loadError && !isAdmin) {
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
          {loadError ? (
            <ErrorBanner message={loadError.message} />
          ) : loading || !hub ? (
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
