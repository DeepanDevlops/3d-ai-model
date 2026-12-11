import { InputReview } from "@/components/InputReview";
import { RoutePreview } from "@/components/RoutePreview";

export default async function ProjectInputsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <>
      <InputReview projectId={id} />
      <RoutePreview projectId={id} />
    </>
  );
}
