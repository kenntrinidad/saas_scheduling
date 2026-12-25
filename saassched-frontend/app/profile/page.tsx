"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import AuthGuard, { SignOut, useAccount } from "@/components/AuthGuard";
import { ApiError, apiFetch } from "@/lib/api";
import type { SmsChallenge } from "@/lib/account";
import type { BookingContact } from "@/lib/subscriptions";

type Profile = BookingContact & { business_name: string | null; email: string; mobile_number: string | null };

const input = "mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-slate-900";

export default function ProfilePage() {
  return <div className="min-h-screen bg-gray-100">
    <AuthGuard mode="profile"><ProfileForm /></AuthGuard>
  </div>;
}

function ProfileForm() {
  const account = useAccount();
  const router = useRouter();
  const [saved, setSaved] = useState<Profile | null>(null);
  const [draft, setDraft] = useState<Profile | null>(null);
  const [password, setPassword] = useState("");
  const [challenge, setChallenge] = useState<SmsChallenge | null>(null);
  const [code, setCode] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    apiFetch<Profile>("/auth/profile", { signal: controller.signal, cache: "no-store" })
      .then((data) => { if (!controller.signal.aborted) { setDraft(data); setSaved(data); } })
      .catch((problem) => { if (!controller.signal.aborted) setError(problem.message); });
    return () => controller.abort();
  }, []);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft || !saved) return;
    setWorking(true);
    setError("");
    setNotice("");
    try {
      const result = await apiFetch<Profile | SmsChallenge>("/auth/profile", {
        method: "PATCH",
        body: JSON.stringify({
          ...draft, current_password: password,
          booking_contact_phone: draft.booking_contact_phone?.trim() || null,
          booking_contact_email: draft.booking_contact_email?.trim() || null,
          verification: challenge ? { challenge: challenge.challenge, code } : undefined,
        }),
      });
      if ("challenge" in result) {
        setChallenge(result);
        return;
      }
      setDraft(result);
      setSaved(result);
      setPassword("");
      setChallenge(null);
      setCode("");
      if (saved.email !== result.email || saved.mobile_number !== result.mobile_number) {
        localStorage.removeItem("token");
        router.replace("/login");
      } else {
        setNotice("Account settings saved.");
      }
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 401) {
        localStorage.removeItem("token");
        router.replace("/login");
      }
      setError(problem instanceof Error ? problem.message : "Could not save account settings.");
    } finally {
      setWorking(false);
    }
  }

  return <main className="mx-auto max-w-xl px-4 py-8 text-slate-900 sm:px-6">
    <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-semibold">Account settings</h1>
      <nav className="flex gap-3 text-sm text-teal-800">
        {account?.is_owner && <Link className="underline" href={account.workspace_access?.allowed ? "/" : "/billing"}>
          {account.workspace_access?.allowed ? "Dashboard" : "Billing"}
        </Link>}
        {account?.is_platform_admin && <Link className="underline" href="/admin">Platform Admin</Link>}
        <SignOut className="underline" />
      </nav>
    </header>
    {error && <p role="alert" className="mb-4 rounded-lg bg-rose-50 p-3 text-sm text-rose-800">{error}</p>}
    {notice && <p role="status" className="mb-4 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">{notice}</p>}
    {draft ? <form onSubmit={save} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 sm:p-6">
      <fieldset disabled={working || !!challenge} className="space-y-4">
        {draft.business_name !== null && <label className="block text-sm font-medium">
          Business name
          <input className={input} required maxLength={200} autoComplete="organization" value={draft.business_name}
            onChange={(e) => setDraft({ ...draft, business_name: e.target.value })} />
        </label>}
        <label className="block text-sm font-medium">
          Sign-in email
          <input className={input} type="email" required autoComplete="username" value={draft.email}
            onChange={(e) => setDraft({ ...draft, email: e.target.value })} />
        </label>
        <label className="block text-sm font-medium">
          Mobile number
          <input className={input} type="tel" required autoComplete="tel" placeholder="+639171234567"
            value={draft.mobile_number ?? ""} onChange={(e) => setDraft({ ...draft, mobile_number: e.target.value })} />
          <span className="mt-1 block text-xs text-slate-600">Use a number you own and agree to receive sign-in codes on.</span>
        </label>
        {draft.business_name !== null && <div id="booking-contact" className="space-y-4 border-t border-slate-200 pt-4">
          <div>
            <h2 className="font-semibold">Public booking contact</h2>
            <p className="mt-1 text-sm text-slate-600">Share a business phone number or email for inquiries on your public booking page. Both fields are optional.</p>
          </div>
          <label className="block text-sm font-medium">
            Booking contact number
            <input className={input} type="tel" placeholder="+639171234567"
              value={draft.booking_contact_phone ?? ""}
              onChange={(e) => setDraft({ ...draft, booking_contact_phone: e.target.value })} />
          </label>
          <label className="block text-sm font-medium">
            Booking contact email
            <input className={input} type="email" maxLength={254}
              value={draft.booking_contact_email ?? ""}
              onChange={(e) => setDraft({ ...draft, booking_contact_email: e.target.value })} />
          </label>
        </div>}
        <label className="block text-sm font-medium">
          Current password
          <input className={input} type="password" required autoComplete="current-password" value={password}
            onChange={(e) => setPassword(e.target.value)} />
        </label>
      </fieldset>
      {challenge && <label className="block text-sm font-medium">
        SMS code sent to the number ending in {challenge.mobile_ending}
        <input className={input} required autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{4,10}"
          value={code} onChange={(e) => setCode(e.target.value)} />
      </label>}
      <p className="text-xs text-slate-600">Changing your email or mobile number requires signing in again.</p>
      <div className="flex flex-wrap items-center gap-4">
        <button disabled={working} className="rounded-lg bg-teal-800 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
          {working ? "Saving…" : challenge ? "Verify and save" : "Save changes"}
        </button>
        {challenge && <button type="button" disabled={working} className="text-sm text-teal-800 underline"
          onClick={() => { setChallenge(null); setCode(""); setError(""); }}>Back to account details</button>}
      </div>
    </form> : !error && <p role="status">Loading account settings…</p>}
  </main>;
}
