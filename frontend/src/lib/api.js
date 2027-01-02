const TOKEN_KEY = "sf_token";

export const getToken = () => localStorage.getItem(TOKEN_KEY);

export const setToken = (t) => {
  if (t) localStorage.setItem(TOKEN_KEY, t);
  else localStorage.removeItem(TOKEN_KEY);
};

export async function api(path, opts = {}) {
  const { method = "GET", body, auth = true } = opts;
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (auth) {
    const t = getToken();
    if (t) headers.Authorization = `Bearer ${t}`;
  }
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const detail = data && typeof data === "object" ? data.detail : null;
    let msg;
    if (typeof detail === "string") msg = detail;
    else if (detail && typeof detail === "object" && typeof detail.message === "string")
      msg = detail.message;
    else if (Array.isArray(detail))
      msg = detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
    else msg = `Request failed (${res.status})`;
    if (res.status === 401 && auth) setToken(null);
    const err = new Error(msg);
    err.status = res.status;
    err.detail = detail;
    throw err;
  }
  return data;
}
