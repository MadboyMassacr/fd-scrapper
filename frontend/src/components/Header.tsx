"use client";

import React from "react";

interface HeaderProps {
  lastUpdated?: string | null;
}

export default function Header({ lastUpdated }: HeaderProps) {
  const formattedDate = lastUpdated
    ? new Date(lastUpdated).toLocaleString("en-IN", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : null;

  return (
    <header className="bg-gradient-to-r from-[#0f2439] via-[#1e3a5f] to-[#0f2439] text-white shadow-lg">
      <div className="mx-auto max-w-7xl px-4 py-5 sm:px-6 lg:px-8">
        <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">
              🏦 FD Rate Tracker
            </h1>
            <p className="mt-1 text-sm text-blue-200">
              Compare Fixed Deposit rates across Indian banks
            </p>
          </div>
          {formattedDate && (
            <div className="mt-2 sm:mt-0">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-blue-100 backdrop-blur-sm">
                <span className="h-1.5 w-1.5 rounded-full bg-green-400 animate-pulse" />
                Updated: {formattedDate}
              </span>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
