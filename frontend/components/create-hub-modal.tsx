"use client";

import { useState } from "react";
import { Modal } from "@/components/ui/modal";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { createHub, type HubPublic } from "@/lib/api";

interface CreateHubModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCreated: (hub: HubPublic) => void;
  token: string | null;
}

export function CreateHubModal({ isOpen, onClose, onCreated, token }: CreateHubModalProps) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");

  async function handleCreate() {
    if (!token || !name.trim() || creating) return;
    setCreating(true);
    setError("");
    try {
      const hub = await createHub(
        { name: name.trim(), description: description.trim() || null },
        token
      );
      onCreated(hub);
      setName("");
      setDescription("");
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create hub");
    } finally {
      setCreating(false);
    }
  }

  function handleClose() {
    if (!creating) {
      setName("");
      setDescription("");
      setError("");
      onClose();
    }
  }

  return (
    <Modal isOpen={isOpen} onClose={handleClose} title="Create New Hub">
      <div className="space-y-4">
        <ErrorBanner message={error} />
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
        <div className="flex items-center gap-3 pt-2">
          <Button
            onClick={handleCreate}
            disabled={creating || !name.trim()}
            className="flex-1"
          >
            {creating ? (
              <span className="flex items-center justify-center gap-2">
                <Spinner className="h-4 w-4 border-white" />
                Creating...
              </span>
            ) : (
              <span className="flex items-center justify-center gap-2">
                <Icon name="add" />
                Create Hub
              </span>
            )}
          </Button>
          <Button
            variant="secondary"
            onClick={handleClose}
            disabled={creating}
          >
            Cancel
          </Button>
        </div>
      </div>
    </Modal>
  );
}
