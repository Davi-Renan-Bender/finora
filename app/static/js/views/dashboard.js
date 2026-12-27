import { api } from "../api.js";
import {
  clear,
  closeModal,
  el,
  formatDateBR,
  formatDecimalForInput,
  formatMonthLabel,
  moneySpan,
  normalizeDecimalInput,
  openConfirmModal,
  openModal,
  showToast,
} from "../ui.js";

const SOURCE_LABELS = {
  manual: "Manual",
  salary: "Salário",
  fixed_expense: "Conta fixa",
  credit_card_bill: "Fatura cartão",
  goal: "Meta",
};

function openSalaryProfileModal({ state, existingProfile, onSaved }) {
  const errorBox = el("div", { className: "form-error is-hidden" });

  const grossInput = el("input", {
    id: "sal-gross",
    className: "input",
    attrs: {
      type: "text",
      inputmode: "decimal",
      placeholder: "Ex.: 4500,00",
      value: existingProfile
        ? formatDecimalForInput(existingProfile.gross_amount)
        : "",
      required: true,
    },
  });
  const netInput = el("input", {
    id: "sal-net",
    className: "input",
    attrs: {
      type: "text",
      inputmode: "decimal",
      placeholder: "Ex.: 3800,00",
      value: existingProfile
        ? formatDecimalForInput(existingProfile.net_amount)
        : "",
      required: true,
    },
  });

  const ruleSelect = el("select", { id: "sal-rule", className: "select" });
  [
    { value: "nth_business_day", label: "N-ésimo dia útil (ex.: 5º dia útil)" },
    { value: "fixed_day", label: "Dia fixo do mês (ex.: dia 5)" },
    { value: "last_business_day", label: "Último dia útil do mês" },
  ].forEach((opt) => {
    ruleSelect.appendChild(
      el("option", { text: opt.label, attrs: { value: opt.value } }),
    );
  });
  ruleSelect.value = existingProfile?.payday_rule || "nth_business_day";

  const dayValueInput = el("input", {
    id: "sal-day",
    className: "input",
    attrs: {
      type: "number",
      min: "1",
      max: "31",
      value:
        existingProfile && existingProfile.payday_value !== null
          ? String(existingProfile.payday_value)
          : "5",
    },
  });
  const dayValueField = el(
    "div",
    { className: "field" },
    el("label", { text: "Dia / Nº do dia útil", attrs: { for: "sal-day" } }),
    dayValueInput,
  );

  const bizModeSelect = el("select", {
    id: "sal-biz-mode",
    className: "select",
  });
  bizModeSelect.append(
    el("option", { text: "Segunda a Sexta", attrs: { value: "mon_fri" } }),
    el("option", { text: "Segunda a Sábado", attrs: { value: "mon_sat" } }),
  );
  bizModeSelect.value = existingProfile?.business_days_mode || "mon_fri";

  const holidaysCheckbox = el("input", {
    id: "sal-holidays",
    attrs: { type: "checkbox" },
  });
  holidaysCheckbox.checked = existingProfile
    ? Boolean(existingProfile.consider_national_holidays)
    : true;

  const businessOptionsBlock = el(
    "div",
    { className: "form-stack" },
    el(
      "div",
      { className: "field" },
      el("label", {
        text: "Contagem de dias úteis",
        attrs: { for: "sal-biz-mode" },
      }),
      bizModeSelect,
    ),
    el(
      "label",
      { className: "checkbox-field" },
      holidaysCheckbox,
      "Considerar feriados nacionais brasileiros",
    ),
  );

  const scopeSelect = el("select", { id: "sal-scope", className: "select" });
  scopeSelect.appendChild(
    el("option", { text: "Pessoal (Privado)", attrs: { value: "" } }),
  );
  for (const fam of state.families || []) {
    scopeSelect.appendChild(
      el("option", { text: `Família: ${fam.name}`, attrs: { value: fam.id } }),
    );
  }
  if (existingProfile) {
    scopeSelect.value = existingProfile.family_id || "";
  } else {
    scopeSelect.value = state.scopeFamilyId || "";
  }

  const syncRuleVisibility = () => {
    const rule = ruleSelect.value;
    dayValueField.classList.toggle("is-hidden", rule === "last_business_day");
    businessOptionsBlock.classList.toggle("is-hidden", rule === "fixed_day");
  };
  ruleSelect.addEventListener("change", syncRuleVisibility);
  syncRuleVisibility();

  const submitBtn = el("button", {
    className: "btn btn-primary",
    text: "Salvar perfil salarial",
    attrs: { type: "submit" },
  });

  const form = el(
    "form",
    { className: "form-stack", attrs: { novalidate: true } },
    errorBox,
    el(
      "div",
      { className: "form-row form-row-2" },
      el(
        "div",
        { className: "field" },
        el("label", {
          text: "Salário bruto (R$)",
          attrs: { for: "sal-gross" },
        }),
        grossInput,
      ),
      el(
        "div",
        { className: "field" },
        el("label", {
          text: "Salário líquido (R$)",
          attrs: { for: "sal-net" },
        }),
        netInput,
      ),
    ),
    el(
      "div",
      { className: "field" },
      el("label", { text: "Regra de pagamento", attrs: { for: "sal-rule" } }),
      ruleSelect,
    ),
    dayValueField,
    businessOptionsBlock,
    el(
      "div",
      { className: "field" },
      el("label", {
        text: "Lançar salário no escopo",
        attrs: { for: "sal-scope" },
      }),
      scopeSelect,
    ),
    el(
      "div",
      { className: "modal-actions" },
      el("button", {
        className: "btn btn-secondary",
        text: "Cancelar",
        attrs: { type: "button" },
        on: { click: () => closeModal() },
      }),
      submitBtn,
    ),
  );

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorBox.classList.add("is-hidden");

    const gross = normalizeDecimalInput(grossInput.value);
    const net = normalizeDecimalInput(netInput.value);
    if (!gross || !net) {
      errorBox.textContent =
        "Informe salário bruto e líquido válidos maiores que zero.";
      errorBox.classList.remove("is-hidden");
      return;
    }
    if (Number(net) > Number(gross)) {
      errorBox.textContent =
        "O salário líquido não pode ser maior que o bruto.";
      errorBox.classList.remove("is-hidden");
      return;
    }

    const rule = ruleSelect.value;
    const paydayValue =
      rule === "last_business_day"
        ? null
        : Number.parseInt(dayValueInput.value, 10);

    submitBtn.disabled = true;
    try {
      await api.upsertSalaryProfile({
        gross_amount: gross,
        net_amount: net,
        payday_rule: rule,
        payday_value: paydayValue,
        business_days_mode: bizModeSelect.value,
        consider_national_holidays: holidaysCheckbox.checked,
        family_id: scopeSelect.value || null,
        is_active: true,
      });
      showToast("Perfil salarial salvo com sucesso!", "success");
      closeModal();
      await onSaved();
    } catch (err) {
      errorBox.textContent = err.message || "Erro ao salvar perfil salarial.";
      errorBox.classList.remove("is-hidden");
      submitBtn.disabled = false;
    }
  });

  openModal("Configurar salário inteligente", form);
}

function openSalaryConfirmModal({ month, salaryCard, onConfirmed }) {
  const errorBox = el("div", { className: "form-error is-hidden" });
  const amountInput = el("input", {
    id: "sal-confirm-amount",
    className: "input",
    attrs: {
      type: "text",
      inputmode: "decimal",
      value: formatDecimalForInput(salaryCard.expected_net_amount),
      required: true,
    },
  });
  const notesInput = el("input", {
    id: "sal-confirm-notes",
    className: "input",
    attrs: {
      type: "text",
      maxlength: "255",
      placeholder: "Opcional (ex.: hora extra, desconto VR)",
    },
  });
  const submitBtn = el("button", {
    className: "btn btn-primary",
    text: "Confirmar e lançar receita",
    attrs: { type: "submit" },
  });

  const form = el(
    "form",
    { className: "form-stack", attrs: { novalidate: true } },
    errorBox,
    el("p", {
      className: "section-subtitle",
      text: `Referência: ${formatMonthLabel(month)} • Data prevista: ${formatDateBR(salaryCard.expected_payday)}. Ajuste o valor líquido se houve variação neste mês.`,
    }),
    el(
      "div",
      { className: "field" },
      el("label", {
        text: "Valor líquido recebido (R$)",
        attrs: { for: "sal-confirm-amount" },
      }),
      amountInput,
    ),
    el(
      "div",
      { className: "field" },
      el("label", { text: "Observação", attrs: { for: "sal-confirm-notes" } }),
      notesInput,
    ),
    el(
      "div",
      { className: "modal-actions" },
      el("button", {
        className: "btn btn-secondary",
        text: "Cancelar",
        attrs: { type: "button" },
        on: { click: () => closeModal() },
      }),
      submitBtn,
    ),
  );

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorBox.classList.add("is-hidden");

    const confirmedNet = normalizeDecimalInput(amountInput.value);
    if (!confirmedNet) {
      errorBox.textContent = "Informe um valor líquido válido maior que zero.";
      errorBox.classList.remove("is-hidden");
      return;
    }

    submitBtn.disabled = true;
    try {
      await api.confirmSalary({
        month,
        confirmed_net_amount: confirmedNet,
        notes: notesInput.value.trim(),
      });
      showToast("Salário confirmado e lançado nas receitas!", "success");
      closeModal();
      await onConfirmed();
    } catch (err) {
      errorBox.textContent = err.message || "Erro ao confirmar salário.";
      errorBox.classList.remove("is-hidden");
      submitBtn.disabled = false;
    }
  });

  openModal("Confirmar salário do mês", form);
}

function buildSalaryBanner({ state, summary, onRefresh }) {
  const card = summary.salary_card;

  const openEditProfile = async () => {
    try {
      const status = await api.getSalaryStatus({ month: state.month });
      openSalaryProfileModal({
        state,
        existingProfile: status.profile,
        onSaved: onRefresh,
      });
    } catch (err) {
      showToast(err.message || "Erro ao carregar perfil salarial.", "error");
    }
  };

  if (!card.has_profile) {
    return el(
      "div",
      { className: "card salary-banner" },
      el(
        "div",
        {},
        el("strong", { text: "Motor de Salário Inteligente" }),
        el("div", {
          className: "section-subtitle",
          text: "Cadastre seu salário líquido e a regra de dia útil para projetar o mês automaticamente.",
        }),
      ),
      el("button", {
        className: "btn btn-primary btn-sm",
        text: "Configurar salário",
        attrs: { type: "button" },
        on: { click: openEditProfile },
      }),
    );
  }

  if (card.is_confirmed) {
    return el(
      "div",
      { className: "card salary-banner is-confirmed" },
      el(
        "div",
        {},
        el("strong", { text: "Salário do mês confirmado" }),
        el("div", {
          className: "section-subtitle",
          text: `Previsto para ${formatDateBR(card.expected_payday)} • Receita já consolidada no ciclo.`,
        }),
      ),
      el("button", {
        className: "btn btn-secondary btn-sm",
        text: "Editar perfil",
        attrs: { type: "button" },
        on: { click: openEditProfile },
      }),
    );
  }

  const bannerClass = card.should_prompt_confirmation
    ? "card salary-banner is-urgent"
    : "card salary-banner";

  return el(
    "div",
    { className: bannerClass },
    el(
      "div",
      {},
      el("strong", {
        text: card.should_prompt_confirmation
          ? "Dia de confirmar seu salário do mês!"
          : "Salário previsto neste mês",
      }),
      el(
        "div",
        { className: "section-subtitle" },
        `Pagamento em ${formatDateBR(card.expected_payday)} • Líquido estimado: `,
        moneySpan(card.expected_net_amount),
      ),
    ),
    el(
      "div",
      { className: "inline-actions" },
      el("button", {
        className: "btn btn-primary btn-sm",
        text: "Confirmar salário",
        attrs: { type: "button" },
        on: {
          click: () =>
            openSalaryConfirmModal({
              month: state.month,
              salaryCard: card,
              onConfirmed: onRefresh,
            }),
        },
      }),
      el("button", {
        className: "btn btn-secondary btn-sm",
        text: "Perfil",
        attrs: { type: "button" },
        on: { click: openEditProfile },
      }),
    ),
  );
}

export async function renderDashboardView(
  container,
  { state, onRefresh, onOpenQuickAdd },
) {
  clear(container);
  container.appendChild(
    el("div", {
      className: "card empty-state",
      text: "Carregando painel financeiro...",
    }),
  );

  const [summary, txData] = await Promise.all([
    api.getDashboardSummary({
      familyId: state.scopeFamilyId,
      month: state.month,
    }),
    api.listTransactions({
      familyId: state.scopeFamilyId,
      month: state.month,
      limit: 8,
    }),
  ]);

  clear(container);

  const firstName = (state.user?.full_name || "Você").split(" ")[0];
  container.appendChild(
    el(
      "div",
      { className: "section-header" },
      el(
        "div",
        {},
        el("h1", { className: "section-title", text: `Olá, ${firstName}` }),
        el("p", {
          className: "section-subtitle",
          text: `${state.scopeLabel} • ${formatMonthLabel(summary.month)}`,
        }),
      ),
      el(
        "div",
        { className: "inline-actions" },
        el("button", {
          className: "btn btn-secondary btn-sm",
          text: "+ Despesa",
          attrs: { type: "button" },
          on: { click: () => onOpenQuickAdd("expense") },
        }),
        el("button", {
          className: "btn btn-secondary btn-sm",
          text: "+ Receita",
          attrs: { type: "button" },
          on: { click: () => onOpenQuickAdd("income") },
        }),
        el("button", {
          className: "btn btn-primary btn-sm",
          text: "+ Crédito",
          attrs: { type: "button" },
          on: { click: () => onOpenQuickAdd("credit") },
        }),
      ),
    ),
  );

  // Card principal: Saldo Livre Real vs Saldo Atual vs Comprometido
  const heroCard = el(
    "div",
    { className: "card card-hero" },
    el(
      "div",
      { className: "hero-top" },
      el(
        "div",
        {},
        el("span", {
          className: "muted-label",
          text: "Saldo Livre Real (projetado)",
        }),
        moneySpan(summary.projected_free_balance, "big-amount"),
      ),
      el("span", {
        className: "hero-pill",
        text: summary.scope === "family" ? "Modo Família" : "Pessoal (Privado)",
      }),
    ),
    el(
      "div",
      { className: "hero-metrics" },
      el(
        "div",
        { className: "hero-metric-box" },
        el("span", { className: "muted-label", text: "Saldo Atual" }),
        moneySpan(summary.current_balance, "medium-amount"),
      ),
      el(
        "div",
        { className: "hero-metric-box" },
        el("span", { className: "muted-label", text: "Comprometido no Mês" }),
        moneySpan(summary.total_committed, "medium-amount"),
      ),
      el(
        "div",
        { className: "hero-metric-box" },
        el("span", {
          className: "muted-label",
          text: "Livre + Salário Pendente",
        }),
        moneySpan(summary.projected_balance_with_salary, "medium-amount"),
      ),
    ),
  );
  container.appendChild(heroCard);

  // Card de salario do mes
  container.appendChild(buildSalaryBanner({ state, summary, onRefresh }));

  // Grade com resumo do mes e compromissos
  const summaryGrid = el(
    "div",
    { className: "grid-2" },
    el(
      "div",
      { className: "card" },
      el("h2", { className: "card-title", text: "Movimentação do mês" }),
      el(
        "div",
        { className: "kv-list" },
        el(
          "div",
          { className: "kv-row" },
          el("span", { className: "kv-label", text: "Receitas no mês" }),
          moneySpan(summary.month_income, "kv-value amount-positive"),
        ),
        el(
          "div",
          { className: "kv-row" },
          el("span", { className: "kv-label", text: "Despesas no mês" }),
          moneySpan(summary.month_expense, "kv-value amount-negative"),
        ),
        el("hr", { className: "divider" }),
        el(
          "div",
          { className: "kv-row" },
          el("span", { className: "kv-label", text: "Salário ainda previsto" }),
          moneySpan(summary.expected_salary_pending, "kv-value"),
        ),
      ),
    ),
    el(
      "div",
      { className: "card" },
      el("h2", { className: "card-title", text: "Compromissos do ciclo" }),
      el(
        "div",
        { className: "kv-list" },
        el(
          "div",
          { className: "kv-row" },
          el("span", {
            className: "kv-label",
            text: `Fixas pendentes (${summary.pending_fixed_count})`,
          }),
          moneySpan(summary.pending_fixed_expenses, "kv-value"),
        ),
        el(
          "div",
          { className: "kv-row" },
          el("span", { className: "kv-label", text: "Fixas já pagas" }),
          moneySpan(summary.paid_fixed_expenses, "kv-value"),
        ),
        el(
          "div",
          { className: "kv-row" },
          el("span", {
            className: "kv-label",
            text: "Faturas abertas no cartão",
          }),
          moneySpan(summary.open_credit_card_bills, "kv-value"),
        ),
        el(
          "div",
          { className: "kv-row" },
          el("span", { className: "kv-label", text: "Faturas já pagas" }),
          moneySpan(summary.paid_credit_card_bills, "kv-value"),
        ),
      ),
    ),
  );
  container.appendChild(summaryGrid);

  // Ultimos lancamentos do mes
  const txCard = el("div", { className: "card" });
  txCard.appendChild(
    el(
      "div",
      { className: "section-header" },
      el("h2", { className: "card-title", text: "Últimos lançamentos do mês" }),
      el("span", {
        className: "status-pill",
        text: `${txData.total} no período`,
      }),
    ),
  );

  if (!txData.items || txData.items.length === 0) {
    txCard.appendChild(
      el("div", {
        className: "empty-state",
        text: "Nenhum lançamento neste mês ainda. Use o botão + para registrar em segundos.",
      }),
    );
  } else {
    const list = el("div", { className: "item-list" });
    for (const tx of txData.items) {
      const isIncome = tx.type === "income";
      const amountText = el(
        "span",
        {
          className: `money-value ${isIncome ? "amount-positive" : "amount-negative"}`,
          text: `${isIncome ? "+" : "-"} `,
        },
        moneySpan(tx.amount),
      );
      const sourceLabel = SOURCE_LABELS[tx.source] || tx.source;

      const actions = el("div", { className: "list-row-actions" }, amountText);
      if (tx.source === "manual") {
        actions.appendChild(
          el("button", {
            className: "btn btn-ghost btn-sm",
            text: "Excluir",
            attrs: { type: "button" },
            on: {
              click: () =>
                openConfirmModal({
                  title: "Excluir lançamento?",
                  message: `Deseja remover "${tx.description || tx.category}"? Esta ação não pode ser desfeita.`,
                  confirmLabel: "Excluir",
                  danger: true,
                  onConfirm: async () => {
                    await api.deleteTransaction(tx.id);
                    showToast("Lançamento removido.", "success");
                    await onRefresh();
                  },
                }),
            },
          }),
        );
      }

      list.appendChild(
        el(
          "div",
          { className: "list-row" },
          el(
            "div",
            { className: "list-row-main" },
            el("div", {
              className: "list-row-title",
              text: tx.description || tx.category,
            }),
            el("div", {
              className: "list-row-meta",
              text: `${tx.category} • ${formatDateBR(tx.occurred_at)} • ${sourceLabel}`,
            }),
          ),
          actions,
        ),
      );
    }
    txCard.appendChild(list);
  }

  container.appendChild(txCard);
}
