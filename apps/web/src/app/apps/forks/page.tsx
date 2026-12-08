import type { Metadata } from "next";
import { ForksScreen } from "./ForksScreen";

export const metadata: Metadata = { title: "Forks" };

export default function Page() {
  return <ForksScreen />;
}
