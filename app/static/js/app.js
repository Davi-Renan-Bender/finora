import { api, setUnauthorizedHandler } from "./api.js";
import { openQuickAddModal } from "./modals/quick_add.js";
import {
  clear,
  closeModal,
  currentMonthISO,
  el,
  initModalChrome,
  showToast,
} from "./ui.js";
import { renderDashboardView } from "./views/dashboard.js";

const STORAGE_KEYS = {
  theme: "finora_theme",
  privacy: "finora_privacy",
};

const state = {
  user: null,
  families: [],
  categories: [],
  cards: [],
  scopeFamilyId: null,
  scopeLabel: "Pessoal (Privado)",
  month: currentMonthISO(),
  activeView: "dashboard",
};

const PENDING_VIEW_COPY = {
  transactions: {
    title: "Extrato e Exportação CSV",
    detail:
      "Filtros completos por categoria/tipo e exportação CSV segura entram na Fase 6C.",
  },
  cards: {
    title: "Cartões e Faturas",
    detail:
      "Visualização por fatura mensal, parcelas e pagamento de fatura entram na Fase 6C. Você já pode lançar compras pelo botão +.",
  },
  fixed: {
    title: "Despesas Fixas (Checklist Mensal)",
    detail:
      "Checklist pago/pendente de contas fixas recorrentes entra na Fase 6C.",
  },
  planning: {
    title: "Planejar (Metas, Limites, Categorias e Família)",
    detail:
      "Metas, alertas de orçamento, gráficos SVG, categorias e convites familiares entram na Fase 6C.",
  },
};

function applyTheme(theme) {
  const resolved = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = resolved;
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) {
    metaTheme.setAttribute(
      "content",
      resolved === "dark" ? "#0B1120" : "#141A24",
    );
  }
  try {
    window.localStorage.setItem(STORAGE_KEYS.theme, resolved);
  } catch {
    // Ignora falha de armazenamento em navegacao privada restrita.
  }
}

function initTheme() {
  let saved = null;
  try {
    saved = window.localStorage.getItem(STORAGE_KEYS.theme);
  } catch {
    saved = null;
  }
  if (saved === "dark" || saved === "light") {
    applyTheme(saved);
  } else {
    const prefersDark =
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches;
    applyTheme(prefersDark ? "dark" : "light");
  }

  const toggle = () => {
    const current = document.documentElement.dataset.theme;
    applyTheme(current === "dark" ? "light" : "dark");
  };

  document
    .getElementById("theme-toggle-auth")
    ?.addEventListener("click", toggle);
  document.getElementById("theme-toggle")?.addEventListener("click", toggle);
}

function applyPrivacy(hidden) {
  document.documentElement.dataset.privacy = hidden ? "hidden" : "visible";
  const btn = document.getElementById("privacy-toggle");
  if (btn) {
    btn.setAttribute("aria-pressed", hidden ? "true" : "false");
  }
  try {
    window.localStorage.setItem(
      STORAGE_KEYS.privacy,
      hidden ? "hidden" : "visible",
    );
  } catch {
    // Ignora falha de armazenamento em navegacao privada restrita.
  }
}

function initPrivacy() {
  let saved = "visible";
  try {
    saved = window.localStorage.getItem(STORAGE_KEYS.privacy) || "visible";
  } catch {
    saved = "visible";
  }
  applyPrivacy(saved === "hidden");

  document.getElementById("privacy-toggle")?.addEventListener("click", () => {
    const isHidden = document.documentElement.dataset.privacy === "hidden";
    applyPrivacy(!isHidden);
  });
}

function showAuthError(message) {
  const box = document.getElementById("auth-error");
  if (!box) {
    return;
  }
  if (!message) {
    box.textContent = "";
    box.classList.add("is-hidden");
    return;
  }
  box.textContent = message;
  box.classList.remove("is-hidden");
}

function showAuthScreen(message = null) {
  closeModal();
  state.user = null;
  state.families = [];
  state.categories = [];
  state.cards = [];
  state.scopeFamilyId = null;
  state.scopeLabel = "Pessoal (Privado)";

  document.getElementById("app-shell")?.classList.add("is-hidden");
  document.getElementById("auth-screen")?.classList.remove("is-hidden");
  if (message) {
    showToast(message, "info");
  }
}

function populateScopeSelector() {
  const select = document.getElementById("scope-select");
  if (!select) {
    return;
  }
  clear(select);
  select.appendChild(
    el("option", { text: "Pessoal (Privado)", attrs: { value: "" } }),
  );
  for (const family of state.families) {
    select.appendChild(
      el("option", {
        text: `Família: ${family.name}`,
        attrs: { value: family.id },
      }),
    );
  }

  const stillValid =
    !state.scopeFamilyId ||
    state.families.some((fam) => fam.id === state.scopeFamilyId);
  if (!stillValid) {
    state.scopeFamilyId = null;
  }

  select.value = state.scopeFamilyId || "";
  const selectedOpt = select.options[select.selectedIndex];
  state.scopeLabel = selectedOpt
    ? selectedOpt.textContent
    : "Pessoal (Privado)";
}

async function loadScopeMetadata() {
  const [categories, cards] = await Promise.all([
    api.listCategories({ familyId: state.scopeFamilyId }),
    api.listCreditCards({ familyId: state.scopeFamilyId, month: state.month }),
  ]);
  state.categories = categories || [];
  state.cards = cards || [];
}

function renderPendingView(container, viewName) {
  const copy = PENDING_VIEW_COPY[viewName];
  clear(container);
  container.appendChild(
    el(
      "div",
      { className: "card form-stack" },
      el("h1", { className: "section-title", text: copy.title }),
      el("p", { className: "section-subtitle", text: copy.detail }),
      el(
        "div",
        { className: "inline-actions" },
        el("button", {
          className: "btn btn-primary btn-sm",
          text: "Novo lançamento (+)",
          attrs: { type: "button" },
          on: { click: () => triggerQuickAdd("expense") },
        }),
        el("button", {
          className: "btn btn-secondary btn-sm",
          text: "Voltar ao Início",
          attrs: { type: "button" },
          on: { click: () => switchView("dashboard") },
        }),
      ),
    ),
  );
}

async function renderActiveView() {
  const panel = document.querySelector(
    `[data-view-panel="${state.activeView}"]`,
  );
  if (!panel) {
    return;
  }

  try {
    if (state.activeView === "dashboard") {
      await renderDashboardView(panel, {
        state,
        onRefresh: refreshAll,
        onOpenQuickAdd: triggerQuickAdd,
      });
      return;
    }
    renderPendingView(panel, state.activeView);
  } catch (err) {
    clear(panel);
    panel.appendChild(
      el(
        "div",
        { className: "card form-stack" },
        el("div", {
          className: "form-error",
          text: err.message || "Erro ao carregar dados.",
        }),
        el("button", {
          className: "btn btn-secondary btn-sm",
          text: "Tentar novamente",
          attrs: { type: "button" },
          on: { click: () => refreshAll() },
        }),
      ),
    );
  }
}

async function refreshAll() {
  if (!state.user) {
    return;
  }
  await loadScopeMetadata();
  await renderActiveView();
}

function switchView(viewName) {
  state.activeView = viewName;

  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.view === viewName);
  });
  document.querySelectorAll("[data-view-panel]").forEach((panel) => {
    panel.classList.toggle("is-hidden", panel.dataset.viewPanel !== viewName);
  });

  renderActiveView();
}

function triggerQuickAdd(initialMode = "expense") {
  openQuickAddModal({
    state,
    initialMode,
    onSaved: refreshAll,
    onReloadMeta: loadScopeMetadata,
  });
}

async function enterAppShell(user) {
  state.user = user;
  state.month = state.month || currentMonthISO();

  const monthPicker = document.getElementById("month-picker");
  if (monthPicker) {
    monthPicker.value = state.month;
  }

  document.getElementById("auth-screen")?.classList.add("is-hidden");
  document.getElementById("app-shell")?.classList.remove("is-hidden");

  try {
    state.families = await api.listFamilies();
  } catch {
    state.families = [];
  }
  populateScopeSelector();
  await loadScopeMetadata();
  switchView("dashboard");
}

function initAuthForms() {
  const tabLogin = document.getElementById("tab-login");
  const tabRegister = document.getElementById("tab-register");
  const loginForm = document.getElementById("login-form");
  const registerForm = document.getElementById("register-form");

  const switchAuthMode = (mode) => {
    const isLogin = mode === "login";
    tabLogin?.classList.toggle("is-active", isLogin);
    tabRegister?.classList.toggle("is-active", !isLogin);
    tabLogin?.setAttribute("aria-selected", isLogin ? "true" : "false");
    tabRegister?.setAttribute("aria-selected", !isLogin ? "true" : "false");
    loginForm?.classList.toggle("is-hidden", !isLogin);
    registerForm?.classList.toggle("is-hidden", isLogin);
    showAuthError("");
  };

  tabLogin?.addEventListener("click", () => switchAuthMode("login"));
  tabRegister?.addEventListener("click", () => switchAuthMode("register"));

  loginForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    showAuthError("");
    const email = document.getElementById("login-email")?.value.trim() || "";
    const password = document.getElementById("login-password")?.value || "";
    if (!email || !password) {
      showAuthError("Informe seu e-mail e sua senha.");
      return;
    }

    const submitBtn = loginForm.querySelector('button[type="submit"]');
    if (submitBtn) {
      submitBtn.disabled = true;
    }
    try {
      const user = await api.login({ email, password });
      loginForm.reset();
      showToast(
        `Bem-vindo de volta, ${user.full_name.split(" ")[0]}!`,
        "success",
      );
      await enterAppShell(user);
    } catch (err) {
      showAuthError(err.message || "Não foi possível entrar.");
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
      }
    }
  });

  registerForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    showAuthError("");
    const fullName =
      document.getElementById("register-name")?.value.trim() || "";
    const email = document.getElementById("register-email")?.value.trim() || "";
    const password = document.getElementById("register-password")?.value || "";

    if (fullName.length < 2) {
      showAuthError("Informe seu nome completo (mínimo 2 caracteres).");
      return;
    }
    if (password.length < 10) {
      showAuthError(
        "A senha deve ter no mínimo 10 caracteres (letra e número).",
      );
      return;
    }

    const submitBtn = registerForm.querySelector('button[type="submit"]');
    if (submitBtn) {
      submitBtn.disabled = true;
    }
    try {
      const user = await api.register({
        full_name: fullName,
        email,
        password,
      });
      registerForm.reset();
      showToast("Conta criada com sucesso!", "success");
      await enterAppShell(user);
    } catch (err) {
      showAuthError(err.message || "Não foi possível criar a conta.");
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
      }
    }
  });
}

function initAppControls() {
  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.addEventListener("click", () => {
      switchView(btn.dataset.view);
    });
  });

  document
    .getElementById("scope-select")
    ?.addEventListener("change", async (e) => {
      const select = e.target;
      state.scopeFamilyId = select.value || null;
      const opt = select.options[select.selectedIndex];
      state.scopeLabel = opt ? opt.textContent : "Pessoal (Privado)";
      await refreshAll();
    });

  document
    .getElementById("month-picker")
    ?.addEventListener("change", async (e) => {
      if (e.target.value) {
        state.month = e.target.value;
        await refreshAll();
      }
    });

  document.getElementById("fab-quick-add")?.addEventListener("click", () => {
    triggerQuickAdd("expense");
  });

  document.getElementById("logout-btn")?.addEventListener("click", async () => {
    try {
      await api.logout();
    } catch {
      // Mesmo se o cookie ja tiver expirado, retorna para a tela de login.
    }
    showAuthScreen("Sessão encerrada com sucesso.");
  });
}

async function checkApiHealth() {
  const pill = document.getElementById("api-status-pill");
  if (!pill) {
    return;
  }
  try {
    const data = await api.health();
    if (data && data.status === "ok") {
      pill.textContent = "API online";
      pill.className = "status-pill is-ok";
      return;
    }
    throw new Error("invalid_payload");
  } catch {
    pill.textContent = "API indisponível";
    pill.className = "status-pill is-danger";
  }
}

async function registerServiceWorker() {
  const statusEl = document.getElementById("pwa-status-text");
  if (!("serviceWorker" in navigator)) {
    if (statusEl) {
      statusEl.textContent = "Navegador sem Service Worker";
    }
    return;
  }
  try {
    await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    if (statusEl) {
      statusEl.textContent = "PWA ativo";
    }
  } catch {
    if (statusEl) {
      statusEl.textContent = "PWA inativo neste ambiente";
    }
  }
}

async function restoreSession() {
  try {
    const user = await api.me();
    await enterAppShell(user);
  } catch {
    showAuthScreen();
  }
}

function bootstrap() {
  initTheme();
  initPrivacy();
  initModalChrome();
  initAuthForms();
  initAppControls();
  setUnauthorizedHandler(() => {
    showAuthScreen("Sua sessão expirou. Faça login novamente.");
  });
  checkApiHealth();
  registerServiceWorker();
  restoreSession();
}

document.addEventListener("DOMContentLoaded", bootstrap);
