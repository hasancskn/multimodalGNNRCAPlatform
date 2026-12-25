"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Lock } from "lucide-react";
import { apiFetch, setStoredAuth } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("admin@nexus-rca.local");
  const [password, setPassword] = useState("NexusAdmin!2026");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ access_token: string; user: unknown }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setStoredAuth(res.access_token, res.user);
      router.push("/");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Giriş başarısız.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas flex items-center justify-center p-4">
      <div className="w-full max-w-[400px] panel p-6 space-y-4">
        <div className="flex items-center gap-2.5 border-b border-line pb-3">
          <div className="w-8 h-8 bg-primary text-white font-mono-num font-bold text-xs flex items-center justify-center rounded-sm">
            NX
          </div>
          <div>
            <div className="text-[15px] font-bold text-ink">NEXUS RCA PLATFORM</div>
            <div className="text-[11px] font-mono-num text-muted">KURUMSAL SRE KİMLİK DOĞRULAMA</div>
          </div>
        </div>

        {error && (
          <div className="p-2.5 text-[12px] bg-red-600/10 border border-red-600/30 text-critical rounded-sm">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3">
          <div>
            <label className="text-[11.5px] font-semibold text-muted block mb-1">Kurumsal E-posta</label>
            <input
              type="email"
              className="input-field font-mono-num"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>
          <div>
            <label className="text-[11.5px] font-semibold text-muted block mb-1">Parola</label>
            <input
              type="password"
              className="input-field font-mono-num"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          <button type="submit" disabled={loading} className="btn-primary w-full justify-center !py-2">
            <Lock className="w-3.5 h-3.5" />
            <span>{loading ? "Doğrulanıyor..." : "JWT Oturumu Aç"}</span>
          </button>
        </form>

        <div className="pt-3 border-t border-line text-[11px] font-mono-num text-muted space-y-1">
          <div className="font-semibold text-ink">Varsayılan Seed Hesapları:</div>
          <div>Admin: admin@nexus-rca.local / NexusAdmin!2026</div>
          <div>SRE: sre@nexus-rca.local / NexusSRE!2026</div>
          <div>Viewer: viewer@nexus-rca.local / NexusView!2026</div>
        </div>
      </div>
    </div>
  );
}
