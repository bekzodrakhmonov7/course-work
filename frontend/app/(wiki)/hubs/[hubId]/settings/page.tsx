"use client";

import { useMemo, useState } from "react";
import { useRouter, useParams } from "next/navigation";
import { useActiveHub, useApiClient, useHubPermissions, useRequireAccess, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { FormModal } from "@/components/ui/form-modal";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Table, Thead, Tbody, Tr, Th, Td } from "@/components/ui/table";
import { useResource } from "@/components/ui/use-resource";
import type { HubRole, UserPublic } from "@/lib/api";
import { formatDate } from "@/lib/utils";

const ROLE_OPTIONS: { value: HubRole; label: string }[] = [
  { value: "viewer", label: "Viewer" },
  { value: "editor", label: "Editor" },
  { value: "admin", label: "Hub admin" },
];

export default function HubSettingsPage() {
  const router = useRouter();
  const params = useParams();
  const hubId = params.hubId as string;
  const api = useApiClient();
  const { hub } = useActiveHub();
  const { canManageHub } = useHubPermissions();
  const allowed = useRequireAccess(canManageHub, `/hubs/${hubId}`);

  const settings = useResource(
    async (client) => {
      const [members, users] = await Promise.all([client.hubs.listMembers(hubId), client.users.list()]);
      return { members, users };
    },
    [hubId],
    // Load nothing while the redirect is pending; a denied caller would only get 403s.
    { fallback: "Failed to load hub settings", enabled: allowed }
  );
  const users = settings.data?.users;
  const [assignOpen, setAssignOpen] = useState(false);

  const userMap = useMemo(() => {
    const map = new Map<string, UserPublic>();
    users?.forEach((u) => map.set(u.id, u));
    return map;
  }, [users]);

  /** Rejections surface in the modal's banner; it closes itself on success. */
  async function handleAssign(userId: string, role: HubRole) {
    const assigned = await api.hubs.assignMember(hubId, { user_id: userId, role });
    settings.setData((current) => ({
      ...current,
      members: [...current.members.filter((m) => m.user_id !== assigned.user_id), assigned],
    }));
  }

  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hubId}` },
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
          {settings.status === "error" ? (
            <ErrorBanner message={settings.error.message} />
          ) : settings.status === "loading" ? (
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
                {settings.data.members.length === 0 ? (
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
                      {settings.data.members.map((member) => {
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

      {assignOpen && (
        <AssignRoleModal onClose={() => setAssignOpen(false)} onAssign={handleAssign} users={users ?? []} />
      )}
    </>
  );
}

function AssignRoleModal({
  onClose,
  onAssign,
  users,
}: {
  onClose: () => void;
  onAssign: (userId: string, role: HubRole) => Promise<void>;
  users: UserPublic[];
}) {
  const [userId, setUserId] = useState("");
  const [role, setRole] = useState<HubRole>("viewer");

  const options = users.map((u) => ({
    value: u.id,
    label: `${u.full_name || "(no name)"} (${u.email})`,
  }));

  return (
    <FormModal
      title="Assign role"
      isOpen
      onClose={onClose}
      onSubmit={() => onAssign(userId, role)}
      submitLabel="Assign"
      pendingLabel="Assigning..."
      disabled={!userId}
      errorFallback="Failed to assign role"
    >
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
        onChange={(e) => setRole(e.target.value as HubRole)}
      />
      <p className="flex items-start gap-1.5 text-[13px] text-[#737686]">
        <Icon name="info" className="mt-0.5 text-[16px]" />
        Assigning an existing member changes their role.
      </p>
    </FormModal>
  );
}

function RoleBadge({ role }: { role: HubRole }) {
  const styles = {
    admin: "bg-[#2563EB] text-white",
    editor: "bg-[#3E3FCC] text-white",
    viewer: "bg-[#EFF4FF] text-[#434655]",
  };
  const labels = { admin: "Hub admin", editor: "Editor", viewer: "Viewer" };
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[12px] font-semibold ${styles[role]}`}
    >
      {labels[role]}
    </span>
  );
}
