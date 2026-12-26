"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Cpu,
  FlaskConical,
  LogIn,
  LogOut,
  Menu,
  Moon,
  Network,
  Plug,
  Radio,
  Settings,
  Sun,
  X,
} from "lucide-react";
import { useTheme } from "@/lib/theme";
import { clearStoredAuth, getStoredUser } from "@/lib/api";
import { useLiveEvents } from "@/lib/useLiveEvents";

const NAV_ITEMS = [
  { href: "/", label: "Komuta Merkezi", icon: Activity },
  { href: "/incidents", label: "Olay Savaş Odası", icon: AlertTriangle },
  { href: "/workbench", label: "Manuel Analiz", icon: FlaskConical },
  { href: "/explorer", label: "Topoloji & Log", icon: Network },
  { href: "/integrations", label: "Entegrasyon & Agent", icon: Plug },
  { href: "/models", label: "Model & Benchmark", icon: Cpu },
  { href: "/docs", label: "Kullanım Kılavuzu", icon: BookOpen },
  { href: "/settings", label: "Ayarlar & RBAC", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { theme, toggleTheme } = useTheme();
  const [user, setUser] = useState<{ email: string; full_name: string; role: string } | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const { connected, latestIncident, dismissLatest } = useLiveEvents();

  useEffect(() => {
    setUser(getStoredUser());
    setMobileNavOpen(false);
  }, [pathname]);

  if (pathname === "/login") {
    return <>{children}</>;
  }

  const handleLogout = () => {
    clearStoredAuth();
    setUser(null);
    router.push("/login");
  };

  const activeNavLabel =
    NAV_ITEMS.find((i) => (i.href === "/" ? pathname === "/" : pathname === i.href || pathname.startsWith(`${i.href}/`)))
      ?.label || "Nexus RCA";

  return (
    <div className="min-h-screen flex bg-canvas text-ink">
      {/* Mobile Sidebar Backdrop */}
      {mobileNavOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/50 lg:hidden"
          onClick={() => setMobileNavOpen(false)}
        />
      )}

      {/* Left Enterprise Rail */}
      <aside
        className={`w-[228px] shrink-0 bg-surface border-r border-line flex flex-col justify-between h-screen z-40 transition-transform lg:sticky lg:top-0 lg:translate-x-0 fixed top-0 left-0 ${
          mobileNavOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div>
          <div className="h-12 px-4 border-b border-line flex items-center justify-between">
            <Link href="/" className="flex items-center gap-2 no-underline text-ink">
              <div className="w-6 h-6 bg-primary text-white font-mono-num font-bold text-xs flex items-center justify-center rounded-sm">
                NX
              </div>
              <div className="leading-tight">
                <div className="text-[13px] font-bold tracking-tight">NEXUS RCA</div>
                <div className="text-[10px] font-mono-num text-muted">GATv2 + VLM v1.4</div>
              </div>
            </Link>
            <button
              type="button"
              onClick={() => setMobileNavOpen(false)}
              className="lg:hidden btn-secondary !p-1"
              title="Menüyü Kapat"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          <nav className="p-2 space-y-0.5">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active =
                item.href === "/" ? pathname === "/" : pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center gap-2.5 px-2.5 py-2 rounded-sm text-[12.5px] font-medium transition-colors ${
                    active
                      ? "bg-primary/10 text-primary border-l-2 border-primary"
                      : "text-muted hover:text-ink hover:bg-subtle border-l-2 border-transparent"
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" strokeWidth={1.75} />
                  <span>{item.label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="p-3 border-t border-line text-[11px] text-muted space-y-1.5">
          <div className="flex items-center justify-between font-mono-num">
            <span>MOTOR</span>
            <span className="text-ink font-semibold">GATv2 + Drain3</span>
          </div>
          <div className="flex items-center justify-between font-mono-num">
            <span>HAT DURUMU</span>
            <span className="text-healthy font-semibold">AKTİF</span>
          </div>
          <div className="flex items-center justify-between font-mono-num">
            <span>SÜRÜM</span>
            <span>v1.4.0</span>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-12 bg-surface border-b border-line px-4 lg:px-5 flex items-center justify-between sticky top-0 z-20 gap-2">
          <div className="flex items-center gap-2.5 text-[12px] text-muted font-mono-num min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              className="lg:hidden btn-secondary !p-1.5 shrink-0"
              title="Menüyü Aç"
            >
              <Menu className="w-4 h-4" />
            </button>
            <span className="font-sans font-semibold text-ink truncate">{activeNavLabel}</span>
            <span className="text-line hidden sm:inline">|</span>
            <span className={`hidden sm:inline-flex items-center gap-1.5 font-semibold shrink-0 ${connected ? "text-healthy" : "text-warning"}`}>
              <Radio className="w-3.5 h-3.5" />
              <span>{connected ? "CANLI SSE: BAĞLI" : "SSE: YENİDEN BAĞLANIYOR"}</span>
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={toggleTheme}
              className="btn-secondary !py-1 !px-2.5 text-[12px]"
              title="Açık / Karbon Koyu Tema Değiştir"
            >
              {theme === "light" ? <Moon className="w-3.5 h-3.5" /> : <Sun className="w-3.5 h-3.5" />}
              <span>{theme === "light" ? "Karbon Koyu" : "Endüstriyel Açık"}</span>
            </button>

            {user ? (
              <div className="flex items-center gap-2 pl-2 border-l border-line">
                <div className="text-right leading-tight">
                  <div className="text-[12px] font-medium text-ink">{user.full_name}</div>
                  <div className="text-[10.5px] font-mono-num text-muted">
                    {user.role.toUpperCase()} · {user.email}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="btn-secondary !p-1.5"
                  title="Çıkış Yap"
                >
                  <LogOut className="w-3.5 h-3.5" />
                </button>
              </div>
            ) : (
              <Link href="/login" className="btn-secondary !py-1 !px-2.5 text-[12px]">
                <LogIn className="w-3.5 h-3.5" />
                <span>Oturum Aç</span>
              </Link>
            )}
          </div>
        </header>

        {latestIncident && (
          <div className="bg-red-600/10 border-b border-red-600/30 px-5 py-2 flex items-center justify-between gap-3 text-[12px] no-print">
            <div className="flex items-center gap-2 font-mono-num">
              <span className="px-1.5 py-0.5 bg-critical text-white font-semibold rounded-sm text-[10.5px]">
                YENİ OLAY
              </span>
              <span className="font-semibold text-ink">{latestIncident.code}</span>
              <span className="text-muted">—</span>
              <span className="text-ink font-sans font-medium">{latestIncident.title}</span>
              {latestIncident.top_suspect_service && (
                <span className="text-critical font-semibold">
                  (Odak: {latestIncident.top_suspect_service})
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <Link
                href={`/incidents/${latestIncident.id}`}
                onClick={dismissLatest}
                className="btn-primary !py-1 !px-2 text-[11px]"
              >
                Savaş Odasına Git
              </Link>
              <button type="button" onClick={dismissLatest} className="btn-secondary !p-1" title="Kapat">
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}

        <main className="flex-1 p-5 max-w-[1680px] w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
