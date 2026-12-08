import type { Metadata } from "next";
import { UpdatesScreen } from "./UpdatesScreen";

export const metadata: Metadata = { title: "Updates" };

export default function Page() {
  return <UpdatesScreen />;
}
