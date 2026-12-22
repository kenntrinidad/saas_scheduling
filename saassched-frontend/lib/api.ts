import { API_BASE as API_URL } from "@/lib/api-base";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function request(endpoint: string, options: RequestInit): Promise<Response> {
  const token = typeof window !== "undefined" ? localStorage.getItem("token") : null;

  const headers: Record<string, string> = {
    ...(options.body ? { "Content-Type": "application/json" } : {}),
    ...(options.headers as Record<string, string>),
  };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_URL}${endpoint}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const detail = error.detail;
    const message = typeof detail === "string"
      ? detail
      : Array.isArray(detail) && typeof detail[0]?.msg === "string"
        ? detail[0].msg
        : `Request failed (${response.status})`;
    throw new ApiError(response.status, message);
  }

  return response;
}

export async function apiFetch<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  return (await request(endpoint, options)).json();
}

export async function apiDownload(endpoint: string, options: RequestInit): Promise<Blob> {
  return (await request(endpoint, options)).blob();
}
