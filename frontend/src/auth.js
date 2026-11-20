import { createClient } from "@supabase/supabase-js";

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL;
const supabaseKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY || import.meta.env.VITE_SUPABASE_ANON_KEY;

export const supabaseConfigured = Boolean(supabaseUrl && supabaseKey);
export const supabase = supabaseConfigured ? createClient(supabaseUrl, supabaseKey) : null;

export function mapSupabaseUser(user) {
  if (!user) return null;
  const metadata = user.user_metadata || {};
  const appMetadata = user.app_metadata || {};
  return {
    id: user.id,
    name: metadata.name || user.email?.split("@")[0] || "Kitchen staff",
    email: user.email || "",
    role: appMetadata.role || metadata.role || "STATION_COOK"
  };
}

export async function getAccessToken() {
  if (!supabaseConfigured) return localStorage.getItem("lk-token");
  const { data, error } = await supabase.auth.getSession();
  if (error) throw new Error(error.message);
  return data.session?.access_token || null;
}
