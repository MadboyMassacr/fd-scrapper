"use client";

import React, { useEffect, useState, useMemo, useCallback } from "react";
import Header from "@/components/Header";
import StatsBar from "@/components/StatsBar";
import TopBanksStrip from "@/components/TopBanksStrip";
import FilterBar from "@/components/FilterBar";
import RateTable from "@/components/RateTable";
import RateChart from "@/components/RateChart";
import Footer from "@/components/Footer";
import { fetchLatestRates } from "@/lib/api";
import { FDRate, FilterState, RateHistoryEntry } from "@/lib/types";

// ── Sample mock data for when API is unavailable ─────────────────────
const MOCK_RATES: FDRate[] = [
  { id: 1, bank_id: 1, bank_name: "State Bank of India", bank_short_name: "SBI", tenure_label: "1 year", tenure_min_days: 365, tenure_max_days: 365, general_rate: 6.80, senior_citizen_rate: 7.30, effective_date: "2025-01-01", scraped_at: "2025-01-01T00:00:00Z" },
  { id: 2, bank_id: 2, bank_name: "HDFC Bank", bank_short_name: "HDFC", tenure_label: "1 year", tenure_min_days: 365, tenure_max_days: 365, general_rate: 6.60, senior_citizen_rate: 7.10, effective_date: "2025-01-01", scraped_at: "2025-01-01T00:00:00Z" },
  { id: 3, bank_id: 3, bank_name: "ICICI Bank", bank_short_name: "ICICI", tenure_label: "1 year", tenure_min_days: 365, tenure_max_days: 365, general_rate: 6.70, senior_citizen_rate: 7.20, effective_date: "2025-01-01", scraped_at: "2025-01-01T00:00:00Z" },
  { id: 4, bank_id: 1, bank_name: "State Bank of India", bank_short_name: "SBI", tenure_label: "2-3 years", tenure_min_days: 731, tenure_max_days: 1095, general_rate: 7.00, senior_citizen_rate: 7.50, effective_date: "2025-01-01", scraped_at: "2025-01-01T00:00:00Z" },
  { id: 5, bank_id: 2, bank_name: "HDFC Bank", bank_short_name: "HDFC", tenure_label: "2-3 years", tenure_min_days: 731, tenure_max_days: 1095, general_rate: 7.10, senior_citizen_rate: 7.60, effective_date: "2025-01-01", scraped_at: "2025-01-01T00:00:00Z" },
  { id: 6, bank_id: 4, bank_name: "Punjab National Bank", bank_short_name: "PNB", tenure_label: "1 year", tenure_min_days: 365, tenure_max_days: 365, general_rate: 6.90, senior_citizen_rate: 7.40, effective_date: "2025-01-01", scraped_at: "2025-01-01T00:00:00Z" },
  { id: 7, bank_id: 5, bank_name: "Axis Bank", bank_short_name: "AXIS", tenure_label: "1 year", tenure_min_days: 365, tenure_max_days: 365, general_rate: 6.75, senior_citizen_rate: 7.25, effective_date: "2025-01-01", scraped_at: "2025-01-01T00:00:00Z" },
  { id: 8, bank_id: 4, bank_name: "Punjab National Bank", bank_short_name: "PNB", tenure_label: "180-364 days", tenure_min_days: 180, tenure_max_days: 364, general_rate: 6.50, senior_citizen_rate: 7.00, effective_date: "2025-01-01", scraped_at: "2025-01-01T00:00:00Z" },
];

const DEFAULT_FILTERS: FilterState = {
  tenureRange: "all",
  bankType: "All",
  rateType: "general",
  searchQuery: "",
};

export default function HomePage() {
  const [rates, setRates] = useState<FDRate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filters, setFilters] = useState<FilterState>(DEFAULT_FILTERS);
  const [usingMock, setUsingMock] = useState(false);

  useEffect(() => {
    let cancelled = false;

    async function loadData() {
      setLoading(true);
      setError(null);
      try {
        const data = await fetchLatestRates();
        if (!cancelled) {
          setRates(data);
          setUsingMock(false);
        }
      } catch (err) {
        if (!cancelled) {
          console.warn("API unavailable, using sample data:", err);
          setRates(MOCK_RATES);
          setUsingMock(true);
          setError(
            "Could not connect to the API server. Showing sample data."
          );
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    loadData();
    return () => {
      cancelled = true;
    };
  }, []);

  const handleFilterChange = useCallback((newFilters: FilterState) => {
    setFilters(newFilters);
  }, []);

  // Apply client-side filters
  const filteredRates = useMemo(() => {
    let result = rates;

    // Tenure filter
    if (filters.tenureRange !== "all") {
      const [minStr, maxStr] = filters.tenureRange.split("-");
      const min = parseInt(minStr, 10);
      const max = parseInt(maxStr, 10);
      result = result.filter(
        (r) => r.tenure_min_days >= min && r.tenure_max_days <= max
      );
    }

    // Bank type filter — heuristic since FDRate doesn't have bank_type
    // We skip this filter unless we have real bank_type data
    // In the real app, the backend would provide this
    if (filters.bankType !== "All") {
      // Simple heuristic: known public banks
      const publicBanks = [
        "SBI", "PNB", "BOB", "BOI", "CANARA", "UNION", "IOB",
        "INDIAN", "UCO", "CENTRAL", "PSB", "BOM",
      ];
      if (filters.bankType === "Public") {
        result = result.filter((r) =>
          publicBanks.some(
            (pb) =>
              r.bank_short_name.toUpperCase().includes(pb) ||
              r.bank_name.toUpperCase().includes(pb)
          )
        );
      } else {
        result = result.filter(
          (r) =>
            !publicBanks.some(
              (pb) =>
                r.bank_short_name.toUpperCase().includes(pb) ||
                r.bank_name.toUpperCase().includes(pb)
            )
        );
      }
    }

    // Search filter
    if (filters.searchQuery.trim()) {
      const q = filters.searchQuery.toLowerCase();
      result = result.filter(
        (r) =>
          r.bank_name.toLowerCase().includes(q) ||
          r.bank_short_name.toLowerCase().includes(q)
      );
    }

    return result;
  }, [rates, filters]);

  // Determine last updated
  const lastUpdated = useMemo(() => {
    if (rates.length === 0) return null;
    const dates = rates
      .map((r) => r.scraped_at)
      .filter(Boolean)
      .sort()
      .reverse();
    return dates[0] || null;
  }, [rates]);

  // Mock chart data (empty when no real history)
  const chartData: RateHistoryEntry[] = [];

  return (
    <div className="flex min-h-screen flex-col">
      <Header lastUpdated={lastUpdated} />

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
        <div className="flex flex-col gap-6">
          {/* Error banner */}
          {error && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
              <span className="mr-2 font-semibold">⚠️ Note:</span>
              {error}
            </div>
          )}

          {/* Stats */}
          <StatsBar rates={rates} lastUpdated={lastUpdated} />

          {/* Top banks strip */}
          <TopBanksStrip rates={rates} />

          {/* Chart (only show if we have history data) */}
          {chartData.length > 0 && (
            <RateChart data={chartData} title="📉 Rate Trends (Last 30 days)" />
          )}

          {/* Filters */}
          <FilterBar filters={filters} onFilterChange={handleFilterChange} />

          {/* Main rate table */}
          <RateTable
            rates={filteredRates}
            loading={loading}
            rateType={filters.rateType}
          />
        </div>
      </main>

      <Footer />
    </div>
  );
}
