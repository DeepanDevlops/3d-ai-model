import { InputReview } from "@/components/InputReview";

export default async function ProjectInputsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <InputReview projectId={id} />;
}
