CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    failed_logins INTEGER NOT NULL DEFAULT 0 CHECK (failed_logins >= 0),
    locked_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS families (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(80) NOT NULL,
    invite_code VARCHAR(16) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS family_members (
    family_id UUID NOT NULL REFERENCES families(id) ON DELETE RESTRICT,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    role VARCHAR(20) NOT NULL DEFAULT 'member' CHECK (role IN ('owner', 'member')),
    joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (family_id, user_id)
);

CREATE TABLE IF NOT EXISTS categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE RESTRICT,
    family_id UUID REFERENCES families(id) ON DELETE RESTRICT,
    name VARCHAR(50) NOT NULL,
    type VARCHAR(10) NOT NULL CHECK (type IN ('income', 'expense', 'both')),
    color VARCHAR(7) NOT NULL DEFAULT '#6366F1' CHECK (color ~ '^#[0-9A-Fa-f]{6}$'),
    icon VARCHAR(32) NOT NULL DEFAULT 'tag',
    is_system BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (
        (is_system = TRUE AND user_id IS NULL AND family_id IS NULL)
        OR (is_system = FALSE AND user_id IS NOT NULL)
    )
);

CREATE TABLE IF NOT EXISTS category_budgets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    family_id UUID REFERENCES families(id) ON DELETE RESTRICT,
    category_id UUID NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    monthly_limit NUMERIC(12, 2) NOT NULL CHECK (monthly_limit > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS transactions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id UUID REFERENCES families(id) ON DELETE RESTRICT,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    category_id UUID REFERENCES categories(id) ON DELETE RESTRICT,
    type VARCHAR(10) NOT NULL CHECK (type IN ('income', 'expense')),
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    category VARCHAR(50) NOT NULL DEFAULT 'Outros',
    description VARCHAR(255) NOT NULL DEFAULT '',
    source VARCHAR(24) NOT NULL DEFAULT 'manual' CHECK (
        source IN ('manual', 'salary', 'fixed_expense', 'credit_card_bill', 'goal')
    ),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS salary_profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL UNIQUE REFERENCES users(id) ON DELETE RESTRICT,
    family_id UUID REFERENCES families(id) ON DELETE RESTRICT,
    gross_amount NUMERIC(12, 2) NOT NULL CHECK (gross_amount > 0),
    net_amount NUMERIC(12, 2) NOT NULL CHECK (net_amount > 0 AND net_amount <= gross_amount),
    payday_rule VARCHAR(24) NOT NULL CHECK (
        payday_rule IN ('fixed_day', 'nth_business_day', 'last_business_day')
    ),
    payday_value SMALLINT,
    business_days_mode VARCHAR(10) NOT NULL DEFAULT 'mon_fri' CHECK (
        business_days_mode IN ('mon_fri', 'mon_sat')
    ),
    consider_national_holidays BOOLEAN NOT NULL DEFAULT TRUE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (
        (payday_rule = 'last_business_day' AND payday_value IS NULL)
        OR (payday_rule = 'fixed_day' AND payday_value BETWEEN 1 AND 31)
        OR (
            payday_rule = 'nth_business_day'
            AND (
                (business_days_mode = 'mon_fri' AND payday_value BETWEEN 1 AND 23)
                OR (business_days_mode = 'mon_sat' AND payday_value BETWEEN 1 AND 27)
            )
        )
    )
);

CREATE TABLE IF NOT EXISTS salary_confirmations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    salary_profile_id UUID NOT NULL REFERENCES salary_profiles(id) ON DELETE RESTRICT,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reference_month DATE NOT NULL CHECK (EXTRACT(DAY FROM reference_month) = 1),
    expected_payday DATE NOT NULL,
    expected_net_amount NUMERIC(12, 2) NOT NULL CHECK (expected_net_amount > 0),
    confirmed_net_amount NUMERIC(12, 2) NOT NULL CHECK (confirmed_net_amount > 0),
    transaction_id UUID REFERENCES transactions(id) ON DELETE RESTRICT,
    notes VARCHAR(255) NOT NULL DEFAULT '',
    confirmed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, reference_month)
);

CREATE TABLE IF NOT EXISTS fixed_expenses (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    family_id UUID REFERENCES families(id) ON DELETE RESTRICT,
    category_id UUID REFERENCES categories(id) ON DELETE RESTRICT,
    name VARCHAR(100) NOT NULL,
    estimated_amount NUMERIC(12, 2) NOT NULL CHECK (estimated_amount > 0),
    due_day SMALLINT NOT NULL CHECK (due_day BETWEEN 1 AND 31),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fixed_expense_payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    fixed_expense_id UUID NOT NULL REFERENCES fixed_expenses(id) ON DELETE RESTRICT,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reference_month DATE NOT NULL CHECK (EXTRACT(DAY FROM reference_month) = 1),
    status VARCHAR(10) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'paid')),
    paid_amount NUMERIC(12, 2) CHECK (paid_amount IS NULL OR paid_amount > 0),
    paid_at TIMESTAMPTZ,
    transaction_id UUID REFERENCES transactions(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (fixed_expense_id, reference_month),
    CHECK (
        (status = 'pending' AND paid_at IS NULL)
        OR (status = 'paid' AND paid_amount IS NOT NULL AND paid_at IS NOT NULL)
    )
);

CREATE TABLE IF NOT EXISTS credit_cards (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    family_id UUID REFERENCES families(id) ON DELETE RESTRICT,
    name VARCHAR(80) NOT NULL,
    last_four_digits VARCHAR(4) CHECK (
        last_four_digits IS NULL OR last_four_digits ~ '^[0-9]{4}$'
    ),
    credit_limit NUMERIC(12, 2) CHECK (credit_limit IS NULL OR credit_limit > 0),
    closing_day SMALLINT NOT NULL CHECK (closing_day BETWEEN 1 AND 31),
    due_day SMALLINT NOT NULL CHECK (due_day BETWEEN 1 AND 31),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS credit_card_purchases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    credit_card_id UUID NOT NULL REFERENCES credit_cards(id) ON DELETE RESTRICT,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    family_id UUID REFERENCES families(id) ON DELETE RESTRICT,
    category_id UUID REFERENCES categories(id) ON DELETE RESTRICT,
    description VARCHAR(255) NOT NULL,
    total_amount NUMERIC(12, 2) NOT NULL CHECK (total_amount > 0),
    installments_count SMALLINT NOT NULL DEFAULT 1 CHECK (
        installments_count BETWEEN 1 AND 60
    ),
    purchased_at DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS credit_card_installments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    purchase_id UUID NOT NULL REFERENCES credit_card_purchases(id) ON DELETE RESTRICT,
    credit_card_id UUID NOT NULL REFERENCES credit_cards(id) ON DELETE RESTRICT,
    installment_number SMALLINT NOT NULL CHECK (installment_number BETWEEN 1 AND 60),
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    statement_month DATE NOT NULL CHECK (EXTRACT(DAY FROM statement_month) = 1),
    due_date DATE NOT NULL,
    is_paid BOOLEAN NOT NULL DEFAULT FALSE,
    paid_at TIMESTAMPTZ,
    payment_transaction_id UUID REFERENCES transactions(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (purchase_id, installment_number),
    CHECK (
        (is_paid = FALSE AND paid_at IS NULL)
        OR (is_paid = TRUE AND paid_at IS NOT NULL)
    )
);

CREATE TABLE IF NOT EXISTS goals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    family_id UUID REFERENCES families(id) ON DELETE RESTRICT,
    name VARCHAR(100) NOT NULL,
    target_amount NUMERIC(12, 2) NOT NULL CHECK (target_amount > 0),
    target_date DATE,
    is_archived BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS goal_contributions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    goal_id UUID NOT NULL REFERENCES goals(id) ON DELETE RESTRICT,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    type VARCHAR(12) NOT NULL CHECK (type IN ('deposit', 'withdrawal')),
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    note VARCHAR(255) NOT NULL DEFAULT '',
    transaction_id UUID REFERENCES transactions(id) ON DELETE RESTRICT,
    contributed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower
    ON users (LOWER(email));

CREATE INDEX IF NOT EXISTS idx_family_members_user_id
    ON family_members (user_id);

CREATE INDEX IF NOT EXISTS idx_categories_user_id
    ON categories (user_id);

CREATE INDEX IF NOT EXISTS idx_categories_family_id
    ON categories (family_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_system_unique
    ON categories (LOWER(name), type)
    WHERE is_system = TRUE;

CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_personal_unique
    ON categories (user_id, LOWER(name), type)
    WHERE is_system = FALSE AND family_id IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_family_unique
    ON categories (family_id, LOWER(name), type)
    WHERE is_system = FALSE AND family_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_category_budgets_personal_unique
    ON category_budgets (user_id, category_id)
    WHERE family_id IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_category_budgets_family_unique
    ON category_budgets (family_id, category_id)
    WHERE family_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_transactions_family_occurred
    ON transactions (family_id, occurred_at DESC);

CREATE INDEX IF NOT EXISTS idx_transactions_user_occurred
    ON transactions (user_id, occurred_at DESC);

CREATE INDEX IF NOT EXISTS idx_transactions_category_id
    ON transactions (category_id);

CREATE INDEX IF NOT EXISTS idx_salary_confirmations_user_month
    ON salary_confirmations (user_id, reference_month DESC);

CREATE INDEX IF NOT EXISTS idx_fixed_expenses_user_active
    ON fixed_expenses (user_id, is_active);

CREATE INDEX IF NOT EXISTS idx_fixed_expenses_family_active
    ON fixed_expenses (family_id, is_active);

CREATE INDEX IF NOT EXISTS idx_fixed_expense_payments_month
    ON fixed_expense_payments (reference_month, status);

CREATE INDEX IF NOT EXISTS idx_credit_cards_user_active
    ON credit_cards (user_id, is_active);

CREATE INDEX IF NOT EXISTS idx_credit_card_purchases_card_date
    ON credit_card_purchases (credit_card_id, purchased_at DESC);

CREATE INDEX IF NOT EXISTS idx_credit_card_installments_card_month
    ON credit_card_installments (credit_card_id, statement_month, is_paid);

CREATE INDEX IF NOT EXISTS idx_goals_user_active
    ON goals (user_id, is_archived);

CREATE INDEX IF NOT EXISTS idx_goals_family_active
    ON goals (family_id, is_archived);

CREATE INDEX IF NOT EXISTS idx_goal_contributions_goal_date
    ON goal_contributions (goal_id, contributed_at DESC);