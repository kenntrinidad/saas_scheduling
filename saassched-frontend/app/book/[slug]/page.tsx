import BookingForm from "./BookingForm";

export default async function PublicBookPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return <BookingForm key={slug} slug={slug} />;
}
