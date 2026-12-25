"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ChevronDown, ChevronRight, Lock, Shield, UserPlus } from "lucide-react";
import { apiFetch, formatRelativeTime, getStoredUser } from "@/lib/api";

interface UserRow {
  id: number;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
}

interface AuditRow {
  id: number;
  actor_email: string;
  actor_role: string;
  action: string;
  resource_type: string;
  resource_id: string;
  details: Record<string, unknown>;
  created_at: string;
}

export default function SettingsPage() {
  const [users, setUsers] = useState<UserRow[]>([]);
  const [audits, setAudits] = useState<AuditRow[]>([]);
  const [usersError, setUsersError] = useState<string | null>(null);
  const [currentUser, setCurrentUser] = useState<{ email: string; role: string } | null>(null);
  const [expandedAuditId, setExpandedAuditId] = useState<number | null>(null);

  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("SRE");
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    const stored = getStoredUser();
    setCurrentUser(stored);
    try {
      const a = await apiFetch<AuditRow[]>("/auth/audit-logs?limit=80");
      setAudits(a);
    } catch {
      // ignore
    }
    if (!stored || stored.role !== "Admin") {
      setUsers([]);
      setUsersError("Kullanıcı listesi ve hesap yönetimi yalnızca Admin rolündeki oturumlara açıktır.");
      return;
    }
    try {
      const u = await apiFetch<UserRow[]>("/auth/users");
      setUsers(u);
      setUsersError(null);
    } catch (e: unknown) {
      setUsersError(e instanceof Error ? e.message : "Kullanıcı listesi yüklenemedi.");
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiFetch("/auth/users", {
        method: "POST",
        body: JSON.stringify({ email, full_name: fullName, password, role }),
      });
      setEmail("");
      setFullName("");
      setPassword("");
      setMsg("Yeni RBAC kullanıcısı oluşturuldu.");
      load();
    } catch (err: unknown) {
      setMsg(err instanceof Error ? err.message : "Kullanıcı oluşturulamadı.");
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-bold tracking-tight text-ink">Ayarlar, RBAC ve Denetim Kayıtları</h1>
          <p className="text-[12px] text-muted m-0">
            Rol tabanlı erişim denetimi (Admin / SRE / Viewer) ve değiştirilemez işlem denetim günlüğü
          </p>
        </div>
        <div className="font-mono-num text-[11.5px] px-2.5 py-1 bg-surface border border-line rounded-sm text-muted">
          Aktif Oturum:{" "}
          <span className="text-ink font-semibold">
            {currentUser ? `${currentUser.email} (${currentUser.role})` : "Anonim (Salt Okunur)"}
          </span>
        </div>
      </div>

      {msg && <div className="panel p-2.5 text-[12px] bg-blue-600/10 border-blue-600/30 text-primary">{msg}</div>}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        <div className="xl:col-span-8 panel overflow-x-auto">
          <div className="panel-header">
            <div className="flex items-center gap-2">
              <Shield className="w-4 h-4 text-primary" />
              <span className="text-[13px] font-semibold">RBAC Kullanıcıları</span>
            </div>
          </div>
          {usersError ? (
            <div className="p-5 flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 text-[12.5px] text-muted">
                <Lock className="w-4 h-4 text-warning shrink-0" />
                <span>{usersError}</span>
              </div>
              <Link href="/login" className="btn-primary !py-1.5 text-[12px]">
                Admin Girişi Yap
              </Link>
            </div>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Ad Soyad</th>
                  <th>E-posta</th>
                  <th>Rol</th>
                  <th>Durum</th>
                  <th>Oluşturulma</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="font-medium whitespace-nowrap">{u.full_name}</td>
                    <td className="font-mono-num text-[12px] whitespace-nowrap">{u.email}</td>
                    <td className="font-mono-num font-semibold text-primary whitespace-nowrap">{u.role}</td>
                    <td className="font-mono-num text-healthy whitespace-nowrap">{u.is_active ? "AKTİF" : "PASİF"}</td>
                    <td className="font-mono-num text-[11px] text-muted whitespace-nowrap">{formatRelativeTime(u.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <form onSubmit={handleCreateUser} className="xl:col-span-4 panel p-4 space-y-3">
          <div className="text-[13px] font-semibold text-ink">Yeni Kullanıcı Ekle (Admin)</div>
          <input
            type="text"
            className="input-field"
            placeholder="Ad Soyad"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            required
          />
          <input
            type="email"
            className="input-field font-mono-num"
            placeholder="eposta@kurum.local"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
          <input
            type="password"
            className="input-field font-mono-num"
            placeholder="Parola (en az 6 karakter)"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
          <select className="input-field" value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="Admin">Admin</option>
            <option value="SRE">SRE</option>
            <option value="Viewer">Viewer</option>
          </select>
          <button
            type="submit"
            disabled={currentUser?.role !== "Admin"}
            className="btn-primary w-full justify-center"
          >
            <UserPlus className="w-3.5 h-3.5" />
            <span>Kullanıcı Oluştur</span>
          </button>
        </form>
      </div>

      {/* Audit Log Table with Expandable JSON Details */}
      <div className="panel overflow-x-auto">
        <div className="panel-header">
          <span className="text-[13px] font-semibold">Denetim Kayıtları (Audit Log)</span>
          <span className="font-mono-num text-[11px] text-muted">Son {audits.length} kayıt</span>
        </div>
        <table className="data-table">
          <thead>
            <tr>
              <th>Zaman</th>
              <th>Aktör</th>
              <th>Rol</th>
              <th>Eylem</th>
              <th>Kaynak</th>
              <th>Detay</th>
            </tr>
          </thead>
          <tbody>
            {audits.map((a) => {
              const isExpanded = expandedAuditId === a.id;
              const rawJson = JSON.stringify(a.details || {});
              const hasDetails = rawJson !== "{}";
              return (
                <React.Fragment key={a.id}>
                  <tr>
                    <td className="font-mono-num text-[11px] text-muted whitespace-nowrap">
                      {formatRelativeTime(a.created_at)}
                    </td>
                    <td className="font-mono-num text-[11.5px] whitespace-nowrap">{a.actor_email}</td>
                    <td className="font-mono-num text-[11px] text-muted whitespace-nowrap">{a.actor_role}</td>
                    <td className="font-mono-num text-[11.5px] font-semibold text-primary whitespace-nowrap">{a.action}</td>
                    <td className="font-mono-num text-[11.5px] whitespace-nowrap">
                      {a.resource_type}#{a.resource_id}
                    </td>
                    <td className="font-mono-num text-[11px] text-muted max-w-[340px]">
                      {hasDetails ? (
                        <button
                          type="button"
                          onClick={() => setExpandedAuditId(isExpanded ? null : a.id)}
                          className="inline-flex items-center gap-1 text-left text-muted hover:text-ink max-w-full"
                        >
                          {isExpanded ? <ChevronDown className="w-3 h-3 shrink-0" /> : <ChevronRight className="w-3 h-3 shrink-0" />}
                          <span className="truncate">{rawJson}</span>
                        </button>
                      ) : (
                        <span>—</span>
                      )}
                    </td>
                  </tr>
                  {isExpanded && (
                    <tr>
                      <td colSpan={6} className="bg-canvas !p-3">
                        <pre className="m-0 font-mono-num text-[11px] text-ink whitespace-pre-wrap">
                          {JSON.stringify(a.details, null, 2)}
                        </pre>
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
