import type { Metadata } from "next";
import { ExportScherm } from "./ExportScherm";

export const metadata: Metadata = { title: "Exporteren" };

export default function Page() {
  return <ExportScherm />;
}
