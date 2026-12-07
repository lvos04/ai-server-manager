import type { Metadata } from "next";
import { ApparatenScreen } from "./ApparatenScreen";

export const metadata: Metadata = { title: "Apparaten (Jelly Leon)" };

export default function Page() {
  return <ApparatenScreen />;
}
