import { API_BASE } from "@/lib/api-base";

export type SmsChallenge = { challenge: string; mobile_ending: string };

export async function requestAuth<T>(path: string, body: object): Promise<T> {
  const response = await fetch(`${API_BASE}/auth${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    const detail = data.detail;
    throw new Error(typeof detail === "string" ? detail : detail?.[0]?.msg || "Could not complete the request.");
  }
  return data;
}
