"use client";

import React from "react";
import { FDRate } from "@/lib/types";

interface StatsBarProps {
  rates: FDRate[];
  lastUpdated?: string | null;
}

export default function StatsBar({ rates, lastUpdated }: StatsBarProps) {
  const banksTracked = new Set(rates.map((r) => r.bank_name)).size;

  // Find highest rate
  let highestRate = 0;
  let highestRateBank = "—";
  for (const r of rates) {
    if (r.general_rate > highestRate) {
      highestRate = r.general_rate;
      highestRateBank = r.bank_name;
    }
  }

  // Average 1-year rate (tenure_min_days around 365)
  const oneYearRates = rates.filter(
    (r) => r.tenure_min_days >= 360 && r.tenure_min_days <= 370
  );
  const avgOneYearRate =
    oneYearRates.length > 0
      ? oneYearRates.reduce((sum, r) => sum + r.general_rate, 0) /
        oneYearRates.length
      : 0;

  const formattedDate = lastUpdated
    ? new Date(lastUpdated).toLocaleString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";

  const stats = [
    {
      label: "Banks Tracked",
      value: banksTracked > 0 ? String(banksTracked) : "—",
      icon: "🏦",
      color: "text-blue-700",
    },
    {
      label: "Highest Rate",
      value:
        highestRate > 0
          ? `${highestRate.toFixed(2)}%`
          : "—",
      subtitle: highestRate > 0 ? highestRateBank : undefined,
      icon: "📈",
      color: "text-emerald-700",
    },
    {
      label: "Avg 1-Year Rate",
      value: avgOneYearRate > 0 ? `${avgOneYearRate.toFixed(2)}%` : "—",
      icon: "📊",
      color: "text-amber-700",
    },
    {
      label: "Last Updated",
      value: formattedDate,
      icon: "🕐",
      color: "text-gray-700",
    },
  ];

  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {stats.map((stat) => (
        <div
          key={stat.label}
          className="rounded-xl border border-gray-200 bg-white px-4 py-3 shadow-sm"
        >
          <div className="flex items-center gap-2">
            <span className="text-lg">{stat.icon}</span>
            <span className="text-xs font-semibold uppercase tracking-wider text-gray-400">
              {stat.label}
            </span>
          </div>
          <div className={`mt-1 text-xl font-extrabold ${stat.color}`}>
            {stat.value}
          </div>
          {stat.subtitle && (
            <p className="mt-0.5 truncate text-xs text-gray-500">
              {stat.subtitle}
            </p>
          )}
        </div>
      ))}
    </div>
  );
}
