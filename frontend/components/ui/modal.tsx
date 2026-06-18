"use client";

import { useEffect, useRef } from "react";
import { Icon } from "@/components/ui/icon";

interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
}

export function Modal({ isOpen, onClose, title, children }: ModalProps) {
  const overlayRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (isOpen) {
      document.body.style.overflow = "hidden";
    } else {
      document.body.style.overflow = "";
    }
    return () => {
      document.body.style.overflow = "";
    };
  }, [isOpen]);

  if (!isOpen) return null;

  return (
    <div
      ref={overlayRef}
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#0B1C30]/40 backdrop-blur-sm"
      onClick={(e) => {
        if (e.target === overlayRef.current) onClose();
      }}
    >
      <div className="w-full max-w-[480px] rounded-2xl bg-white shadow-2xl border border-[#C3C6D7]/50 animate-modal-in">
        <div className="flex items-center justify-between px-6 py-4 border-b border-[#C3C6D7]/50">
          <h2 className="text-lg font-semibold text-[#0B1C30]">{title}</h2>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-[#737686] hover:bg-[#F1F4FF] transition-colors"
          >
            <Icon name="close" />
          </button>
        </div>
        <div className="px-6 py-6">{children}</div>
      </div>
    </div>
  );
}
