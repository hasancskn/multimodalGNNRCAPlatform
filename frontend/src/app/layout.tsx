import type { Metadata } from "next";
import "./globals.css";
import { ThemeProvider } from "@/lib/theme";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: "Nexus RCA — Kurumsal Çok Modlu Kök Neden Analizi Platformu",
  description: "Graf Sinir Ağları (GAT/GCN), Drain3 ve Görsel-Dil Modelleri (VLM) ile Otomatik Kök Neden Analizi",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="tr" suppressHydrationWarning>
      <body>
        <ThemeProvider>
          <AppShell>{children}</AppShell>
        </ThemeProvider>
      </body>
    </html>
  );
}
