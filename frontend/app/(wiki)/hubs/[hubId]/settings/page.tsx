"use client";

import { useState } from "react";
import { useRouter, useParams } from "next/navigation";
import Link from "next/link";
import { useAuth } from "@/components/auth-provider";
import { canSeeAdminArea } from "@/lib/permissions";
import {
  useActiveHub,
  useApiClient,
  useHubPermissions,
  useHubs,
  useRequireAccess,
  WikiTopbar,
} from "@/components/shell";
import { Button } from "@/components/ui/button";
import { FormModal } from "@/components/ui/form-modal";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Table, Thead, Tbody, Tr, Th, Td } from "@/components/ui/table";
import { useResource } from "@/components/ui/use-resource";
import type { HubMemberPublic, HubMembershipAssignPayload, HubRole } from "@/lib/api";
import { userOption, type UserOption } from "@/lib/user-options";
import { formatDate } from "@/lib/utils";
import { ModelsSection } from "./models-section";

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
  const { user } = useAuth();
  const { refresh: refreshHubs } = useHubs();
  const { canManageHub } = useHubPermissions();
  const allowed = useRequireAccess(canManageHub, `/hubs/${hubId}`);

  // Membership is decided inside the hub: the list of members carries each member's name and
  // email address, and the list of users is never asked for, whatever the caller's global role.
  const members = useResource(
    (client) => client.hubs.listMembers(hubId),
    [hubId],
    // Load nothing while the redirect is pending; a denied caller would only get 403s.
    { fallback: "Failed to load hub settings", enabled: allowed }
  );
  const [dialog, setDialog] = useState<"add" | "change" | null>(null);
  const [removing, setRemoving] = useState<HubMemberPublic | null>(null);

  /** Rejections surface in the open dialog's banner; it closes itself on success. */
  async function giveHubRole(payload: HubMembershipAssignPayload) {
    const given = await api.hubs.assignMember(hubId, payload);
    members.setData((current) => [...current.filter((m) => m.user_id !== given.user_id), given]);
  }

  /** A refusal surfaces in the confirmation's banner. Having removed themselves, the caller leaves the hub. */
  async function removeMember(member: HubMemberPublic) {
    await api.hubs.removeMember(hubId, member.user_id);
    if (member.user_id === user?.id) {
      await refreshHubs();
      router.push("/dashboard");
      return;
    }
    members.setData((current) => current.filter((m) => m.user_id !== member.user_id));
  }

  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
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
          {members.status === "error" ? (
            <ErrorBanner message={members.error.message} />
          ) : members.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : (
            <>
              <div>
                <h1 className="text-xl font-semibold text-fg">
                  Hub Settings
                </h1>
                <p className="mt-1 text-sm text-fg-muted">{hub.name}</p>
              </div>

              {canSeeAdminArea(user) && (
                <p className="flex items-start gap-2 rounded-md border border-line bg-surface-subtle px-3 py-2.5 text-sm text-fg-muted">
                  <Icon name="shield" className="mt-0.5 text-[16px]" />
                  <span>
                    You are a system administrator. Archive the hub or bring it back in the{" "}
                    <Link href="/admin/hubs" className="text-accent underline underline-offset-2">
                      Hub directory
                    </Link>
                    .
                  </span>
                </p>
              )}

              {/* Members */}
              <section className="rounded-lg border border-line bg-white p-5">
                <div className="mb-4 flex items-center justify-between">
                  <h2 className="text-xl font-semibold text-fg">
                    Members
                  </h2>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="secondary"
                      onClick={() => setDialog("change")}
                      size="sm"
                      className="gap-1.5"
                    >
                      <Icon name="manage_accounts" className="text-[18px]" />
                      Change role
                    </Button>
                    <Button
                      onClick={() => setDialog("add")}
                      size="sm"
                      className="gap-1.5"
                    >
                      <Icon name="person_add" className="text-[18px]" />
                      Add member
                    </Button>
                  </div>
                </div>
                {members.data.length === 0 ? (
                  <p className="text-sm text-fg-muted">No members yet.</p>
                ) : (
                  <Table>
                    <Thead>
                      <Tr>
                        <Th>User</Th>
                        <Th>Role</Th>
                        <Th>Assigned</Th>
                        <Th>
                          <span className="sr-only">Actions</span>
                        </Th>
                      </Tr>
                    </Thead>
                    <Tbody>
                      {members.data.map((member) => (
                        <Tr key={member.user_id}>
                          <Td className="text-sm font-medium text-fg">
                            {member.full_name || "(no name)"}
                            <div className="text-[12px] font-normal text-fg-muted">
                              {member.email}
                            </div>
                          </Td>
                          <Td>
                            <RoleBadge role={member.role} />
                          </Td>
                          <Td className="text-fg-muted">
                            {formatDate(member.updated_at)}
                          </Td>
                          <Td className="text-right">
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => setRemoving(member)}
                              aria-label={`Remove ${member.full_name || member.email}`}
                            >
                              Remove
                            </Button>
                          </Td>
                        </Tr>
                      ))}
                    </Tbody>
                  </Table>
                )}
              </section>

              <ModelsSection />
            </>
          )}
        </div>
      </main>

      {dialog === "add" && (
        <AddMemberModal
          onClose={() => setDialog(null)}
          onAdd={(email, role) => giveHubRole({ email, role })}
        />
      )}
      {dialog === "change" && (
        <ChangeRoleModal
          onClose={() => setDialog(null)}
          onChange={(userId, role) => giveHubRole({ user_id: userId, role })}
          options={(members.data ?? []).map(memberOption)}
        />
      )}
      {removing && (
        <FormModal
          title="Remove member"
          isOpen
          onClose={() => setRemoving(null)}
          onSubmit={() => removeMember(removing)}
          submitLabel="Remove"
          pendingLabel="Removing..."
          errorFallback="Failed to remove member"
        >
          <p className="text-sm text-fg-muted">
            {removing.user_id === user?.id
              ? `Remove yourself from ${hub.name}? You will lose access to this hub at once, and only one of its hub administrators can add you back.`
              : `Remove ${removing.full_name || removing.email} from ${hub.name}? They lose access to this hub at once. Nothing they wrote is deleted, and they can be added again later.`}
          </p>
        </FormModal>
      )}
    </>
  );
}

/** A member as a picker option, labelled as every user picker labels a user. */
function memberOption(member: HubMemberPublic): UserOption {
  return userOption({ id: member.user_id, email: member.email, full_name: member.full_name });
}

/** The one way to add a member, the same for everyone: the user's exact email address and a hub role. */
function AddMemberModal({
  onClose,
  onAdd,
}: {
  onClose: () => void;
  onAdd: (email: string, role: HubRole) => Promise<void>;
}) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<HubRole>("viewer");

  return (
    <FormModal
      title="Add member"
      isOpen
      onClose={onClose}
      onSubmit={() => onAdd(email.trim(), role)}
      submitLabel="Add"
      pendingLabel="Adding..."
      disabled={!email.trim()}
      errorFallback="Failed to add member"
    >
      <Input
        label="Email address"
        type="email"
        placeholder="name@example.com"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      <Select
        label="Role"
        options={ROLE_OPTIONS}
        value={role}
        onChange={(e) => setRole(e.target.value as HubRole)}
      />
      <p className="flex items-start gap-1.5 text-sm text-fg-muted">
        <Icon name="info" className="mt-0.5 text-[16px]" />
        Type the exact email address the user signs in with.
      </p>
    </FormModal>
  );
}

function ChangeRoleModal({
  onClose,
  onChange,
  options,
}: {
  onClose: () => void;
  onChange: (userId: string, role: HubRole) => Promise<void>;
  /** The hub's members. */
  options: UserOption[];
}) {
  const [userId, setUserId] = useState("");
  const [role, setRole] = useState<HubRole>("viewer");

  return (
    <FormModal
      title="Change role"
      isOpen
      onClose={onClose}
      onSubmit={() => onChange(userId, role)}
      submitLabel="Change"
      pendingLabel="Changing..."
      disabled={!userId}
      errorFallback="Failed to change role"
    >
      <Select
        label="Member"
        placeholder="Select a member"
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
    </FormModal>
  );
}

function RoleBadge({ role }: { role: HubRole }) {
  const styles = {
    admin: "bg-accent-subtle text-accent-hover",
    editor: "bg-surface-muted text-fg",
    viewer: "bg-surface-muted text-fg-muted",
  };
  const labels = { admin: "Hub admin", editor: "Editor", viewer: "Viewer" };
  return (
    <span
      className={`inline-flex items-center rounded-sm px-1.5 py-0.5 text-xs font-medium ${styles[role]}`}
    >
      {labels[role]}
    </span>
  );
}
