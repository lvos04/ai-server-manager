import type { Metadata } from "next";
import { AiSchermen } from "./AiSchermen";

export const metadata: Metadata = { title: "AI" };

export default function Page() {
  return <AiSchermen onderdeel="overzicht" />;
}
