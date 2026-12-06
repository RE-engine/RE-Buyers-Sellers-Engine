"use client";

import { Notice } from "@/components/QualityNotice";
import { ExpansionDashboard } from "@/components/intelligence/ExpansionDashboard";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope } from "@/types/api";

/** Owner decision D5 keeps corporate expansion output research-only; the API enforces it and this page says so. */
export default function ExpansionPage() {
  const sel = useSelection();
  const gate = useApi<Envelope<unknown>>(apiUrl("/intelligence/expansion/summary", { snapshot_id: sel.snapshot }));
  if (gate.error?.code === "owner_approval_pending") {
    return (
      <div className="space-y-4" data-testid="expansion-gate">
        <h1 className="text-xl font-semibold">Corporate expansion (research)</h1>
        <Notice kind="info" title="Awaiting owner approval">
          <p>{gate.error.message}</p>
          <p className="mt-1">
            Open decisions: event source (D1), EDGAR contact (D2), international or domestic scope (D3), display of announced jobs and
            investment (D4) and UI exposure (D5). See proposal P1 in docs/decisions/0004-blocked-work-proposals.md.
          </p>
        </Notice>
      </div>
    );
  }
  if (gate.loading) return <p role="status" className="py-6 text-sm text-ink-2">Loading…</p>;
  return <ExpansionDashboard />;
}
