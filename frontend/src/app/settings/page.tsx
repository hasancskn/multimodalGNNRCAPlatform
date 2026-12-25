"use client";

import React, { useEffect, useState } from "react";
import { Shield, UserPlus } from "lucide-react";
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

  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("SRE");
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    setCurrentUser(getStoredUser());
    try {
      const a = await apiFetch<AuditRow[]>("/auth/audit-logs?limit=80");
      setAudits(a);
    } catch {
      // ignore
    }
    try {
      const u = await apiFetch<UserRow[]>("/auth/users");
      setUsers(u);
      setUsersError(null);
    } catch (e: unknown) {
      setUsersError(e instanceof Error ? e.message : "Kullanıcı listesi için Admin oturumu gereklidir.");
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
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-[18px] font-bold tracking-tight text-ink">Ayarlar, RBAC ve Denetim Kayıtları</h1>
          <p className="text-[12px] text-muted m-0">
            Rol tabanlı erişim denetimi (Admin / SRE / Viewer) ve değiştirilemez işlem denetim günlüğü
          </p>
        </div>
        <div className="font-mono-num text-[11.5px] text-muted">
          Aktif Oturum: {currentUser ? `${currentUser.email} (${currentUser.role})` : "Anonim (Salt Okunur)"}
        </div>
      </div>

      {msg && <div className="panel p-2.5 text-[12px] bg-blue-600/10 border-blue-600/30 text-primary">{msg}</div>}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-8 panel overflow-x-auto">
          <div className="panel-header">
            <div className="flex items-center gap-2">
              <Shield className="w-4 h-4 text-primary" />
              <span className="text-[13px] font-semibold">RBAC Kullanıcıları</span>
            </div>
          </div>
          {usersError ? (
            <div className="p-4 text-[12.5px] text-muted">
              {usersError} — Kullanıcı yönetimi için <strong>Admin</strong> hesabıyla <code>/login</code> üzerinden oturum açın.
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
                    <td className="font-medium">{u.full_name}</td>
                    <td className="font-mono-num text-[12px]">{u.email}</td>
                    <td className="font-mono-num font-semibold text-primary">{u.role}</td>
                    <td className="font-mono-num text-healthy">{u.is_active ? "AKTİF" : "PASİF"}</td>
                    <td className="font-mono-num text-[11px] text-muted">{formatRelativeTime(u.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <form onSubmit={handleCreateUser} className="xl:col-span-4 panel p-4 space-y-3 h-fit">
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
          <button type="submit" className="btn-primary w-full justify-center">
            <UserPlus className="w-3.5 h-3.5" />
            <span>Kullanıcı Oluştur</span>
          </button>
        </form>
      </div>

      {/* Audit Log Table */}
      <div className="panel overflow-x-auto">
        <div className="panel-header">
          <span className="text-[13px] font-semibold">Denetim Kayıtları (Audit Log)</span>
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
            {audits.map((a) => (
              <tr key={a.id}>
                <td className="font-mono-num text-[11px] text-muted whitespace-nowrap">
                  {formatRelativeTime(a.created_at)}
                </td>
                <td className="font-mono-num text-[11.5px]">{a.actor_email}</td>
                <td className="font-mono-num text-[11px] text-muted">{a.actor_role}</td>
                <td className="font-mono-num text-[11.5px] font-semibold text-primary">{a.action}</td>
                <td className="font-mono-num text-[11.5px]">
                  {a.resource_type}#{a.resource_id}
                </td>
                <td className="font-mono-num text-[11px] text-muted max-w-[360px] truncate">
                  {JSON.stringify(a.details)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
