"use client";

import { backupGate } from "./backups";
import type { Coverage, Gate, SelfBackupList } from "./types";
import { useBronlijst, useBronstand, useMeting } from "./use-meting";

/** Oudere deelrapporten hebben alleen meettijden per bron. Hun eigen versheidscontrole blijft bepalend. */
export function useAfleiding<T extends { afgeleid_op: string }>(pad: string | null) {
  const lezing = useMeting<T>(pad);
  const stand = useBronstand(lezing, lezing.data?.afgeleid_op);
  return { ...stand, stale: lezing.data?.afgeleid_op === undefined ? lezing.stale : stand.stale };
}

export function useBackupGate(lezen: boolean, nu: number) {
  const gate = useAfleiding<Gate>(lezen ? "/api/v1/gates/backup_gate" : null);
  const dekking = useAfleiding<Coverage>(lezen ? "/api/v1/backups/coverage" : null);
  const eigen = useBronlijst<SelfBackupList>(lezen ? "/api/v1/backups/self" : null);
  const stand = backupGate(gate.data, dekking.stale ? undefined : dekking.data, gate.stale, nu, eigen.stale ? undefined : eigen.data);
  return { gate, dekking, eigen, stand };
}
