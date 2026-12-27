import { api } from "../api.js";
import {
  clear,
  closeModal,
  el,
  formatBRL,
  normalizeDecimalInput,
  openModal,
  showToast,
  todayISO,
  toNoonUTC,
} from "../ui.js";

function buildCategorySelect(categories, filterType, selectId) {
  const allowed = (categories || []).filter(
    (cat) => cat.is_active && (cat.type === filterType || cat.type === "both"),
  );
  const select = el("select", {
    id: selectId,
    className: "select",
    attrs: { name: "category_id" },
  });
  select.appendChild(
    el("option", { text: "Sem categoria", attrs: { value: "" } }),
  );
  for (const cat of allowed) {
    select.appendChild(
      el("option", { text: cat.name, attrs: { value: cat.id } }),
    );
  }
  return select;
}

function openQuickCardForm({ state, onCardCreated }) {
  const errorBox = el("div", { className: "form-error is-hidden" });
  const nameInput = el("input", {
    id: "qc-name",
    className: "input",
    attrs: {
      type: "text",
      placeholder: "Ex.: Nubank, Inter, Itaú",
      minlength: "2",
      maxlength: "80",
      required: true,
    },
  });
  const digitsInput = el("input", {
    id: "qc-digits",
    className: "input",
    attrs: {
      type: "text",
      inputmode: "numeric",
      placeholder: "Opcional (4 dígitos)",
      maxlength: "4",
    },
  });
  const limitInput = el("input", {
    id: "qc-limit",
    className: "input",
    attrs: {
      type: "text",
      inputmode: "decimal",
      placeholder: "Opcional (ex.: 3000,00)",
    },
  });
  const closingInput = el("input", {
    id: "qc-closing",
    className: "input",
    attrs: { type: "number", min: "1", max: "31", value: "20", required: true },
  });
  const dueInput = el("input", {
    id: "qc-due",
    className: "input",
    attrs: { type: "number", min: "1", max: "31", value: "27", required: true },
  });
  const submitBtn = el("button", {
    className: "btn btn-primary",
    text: "Salvar cartão",
    attrs: { type: "submit" },
  });

  const form = el(
    "form",
    { className: "form-stack", attrs: { novalidate: true } },
    errorBox,
    el(
      "div",
      { className: "field" },
      el("label", { text: "Nome do cartão", attrs: { for: "qc-name" } }),
      nameInput,
    ),
    el(
      "div",
      { className: "form-row form-row-2" },
      el(
        "div",
        { className: "field" },
        el("label", {
          text: "Dia de fechamento",
          attrs: { for: "qc-closing" },
        }),
        closingInput,
      ),
      el(
        "div",
        { className: "field" },
        el("label", { text: "Dia de vencimento", attrs: { for: "qc-due" } }),
        dueInput,
      ),
    ),
    el(
      "div",
      { className: "form-row form-row-2" },
      el(
        "div",
        { className: "field" },
        el("label", { text: "Últimos 4 dígitos", attrs: { for: "qc-digits" } }),
        digitsInput,
      ),
      el(
        "div",
        { className: "field" },
        el("label", { text: "Limite (R$)", attrs: { for: "qc-limit" } }),
        limitInput,
      ),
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

    const name = nameInput.value.trim();
    const closingDay = Number.parseInt(closingInput.value, 10);
    const dueDay = Number.parseInt(dueInput.value, 10);
    const digits = digitsInput.value.trim();
    const rawLimit = limitInput.value.trim();

    if (name.length < 2) {
      errorBox.textContent = "Informe o nome do cartão (mínimo 2 letras).";
      errorBox.classList.remove("is-hidden");
      return;
    }
    if (digits && !/^\d{4}$/.test(digits)) {
      errorBox.textContent =
        "Os últimos dígitos devem ter exatamente 4 números.";
      errorBox.classList.remove("is-hidden");
      return;
    }

    let creditLimit = null;
    if (rawLimit) {
      creditLimit = normalizeDecimalInput(rawLimit);
      if (!creditLimit) {
        errorBox.textContent = "Limite inválido. Use formato como 2500,00.";
        errorBox.classList.remove("is-hidden");
        return;
      }
    }

    submitBtn.disabled = true;
    try {
      const card = await api.createCreditCard({
        name,
        last_four_digits: digits || null,
        credit_limit: creditLimit,
        closing_day: closingDay,
        due_day: dueDay,
        family_id: state.scopeFamilyId || null,
      });
      showToast(`Cartão "${card.name}" cadastrado!`, "success");
      await onCardCreated(card);
    } catch (err) {
      errorBox.textContent = err.message || "Erro ao cadastrar cartão.";
      errorBox.classList.remove("is-hidden");
      submitBtn.disabled = false;
    }
  });

  openModal("Cadastrar 1º cartão", form);
}

export function openQuickAddModal({
  state,
  initialMode = "expense",
  onSaved,
  onReloadMeta,
}) {
  let activeMode = initialMode;

  const wrapper = el("div", { className: "form-stack" });
  const tabsRow = el("div", {
    className: "segmented-tabs segmented-tabs-3",
    attrs: { role: "tablist" },
  });
  const tabExpense = el("button", {
    className: "segmented-tab",
    text: "Despesa",
    attrs: { type: "button", role: "tab" },
  });
  const tabIncome = el("button", {
    className: "segmented-tab",
    text: "Receita",
    attrs: { type: "button", role: "tab" },
  });
  const tabCredit = el("button", {
    className: "segmented-tab",
    text: "Crédito",
    attrs: { type: "button", role: "tab" },
  });
  tabsRow.append(tabExpense, tabIncome, tabCredit);

  const scopeBadge = el("div", {
    className: "field-hint",
    text: `Escopo atual: ${state.scopeLabel}`,
  });
  const formHost = el("div");

  function renderTransactionForm(txType) {
    clear(formHost);
    const errorBox = el("div", { className: "form-error is-hidden" });
    const amountInput = el("input", {
      id: "qa-amount",
      className: "input",
      attrs: {
        type: "text",
        inputmode: "decimal",
        placeholder: "0,00",
        required: true,
      },
    });
    const categorySelect = buildCategorySelect(
      state.categories,
      txType,
      "qa-category",
    );
    const descriptionInput = el("input", {
      id: "qa-description",
      className: "input",
      attrs: {
        type: "text",
        maxlength: "255",
        placeholder:
          txType === "expense"
            ? "Ex.: Mercado, almoço, farmácia"
            : "Ex.: Freelance, venda, reembolso",
      },
    });
    const dateInput = el("input", {
      id: "qa-date",
      className: "input",
      attrs: { type: "date", value: todayISO(), required: true },
    });
    const submitBtn = el("button", {
      className: "btn btn-primary btn-block",
      text: txType === "expense" ? "Salvar despesa" : "Salvar receita",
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
          el("label", { text: "Valor (R$)", attrs: { for: "qa-amount" } }),
          amountInput,
        ),
        el(
          "div",
          { className: "field" },
          el("label", { text: "Data", attrs: { for: "qa-date" } }),
          dateInput,
        ),
      ),
      el(
        "div",
        { className: "field" },
        el("label", { text: "Categoria", attrs: { for: "qa-category" } }),
        categorySelect,
      ),
      el(
        "div",
        { className: "field" },
        el("label", { text: "Descrição", attrs: { for: "qa-description" } }),
        descriptionInput,
      ),
      submitBtn,
    );

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      errorBox.classList.add("is-hidden");

      const amount = normalizeDecimalInput(amountInput.value);
      if (!amount) {
        errorBox.textContent =
          "Informe um valor válido maior que zero (ex.: 45,90).";
        errorBox.classList.remove("is-hidden");
        return;
      }

      submitBtn.disabled = true;
      try {
        await api.createTransaction({
          type: txType,
          amount,
          family_id: state.scopeFamilyId || null,
          category_id: categorySelect.value || null,
          description: descriptionInput.value.trim(),
          occurred_at: toNoonUTC(dateInput.value),
        });
        showToast(
          txType === "expense"
            ? "Despesa registrada com sucesso!"
            : "Receita registrada com sucesso!",
          "success",
        );
        closeModal();
        await onSaved();
      } catch (err) {
        errorBox.textContent = err.message || "Erro ao salvar lançamento.";
        errorBox.classList.remove("is-hidden");
        submitBtn.disabled = false;
      }
    });

    formHost.appendChild(form);
    window.setTimeout(() => amountInput.focus(), 40);
  }

  function renderCreditForm(preferredCardId = null) {
    clear(formHost);
    const activeCards = (state.cards || []).filter((c) => c.is_active);

    if (activeCards.length === 0) {
      formHost.appendChild(
        el(
          "div",
          { className: "empty-state form-stack" },
          el("div", {
            text: "Nenhum cartão cadastrado neste escopo ainda.",
          }),
          el("button", {
            className: "btn btn-primary",
            text: "Cadastrar 1º cartão agora",
            attrs: { type: "button" },
            on: {
              click: () =>
                openQuickCardForm({
                  state,
                  onCardCreated: async (card) => {
                    await onReloadMeta();
                    openQuickAddModal({
                      state,
                      initialMode: "credit",
                      onSaved,
                      onReloadMeta,
                    });
                    const cardSel = document.getElementById("qa-card");
                    if (cardSel && card?.id) {
                      cardSel.value = card.id;
                    }
                  },
                }),
            },
          }),
        ),
      );
      return;
    }

    const errorBox = el("div", { className: "form-error is-hidden" });
    const cardSelect = el("select", {
      id: "qa-card",
      className: "select",
      attrs: { required: true },
    });
    for (const card of activeCards) {
      const suffix = card.last_four_digits ? ` ••${card.last_four_digits}` : "";
      cardSelect.appendChild(
        el("option", {
          text: `${card.name}${suffix} (fecha dia ${card.closing_day})`,
          attrs: { value: card.id },
        }),
      );
    }
    if (preferredCardId) {
      cardSelect.value = preferredCardId;
    }

    const amountInput = el("input", {
      id: "qa-cc-amount",
      className: "input",
      attrs: {
        type: "text",
        inputmode: "decimal",
        placeholder: "0,00",
        required: true,
      },
    });
    const installmentsInput = el("input", {
      id: "qa-cc-installments",
      className: "input",
      attrs: {
        type: "number",
        min: "1",
        max: "60",
        value: "1",
        required: true,
      },
    });
    const previewHint = el("span", {
      className: "field-hint",
      text: "À vista (1x) na fatura correspondente ao fechamento do cartão.",
    });
    const descriptionInput = el("input", {
      id: "qa-cc-description",
      className: "input",
      attrs: {
        type: "text",
        minlength: "2",
        maxlength: "255",
        placeholder: "Ex.: Blusa, tênis, farmácia",
        required: true,
      },
    });
    const categorySelect = buildCategorySelect(
      state.categories,
      "expense",
      "qa-cc-category",
    );
    const dateInput = el("input", {
      id: "qa-cc-date",
      className: "input",
      attrs: { type: "date", value: todayISO(), required: true },
    });
    const submitBtn = el("button", {
      className: "btn btn-primary btn-block",
      text: "Lançar no cartão",
      attrs: { type: "submit" },
    });

    const updatePreview = () => {
      const normalized = normalizeDecimalInput(amountInput.value);
      const count = Number.parseInt(installmentsInput.value, 10) || 1;
      if (!normalized || count < 1) {
        previewHint.textContent =
          "O sistema aloca automaticamente a fatura pela data de fechamento.";
        return;
      }
      const perInstallment = Number(normalized) / count;
      previewHint.textContent =
        count === 1
          ? `1x de ${formatBRL(perInstallment)} na fatura correspondente.`
          : `${count}x de aprox. ${formatBRL(perInstallment)} (centavos ajustados na 1ª parcela).`;
    };
    amountInput.addEventListener("input", updatePreview);
    installmentsInput.addEventListener("input", updatePreview);

    const form = el(
      "form",
      { className: "form-stack", attrs: { novalidate: true } },
      errorBox,
      el(
        "div",
        { className: "field" },
        el("label", { text: "Cartão", attrs: { for: "qa-card" } }),
        cardSelect,
      ),
      el(
        "div",
        { className: "form-row form-row-2" },
        el(
          "div",
          { className: "field" },
          el("label", {
            text: "Valor total (R$)",
            attrs: { for: "qa-cc-amount" },
          }),
          amountInput,
        ),
        el(
          "div",
          { className: "field" },
          el("label", {
            text: "Parcelas (1 a 60)",
            attrs: { for: "qa-cc-installments" },
          }),
          installmentsInput,
        ),
      ),
      previewHint,
      el(
        "div",
        { className: "field" },
        el("label", {
          text: "Descrição da compra",
          attrs: { for: "qa-cc-description" },
        }),
        descriptionInput,
      ),
      el(
        "div",
        { className: "form-row form-row-2" },
        el(
          "div",
          { className: "field" },
          el("label", { text: "Categoria", attrs: { for: "qa-cc-category" } }),
          categorySelect,
        ),
        el(
          "div",
          { className: "field" },
          el("label", { text: "Data da compra", attrs: { for: "qa-cc-date" } }),
          dateInput,
        ),
      ),
      submitBtn,
    );

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      errorBox.classList.add("is-hidden");

      const totalAmount = normalizeDecimalInput(amountInput.value);
      const count = Number.parseInt(installmentsInput.value, 10);
      const description = descriptionInput.value.trim();

      if (!totalAmount) {
        errorBox.textContent = "Informe um valor total válido maior que zero.";
        errorBox.classList.remove("is-hidden");
        return;
      }
      if (!Number.isInteger(count) || count < 1 || count > 60) {
        errorBox.textContent = "Parcelas devem estar entre 1 e 60.";
        errorBox.classList.remove("is-hidden");
        return;
      }
      if (description.length < 2) {
        errorBox.textContent =
          "Informe uma descrição com pelo menos 2 caracteres.";
        errorBox.classList.remove("is-hidden");
        return;
      }

      submitBtn.disabled = true;
      try {
        await api.createCreditCardPurchase(cardSelect.value, {
          description,
          total_amount: totalAmount,
          installments_count: count,
          purchased_at: dateInput.value || null,
          category_id: categorySelect.value || null,
        });
        showToast("Compra lançada na fatura do cartão!", "success");
        closeModal();
        await onSaved();
      } catch (err) {
        errorBox.textContent =
          err.message || "Erro ao registrar compra no cartão.";
        errorBox.classList.remove("is-hidden");
        submitBtn.disabled = false;
      }
    });

    formHost.appendChild(form);
    window.setTimeout(() => amountInput.focus(), 40);
  }

  function setMode(mode) {
    activeMode = mode;
    tabExpense.classList.toggle("is-active", mode === "expense");
    tabIncome.classList.toggle("is-active", mode === "income");
    tabCredit.classList.toggle("is-active", mode === "credit");
    tabExpense.setAttribute(
      "aria-selected",
      mode === "expense" ? "true" : "false",
    );
    tabIncome.setAttribute(
      "aria-selected",
      mode === "income" ? "true" : "false",
    );
    tabCredit.setAttribute(
      "aria-selected",
      mode === "credit" ? "true" : "false",
    );

    if (mode === "credit") {
      renderCreditForm();
    } else {
      renderTransactionForm(mode);
    }
  }

  tabExpense.addEventListener("click", () => setMode("expense"));
  tabIncome.addEventListener("click", () => setMode("income"));
  tabCredit.addEventListener("click", () => setMode("credit"));

  wrapper.append(tabsRow, scopeBadge, formHost);
  openModal("Novo lançamento rápido", wrapper);
  setMode(activeMode);
}
