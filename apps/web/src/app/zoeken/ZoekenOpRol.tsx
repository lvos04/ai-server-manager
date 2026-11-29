"use client";

import { useRole } from "@/lib/session";
import { KindZoeken } from "../KindScreens";
import { ZoekScherm } from "./ZoekScherm";

/** /zoeken: de kindschil houdt KindZoeken; andere rollen krijgen het zoekscherm met antwoordkaart (S-P5-57). */
export function ZoekenOpRol() {
  return useRole() === "kind" ? <KindZoeken /> : <ZoekScherm />;
}
