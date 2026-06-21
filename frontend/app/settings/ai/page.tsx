"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Image from "next/image";
import { useAuth } from "@/components/auth-provider";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import {
  fetchMyAISettings,
  updateMyAISettings,
  fetchAdminAISettings,
  updateAdminAISettings,
  type AISettingsResponse,
  type AdminAISettingsResponse,
  type ProviderPublic,
} from "@/lib/api";

export default function AISettingsPage() {
  const router = useRouter();
  const { user, isLoading, token } = useAuth();

  const [data, setData] = useState<AISettingsResponse | null>(null);
  const [adminData, setAdminData] = useState<AdminAISettingsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [savingUser, setSavingUser] = useState(false);
  const [savingAdmin, setSavingAdmin] = useState(false);
  const [message, setMessage] = useState("");

  // User LLM form state
  const [llmProvider, setLlmProvider] = useState("");
  const [llmModel, setLlmModel] = useState("");
  const [llmKey, setLlmKey] = useState("");
  const [llmKeyChanged, setLlmKeyChanged] = useState(false);

  // Admin embedding form state
  const [embProvider, setEmbProvider] = useState("");
  const [embModel, setEmbModel] = useState("");
  const [embKey, setEmbKey] = useState("");
  const [embKeyChanged, setEmbKeyChanged] = useState(false);

  useEffect(() => {
    if (!isLoading && !user) {
      router.push("/login");
    }
  }, [user, isLoading, router]);

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    fetchMyAISettings(token)
      .then((res) => {
        setData(res);
        setLlmProvider(res.settings.llm_provider || "");
        setLlmModel(res.settings.llm_model || "");
        if (res.is_superuser) {
          fetchAdminAISettings(token)
            .then((adminRes) => {
              setAdminData(adminRes);
              setEmbProvider(adminRes.settings.embedding_provider || "");
              setEmbModel(adminRes.settings.embedding_model || "");
            })
            .catch(() => {});
        }
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [token]);

  const llmProviderInfo = useMemo(
    () => data?.providers.find((p) => p.id === llmProvider) || null,
    [data, llmProvider]
  );

  const embProviderInfo = useMemo(
    () => adminData?.providers.find((p) => p.id === embProvider) || null,
    [adminData, embProvider]
  );

  async function handleSaveUser(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setSavingUser(true);
    setMessage("");
    try {
      const payload: Record<string, unknown> = {
        llm_provider: llmProvider || null,
        llm_model: llmModel || null,
      };
      if (llmKeyChanged) {
        payload.llm_api_key = llmKey || "";
      }
      const updated = await updateMyAISettings(payload, token);
      setData((prev) =>
        prev
          ? {
              ...prev,
              settings: updated,
            }
          : prev
      );
      setLlmKey("");
      setLlmKeyChanged(false);
      setMessage("LLM settings saved successfully.");
    } catch (err: any) {
      setMessage(err.message || "Failed to save LLM settings.");
    } finally {
      setSavingUser(false);
    }
  }

  async function handleSaveAdmin(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setSavingAdmin(true);
    setMessage("");
    try {
      const payload: Record<string, unknown> = {
        embedding_provider: embProvider || null,
        embedding_model: embModel || null,
      };
      if (embKeyChanged) {
        payload.embedding_api_key = embKey || "";
      }
      const updated = await updateAdminAISettings(payload, token);
      setAdminData((prev) =>
        prev
          ? {
              ...prev,
              settings: updated,
            }
          : prev
      );
      setEmbKey("");
      setEmbKeyChanged(false);
      setMessage("Embedding settings saved successfully.");
    } catch (err: any) {
      setMessage(err.message || "Failed to save embedding settings.");
    } finally {
      setSavingAdmin(false);
    }
  }

  if (isLoading || loading) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-[#F8F9FF]">
        <Spinner className="h-8 w-8" />
      </div>
    );
  }

  if (!user) return null;

  return (
    <div className="min-h-dvh bg-[#F1F5F9] flex flex-col">
      {/* Header */}
      <header className="sticky top-0 z-50 flex h-12 items-center justify-between border-b border-[#C3C6D7] bg-white px-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#EBF1FF] overflow-hidden">
            <Image src="/logo.svg" alt="Course Work" width={28} height={28} className="object-contain" />
          </div>
          <span className="text-base font-bold text-[#0B1C30]">Course Work</span>
        </div>
        <div className="flex items-center gap-4">
          <span className="hidden text-[13px] text-[#737686] sm:block">{user.email}</span>
          <button
            onClick={() => router.push("/dashboard")}
            className="rounded-lg px-2.5 py-1 text-[13px] text-[#737686] transition-colors hover:bg-[#F2F3FF]"
          >
            Dashboard
          </button>
        </div>
      </header>

      <main className="flex-1">
        <div className="mx-auto max-w-2xl px-4 py-8">
          <h1 className="text-xl font-semibold text-[#0B1C30] mb-1">AI Settings</h1>
          <p className="text-[13px] text-[#737686] mb-6">
            Configure your LLM provider and model. Administrators can also set the shared embedding model.
          </p>

          {message && (
            <div
              className={`mb-4 rounded-lg px-4 py-2.5 text-[13px] font-medium ${
                message.includes("success")
                  ? "bg-green-50 text-green-700 border border-green-200"
                  : "bg-red-50 text-red-700 border border-red-200"
              }`}
            >
              {message}
            </div>
          )}

          {/* LLM Settings */}
          <section className="rounded-2xl border border-[#C3C6D7]/40 bg-white p-6 shadow-sm mb-6">
            <div className="flex items-center gap-2 mb-4">
              <Icon name="chat" className="text-[20px] text-[#2563EB]" />
              <h2 className="text-base font-semibold text-[#0B1C30]">LLM Provider</h2>
            </div>
            <form onSubmit={handleSaveUser} className="space-y-4">
              <SelectField
                label="Provider"
                value={llmProvider}
                onChange={(v) => {
                  setLlmProvider(v);
                }}
                options={(data?.providers || []).map((p) => ({ value: p.id, label: p.label }))}
                placeholder="Choose a provider"
              />

              {llmProviderInfo && (
                <>
                  <SelectField
                    label="Model"
                    value={llmModel}
                    onChange={setLlmModel}
                    options={llmProviderInfo.llm_models.map((m) => ({ value: m, label: m }))}
                    placeholder="Choose a model"
                  />

                  {llmProviderInfo.requires_key && (
                    <KeyField
                      label="API Key"
                      hint={llmProviderInfo.key_env_hint}
                      hasKey={data?.settings.has_llm_api_key || false}
                      value={llmKey}
                      onChange={(v) => {
                        setLlmKey(v);
                        setLlmKeyChanged(true);
                      }}
                      onClear={() => {
                        setLlmKey("");
                        setLlmKeyChanged(true);
                      }}
                    />
                  )}


                </>
              )}

              <div className="pt-2">
                <button
                  type="submit"
                  disabled={savingUser}
                  className="inline-flex items-center gap-2 rounded-lg bg-[#2563EB] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#1D4ED8] transition-colors disabled:opacity-60"
                >
                  {savingUser && <Spinner className="h-4 w-4" />}
                  Save LLM Settings
                </button>
              </div>
            </form>
          </section>

          {/* Admin Embedding Settings */}
          {user.is_superuser && (
            <section className="rounded-2xl border border-[#C3C6D7]/40 bg-white p-6 shadow-sm">
              <div className="flex items-center gap-2 mb-4">
                <Icon name="memory" className="text-[20px] text-[#2563EB]" />
                <h2 className="text-base font-semibold text-[#0B1C30]">Embedding Model (Admin)</h2>
              </div>
              <form onSubmit={handleSaveAdmin} className="space-y-4">
                <SelectField
                  label="Provider"
                  value={embProvider}
                  onChange={(v) => {
                    setEmbProvider(v);
                  }}
                  options={(adminData?.providers || []).map((p) => ({ value: p.id, label: p.label }))}
                  placeholder="Choose an embedding provider"
                />

                {embProviderInfo && (
                  <>
                    <SelectField
                      label="Model"
                      value={embModel}
                      onChange={setEmbModel}
                      options={embProviderInfo.embedding_models.map((m) => ({
                        value: m.name,
                        label: `${m.name}${m.dim != null ? ` (${m.dim}d)` : ""}`,
                      }))}
                      placeholder="Choose a model"
                    />

                    {embProviderInfo.requires_key && (
                      <KeyField
                        label="API Key"
                        hint={embProviderInfo.key_env_hint}
                        hasKey={adminData?.settings.has_embedding_api_key || false}
                        value={embKey}
                        onChange={(v) => {
                          setEmbKey(v);
                          setEmbKeyChanged(true);
                        }}
                        onClear={() => {
                          setEmbKey("");
                          setEmbKeyChanged(true);
                        }}
                      />
                    )}


                  </>
                )}

                <div className="pt-2">
                  <button
                    type="submit"
                    disabled={savingAdmin}
                    className="inline-flex items-center gap-2 rounded-lg bg-[#2563EB] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#1D4ED8] transition-colors disabled:opacity-60"
                  >
                    {savingAdmin && <Spinner className="h-4 w-4" />}
                    Save Embedding Settings
                  </button>
                </div>
              </form>
            </section>
          )}
        </div>
      </main>
    </div>
  );
}

function SelectField({
  label,
  value,
  onChange,
  options,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  placeholder: string;
}) {
  return (
    <div>
      <label className="mb-1 block text-[13px] font-medium text-[#0B1C30]">{label}</label>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded-lg border border-[#C3C6D7] bg-white px-3 py-2 text-[13px] text-[#0B1C30] outline-none focus:border-[#2563EB] focus:ring-1 focus:ring-[#2563EB]"
      >
        <option value="">{placeholder}</option>
        {options.map((opt) => (
          <option key={opt.value} value={opt.value}>
            {opt.label}
          </option>
        ))}
      </select>
    </div>
  );
}

function KeyField({
  label,
  hint,
  hasKey,
  value,
  onChange,
  onClear,
}: {
  label: string;
  hint: string;
  hasKey: boolean;
  value: string;
  onChange: (v: string) => void;
  onClear: () => void;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <div>
      <label className="mb-1 block text-[13px] font-medium text-[#0B1C30]">
        {label}
        {hint && <span className="ml-1 font-normal text-[#737686]">({hint})</span>}
      </label>
      {hasKey && !visible && (
        <div className="flex items-center gap-2">
          <span className="text-[13px] text-green-700 flex items-center gap-1">
            <Icon name="check_circle" className="text-sm" />
            API key saved
          </span>
          <button
            type="button"
            onClick={() => setVisible(true)}
            className="text-[13px] text-[#2563EB] hover:underline"
          >
            Change
          </button>
          <button
            type="button"
            onClick={onClear}
            className="text-[13px] text-red-600 hover:underline"
          >
            Clear
          </button>
        </div>
      )}
      {(!hasKey || visible) && (
        <input
          type="password"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={hasKey ? "Enter new API key" : "Enter API key"}
          className="w-full rounded-lg border border-[#C3C6D7] bg-white px-3 py-2 text-[13px] text-[#0B1C30] outline-none focus:border-[#2563EB] focus:ring-1 focus:ring-[#2563EB]"
        />
      )}
    </div>
  );
}
