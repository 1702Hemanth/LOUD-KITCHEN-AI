import { getAccessToken } from "./auth";

const API = import.meta.env.VITE_API_URL || "http://127.0.0.1:8001/api";
export async function api(path, options = {}) {
  const token = await getAccessToken();
  const response = await fetch(`${API}${path}`, { headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(options.headers || {}) }, ...options });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "Request failed");
  return data;
}
export const wsUrl = (import.meta.env.VITE_WS_URL || "ws://127.0.0.1:8001") + "/ws";
