"use client";

import React from "react";
import { FilterState, RateType } from "@/lib/types";

interface FilterBarProps {
  filters: FilterState;
  onFilterChange: (filters: FilterState) => void;
}

const TENURE_OPTIONS = [
  { label: "All", value: "all" },
  { label: "7-45 days", value: "7-45" },
  { label: "46-179 days", value: "46-179" },
  { label: "180-364 days", value: "180-364" },
  { label: "1 year", value: "365-365" },
  { label: "1-2 years", value: "366-730" },
  { label: "2-3 years", value: "731-1095" },
  { label: "3-5 years", value: "1096-1825" },
  { label: "5-10 years", value: "1826-3650" },
];

const BANK_TYPE_OPTIONS = ["All", "Public", "Private"];

export default function FilterBar({ filters, onFilterChange }: FilterBarProps) {
  const update = (partial: Partial<FilterState>) =>
    onFilterChange({ ...filters, ...partial });

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:gap-6">
        {/* Search */}
        <div className="min-w-0 flex-1">
          <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-gray-500">
            Search Bank
          </label>
          <input
            type="text"
            placeholder="e.g. SBI, HDFC…"
            value={filters.searchQuery}
            onChange={(e) => update({ searchQuery: e.target.value })}
            className="w-full rounded-lg border border-gray-300 bg-gray-50 px-3 py-2 text-sm text-gray-800 placeholder-gray-400 transition focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
          />
        </div>

        {/* Tenure filter */}
        <div className="min-w-0 flex-shrink-0">
          <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-gray-500">
            Tenure
          </label>
          <div className="flex flex-wrap gap-1.5">
            {TENURE_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                onClick={() => update({ tenureRange: opt.value })}
                className={`rounded-full px-3 py-1.5 text-xs font-medium transition-all ${
                  filters.tenureRange === opt.value
                    ? "bg-[#1e3a5f] text-white shadow-sm"
                    : "bg-gray-100 text-gray-600 hover:bg-gray-200"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {/* Bank type */}
        <div className="flex-shrink-0">
          <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-gray-500">
            Bank Type
          </label>
          <div className="flex gap-1.5">
            {BANK_TYPE_OPTIONS.map((type) => (
              <button
                key={type}
                onClick={() => update({ bankType: type })}
                className={`rounded-full px-3 py-1.5 text-xs font-medium transition-all ${
                  filters.bankType === type
                    ? "bg-[#1e3a5f] text-white shadow-sm"
                    : "bg-gray-100 text-gray-600 hover:bg-gray-200"
                }`}
              >
                {type}
              </button>
            ))}
          </div>
        </div>

        {/* Rate type toggle */}
        <div className="flex-shrink-0">
          <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-gray-500">
            Rate Type
          </label>
          <div className="inline-flex overflow-hidden rounded-lg border border-gray-300">
            {(["general", "senior"] as RateType[]).map((rt) => (
              <button
                key={rt}
                onClick={() => update({ rateType: rt })}
                className={`px-3 py-1.5 text-xs font-medium transition-all ${
                  filters.rateType === rt
                    ? "bg-[#1e3a5f] text-white"
                    : "bg-white text-gray-600 hover:bg-gray-50"
                }`}
              >
                {rt === "general" ? "General" : "Senior Citizen"}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
