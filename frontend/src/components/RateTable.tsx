"use client";

import React, { useMemo } from "react";
import {
  useReactTable,
  getCoreRowModel,
  getSortedRowModel,
  type SortingState,
  type ColumnDef,
  flexRender,
} from "@tanstack/react-table";
import { ArrowUpDown, ArrowUp, ArrowDown } from "lucide-react";
import { FDRate } from "@/lib/types";

interface RateTableProps {
  rates: FDRate[];
  loading: boolean;
  rateType: "general" | "senior";
}

export default function RateTable({ rates, loading, rateType }: RateTableProps) {
  const [sorting, setSorting] = React.useState<SortingState>([]);

  // Determine best rate per tenure group
  const bestRatesByTenure = useMemo(() => {
    const map = new Map<string, number>();
    for (const r of rates) {
      const key = r.tenure_label;
      const rate =
        rateType === "general" ? r.general_rate : r.senior_citizen_rate;
      const current = map.get(key) ?? 0;
      if (rate > current) map.set(key, rate);
    }
    return map;
  }, [rates, rateType]);

  const columns = useMemo<ColumnDef<FDRate>[]>(
    () => [
      {
        accessorKey: "bank_name",
        header: "Bank Name",
        cell: ({ row }) => {
          const bankType = row.original.bank_short_name; // We use short_name in badge
          // Determine bank type heuristic: public banks often have "SBI", "PNB", "BOB", "BOI" etc.
          // We don't have bank_type directly on FDRate, so we'll skip the badge or derive it.
          return (
            <div className="flex items-center gap-2">
              <span className="font-medium text-gray-900">
                {row.original.bank_name}
              </span>
              <span className="rounded bg-gray-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-gray-500">
                {row.original.bank_short_name}
              </span>
            </div>
          );
        },
      },
      {
        accessorKey: "tenure_label",
        header: "Tenure",
        cell: ({ getValue }) => (
          <span className="text-sm text-gray-700">{getValue<string>()}</span>
        ),
      },
      {
        accessorKey: "general_rate",
        header: "General Rate (%)",
        cell: ({ row }) => {
          const rate = row.original.general_rate;
          const isBest =
            rateType === "general" &&
            bestRatesByTenure.get(row.original.tenure_label) === rate &&
            rate > 0;
          return (
            <span
              className={`inline-flex items-center rounded-md px-2 py-0.5 text-sm font-semibold ${
                isBest
                  ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/20"
                  : "text-gray-800"
              }`}
            >
              {rate > 0 ? `${rate.toFixed(2)}%` : "—"}
              {isBest && (
                <span className="ml-1 text-[10px] font-bold text-emerald-600">
                  BEST
                </span>
              )}
            </span>
          );
        },
      },
      {
        accessorKey: "senior_citizen_rate",
        header: "Senior Citizen Rate (%)",
        cell: ({ row }) => {
          const rate = row.original.senior_citizen_rate;
          const isBest =
            rateType === "senior" &&
            bestRatesByTenure.get(row.original.tenure_label) === rate &&
            rate > 0;
          return (
            <span
              className={`inline-flex items-center rounded-md px-2 py-0.5 text-sm font-semibold ${
                isBest
                  ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/20"
                  : "text-gray-800"
              }`}
            >
              {rate > 0 ? `${rate.toFixed(2)}%` : "—"}
              {isBest && (
                <span className="ml-1 text-[10px] font-bold text-emerald-600">
                  BEST
                </span>
              )}
            </span>
          );
        },
      },
    ],
    [bestRatesByTenure, rateType]
  );

  const table = useReactTable({
    data: rates,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  if (loading) {
    return <LoadingSkeleton />;
  }

  if (rates.length === 0) {
    return (
      <div className="rounded-xl border border-gray-200 bg-white p-12 text-center shadow-sm">
        <div className="mx-auto mb-4 text-5xl">📊</div>
        <h3 className="text-lg font-semibold text-gray-700">No rates found</h3>
        <p className="mt-1 text-sm text-gray-500">
          Try adjusting your filters or check back later.
        </p>
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-gray-200">
          <thead className="bg-gray-50">
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id}>
                {headerGroup.headers.map((header) => (
                  <th
                    key={header.id}
                    className="cursor-pointer select-none px-4 py-3 text-left text-xs font-bold uppercase tracking-wider text-gray-500 transition hover:text-gray-900"
                    onClick={header.column.getToggleSortingHandler()}
                  >
                    <div className="flex items-center gap-1.5">
                      {flexRender(
                        header.column.columnDef.header,
                        header.getContext()
                      )}
                      {header.column.getIsSorted() === "asc" ? (
                        <ArrowUp className="h-3.5 w-3.5 text-blue-600" />
                      ) : header.column.getIsSorted() === "desc" ? (
                        <ArrowDown className="h-3.5 w-3.5 text-blue-600" />
                      ) : (
                        <ArrowUpDown className="h-3.5 w-3.5 text-gray-300" />
                      )}
                    </div>
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody className="divide-y divide-gray-100">
            {table.getRowModel().rows.map((row, idx) => (
              <tr
                key={row.id}
                className={`transition hover:bg-blue-50/40 ${
                  idx % 2 === 0 ? "bg-white" : "bg-gray-50/50"
                }`}
              >
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id} className="whitespace-nowrap px-4 py-3">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="border-t border-gray-100 bg-gray-50 px-4 py-2 text-xs text-gray-500">
        Showing {rates.length} rate{rates.length !== 1 ? "s" : ""}
      </div>
    </div>
  );
}

function LoadingSkeleton() {
  return (
    <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
      <div className="animate-pulse">
        <div className="bg-gray-50 px-4 py-3">
          <div className="flex gap-8">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="h-4 w-28 rounded bg-gray-200" />
            ))}
          </div>
        </div>
        {Array.from({ length: 8 }).map((_, i) => (
          <div
            key={i}
            className={`flex gap-8 px-4 py-3 ${i % 2 === 0 ? "bg-white" : "bg-gray-50/50"}`}
          >
            <div className="h-4 w-36 rounded bg-gray-200" />
            <div className="h-4 w-24 rounded bg-gray-200" />
            <div className="h-4 w-16 rounded bg-gray-200" />
            <div className="h-4 w-16 rounded bg-gray-200" />
          </div>
        ))}
      </div>
    </div>
  );
}
