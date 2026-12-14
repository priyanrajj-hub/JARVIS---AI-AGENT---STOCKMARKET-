/**
 * Hardened JSON API helper:
 * - Never calls raw `res.json()` (prevents "Unexpected end of JSON input" on empty/HTML 5xx bodies).
 * - Enforces a request timeout via AbortController.
 * - Retries transient GET failures (network reset, 502/503/504, empty body) once before failing cleanly.
 */
export async function apiJson(url, opts = {}) {
  const adminTok =
    typeof sessionStorage !== "undefined" ? sessionStorage.getItem("jarvis_admin_token") || "" : "";
  const headers = {
    ...(opts.headers || {}),
    ...(adminTok ? { "X-Admin-Token": adminTok } : {}),
  };
  const method = (opts.method || "GET").toUpperCase();
  const timeoutMs = typeof opts.timeoutMs === "number" ? opts.timeoutMs : 35000;
  const maxAttempts = method === "GET" ? 2 : 1;

  let lastErr = null;
  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    const controller = !opts.signal ? new AbortController() : null;
    const timer = controller ? window.setTimeout(() => controller.abort(), timeoutMs) : null;
    try {
      const res = await fetch(url, {
        credentials: "include",
        ...opts,
        headers,
        signal: opts.signal || controller?.signal,
      });
      const rawText = await res.text();
      let data = null;
      if (rawText && rawText.trim()) {
        try {
          data = JSON.parse(rawText);
        } catch {
          data = null;
        }
      }

      if (!res.ok) {
        const msg =
          (data && (data.detail || data.message)) ||
          (rawText && !rawText.trim().startsWith("<") ? rawText.slice(0, 140) : `HTTP ${res.status} ${res.statusText || "Error"}`);
        if (attempt + 1 < maxAttempts && [502, 503, 504].includes(res.status)) {
          await new Promise((r) => setTimeout(r, 400));
          continue;
        }
        throw new Error(msg);
      }

      if (data === null) {
        if (attempt + 1 < maxAttempts) {
          await new Promise((r) => setTimeout(r, 400));
          continue;
        }
        throw new Error("Empty or non-JSON response from backend server");
      }
      return data;
    } catch (err) {
      const normalized =
        err?.name === "AbortError"
          ? new Error("Request timed out while waiting for live market feed")
          : err?.message === "Failed to fetch"
          ? new Error("Cannot reach backend server (verify server is running)")
          : err;
      lastErr = normalized;
      if (attempt + 1 < maxAttempts) {
        await new Promise((r) => setTimeout(r, 400));
        continue;
      }
      throw normalized;
    } finally {
      if (timer !== null) window.clearTimeout(timer);
    }
  }
  throw lastErr || new Error("API request failed");
}

export function safeExternalUrl(url) {
  if (typeof url !== "string" || !url.trim()) return "";
  try {
    const parsed = new URL(url.trim(), window.location.origin);
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return parsed.href;
    }
    return "";
  } catch {
    return "";
  }
}
