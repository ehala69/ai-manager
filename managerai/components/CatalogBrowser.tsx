"use client";

import { useEffect, useMemo, useState } from "react";
import { apiFetch, Product } from "@/lib/api";
import { EmptyState, ErrorState, LoadingState } from "./DataState";

export function CatalogBrowser() {
  const [products, setProducts] = useState<Product[]>([]);
  const [query, setQuery] = useState("");
  const [brand, setBrand] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<Product[]>("/api/catalog/products").then(setProducts).catch((err) => setError(err.message)).finally(() => setLoading(false));
  }, []);

  const brands = useMemo(() => Array.from(new Set(products.map((product) => product.brand).filter(Boolean))).sort() as string[], [products]);
  const filtered = useMemo(() => {
    const q = query.toLowerCase();
    return products.filter((product) => {
      const text = [product.name, product.sku, product.brand, product.grade, product.weight_kg].join(" ").toLowerCase();
      return (!brand || product.brand === brand) && text.includes(q);
    });
  }, [products, query, brand]);

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} />;

  return (
    <div className="space-y-3">
      <div className="grid gap-3 md:grid-cols-[1fr_220px]">
        <input className="rounded-md border border-slate-300 px-3 py-2 text-sm" placeholder="Search product, SKU, brand, weight, grade..." value={query} onChange={(event) => setQuery(event.target.value)} />
        <select className="rounded-md border border-slate-300 px-3 py-2 text-sm" value={brand} onChange={(event) => setBrand(event.target.value)}>
          <option value="">All brands</option>
          {brands.map((item) => <option key={item} value={item}>{item}</option>)}
        </select>
      </div>
      {!filtered.length ? <EmptyState message="No products found." /> : (
        <div className="overflow-x-auto rounded-md border border-slate-200 bg-white">
          <table className="w-full min-w-[860px] text-left text-sm">
            <thead className="bg-slate-100 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Product</th>
                <th className="px-4 py-3">SKU</th>
                <th className="px-4 py-3">Brand</th>
                <th className="px-4 py-3">Weight</th>
                <th className="px-4 py-3">Grade</th>
                <th className="px-4 py-3">Price</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((product) => (
                <tr key={product.id} className="border-t border-slate-100">
                  <td className="px-4 py-3 font-medium">{product.name}</td>
                  <td className="px-4 py-3">{product.sku}</td>
                  <td className="px-4 py-3">{product.brand || "-"}</td>
                  <td className="px-4 py-3">{product.weight_kg ? `${product.weight_kg} kg` : "-"}</td>
                  <td className="px-4 py-3">{product.grade || "-"}</td>
                  <td className="px-4 py-3">{product.price_kzt ? `${product.price_kzt} KZT` : "-"}</td>
                  <td className="px-4 py-3">
                    <span className="rounded bg-slate-100 px-2 py-1 text-xs">{product.is_active ? "Active" : "Inactive"}{product.is_demo ? " / Demo" : ""}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
