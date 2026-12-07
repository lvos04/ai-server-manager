import type { Metadata } from "next";
import { AanbevelingenScreen } from "./AanbevelingenScreen";

export const metadata: Metadata = { title: "Aanbevelingen (Jelly Leon)" };

export default function Page() {
  return <AanbevelingenScreen />;
}
