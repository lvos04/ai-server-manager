import type { Metadata } from "next";
import { BronnenScreen } from "./BronnenScreen";

export const metadata: Metadata = { title: "Zoekbronnen en privacy" };

export default function Page() {
  return <BronnenScreen />;
}
