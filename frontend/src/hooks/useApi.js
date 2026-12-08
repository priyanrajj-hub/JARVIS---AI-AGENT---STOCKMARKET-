export async function apiJson(url, opts = {}) {
  const adminTok =
    typeof sessionStorage !== "undefined" ? sessionStorage.getItem("jarvis_admin_token") || "" : "";
  const headers = {
    ...(opts.headers || {}),
    ...(adminTok ? { "X-Admin-Token": adminTok } : {}),
  };
  const res = await fetch(url, { credentials: "include", ...opts, headers });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || "API request failed");
  return data;
}
