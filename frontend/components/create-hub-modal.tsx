"use client";

import { useState } from "react";
import { FormModal } from "@/components/ui/form-modal";
import { Input } from "@/components/ui/input";
import { useApi } from "@/components/auth-provider";
import type { HubPublic } from "@/lib/api";

interface CreateHubModalProps {
  onClose: () => void;
  onCreated: (hub: HubPublic) => void;
}

/** Mount only while open; the fields reset by unmounting. */
export function CreateHubModal({ onClose, onCreated }: CreateHubModalProps) {
  const api = useApi();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  async function submit() {
    if (!api) throw new Error("Not signed in");
    const hub = await api.hubs.create({
      name: name.trim(),
      description: description.trim() || null,
    });
    onCreated(hub);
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
      disabled={!api || !name.trim()}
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
    </FormModal>
  );
}
