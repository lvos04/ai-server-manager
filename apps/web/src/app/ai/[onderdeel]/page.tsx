import { notFound } from "next/navigation";
import { AiSchermen } from "../AiSchermen";

export default async function Page({ params, searchParams }: {
  params: Promise<{ onderdeel: string }>; searchParams: Promise<{ incident?: string }>;
}) {
  const { onderdeel } = await params;
  if (onderdeel !== "chat" && onderdeel !== "veiligheid" && onderdeel !== "aanbevelingen" && onderdeel !== "automatiseringsvoorstellen") notFound();
  const { incident } = await searchParams;
  return <AiSchermen onderdeel={onderdeel} incident={typeof incident === "string" ? incident : undefined} />;
}
