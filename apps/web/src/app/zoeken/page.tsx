import type { Metadata } from "next";
import { ZoekenOpRol } from "./ZoekenOpRol";

export const metadata: Metadata = { title: "Zoeken" };

export default function Page() {
  return <ZoekenOpRol />;
}
