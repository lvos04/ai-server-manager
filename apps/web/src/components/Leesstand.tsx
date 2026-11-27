import { toonbareFout, vasteFout } from "@/lib/acties";
import { formatDateTime, formatTime } from "@/lib/format";
import type { ApiState } from "@/lib/use-api";
import { ErrorPanel } from "./ErrorPanel";
import { Loading } from "./Loading";
import { StatusBadge } from "./StatusBadge";

export function bronKaart(oud: boolean) {
  return oud ? "card stack arcering border-dashed border-stale" : "card stack";
}

export function Leesstand({ bron, naam }: { bron: ApiState<unknown> & { bronTijd?: string | null }; naam: string }) {
  const tijd = bron.bronTijd;
  return <>
    {bron.error && <ErrorPanel error={toonbareFout(bron.error)} vast={vasteFout} title={`${naam} onbekend`} onRetry={() => void bron.reload()} alert={false} />}
    {bron.stale && bron.data !== undefined && <div className="arcering rounded-lg border-2 border-dashed border-stale p-3" data-testid="bronstand">
      <StatusBadge view={tijd ? { tone: "stale", label: `Verouderd · stand van ${formatTime(tijd)}` }
        : { tone: "unknown", label: tijd === null ? "Tijdstip onbekend" : "Verouderd" }} />
      {tijd && <p>Laatst bekend · {formatDateTime(tijd)}</p>}
      {tijd === undefined && bron.lastOk && <p>Laatst opgehaald · {formatDateTime(bron.lastOk)}</p>}
    </div>}
    {!bron.data && bron.loading && <Loading text={`${naam} ophalen…`} />}
  </>;
}
