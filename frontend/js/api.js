export class ApiError extends Error {
  constructor(message, status = 0, detail = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export class Api {
  constructor(base = "", { onUnauthorized = null } = {}) {
    this.base = base;
    this.onUnauthorized = typeof onUnauthorized === "function" ? onUnauthorized : null;
  }

  setUnauthorizedHandler(fn) {
    this.onUnauthorized = typeof fn === "function" ? fn : null;
  }

  async request(path, { method = "GET", body, headers = {}, cache = "no-store" } = {}) {
    const opts = { method, credentials: "same-origin", cache, headers: { ...headers } };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await fetch(this.base + path, opts);
    } catch (e) {
      throw new ApiError("网络连不上小岛，请稍后再试", 0, e && e.message);
    }
    if (res.status === 204) return null;
    const ctype = res.headers.get("content-type") || "";
    let payload = null;
    if (ctype.includes("application/json")) {
      try { payload = await res.json(); } catch (e) { payload = null; }
    } else {
      try { payload = await res.text(); } catch (e) { payload = null; }
    }
    if (!res.ok) {
      if (res.status === 401 && this.onUnauthorized) {
        try { this.onUnauthorized({ status: 401, path, method }); } catch (e) { /* ignore */ }
      }
      let msg = `请求失败（${res.status}）`;
      if (payload && typeof payload === "object" && payload.detail) {
        msg = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail);
      }
      throw new ApiError(msg, res.status, payload);
    }
    return payload;
  }

  get(path, headers = {}, opts = {}) { return this.request(path, { method: "GET", headers, ...opts }); }
  post(path, body, headers = {}) { return this.request(path, { method: "POST", body, headers }); }
  patch(path, body, headers = {}) { return this.request(path, { method: "PATCH", body, headers }); }
}
