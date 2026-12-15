"use client";

import { useParams } from "next/navigation";
import { ExceptionList } from "@/components/exceptions";
import { Crumbs } from "@/components/shell";
import { Mono, Panel } from "@/components/ui";

export default function Exceptions() {
  const { org } = useParams<{ org: string }>();
  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Exceptions" }]} />
      <h1 className="mb-1 font-display text-2xl font-semibold">Policy exceptions</h1>
      <p className="mb-4 max-w-3xl text-sm text-slate dark:text-slate-d">
        An exception lets one known finding ship until a date. It needs approval from a second admin or owner, and it
        stops applying when it expires. Runners use approved exceptions through{" "}
        <Mono>codevow exceptions pull --project SLUG</Mono> and <Mono>policy.exceptions_file</Mono> in <Mono>codevow.yaml</Mono>.
      </p>
      <Panel><ExceptionList org={org} /></Panel>
    </>
  );
}
