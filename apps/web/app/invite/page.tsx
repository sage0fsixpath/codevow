import type { Metadata } from "next";
import { Suspense } from "react";
import { AcceptInvite } from "@/components/token-pages";

export const metadata: Metadata = { title: "Join an organization", robots: { index: false } };

export default function Page() {
  return <Suspense><AcceptInvite /></Suspense>;
}
