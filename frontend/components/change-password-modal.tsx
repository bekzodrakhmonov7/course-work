"use client";

import { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { useApiClient } from "@/components/shell/use-api-client";
import { FormModal } from "@/components/ui/form-modal";
import { Input } from "@/components/ui/input";
import { PasswordRequirements, usePasswordRule } from "@/components/ui/password-requirements";
import { PasswordToggle } from "@/components/ui/password-toggle";
import { usePasswordRefusal } from "@/components/ui/use-password-refusal";
import { passwordRefusal, refusedRequirement } from "@/lib/password-rule";

/**
 * The signed-in user changes their own password. Every session of theirs ends; the server gives this browser a new one, so they stay signed in here.
 * Mount only while open; the fields reset by unmounting.
 */
export function ChangePasswordModal({ onClose }: { onClose: () => void }) {
  const api = useApiClient();
  const { user } = useAuth();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [shown, setShown] = useState(false);
  const rule = usePasswordRule();
  const refusal = usePasswordRefusal();

  const mismatch = confirmPassword !== "" && confirmPassword !== newPassword;

  async function submit() {
    const failed = refusedRequirement(newPassword, { email: user?.email, name: user?.full_name }, rule);
    if (failed) throw new Error(passwordRefusal(failed, rule));
    if (newPassword !== confirmPassword) throw new Error("Passwords do not match");
    try {
      await api.auth.changePassword({ current_password: currentPassword, new_password: newPassword });
    } catch (err) {
      refusal.note(err, newPassword);
      throw err;
    }
  }

  const toggle = <PasswordToggle shown={shown} onToggle={() => setShown(!shown)} />;
  const type = shown ? "text" : "password";

  return (
    <FormModal
      title="Change password"
      isOpen
      onClose={onClose}
      onSubmit={submit}
      submitLabel="Change password"
      pendingLabel="Changing..."
      submitIcon="key"
      disabled={!currentPassword || !newPassword || !confirmPassword}
      errorFallback="Failed to change the password"
    >
      <Input
        label="Current password"
        type={type}
        value={currentPassword}
        onChange={(e) => setCurrentPassword(e.target.value)}
        autoComplete="current-password"
        trailing={toggle}
        autoFocus
      />
      <Input
        label="New password"
        type={type}
        value={newPassword}
        onChange={(e) => setNewPassword(e.target.value)}
        autoComplete="new-password"
        trailing={toggle}
      />
      <PasswordRequirements
        rule={rule}
        password={newPassword}
        email={user?.email}
        name={user?.full_name}
        refused={refusal.requirementFor(newPassword)}
      />
      <Input
        label="Confirm new password"
        type={type}
        value={confirmPassword}
        onChange={(e) => setConfirmPassword(e.target.value)}
        autoComplete="new-password"
        error={mismatch ? "Passwords do not match" : undefined}
        trailing={toggle}
      />
    </FormModal>
  );
}
