"use client";

import React from "react";

interface BankCardProps {
  bankName: string;
  shortName: string;
  bankType: string;
  bestRate: number;
  tenureForBestRate: string;
}

export default function BankCard({
  bankName,
  shortName,
  bankType,
  bestRate,
  tenureForBestRate,
}: BankCardProps) {
  return (
    <div className="group min-w-[220px] flex-shrink-0 rounded-xl border border-gray-200 bg-white p-4 shadow-sm transition-all hover:shadow-md hover:border-blue-200">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="truncate text-sm font-bold text-gray-900 group-hover:text-[#1e3a5f]">
            {bankName}
          </h3>
          <span
            className={`mt-1 inline-block rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
              bankType === "Public"
                ? "bg-blue-50 text-blue-700"
                : "bg-purple-50 text-purple-700"
            }`}
          >
            {bankType || shortName}
          </span>
        </div>
        <div className="text-right flex-shrink-0">
          <div className="text-xl font-extrabold text-emerald-600">
            {bestRate.toFixed(2)}%
          </div>
        </div>
      </div>
      <p className="mt-2 truncate text-xs text-gray-500">
        Best for: {tenureForBestRate}
      </p>
    </div>
  );
}
