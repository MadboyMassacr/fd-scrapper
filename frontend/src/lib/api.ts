import { Bank, FDRate, BestRate, RateComparison, RateHistoryEntry } from "./types";

const BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

/**
 * Generic fetch wrapper with error handling
 */
async function apiFetch<T>(
  endpoint: string,
  options?: RequestInit
): Promise<T> {
  const url = `${BASE_URL}${endpoint}`;
  const res = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...options?.headers,
    },
    ...options,
  });

  if (!res.ok) {
    const errorBody = await res.text().catch(() => "Unknown error");
    throw new Error(
      `API Error ${res.status}: ${res.statusText} — ${errorBody}`
    );
  }

  return res.json() as Promise<T>;
}

/**
 * Fetch all tracked banks
 */
export async function fetchBanks(): Promise<Bank[]> {
  return apiFetch<Bank[]>("/api/banks");
}

/**
 * Fetch latest FD rates across all banks
 */
export async function fetchLatestRates(): Promise<FDRate[]> {
  return apiFetch<FDRate[]>("/api/rates/latest");
}

/**
 * Fetch rates with optional filters
 */
export async function fetchRates(params?: {
  date?: string;
  bank_id?: number;
  min_tenure?: number;
  max_tenure?: number;
}): Promise<FDRate[]> {
  const searchParams = new URLSearchParams();
  if (params?.date) searchParams.set("date", params.date);
  if (params?.bank_id) searchParams.set("bank_id", String(params.bank_id));
  if (params?.min_tenure)
    searchParams.set("min_tenure", String(params.min_tenure));
  if (params?.max_tenure)
    searchParams.set("max_tenure", String(params.max_tenure));

  const query = searchParams.toString();
  return apiFetch<FDRate[]>(`/api/rates${query ? `?${query}` : ""}`);
}

/**
 * Fetch the best rates across all tenures
 */
export async function fetchBestRates(): Promise<BestRate[]> {
  return apiFetch<BestRate[]>("/api/rates/best");
}

/**
 * Fetch rate history for a specific bank
 */
export async function fetchRateHistory(
  bankId: number
): Promise<RateHistoryEntry[]> {
  return apiFetch<RateHistoryEntry[]>(`/api/rates/history/${bankId}`);
}

/**
 * Fetch rate comparison for a given tenure (days)
 */
export async function fetchCompareRates(
  tenure: number
): Promise<RateComparison> {
  return apiFetch<RateComparison>(`/api/rates/compare?tenure=${tenure}`);
}

/**
 * Trigger a new scrape run
 */
export async function triggerScrape(): Promise<{ message: string }> {
  return apiFetch<{ message: string }>("/api/scrape/trigger", {
    method: "POST",
  });
}
