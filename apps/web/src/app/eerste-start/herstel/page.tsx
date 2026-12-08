import type { Metadata } from "next";
import { HerstelWizard } from "./HerstelWizard";

export const metadata: Metadata = { title: "Herstellen uit een bundel" };

export default function Page() {
  return <HerstelWizard />;
}
