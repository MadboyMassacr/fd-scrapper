"use client";

import React from "react";
import BankCard from "./BankCard";
import { FDRate } from "@/lib/types";

interface TopBanksStripProps {
  rates: FDRate[];
}

export default function TopBanksStrip({ rates }: TopBanksStripProps) {
  // Find top 5 banks by highest general rate
  const bankBestRates = new Map<
    string,
    { bankName: string; shortName: string; bestRate: number; tenure: string }
  >();

  for (const r of rates) {
    const current = bankBestRates.get(r.bank_name);
    if (!current || r.general_rate > current.bestRate) {
      bankBestRates.set(r.bank_name, {
        bankName: r.bank_name,
        shortName: r.bank_short_name,
        bestRate: r.general_rate,
        tenure: r.tenure_label,
      });
    }
  }

  const topBanks = Array.from(bankBestRates.values())
    .sort((a, b) => b.bestRate - a.bestRate)
    .slice(0, 5);

  if (topBanks.length === 0) {
    return null;
  }

  return (
    <div>
      <h2 className="mb-3 text-lg font-bold text-gray-900">
        🏆 Top Rates Today
      </h2>
      <div className="flex gap-3 overflow-x-auto pb-2 scrollbar-thin">
        {topBanks.map((bank) => (
          <BankCard
            key={bank.bankName}
            bankName={bank.bankName}
            shortName={bank.shortName}
            bankType=""
            bestRate={bank.bestRate}
            tenureForBestRate={bank.tenure}
          />
        ))}
      </div>
    </div>
  );
}
