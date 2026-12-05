let csrfToken = "";

export function socketAuth() {
  return { csrf_token: csrfToken };
}

export function authenticationExpired() {
  csrfToken = "";
  window.dispatchEvent(new Event("authentication-expired"));
}

export async function apiFetch(url, options = {}) {
  const requestToken = csrfToken;
  const headers = new Headers(options.headers);
  if (!["GET", "HEAD", "OPTIONS"].includes((options.method ?? "GET").toUpperCase())) {
    headers.set("X-CSRF-Token", csrfToken);
  }
  const response = await fetch(url, { ...options, headers, credentials: "same-origin" });
  if (response.status === 401 && requestToken === csrfToken && !url.startsWith("/api/auth/")) {
    authenticationExpired();
  }
  return response;
}

export async function authRequest(action = "session", credentials) {
  const response = await apiFetch(`/api/auth/${action}`, action === "session" ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(credentials ?? {}),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? "Authentication failed.");
  csrfToken = data.csrf_token ?? "";
  return data;
}

export async function getAuthProviders() {
  const response = await apiFetch("/api/auth/providers");
  if (!response.ok) {
    return { password_auth: true, sso_providers: [] };
  }
  return await response.json();
}
