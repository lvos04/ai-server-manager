import type { Metadata } from "next";
import { ModellenScreen } from "./ModellenScreen";

export const metadata: Metadata = { title: "Lokale modellen" };

export default function Page() {
  return <ModellenScreen />;
}
