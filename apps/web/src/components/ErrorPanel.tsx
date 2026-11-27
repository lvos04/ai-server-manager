"use client";

import { OctagonX, RotateCw, WifiOff } from "lucide-react";
import Link from "next/link";
import { toonbareFout, vasteFout } from "@/lib/acties";
import { HubApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { KopieerVeld } from "./KopieerVeld";
import { Button } from "./ui/button";

/**
 * Foutpaneel (C-14): wat er gebeurde → waarom + wat je kunt doen → Code → Trace-ID (kopieerbaar) → Opnieuw proberen
 * Alleen vaste teksten en een gevalideerde trace-ID. `role="alert"` alleen bij een nieuwe fout (`alert`).
 */
export function ErrorPanel({
  error,
  onRetry,
  title,
  alert = true,
  className,
  kind,
  vast = vasteFout,
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
  alert?: boolean;
  className?: string;
  kind?: boolean;
  /** Vaste schermspecifieke uitleg voor een bekende foutcode. */
  vast?: (error: unknown) => string;
}) {
  const toonbaar = toonbareFout(error);
  const e = toonbaar instanceof HubApiError ? toonbaar : null;
  const code = e?.code ?? "onbekend";
  const traceId = e?.traceId;
  const message = vast(error);
  const offline = e?.code === "network_error" || e?.code === "api_unavailable";
  const Icon = offline ? WifiOff : OctagonX;
  if (kind) {
    return (
      <div className={cn("flex flex-col gap-2 rounded-lg border-2 border-down bg-down-bg p-4 text-down-ink", className)} role={alert ? "alert" : undefined} data-testid="error-panel" data-code={code}>
        <p className="font-bold">Er ging iets mis. Vraag het aan een volwassene.</p>
        <details>
          <summary className="min-h-touch cursor-pointer py-2 font-semibold">Details voor een volwassene</summary>
          <p>
            Code <code>{code}</code>
            {traceId ? (
              <>
                {" "}
                · Trace-ID <code>{traceId}</code>
              </>
            ) : null}
          </p>
        </details>
      </div>
    );
  }
  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-lg border-2 p-4 sm:flex-row",
        offline ? "border-dashed border-unknown bg-unknown-bg text-unknown-ink" : "border-down bg-down-bg text-down-ink",
        className,
      )}
      role={alert ? "alert" : undefined}
      data-testid="error-panel"
      data-code={code}
    >
      <Icon aria-hidden="true" className={cn("size-5 shrink-0 sm:mt-0.5", offline ? "text-unknown" : "text-down")} />
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <p className="font-bold">{title ?? (offline ? "Geen verbinding met de Hub" : "Er ging iets mis")}</p>
        <p>{message}</p>
        {code === "hub_keyset_missing" ? (
          <Link className="inline-flex min-h-touch items-center font-semibold underline" href="/instellingen/diensten#vingerafdruk-titel">
            Kopieer de publieke sleutelset bij Diensten
          </Link>
        ) : null}
        {e ? (
          <>
            <dl className="meta !text-current">
              <div>
                <dt>Code</dt>
                <dd>
                  <code className="rounded-sm bg-card px-1.5 py-0.5 text-foreground">{code}</code>
                  {e.status ? ` · HTTP ${e.status}` : null}
                </dd>
              </div>
            </dl>
            {traceId ? <KopieerVeld label="Trace-ID" waarde={traceId} /> : null}
          </>
        ) : null}
        {onRetry ? (
          <div>
            <Button onClick={onRetry}>
              <RotateCw aria-hidden="true" />
              Opnieuw proberen
            </Button>
          </div>
        ) : null}
      </div>
    </div>
  );
}
