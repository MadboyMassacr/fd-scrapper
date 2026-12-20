// TypeScript types for the FD Rate Tracker application

export interface Bank {
  id: number;
  name: string;
  short_name: string;
  logo_url: string | null;
  website_url: string | null;
  bank_type: "Public" | "Private";
}

export interface FDRate {
  id: number;
  bank_id: number;
  bank_name: string;
  bank_short_name: string;
  tenure_label: string;
  tenure_min_days: number;
  tenure_max_days: number;
  general_rate: number;
  senior_citizen_rate: number;
  effective_date: string;
  scraped_at: string;
}

export interface RateComparisonEntry {
  bank_name: string;
  bank_short_name: string;
  general_rate: number;
  senior_citizen_rate: number;
}

export interface RateComparison {
  tenure_label: string;
  tenure_min_days: number;
  tenure_max_days: number;
  rates: RateComparisonEntry[];
}

export interface BestRate {
  tenure_label: string;
  tenure_min_days: number;
  tenure_max_days: number;
  bank_name: string;
  bank_short_name: string;
  general_rate: number;
  senior_citizen_rate: number;
}

export interface RateHistoryEntry {
  date: string;
  rate: number;
  bank_name: string;
}

export interface ApiError {
  detail: string;
}

export type RateType = "general" | "senior";

export interface FilterState {
  tenureRange: string;
  bankType: string;
  rateType: RateType;
  searchQuery: string;
}
