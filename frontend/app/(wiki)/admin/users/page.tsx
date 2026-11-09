"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { useApiClient, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { FormModal } from "@/components/ui/form-modal";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Table, Thead, Tbody, Tr, Th, Td } from "@/components/ui/table";
import { useResource } from "@/components/ui/use-resource";
import {
  type UserPublic,
  type UserAdminCreatePayload,
  type UserAdminUpdatePayload,
  type GlobalRole,
} from "@/lib/api";
import { formatDate } from "@/lib/utils";
import { canChangeGlobalRole, canManageUsers, isProtectedAccount } from "@/lib/permissions";

const ROLE_LABELS: Record<GlobalRole, string> = {
  user: "User",
  admin: "Admin",
  superadmin: "Superadmin",
};

export default function AdminUsersPage() {
  const router = useRouter();
  const { user } = useAuth();
  const usersRes = useResource((api) => api.users.list(), [], { fallback: "Failed to load users" });
  const [createOpen, setCreateOpen] = useState(false);
  const [editingUser, setEditingUser] = useState<UserPublic | null>(null);

  if (!user) return null;
  if (!canManageUsers(user)) {
    router.push("/dashboard");
    return null;
  }

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Admin", href: "/admin/users" },
          { label: "Users" },
        ]}
        actions={
          <Button
            onClick={() => setCreateOpen(true)}
            className="gap-1.5"
            size="sm"
          >
            <Icon name="person_add" className="text-[18px]" />
            Create User
          </Button>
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
        </div>
      </main>

      {createOpen && (
        <CreateUserModal
          onClose={() => setCreateOpen(false)}
          onCreated={(newUser) => usersRes.setData((prev) => [newUser, ...prev])}
          currentUser={user}
        />
      )}

      {editingUser && (
        <EditUserModal
          user={editingUser}
          onClose={() => setEditingUser(null)}
          onUpdated={(updated) =>
            usersRes.setData((prev) => prev.map((u) => (u.id === updated.id ? updated : u)))
          }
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
    superadmin: "bg-[#3E3FCC] text-white",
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

function RoleSelect({
  value,
  onChange,
  disabled,
  currentUser,
  targetIsSuperadmin,
}: {
  value: GlobalRole;
  onChange: (role: GlobalRole) => void;
  disabled?: boolean;
  currentUser: UserPublic;
  targetIsSuperadmin?: boolean;
}) {
  const isSuperadmin = canChangeGlobalRole(currentUser);
  return (
    <div>
      <label className="mb-1.5 block text-[13px] font-medium text-[#0B1C30]">
        Role
      </label>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value as GlobalRole)}
        disabled={disabled}
        className="w-full rounded-lg border border-[#C3C6D7] bg-white px-3 py-2 text-sm text-[#0B1C30] outline-none transition-colors focus:border-[#2563EB] disabled:cursor-not-allowed disabled:bg-[#F8FAFC] disabled:text-[#737686]"
      >
        <option value="user">User</option>
        <option value="admin" disabled={!isSuperadmin}>
          Admin{!isSuperadmin ? " (superadmin only)" : ""}
        </option>
        <option value="superadmin" disabled={!isSuperadmin || targetIsSuperadmin}>
          Superadmin{!isSuperadmin ? " (superadmin only)" : targetIsSuperadmin ? " (protected)" : ""}
        </option>
      </select>
      {!isSuperadmin && (
        <p className="mt-1 flex items-start gap-1.5 text-[13px] text-[#737686]">
          <Icon name="info" className="mt-0.5 text-[16px]" />
          Only superadmin can assign elevated roles.
        </p>
      )}
    </div>
  );
}

function CreateUserModal({
  onClose,
  onCreated,
  currentUser,
}: {
  onClose: () => void;
  onCreated: (user: UserPublic) => void;
  currentUser: UserPublic;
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
      <RoleSelect
        value={payload.role || "user"}
        onChange={(role) => setPayload((p) => ({ ...p, role }))}
        currentUser={currentUser}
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

  const isSelf = user.id === currentUser.id;
  const targetIsSuperadmin = isProtectedAccount(user);
  const roleDisabled = !canChangeGlobalRole(currentUser) || targetIsSuperadmin;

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
        disabled={isSelf || targetIsSuperadmin}
      />
      {(isSelf || targetIsSuperadmin) && (
        <p className="flex items-start gap-1.5 text-[13px] text-[#737686]">
          <Icon name="info" className="mt-0.5 text-[16px]" />
          {isSelf
            ? "Administrators cannot disable their own account."
            : "Superadmin accounts cannot be disabled."}
        </p>
      )}
      <RoleSelect
        value={payload.role || user.role}
        onChange={(role) => setPayload((p) => ({ ...p, role }))}
        disabled={roleDisabled}
        currentUser={currentUser}
        targetIsSuperadmin={targetIsSuperadmin}
      />
    </FormModal>
  );
}
