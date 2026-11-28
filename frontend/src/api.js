import { getAccessToken } from "./auth";

const API = import.meta.env.VITE_API_URL || "/api";
export async function api(path, options = {}) {
  const token = await getAccessToken();
  const response = await fetch(`${API}${path}`, { headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(options.headers || {}) }, ...options });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "Request failed");
  return data;
}
const configuredWsUrl = import.meta.env.VITE_WS_URL;
export const wsUrl = configuredWsUrl
  ? `${configuredWsUrl.replace(/\/$/, "")}/ws`
  : `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}/ws`;
