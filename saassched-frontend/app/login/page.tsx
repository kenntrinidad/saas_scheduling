"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { API_BASE } from "@/lib/api-base";
import { requestAuth, type SmsChallenge } from "@/lib/account";

const inputStyle = "w-full rounded-lg border border-gray-300 bg-white px-4 py-2.5 text-slate-900 placeholder:text-slate-500 focus:outline-none focus:ring-2 focus:ring-blue-500";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [registering, setRegistering] = useState(false);
  const [businessName, setBusinessName] = useState("");
  const [mobileNumber, setMobileNumber] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [challenge, setChallenge] = useState<SmsChallenge | null>(null);
  const [code, setCode] = useState("");
  const [afterLogin, setAfterLogin] = useState("/");

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);

    try {
      if (challenge) {
        const data = await requestAuth<{ access_token: string }>("/login/verify", {
          challenge: challenge.challenge, code,
        });
        localStorage.setItem("token", data.access_token);
        router.replace(afterLogin);
        return;
      }

      if (registering) {
        await requestAuth("/register", {
          business_name: businessName, email, password, mobile_number: mobileNumber,
        });
        setAfterLogin("/billing");
        setRegistering(false);
      }

      const formData = new FormData();
      formData.append("username", email);
      formData.append("password", password);

      const response = await fetch(`${API_BASE}/auth/login`, {
        method: "POST",
        body: formData,
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(typeof data.detail === "string" ? data.detail : "Sign-in failed.");
      }

      if (data.challenge) {
        setChallenge(data);
        setPassword("");
        return;
      }
      localStorage.setItem("token", data.access_token);

      router.replace(registering ? "/billing" : afterLogin);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-gray-100 p-3 sm:p-6 lg:grid lg:place-items-center lg:p-10">
      <div className="mx-auto grid min-h-[calc(100vh-1.5rem)] w-full max-w-6xl overflow-hidden rounded-2xl bg-white shadow-2xl lg:min-h-[720px] lg:grid-cols-[1.05fr_0.95fr]">
        {/* Left: Business / System overview */}
        <section className="relative flex min-h-[340px] flex-col justify-between overflow-hidden bg-slate-900 p-7 text-white sm:p-10 lg:p-14">
          <div className="absolute -right-28 -top-24 h-72 w-72 rounded-full border border-white/10" />
          <div className="absolute -right-8 -top-5 h-48 w-48 rounded-full border border-white/10" />

          <div className="relative flex items-center gap-3">
            <div className="grid size-11 shrink-0 place-items-center rounded-lg bg-emerald-400 text-slate-900">
              {/* Calendar icon */}
              <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="size-6" aria-hidden="true">
                <path d="M8 2v4" /><path d="M16 2v4" />
                <rect width="18" height="18" x="3" y="4" rx="2" />
                <path d="M3 10h18" />
              </svg>
            </div>
            <div className="min-w-0">
              <p className="text-xl font-bold">Appointment and Scheduling</p>
              <p className="text-xs text-slate-400">Developed by Kenn Trinidad</p>
            </div>
          </div>

          <div className="relative my-10 max-w-lg lg:my-0">
            <p className="mb-4 text-sm font-semibold uppercase text-emerald-400">Simple scheduling for your business.</p>
            <h1 className="text-4xl font-bold leading-tight sm:text-5xl">
              Appointments. Staff. Payments. All in one place.
            </h1>
            <p className="mt-5 max-w-md text-base leading-7 text-slate-400">
              Keep your schedule organized and your business running smoothly.
            </p>
          </div>

          <div className="relative grid gap-3 sm:grid-cols-3 lg:grid-cols-1 xl:grid-cols-3">
            {[
              { title: "Easy scheduling", description: "Appointments organized." },
              { title: "Team management", description: "Know who's available." },
              { title: "Business overview", description: "Keep track of your activity." },
            ].map((feature) => (
              <div key={feature.title} className="border-l-2 border-emerald-400 pl-3">
                <p className="text-sm font-semibold">{feature.title}</p>
                <p className="mt-1 text-xs leading-5 text-slate-400">{feature.description}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Right: Login form */}
        <section className="flex items-center justify-center px-6 py-12 sm:px-12 lg:px-16">
          <div className="w-full max-w-md">
            <div className="mb-6">
              <h2 className="text-3xl font-bold text-gray-900">
                {challenge ? "Verify your sign-in" : registering ? "Create your business workspace" : "Sign in to continue"}
              </h2>
            </div>

            {error && (
              <div className="mb-4 rounded-lg bg-red-50 p-3 text-sm text-red-700" role="alert">
                {error}
              </div>
            )}

            {challenge ? (
              <form onSubmit={handleLogin} className="space-y-4">
                <p className="text-sm text-slate-700">Enter the SMS code sent to your mobile number ending in {challenge.mobile_ending}.</p>
                <label className="block text-sm font-medium text-slate-700">
                  Verification code
                  <input className={`mt-1 ${inputStyle}`} autoComplete="one-time-code" inputMode="numeric"
                    pattern="[0-9]{4,10}" required value={code} onChange={(e) => setCode(e.target.value)} />
                </label>
                <button className="w-full rounded-lg bg-blue-600 py-2.5 font-medium text-white disabled:opacity-50" disabled={loading}>
                  {loading ? "Verifying…" : "Verify and sign in"}
                </button>
                <button type="button" disabled={loading} className="text-sm text-blue-700 underline" onClick={() => {
                  setChallenge(null);
                  setCode("");
                  setError("");
                }}>Return to sign-in to request another code</button>
              </form>
            ) : <>
            <form onSubmit={handleLogin} className="space-y-4">
              {registering && (
                <div>
                  <label htmlFor="business-name" className="mb-1 block text-sm font-medium text-gray-700">
                    Business name
                  </label>
                  <input
                    id="business-name"
                    autoComplete="organization"
                    required
                    maxLength={200}
                    value={businessName}
                    onChange={(e) => setBusinessName(e.target.value)}
                    className={inputStyle}
                  />
                </div>
              )}
              {registering && <label className="block text-sm font-medium text-gray-700">
                Mobile number
                <input type="tel" autoComplete="tel" required value={mobileNumber}
                  onChange={(e) => setMobileNumber(e.target.value)} className={`mt-1 ${inputStyle}`} placeholder="+639171234567" />
                <span className="mt-1 block text-xs text-slate-600">Use a number you own. By creating an account, you agree to receive sign-in codes by SMS.</span>
              </label>}
              <div>
                <label htmlFor="email" className="mb-1 block text-sm font-medium text-gray-700">
                  Email
                </label>
                <input
                  id="email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className={inputStyle}
                  autoComplete="username"
                  placeholder="owner@example.com"
                />
              </div>

              <div>
                <label htmlFor="password" className="mb-1 block text-sm font-medium text-gray-700">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="password"
                    type={showPassword ? "text" : "password"}
                    required
                    minLength={registering ? 8 : undefined}
                    autoComplete={registering ? "new-password" : "current-password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className={`${inputStyle} pr-16`}
                    placeholder="••••••••"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-gray-500 hover:text-gray-700"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                  >
                    {showPassword ? "Hide" : "Show"}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full rounded-lg bg-blue-600 py-2.5 font-medium text-white transition hover:bg-blue-700 disabled:bg-blue-400"
              >
                {registering ? (loading ? "Creating workspace…" : "Create workspace") : (loading ? "Signing in…" : "Sign in")}
              </button>
            </form>
            <button
              type="button"
              disabled={loading}
              onClick={() => {
                setRegistering((value) => !value);
                setAfterLogin("/");
                setError("");
              }}
              className="mt-4 text-sm font-medium text-blue-700 hover:underline"
            >
              {registering ? "Already have an account? Sign in" : "Create a business account"}
            </button>
            </>}
          </div>
        </section>
      </div>
    </div>
  );
}
