import Link from "next/link";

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
        Development build (Phase 3). You can sign in, create projects and upload reference images,
        which are checked for quality. No 3D generation is available yet.
      </p>
      <p>
        <Link href="/login">Sign in</Link> · <Link href="/projects">Projects</Link>
      </p>
      <SystemStatus result={result} />
    </main>
  );
}
