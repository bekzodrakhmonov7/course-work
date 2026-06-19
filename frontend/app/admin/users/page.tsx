"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { WikiLayout, WikiTopbar } from "@/components/wiki-layout";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Modal } from "@/components/ui/modal";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { Table, Thead, Tbody, Tr, Th, Td } from "@/components/ui/table";
import {
  listUsers,
  createUser,
  updateUser,
  type UserPublic,
  type UserAdminCreatePayload,
  type UserAdminUpdatePayload,
} from "@/lib/api";

export default function AdminUsersPage() {
  const router = useRouter();
  const { token, user } = useAuth();
  const [users, setUsers] = useState<UserPublic[]>([]);
  const [loading, setLoading] = useState(true);
  const [createOpen, setCreateOpen] = useState(false);
  const [editingUser, setEditingUser] = useState<UserPublic | null>(null);

  useEffect(() => {
    if (!token) return;
    loadUsers();
  }, [token]);

  async function loadUsers() {
    if (!token) return;
    setLoading(true);
    try {
      const data = await listUsers(token);
      setUsers(data);
    } catch {
      // ignore
    } finally {
      setLoading(false);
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

          {loading ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : users.length === 0 ? (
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
                {users.map((u) => (
                  <Tr key={u.id}>
                    <Td>
                      <span className="text-sm font-medium text-[#0B1C30]">
                        {u.full_name || "(no name)"}
                      </span>
                    </Td>
                    <Td className="text-[#434655]">{u.email}</Td>
                    <Td>
                      {u.is_superuser ? (
                        <Badge variant="superuser">Superuser</Badge>
                      ) : (
                        <Badge variant="muted">User</Badge>
                      )}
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

      <CreateUserModal
        isOpen={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={(newUser) => {
          setUsers((prev) => [newUser, ...prev]);
          setCreateOpen(false);
        }}
        token={token}
      />

      <EditUserModal
        user={editingUser}
        onClose={() => setEditingUser(null)}
        onUpdated={(updated) => {
          setUsers((prev) =>
            prev.map((u) => (u.id === updated.id ? updated : u))
          );
          setEditingUser(null);
        }}
        currentUserId={user.id}
        token={token}
      />
    </WikiLayout>
  );
}

function Badge({
  variant,
  children,
}: {
  variant: "superuser" | "muted" | "active" | "inactive";
  children: React.ReactNode;
}) {
  const styles = {
    superuser: "bg-[#3E3FCC] text-white",
    muted: "bg-[#EFF4FF] text-[#434655]",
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

function CreateUserModal({
  isOpen,
  onClose,
  onCreated,
  token,
}: {
  isOpen: boolean;
  onClose: () => void;
  onCreated: (user: UserPublic) => void;
  token: string | null;
}) {
  const [payload, setPayload] = useState<UserAdminCreatePayload>({
    email: "",
    password: "",
    full_name: "",
    is_superuser: false,
    is_active: true,
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit() {
    if (!token || !payload.email || !payload.password) return;
    if (payload.password.length < 12) {
      setError("Password must be at least 12 characters");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const trimmed: UserAdminCreatePayload = {
        ...payload,
        email: payload.email.trim(),
        full_name: payload.full_name?.trim() || null,
      };
      const user = await createUser(trimmed, token);
      onCreated(user);
      setPayload({
        email: "",
        password: "",
        full_name: "",
        is_superuser: false,
        is_active: true,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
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
    <Modal isOpen={isOpen} onClose={handleClose} title="Create User">
      <div className="space-y-4">
        {error && (
          <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-2.5 text-sm text-[#BA1A1A]">
            <Icon name="error" className="mt-0.5 shrink-0 text-[18px]" />
            <span>{error}</span>
          </div>
        )}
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
        <Checkbox
          label="Superuser — full global admin access"
          checked={payload.is_superuser ?? false}
          onChange={(e) =>
            setPayload((p) => ({ ...p, is_superuser: e.target.checked }))
          }
        />
        <Checkbox
          label="Active"
          checked={payload.is_active ?? true}
          onChange={(e) =>
            setPayload((p) => ({ ...p, is_active: e.target.checked }))
          }
        />
        <div className="flex items-center gap-3 pt-2">
          <Button
            onClick={handleSubmit}
            disabled={
              submitting || !payload.email.trim() || !payload.password
            }
            className="flex-1"
          >
            {submitting ? (
              <span className="flex items-center justify-center gap-2">
                <Spinner className="h-4 w-4 border-white" />
                Creating...
              </span>
            ) : (
              "Create User"
            )}
          </Button>
          <Button variant="secondary" onClick={handleClose} disabled={submitting}>
            Cancel
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function EditUserModal({
  user,
  onClose,
  onUpdated,
  currentUserId,
  token,
}: {
  user: UserPublic | null;
  onClose: () => void;
  onUpdated: (user: UserPublic) => void;
  currentUserId: string;
  token: string | null;
}) {
  const [payload, setPayload] = useState<UserAdminUpdatePayload>({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (user) {
      setPayload({
        full_name: user.full_name,
        is_active: user.is_active,
        is_superuser: user.is_superuser,
      });
      setError("");
    }
  }, [user]);

  async function handleSubmit() {
    if (!token || !user) return;
    setSubmitting(true);
    setError("");
    try {
      const trimmed: UserAdminUpdatePayload = {
        ...payload,
        full_name: payload.full_name?.trim() || null,
      };
      const updated = await updateUser(user.id, trimmed, token);
      onUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user");
    } finally {
      setSubmitting(false);
    }
  }

  function handleClose() {
    if (submitting) return;
    setError("");
    onClose();
  }

  const isSelf = user?.id === currentUserId;

  return (
    <Modal isOpen={!!user} onClose={handleClose} title="Edit User">
      {user && (
        <div className="space-y-4">
          {error && (
            <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-2.5 text-sm text-[#BA1A1A]">
              <Icon name="error" className="mt-0.5 shrink-0 text-[18px]" />
              <span>{error}</span>
            </div>
          )}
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
            disabled={isSelf}
          />
          {isSelf && (
            <p className="flex items-start gap-1.5 text-[13px] text-[#737686]">
              <Icon name="info" className="mt-0.5 text-[16px]" />
              Administrators cannot disable their own account.
            </p>
          )}
          <Checkbox
            label="Superuser — full global admin access"
            checked={payload.is_superuser ?? user.is_superuser}
            onChange={(e) =>
              setPayload((p) => ({ ...p, is_superuser: e.target.checked }))
            }
          />
          <div className="flex items-center gap-3 pt-2">
            <Button
              onClick={handleSubmit}
              disabled={submitting}
              className="flex-1"
            >
              {submitting ? (
                <span className="flex items-center justify-center gap-2">
                  <Spinner className="h-4 w-4 border-white" />
                  Saving...
                </span>
              ) : (
                "Save Changes"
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
      )}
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
