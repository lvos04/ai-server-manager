import type { Metadata } from "next";
import { NetwerkScreen } from "./NetwerkScreen";

export const metadata: Metadata = { title: "Netwerk" };

export default function Page() {
  return <NetwerkScreen />;
}
