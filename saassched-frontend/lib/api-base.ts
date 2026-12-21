const configuredUrl = process.env.NEXT_PUBLIC_API_URL?.trim();
const defaultUrl = process.env.NODE_ENV === "development"
  ? "http://127.0.0.1:8000"
  : "https://saas-scheduling.onrender.com";

export const API_BASE = (configuredUrl || defaultUrl)
  .replace(/\/+$/, "")
  .replace(/\/api(?:\/v1)?$/, "") + "/api/v1";
