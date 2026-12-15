export interface Category {
  id: number;
  name: string;
  color: string;
  icon: string;
  monthly_budget: number | null;
  is_transfer: number;
  is_income: number;
  sort_order: number;
  tx_count?: number;
  rules_count?: number;
}

export interface CategoryRule {
  id: number;
  pattern: string;
  match_type: 'contains' | 'regex';
  category_id: number;
  category_name: string;
  category_color: string;
  priority: number;
}

export interface Statement {
  id: number;
  filename: string;
  period_start: string | null;
  period_end: string | null;
  payment_due: string | null;
  card_number: string | null;
  credit_limit: number | null;
  opening_balance: number | null;
  credits_total: number | null;
  debits_total: number | null;
  closing_balance: number | null;
  parsed_sum: number | null;
  tx_count: number;
  imported_at: string;
}

export interface Transaction {
  id: number;
  statement_id: number | null;
  statement_filename?: string;
  section: string;
  tx_date: string;
  booking_date: string | null;
  tx_type: string;
  description: string;
  merchant_clean: string;
  amount: number;
  category_id: number | null;
  category_name: string | null;
  category_color: string | null;
  category_locked: number;
  is_transfer?: number;
  notes: string;
  receipt_id?: number | null;
  receipt_store?: string | null;
  receipt_items_count?: number | null;
}

export interface DashboardData {
  selected_month: string;
  available_months: string[];
  exclude_transfers: boolean;
  kpis: {
    card_spending: number;
    cashback_and_refunds: number;
    net_card_spending: number;
    planned_csv_total: number;
    installments_month: number;
    fixed_bills_month: number;
    utilities_month: number;
    income_month: number;
    revolut_total: number;
    revolut_fees: number;
    lidl_total: number;
    lidl_count: number;
    biedronka_total: number;
    biedronka_count: number;
    receipts_count: number;
    receipts_matched: number;
    investments_invested: number;
    investments_value: number;
  };
  categories_breakdown: Array<{
    category_id: number | null;
    name: string;
    color: string;
    monthly_budget: number | null;
    amount: number;
    count: number;
    is_transfer: boolean;
  }>;
  top_merchants: Array<{
    merchant: string;
    amount: number;
    count: number;
    category: string;
  }>;
  monthly_trend: Array<{
    month: string;
    card_spending: number;
    planned_budget: number;
    installments: number;
    income: number;
  }>;
  alerts: Array<{
    type: 'warning' | 'info';
    title: string;
    detail: string;
  }>;
}

export interface BudgetMatrix {
  year: number;
  available_years: number[];
  items: Array<{
    item_name: string;
    group_type: 'fixed' | 'utility' | 'installment' | 'variable';
    linked_category_id: number | null;
    linked_category_name: string | null;
    months: Record<string, number>;
    year_total: number;
  }>;
  monthly_totals: Record<string, number>;
  group_monthly: Record<string, Record<string, number>>;
  year_grand_total: number;
}

export interface InstallmentSchedule {
  ref_month: string;
  current_month_total: number;
  total_remaining: number;
  schedules: Array<{
    item_name: string;
    start_month: string;
    end_month: string;
    total_months: number;
    paid_months: number;
    remaining_months: number;
    current_month_amount: number;
    paid_amount: number;
    remaining_amount: number;
    total_amount: number;
    progress_pct: number;
    active: boolean;
  }>;
  timeline: Array<{ month: string; total: number }>;
}

export interface PlanVsActual {
  month: string;
  items: Array<{
    category_id: number;
    category_name: string;
    color: string;
    planned: number;
    planned_source: string;
    actual: number;
    diff: number;
    usage_pct: number | null;
  }>;
}

export interface Receipt {
  id: number;
  store: string;
  external_id: string | null;
  store_name: string | null;
  receipt_date: string;
  receipt_time: string | null;
  total_amount: number;
  total_discount: number;
  payment_method: string | null;
  matched_transaction_id: number | null;
  tx_date?: string | null;
  tx_description?: string | null;
  tx_amount?: number | null;
  raw_source: string;
  items_count?: number;
}

export interface ReceiptItem {
  id: number;
  receipt_id: number;
  name: string;
  normalized_name: string;
  quantity: number;
  unit: string;
  unit_price: number;
  total_price: number;
  discount: number;
  product_category: string;
}

export interface ConnectorStatus {
  lidl: {
    provider: string;
    connected: boolean;
    session_expired?: boolean;
    last_error?: string | null;
    country: string;
    last_sync: string | null;
    endpoints: string[];
    has_pending_pkce: boolean;
  };
  biedronka: {
    provider: string;
    connected: boolean;
    has_cookie?: boolean;
    has_browser_profile?: boolean;
    has_saved_credentials?: boolean;
    saved_username?: string;
    session_expired?: boolean;
    last_keepalive?: string | null;
    keepalive_error?: string | null;
    custom_endpoint: string;
    last_sync: string | null;
    endpoints: string[];
    browser?: {
      state: string;
      message: string;
      receipts_captured: number;
      matched_to_card: number;
      last_url: string;
      active: boolean;
      remote_vnc?: boolean;
      vnc_ready?: boolean;
      vnc_port?: number;
    };
  };
  auto_sync?: {
    enabled: boolean;
    hour: number;
    keepalive_minutes?: number;
    last_run: string | null;
    next_run: string | null;
  };
}

export interface Income {
  id: number;
  date: string;
  year: number;
  month: number;
  source_name: string;
  amount: number;
  category: string;
  notes: string;
}

export interface Investment {
  id: number;
  name: string;
  asset_type: string;
  ticker: string;
  currency: string;
  invested_amount: number;
  current_value: number;
  profit_pln: number;
  profit_pct: number;
  notes: string;
  updated_at: string;
  contributions: Array<{
    id: number;
    date: string;
    amount: number;
    value_after: number | null;
    notes: string;
  }>;
}
