const API_URL = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").trim().replace(/\/$/, "");

function errorMessage(payload, fallback) {
  if (typeof payload?.detail === "string") return payload.detail;
  if (Array.isArray(payload?.detail)) {
    return payload.detail.map((item) => `${item.loc?.slice(1).join(" · ") || "Input"}: ${item.msg}`).join(". ");
  }
  return fallback;
}

export async function api(path, { token, body, ...options } = {}) {
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const isFormData = typeof FormData !== "undefined" && body instanceof FormData;
  if (body !== undefined && !isFormData) headers.set("Content-Type", "application/json");

  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...options,
      headers,
      body: body === undefined ? undefined : isFormData ? body : JSON.stringify(body),
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("Unable to reach bookaround. Check that the API is running.");
  }

  const payload = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && token) window.dispatchEvent(new CustomEvent("bookaround-session-expired", { detail: token }));
    const error = new Error(errorMessage(payload, "Something went wrong. Please try again."));
    error.status = response.status;
    error.fields = Array.isArray(payload?.detail) ? Object.fromEntries(payload.detail.map(item=>[item.loc?.[1]||'form',item.msg])) : {};
    throw error;
  }
  return payload;
}

export { API_URL };
