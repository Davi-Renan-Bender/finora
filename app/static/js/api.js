const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const CSRF_COOKIE_NAME = "finora_csrf";

let unauthorizedHandler = null;

export class ApiError extends Error {
  constructor(message, status, payload = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
  }
}

export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

function readCookie(name) {
  const prefix = `${name}=`;
  const parts = document.cookie ? document.cookie.split(";") : [];
  for (const rawPart of parts) {
    const part = rawPart.trim();
    if (part.startsWith(prefix)) {
      return decodeURIComponent(part.slice(prefix.length));
    }
  }
  return null;
}

function extractErrorMessage(payload, fallback) {
  if (!payload || typeof payload !== "object") {
    return fallback;
  }
  if (typeof payload.detail === "string" && payload.detail.trim()) {
    return payload.detail;
  }
  if (Array.isArray(payload.detail) && payload.detail.length > 0) {
    const first = payload.detail[0];
    if (first && typeof first.msg === "string") {
      return first.msg.replace(/^Value error,\s*/i, "");
    }
  }
  return fallback;
}

function buildQuery(params) {
  const search = new URLSearchParams();
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== null && value !== undefined && value !== "") {
      search.set(key, String(value));
    }
  });
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

async function request(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = {
    Accept: "application/json",
  };

  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  if (MUTATING_METHODS.has(method)) {
    const csrfToken = readCookie(CSRF_COOKIE_NAME);
    if (csrfToken) {
      headers["X-CSRF-Token"] = csrfToken;
    }
  }

  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      credentials: "same-origin",
      cache: "no-store",
      body:
        options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });
  } catch {
    throw new ApiError("Não foi possível conectar ao servidor do Finora.", 0);
  }

  const contentType = response.headers.get("content-type") || "";
  let payload = null;
  if (contentType.includes("application/json")) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const message = extractErrorMessage(
      payload,
      `Erro na requisição (HTTP ${response.status}).`,
    );
    if (
      response.status === 401 &&
      !options.skipAuthRedirect &&
      typeof unauthorizedHandler === "function"
    ) {
      unauthorizedHandler();
    }
    throw new ApiError(message, response.status, payload);
  }

  return payload;
}

export const api = {
  health() {
    return request("/health", { skipAuthRedirect: true });
  },

  // Autenticacao
  me() {
    return request("/api/auth/me", { skipAuthRedirect: true });
  },
  login(body) {
    return request("/api/auth/login", {
      method: "POST",
      body,
      skipAuthRedirect: true,
    });
  },
  register(body) {
    return request("/api/auth/register", {
      method: "POST",
      body,
      skipAuthRedirect: true,
    });
  },
  logout() {
    return request("/api/auth/logout", {
      method: "POST",
      skipAuthRedirect: true,
    });
  },

  // Familias e categorias
  listFamilies() {
    return request("/api/families");
  },
  listCategories({
    familyId = null,
    type = null,
    includeInactive = false,
  } = {}) {
    const qs = buildQuery({
      family_id: familyId,
      type,
      include_inactive: includeInactive ? "true" : null,
    });
    return request(`/api/categories${qs}`);
  },

  // Dashboard
  getDashboardSummary({ familyId = null, month = null } = {}) {
    const qs = buildQuery({ family_id: familyId, month });
    return request(`/api/dashboard/summary${qs}`);
  },

  // Salario
  getSalaryStatus({ month = null } = {}) {
    const qs = buildQuery({ month });
    return request(`/api/salary/status${qs}`);
  },
  upsertSalaryProfile(body) {
    return request("/api/salary/profile", { method: "PUT", body });
  },
  confirmSalary(body) {
    return request("/api/salary/confirm", { method: "POST", body });
  },

  // Transacoes
  listTransactions({
    familyId = null,
    type = null,
    categoryId = null,
    month = null,
    limit = 50,
    offset = 0,
  } = {}) {
    const qs = buildQuery({
      family_id: familyId,
      type,
      category_id: categoryId,
      month,
      limit,
      offset,
    });
    return request(`/api/transactions${qs}`);
  },
  createTransaction(body) {
    return request("/api/transactions", { method: "POST", body });
  },
  deleteTransaction(transactionId) {
    return request(`/api/transactions/${transactionId}`, { method: "DELETE" });
  },

  // Cartoes de credito
  listCreditCards({
    familyId = null,
    month = null,
    includeInactive = false,
  } = {}) {
    const qs = buildQuery({
      family_id: familyId,
      month,
      include_inactive: includeInactive ? "true" : null,
    });
    return request(`/api/credit-cards${qs}`);
  },
  createCreditCard(body) {
    return request("/api/credit-cards", { method: "POST", body });
  },
  createCreditCardPurchase(cardId, body) {
    return request(`/api/credit-cards/${cardId}/purchases`, {
      method: "POST",
      body,
    });
  },
};
