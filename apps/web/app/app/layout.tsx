import type { Metadata } from "next";
import { SessionProvider } from "@/components/session";

export const metadata: Metadata = { title: "App", robots: { index: false } };

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return <SessionProvider>{children}</SessionProvider>;
}
