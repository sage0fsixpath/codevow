"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, ApiError, setCsrf } from "@/lib/api";
import type { Me, Role } from "@/lib/types";
import { Skeleton } from "./ui";

const Ctx = createContext<{ me: Me; reload: () => Promise<void> } | null>(null);

export function useSession() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useSession outside SessionProvider");
  return v;
}

/** Loads the signed-in user; sends anyone else to sign-in and back here afterwards. */
export function SessionProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      const m = await api<Me>("/auth/me");
      setCsrf(m.csrf_token);
      setMe(m);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace(`/signin?next=${encodeURIComponent(path)}`);
      else setFailed(e instanceof Error ? e.message : "Cannot reach the Codevow API.");
    }
  }, [router, path]);

  useEffect(() => { reload(); }, [reload]);

  if (failed) return <p role="alert" className="p-8 text-sm">{failed}</p>;
  if (!me) return <div className="p-8"><Skeleton rows={4} /></div>;
  return <Ctx.Provider value={{ me, reload }}>{children}</Ctx.Provider>;
}

const CAN: Record<"write" | "manage" | "owner", Role[]> = {
  write: ["owner", "admin", "developer"],
  manage: ["owner", "admin"],
  owner: ["owner"],
};

/** UI hint only: the API enforces every permission itself. */
export function useRole(org: string) {
  const { me } = useSession();
  const role = me.organizations.find((o) => o.slug === org)?.role;
  return { role, can: (p: keyof typeof CAN) => !!role && CAN[p].includes(role) };
}
