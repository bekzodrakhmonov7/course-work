"use client";

import { useState } from "react";
import { FormModal } from "@/components/ui/form-modal";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useResource } from "@/components/ui/use-resource";
import { useApiClient } from "@/components/shell";
import type { HubPublic } from "@/lib/api";

interface CreateHubModalProps {
  onClose: () => void;
  /** The created hub and the id of the user named its hub administrator, who is its only member. */
  onCreated: (hub: HubPublic, hubAdministratorId: string) => void;
}

/** Mount only while open; the fields reset by unmounting. */
export function CreateHubModal({ onClose, onCreated }: CreateHubModalProps) {
  const api = useApiClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [hubAdministratorId, setHubAdministratorId] = useState("");
  const users = useResource((client) => client.users.list(), [], { fallback: "Failed to load users" });

  async function submit() {
    const hub = await api.hubs.create({
      name: name.trim(),
      description: description.trim() || null,
      hub_administrator_id: hubAdministratorId,
    });
    onCreated(hub, hubAdministratorId);
  }

  return (
    <FormModal
      title="Create New Hub"
      isOpen
      onClose={onClose}
      onSubmit={submit}
      submitLabel="Create Hub"
      pendingLabel="Creating..."
      submitIcon="add"
      disabled={!name.trim() || !hubAdministratorId}
      errorFallback="Failed to create hub"
    >
      <Input
        label="Hub Name"
        type="text"
        placeholder="e.g., Engineering Wiki"
        value={name}
        onChange={(e) => setName(e.target.value)}
        autoFocus
      />
      <Input
        label="Description (optional)"
        type="text"
        placeholder="What is this hub about?"
        value={description}
        onChange={(e) => setDescription(e.target.value)}
      />
      <Select
        label="Hub Administrator"
        placeholder={users.status === "loading" ? "Loading users..." : "Select a user"}
        options={(users.data ?? [])
          .filter((u) => u.is_active)
          .map((u) => ({ value: u.id, label: u.full_name ? `${u.full_name} (${u.email})` : u.email }))}
        value={hubAdministratorId}
        onChange={(e) => setHubAdministratorId(e.target.value)}
        error={users.error?.message}
        hint="Becomes the hub's first member. You join the hub only if you choose yourself."
      />
    </FormModal>
  );
}
