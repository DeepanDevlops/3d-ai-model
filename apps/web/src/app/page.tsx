import { SystemStatus } from "@/components/SystemStatus";
import { fetchHealth } from "@/lib/health";

// Always render on request so the status is live, never a build-time snapshot.
export const dynamic = "force-dynamic";

export default async function HomePage() {
  const apiBaseUrl = process.env.API_BASE_URL ?? "http://localhost:8000";
  const result = await fetchHealth(apiBaseUrl);
  return (
    <main>
      <h1>Image2Mesh AI</h1>
      <p>
        Development skeleton (Phase 1). No 3D generation is available yet. Features appear here only
        once they are implemented and tested.
      </p>
      <SystemStatus result={result} />
    </main>
  );
}
