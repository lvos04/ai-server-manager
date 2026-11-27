import type { Metadata } from "next";
import { KostenScreen } from "./KostenScreen";

export const metadata: Metadata = { title: "Kosten" };

export default function Page() {
  return <KostenScreen />;
}
