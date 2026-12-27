const BRL_FORMATTER = new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "BRL",
});

export function el(tag, options = {}, ...children) {
  const node = document.createElement(tag);

  if (options.className) {
    node.className = options.className;
  }
  if (options.id) {
    node.id = options.id;
  }
  if (options.text !== undefined && options.text !== null) {
    node.textContent = String(options.text);
  }
  if (options.attrs) {
    Object.entries(options.attrs).forEach(([key, value]) => {
      if (value !== null && value !== undefined && value !== false) {
        node.setAttribute(key, value === true ? "" : String(value));
      }
    });
  }
  if (options.dataset) {
    Object.entries(options.dataset).forEach(([key, value]) => {
      node.dataset[key] = String(value);
    });
  }
  if (options.on) {
    Object.entries(options.on).forEach(([eventName, handler]) => {
      node.addEventListener(eventName, handler);
    });
  }

  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) {
      continue;
    }
    if (typeof child === "string" || typeof child === "number") {
      node.appendChild(document.createTextNode(String(child)));
    } else {
      node.appendChild(child);
    }
  }

  return node;
}

export function clear(node) {
  if (!node) {
    return;
  }
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

export function formatBRL(value) {
  const numeric = Number(value ?? 0);
  if (!Number.isFinite(numeric)) {
    return "R$ 0,00";
  }
  return BRL_FORMATTER.format(numeric);
}

export function formatDateBR(isoValue) {
  if (!isoValue) {
    return "-";
  }
  const datePart = String(isoValue).slice(0, 10);
  const parts = datePart.split("-");
  if (parts.length !== 3) {
    return datePart;
  }
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function formatMonthLabel(monthStr) {
  if (!monthStr || !/^\d{4}-\d{2}$/.test(monthStr)) {
    return monthStr || "";
  }
  const [year, month] = monthStr.split("-").map(Number);
  const dt = new Date(year, month - 1, 1);
  return new Intl.DateTimeFormat("pt-BR", {
    month: "long",
    year: "numeric",
  }).format(dt);
}

export function currentMonthISO() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  return `${y}-${m}`;
}

export function todayISO() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function toNoonUTC(dateStr) {
  if (!dateStr || !/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) {
    return null;
  }
  return `${dateStr}T12:00:00Z`;
}

export function normalizeDecimalInput(raw) {
  const cleaned = String(raw || "")
    .trim()
    .replace(/^R\$\s*/i, "")
    .replace(/\s+/g, "");
  if (!cleaned) {
    return null;
  }

  let normalized = cleaned;
  if (cleaned.includes(",")) {
    normalized = cleaned.replace(/\./g, "").replace(",", ".");
  }

  if (!/^\d+(\.\d{1,2})?$/.test(normalized)) {
    return null;
  }
  if (Number(normalized) <= 0) {
    return null;
  }
  return normalized;
}

export function formatDecimalForInput(value) {
  if (value === null || value === undefined || value === "") {
    return "";
  }
  const num = Number(value);
  if (!Number.isFinite(num)) {
    return "";
  }
  return num.toFixed(2).replace(".", ",");
}

export function moneySpan(value, extraClass = "") {
  const cls = extraClass ? `money-value ${extraClass}` : "money-value";
  return el("span", { className: cls, text: formatBRL(value) });
}

export function showToast(message, variant = "info") {
  const container = document.getElementById("toast-container");
  if (!container) {
    return;
  }
  const toast = el("div", {
    className: `toast is-${variant}`,
    text: message,
  });
  container.appendChild(toast);
  window.setTimeout(() => {
    toast.remove();
  }, 3800);
}

export function openModal(title, contentNode) {
  const backdrop = document.getElementById("modal-backdrop");
  const titleEl = document.getElementById("modal-title");
  const bodyEl = document.getElementById("modal-body");
  if (!backdrop || !titleEl || !bodyEl) {
    return;
  }
  titleEl.textContent = title;
  clear(bodyEl);
  if (contentNode) {
    bodyEl.appendChild(contentNode);
  }
  backdrop.classList.remove("is-hidden");
}

export function closeModal() {
  const backdrop = document.getElementById("modal-backdrop");
  const bodyEl = document.getElementById("modal-body");
  if (backdrop) {
    backdrop.classList.add("is-hidden");
  }
  if (bodyEl) {
    clear(bodyEl);
  }
}

export function openConfirmModal({
  title,
  message,
  confirmLabel = "Confirmar",
  danger = true,
  onConfirm,
}) {
  const errorBox = el("div", { className: "form-error is-hidden" });
  const confirmBtn = el("button", {
    className: danger ? "btn btn-danger" : "btn btn-primary",
    text: confirmLabel,
    attrs: { type: "button" },
  });
  const cancelBtn = el("button", {
    className: "btn btn-secondary",
    text: "Cancelar",
    attrs: { type: "button" },
    on: { click: () => closeModal() },
  });

  confirmBtn.addEventListener("click", async () => {
    confirmBtn.disabled = true;
    errorBox.classList.add("is-hidden");
    try {
      await onConfirm();
      closeModal();
    } catch (err) {
      errorBox.textContent = err.message || "Erro ao executar ação.";
      errorBox.classList.remove("is-hidden");
      confirmBtn.disabled = false;
    }
  });

  const body = el(
    "div",
    { className: "form-stack" },
    errorBox,
    el("p", { className: "section-subtitle", text: message }),
    el("div", { className: "modal-actions" }, cancelBtn, confirmBtn),
  );
  openModal(title, body);
}

export function initModalChrome() {
  const backdrop = document.getElementById("modal-backdrop");
  const closeBtn = document.getElementById("modal-close");

  closeBtn?.addEventListener("click", closeModal);
  backdrop?.addEventListener("click", (event) => {
    if (event.target === backdrop) {
      closeModal();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (
      event.key === "Escape" &&
      backdrop &&
      !backdrop.classList.contains("is-hidden")
    ) {
      closeModal();
    }
  });
}
