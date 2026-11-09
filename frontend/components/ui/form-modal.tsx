"use client";

import type { FormEvent, ReactNode } from "react";
import { Modal } from "@/components/ui/modal";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";

export interface FormModalProps {
  title: string;
  isOpen: boolean;
  onClose: () => void;
  /** Validate, call the API, run side effects. Throw to show a message; return to close. */
  onSubmit: () => void | Promise<void>;
  submitLabel: string;
  /** Label beside the spinner while `onSubmit` runs, e.g. "Creating...". */
  pendingLabel: string;
  /** True while the fields are not valid enough to submit. */
  disabled?: boolean;
  /** Shown when the rejection has no message of its own. */
  errorFallback?: string;
  /** Material icon name rendered before `submitLabel`. */
  submitIcon?: string;
  /** Optional third control in the footer, between submit and Cancel. */
  extraAction?: ReactNode;
  children: ReactNode;
}

/**
 * The chrome every modal form shares: error banner, fields slot, footer with
 * a pending-aware primary button and a Cancel that is ignored while pending.
 *
 * Field state belongs to the caller. Mount the caller only while the modal is
 * open (`{open && <XModal />}`) and the fields reset by unmounting; nothing
 * here needs an explicit reset path.
 */
export function FormModal({
  title,
  isOpen,
  onClose,
  onSubmit,
  submitLabel,
  pendingLabel,
  disabled = false,
  errorFallback = "Something went wrong",
  submitIcon,
  extraAction,
  children,
}: FormModalProps) {
  const action = useAsyncAction(onSubmit, { fallback: errorFallback });

  function handleClose() {
    if (action.pending) return;
    action.reset();
    onClose();
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (disabled || action.pending) return;
    const ok = await action.run();
    if (ok) onClose();
  }

  return (
    <Modal isOpen={isOpen} onClose={handleClose} title={title}>
      <form onSubmit={handleSubmit} noValidate className="space-y-4">
        <ErrorBanner message={action.error} />
        {/* A disabled fieldset locks every field while the action runs. */}
        <fieldset disabled={action.pending} className="min-w-0 space-y-4">
          {children}
        </fieldset>
        <div className="flex items-center gap-3 pt-2">
          <Button type="submit" disabled={disabled || action.pending} className="flex-1">
            {action.pending ? (
              <span className="flex items-center justify-center gap-2">
                <Spinner className="h-4 w-4 border-white" />
                {pendingLabel}
              </span>
            ) : (
              <span className="flex items-center justify-center gap-2">
                {submitIcon && <Icon name={submitIcon} />}
                {submitLabel}
              </span>
            )}
          </Button>
          {extraAction}
          <Button type="button" variant="secondary" onClick={handleClose} disabled={action.pending}>
            Cancel
          </Button>
        </div>
      </form>
    </Modal>
  );
}
