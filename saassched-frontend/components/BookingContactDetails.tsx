import type { BookingContact } from "@/lib/subscriptions";

export default function BookingContactDetails({
  booking_contact_phone: phone,
  booking_contact_email: email,
}: BookingContact) {
  if (!phone && !email) return null;

  return (
    <p className="break-words text-sm leading-relaxed text-neutral-700">
      For inquiries, {phone && <>text us at <a className="font-medium text-teal-800 underline" href={`sms:${phone}`}>{phone}</a></>}
      {phone && email && " or "}
      {email && <>email us at <a className="font-medium text-teal-800 underline"
        href={`mailto:${encodeURIComponent(email).replace("%40", "@")}`}>{email}</a></>}.
    </p>
  );
}
