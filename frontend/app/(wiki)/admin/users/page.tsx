"use client";

import { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { useApiClient, useRequireAccess, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Select, type SelectOption } from "@/components/ui/select";
import { FormModal } from "@/components/ui/form-modal";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Table, Thead, Tbody, Tr, Th, Td } from "@/components/ui/table";
import { useResource } from "@/components/ui/use-resource";
import {
  deactivatedUserIn,
  type DeactivatedUser,
  type UserPublic,
  type UserAdminCreatePayload,
  type UserAdminUpdatePayload,
  type GlobalRole,
} from "@/lib/api";
import { formatDate } from "@/lib/utils";
import { canChangeGlobalRoleAndActiveState, canManageUsers } from "@/lib/permissions";
import { InvitationList } from "./invitation-list";

const ROLE_LABELS: Record<GlobalRole, string> = {
  user: "User",
  admin: "Admin",
};

/** The global role picker's options: both global roles, `user` first, both selectable. */
const ROLE_OPTIONS: SelectOption[] = (["user", "admin"] satisfies GlobalRole[]).map((role) => ({
  value: role,
  label: ROLE_LABELS[role],
}));

const SELF_EDIT_HINT = "You cannot deactivate your own account or change your own global role.";

export default function AdminUsersPage() {
  const { user } = useAuth();
  const allowed = useRequireAccess(canManageUsers(user), "/dashboard");
  // Load nothing while the redirect is pending; a denied caller would only get 403s.
  const usersRes = useResource((api) => api.users.list(), [], { fallback: "Failed to load users", enabled: allowed });
  const [createOpen, setCreateOpen] = useState(false);
  const [inviteOpen, setInviteOpen] = useState(false);
  // The address the last invitation went to. The link itself is never shown here: it travels only by email.
  const [invitedEmail, setInvitedEmail] = useState<string | null>(null);
  // Counts the invitations sent from the dialog, so that the invitation list loads again after each.
  const [invitationsSent, setInvitationsSent] = useState(0);
  // The deactivated user whose address was just invited: nobody was invited, the page asks about them instead.
  const [reactivating, setReactivating] = useState<DeactivatedUser | null>(null);
  const [editingUser, setEditingUser] = useState<UserPublic | null>(null);
  const replaceUser = (updated: UserPublic) =>
    usersRes.setData((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));

  if (!allowed || !user) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Admin", href: "/admin/users" },
          { label: "Users" },
        ]}
        actions={
          <div className="flex items-center gap-2">
            <Button onClick={() => setInviteOpen(true)} className="gap-1.5" size="sm">
              <Icon name="mail" className="text-[18px]" />
              Invite
            </Button>
            <Button
              onClick={() => setCreateOpen(true)}
              className="gap-1.5"
              size="sm"
            >
              <Icon name="person_add" className="text-[18px]" />
              Create User
            </Button>
          </div>
        }
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6">
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Users</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              Manage all platform users
            </p>
          </div>

          {invitedEmail && (
            <p
              role="status"
              className="mb-4 rounded-lg border border-[#C3C6D7] bg-[#EFF4FF] px-4 py-3 text-[13px] text-[#0B1C30]"
            >
              Invitation sent to {invitedEmail}.
            </p>
          )}

          {usersRes.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : usersRes.status === "error" ? (
            <ErrorBanner message={usersRes.error.message} />
          ) : usersRes.data.length === 0 ? (
            <EmptyState onCreate={() => setCreateOpen(true)} />
          ) : (
            <Table>
              <Thead>
                <Tr>
                  <Th>Name</Th>
                  <Th>Email</Th>
                  <Th>Role</Th>
                  <Th>Status</Th>
                  <Th>Created</Th>
                  <Th className="w-16 text-right">Action</Th>
                </Tr>
              </Thead>
              <Tbody>
                {usersRes.data.map((u) => (
                  <Tr key={u.id}>
                    <Td>
                      <span className="text-sm font-medium text-[#0B1C30]">
                        {u.full_name || "(no name)"}
                      </span>
                    </Td>
                    <Td className="text-[#434655]">{u.email}</Td>
                    <Td>
                      <Badge variant={u.role}>{ROLE_LABELS[u.role]}</Badge>
                    </Td>
                    <Td>
                      {u.is_active ? (
                        <Badge variant="active">Active</Badge>
                      ) : (
                        <Badge variant="inactive">Inactive</Badge>
                      )}
                    </Td>
                    <Td className="text-[#737686]">
                      {formatDate(u.created_at)}
                    </Td>
                    <Td className="text-right">
                      <button
                        onClick={() => setEditingUser(u)}
                        className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[#737686] transition-colors hover:bg-[#F1F4FF] hover:text-[#2563EB]"
                        title="Edit user"
                      >
                        <Icon name="edit" className="text-[18px]" />
                      </button>
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )}

          <InvitationList version={invitationsSent} />
        </div>
      </main>

      {createOpen && (
        <CreateUserModal
          onClose={() => setCreateOpen(false)}
          onCreated={(newUser) => usersRes.setData((prev) => [newUser, ...prev])}
        />
      )}

      {inviteOpen && (
        <InviteModal
          onClose={() => setInviteOpen(false)}
          onInvited={(email) => {
            setInvitedEmail(email);
            setInvitationsSent((count) => count + 1);
          }}
          onDeactivatedUser={setReactivating}
        />
      )}

      {reactivating && (
        <ReactivateModal user={reactivating} onClose={() => setReactivating(null)} onReactivated={replaceUser} />
      )}

      {editingUser && (
        <EditUserModal
          user={editingUser}
          onClose={() => setEditingUser(null)}
          onUpdated={replaceUser}
          currentUser={user}
        />
      )}
    </>
  );
}

function Badge({
  variant,
  children,
}: {
  variant: GlobalRole | "active" | "inactive";
  children: React.ReactNode;
}) {
  const styles: Record<string, string> = {
    admin: "bg-[#5B6CFF] text-white",
    user: "bg-[#EFF4FF] text-[#434655]",
    active: "bg-[#DBE1FF] text-[#2563EB]",
    inactive: "bg-[#FFDAD6] text-[#BA1A1A]",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[12px] font-semibold ${styles[variant]}`}
    >
      {children}
    </span>
  );
}

function EmptyState({ onCreate }: { onCreate: () => void }) {
  return (
    <div className="rounded-lg border border-[#C3C6D7] bg-white py-12 text-center">
      <Icon
        name="group_off"
        className="mx-auto mb-3 text-[40px] text-[#737686]"
      />
      <p className="text-sm text-[#737686]">No users yet.</p>
      <Button onClick={onCreate} className="mt-4" size="sm">
        Create User
      </Button>
    </div>
  );
}

function InviteModal({
  onClose,
  onInvited,
  onDeactivatedUser,
}: {
  onClose: () => void;
  onInvited: (email: string) => void;
  /** The address belongs to a deactivated user: nobody was invited. */
  onDeactivatedUser: (user: DeactivatedUser) => void;
}) {
  const api = useApiClient();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<GlobalRole>("user");

  async function submit() {
    try {
      const invitation = await api.invitations.create({ email: email.trim(), role });
      onInvited(invitation.email);
    } catch (err) {
      const deactivated = deactivatedUserIn(err);
      if (!deactivated) throw err;
      // Returning closes this dialog; the page asks whether to reactivate the user.
      onDeactivatedUser(deactivated);
    }
  }

  return (
    <FormModal
      title="Invite"
      isOpen
      onClose={onClose}
      onSubmit={submit}
      submitLabel="Send invitation"
      pendingLabel="Sending..."
      disabled={!email.trim()}
      errorFallback="Failed to send the invitation"
    >
      <p className="text-[13px] text-[#737686]">
        The wiki emails this address a link that works once, for 72 hours. The person chooses their own name and
        password.
      </p>
      <Input label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoFocus />
      <Select
        label="Global role"
        options={ROLE_OPTIONS}
        value={role}
        onChange={(e) => setRole(e.target.value as GlobalRole)}
      />
    </FormModal>
  );
}

/** Asks whether to reactivate the deactivated user whose address was invited. Cancel changes nothing. */
function ReactivateModal({
  user,
  onClose,
  onReactivated,
}: {
  user: DeactivatedUser;
  onClose: () => void;
  onReactivated: (user: UserPublic) => void;
}) {
  const api = useApiClient();

  async function submit() {
    onReactivated(await api.users.update(user.id, { is_active: true }));
  }

  return (
    <FormModal
      title="Reactivate user?"
      isOpen
      onClose={onClose}
      onSubmit={submit}
      submitLabel="Reactivate"
      pendingLabel="Reactivating..."
      errorFallback="Failed to reactivate the user"
    >
      <p className="text-sm text-[#0B1C30]">
        {user.full_name ? `${user.full_name} (${user.email})` : user.email} is a deactivated user, so no invitation was
        sent. Reactivate them instead?
      </p>
      <p className="text-[13px] text-[#737686]">
        They sign in with the password they had and get back their global role and hub memberships. No email is sent.
      </p>
    </FormModal>
  );
}

function CreateUserModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (user: UserPublic) => void;
}) {
  const api = useApiClient();
  const [payload, setPayload] = useState<UserAdminCreatePayload>({
    email: "",
    password: "",
    full_name: "",
    role: "user",
    is_active: true,
  });

  async function submit() {
    if (payload.password.length < 12) {
      throw new Error("Password must be at least 12 characters");
    }
    const user = await api.users.create({
      ...payload,
      email: payload.email.trim(),
      full_name: payload.full_name?.trim() || null,
    });
    onCreated(user);
  }

  return (
    <FormModal
      title="Create User"
      isOpen
      onClose={onClose}
      onSubmit={submit}
      submitLabel="Create User"
      pendingLabel="Creating..."
      disabled={!payload.email.trim() || !payload.password}
      errorFallback="Failed to create user"
    >
      <Input
        label="Email"
        type="email"
        value={payload.email}
        onChange={(e) =>
          setPayload((p) => ({ ...p, email: e.target.value }))
        }
        autoFocus
      />
      <Input
        label="Password"
        type="password"
        value={payload.password}
        onChange={(e) =>
          setPayload((p) => ({ ...p, password: e.target.value }))
        }
        hint="At least 12 characters"
      />
      <Input
        label="Full name"
        type="text"
        value={payload.full_name || ""}
        onChange={(e) =>
          setPayload((p) => ({ ...p, full_name: e.target.value }))
        }
      />
      <Select
        label="Role"
        options={ROLE_OPTIONS}
        value={payload.role || "user"}
        onChange={(e) => setPayload((p) => ({ ...p, role: e.target.value as GlobalRole }))}
      />
      <Checkbox
        label="Active"
        checked={payload.is_active ?? true}
        onChange={(e) =>
          setPayload((p) => ({ ...p, is_active: e.target.checked }))
        }
      />
    </FormModal>
  );
}

function EditUserModal({
  user,
  onClose,
  onUpdated,
  currentUser,
}: {
  user: UserPublic;
  onClose: () => void;
  onUpdated: (user: UserPublic) => void;
  currentUser: UserPublic;
}) {
  const api = useApiClient();
  const [payload, setPayload] = useState<UserAdminUpdatePayload>(() => ({
    full_name: user.full_name,
    is_active: user.is_active,
    role: user.role,
  }));

  async function submit() {
    const updated = await api.users.update(user.id, {
      ...payload,
      full_name: payload.full_name?.trim() || null,
    });
    onUpdated(updated);
  }

  // Only system administrators reach this page, so this is true exactly when one edits themselves.
  const locked = !canChangeGlobalRoleAndActiveState(currentUser, user);

  return (
    <FormModal
      title="Edit User"
      isOpen
      onClose={onClose}
      onSubmit={submit}
      submitLabel="Save Changes"
      pendingLabel="Saving..."
      errorFallback="Failed to update user"
    >
      <p className="text-[13px] text-[#737686]">{user.email}</p>
      <Input
        label="Full name"
        type="text"
        value={payload.full_name || ""}
        onChange={(e) =>
          setPayload((p) => ({ ...p, full_name: e.target.value }))
        }
      />
      <Checkbox
        label="Active"
        checked={payload.is_active ?? user.is_active}
        onChange={(e) =>
          setPayload((p) => ({ ...p, is_active: e.target.checked }))
        }
        disabled={locked}
      />
      <Select
        label="Role"
        options={ROLE_OPTIONS}
        value={payload.role || user.role}
        onChange={(e) => setPayload((p) => ({ ...p, role: e.target.value as GlobalRole }))}
        disabled={locked}
      />
      {locked && (
        <p className="flex items-start gap-1.5 text-[13px] text-[#737686]">
          <Icon name="info" className="mt-0.5 text-[16px]" />
          {SELF_EDIT_HINT}
        </p>
      )}
    </FormModal>
  );
}
