"use client";

import React from "react";

export default function Footer() {
  const year = new Date().getFullYear();

  return (
    <footer className="border-t border-gray-200 bg-white">
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8">
        <div className="flex flex-col items-center gap-2 text-center text-xs text-gray-500">
          <p>
            Data scraped from official bank websites. Rates are indicative and
            subject to change.
          </p>
          <p className="text-gray-400">
            This tool is for informational purposes only. Please verify rates
            with your bank before making investment decisions.
          </p>
          <p className="mt-1 font-medium text-gray-400">
            © {year} FD Rate Tracker
          </p>
        </div>
      </div>
    </footer>
  );
}
