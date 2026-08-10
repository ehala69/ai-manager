"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  addOfferItem,
  apiFetch,
  createOffer,
  deleteOfferItem,
  formatDateTime,
  getLeadOffers,
  Offer,
  previewOffer,
  Product,
  sendOffer,
  updateOffer,
  updateOfferItem,
  updateOfferStatus,
} from "@/lib/api";
import { EmptyState, ErrorState, LoadingState } from "./DataState";

type Props = {
  leadId: string;
  onActivity: () => Promise<void>;
};

export function OffersPanel({ leadId, onActivity }: Props) {
  const [offers, setOffers] = useState<Offer[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [activeId, setActiveId] = useState("");
  const [newTitle, setNewTitle] = useState("Commercial offer");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState("");

  async function load() {
    const [offerData, productData] = await Promise.all([
      getLeadOffers(leadId),
      apiFetch<Product[]>("/api/catalog/products"),
    ]);
    setOffers(offerData);
    setProducts(productData.filter((product) => product.is_active));
    if (!activeId && offerData.length) setActiveId(offerData[0].id);
  }

  useEffect(() => {
    let cancelled = false;
    Promise.all([getLeadOffers(leadId), apiFetch<Product[]>("/api/catalog/products")])
      .then(([offerData, productData]) => {
        if (cancelled) return;
        setOffers(offerData);
        setProducts(productData.filter((product) => product.is_active));
        if (offerData.length) setActiveId(offerData[0].id);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load offers");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [leadId]);

  async function createDraft(event: FormEvent) {
    event.preventDefault();
    if (!newTitle.trim()) return;
    setSubmitting("create");
    setError("");
    try {
      const offer = await createOffer(leadId, newTitle.trim());
      setOffers((current) => [offer, ...current]);
      setActiveId(offer.id);
      setNewTitle("Commercial offer");
      await onActivity();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create offer");
    } finally {
      setSubmitting("");
    }
  }

  async function replaceOffer(updated: Offer, refresh = false) {
    setOffers((current) => current.map((offer) => (offer.id === updated.id ? updated : offer)));
    if (refresh) {
      await load();
      await onActivity();
    }
  }

  if (loading) return <LoadingState />;

  const active = offers.find((offer) => offer.id === activeId) || offers[0];

  return (
    <section className="rounded-md border border-slate-200 bg-white p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h3 className="font-semibold">Offers</h3>
        <form onSubmit={createDraft} className="flex flex-wrap gap-2">
          <input
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            value={newTitle}
            onChange={(event) => setNewTitle(event.target.value)}
            placeholder="Offer title"
          />
          <button disabled={submitting === "create" || !newTitle.trim()} className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">
            Create offer
          </button>
        </form>
      </div>
      {error && <div className="mb-3"><ErrorState message={error} /></div>}
      {!offers.length ? <EmptyState message="No offers yet." /> : (
        <div className="grid gap-4 xl:grid-cols-[280px_1fr]">
          <div className="space-y-2">
            {offers.map((offer) => (
              <button
                key={offer.id}
                type="button"
                onClick={() => setActiveId(offer.id)}
                className={`w-full rounded-md border p-3 text-left ${offer.id === active?.id ? "border-slate-900 bg-slate-50" : "border-slate-200"}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{offer.title}</span>
                  <OfferStatusBadge status={offer.status} />
                </div>
                <div className="mt-1 text-sm text-slate-600">{formatMoney(offer.total_amount)} {offer.currency}</div>
                <div className="mt-1 text-xs text-slate-500">Created {formatDateTime(offer.created_at)}</div>
                <div className="text-xs text-slate-500">Sent {formatDateTime(offer.sent_at)}</div>
                <div className="text-xs text-slate-500">Expires {formatDateTime(offer.expires_at)}</div>
              </button>
            ))}
          </div>
          {active && (
            <OfferEditor
              key={active.id}
              offer={active}
              products={products}
              onReplace={replaceOffer}
              onError={setError}
              onActivity={onActivity}
            />
          )}
        </div>
      )}
    </section>
  );
}

function OfferEditor({
  offer,
  products,
  onReplace,
  onError,
  onActivity,
}: {
  offer: Offer;
  products: Product[];
  onReplace: (offer: Offer, refresh?: boolean) => Promise<void>;
  onError: (message: string) => void;
  onActivity: () => Promise<void>;
}) {
  const readonly = offer.status !== "draft";
  const [title, setTitle] = useState(offer.title);
  const [note, setNote] = useState(offer.note || "");
  const [expiresAt, setExpiresAt] = useState(offer.expires_at ? toInputDateTime(offer.expires_at) : "");
  const [productId, setProductId] = useState("");
  const [customTitle, setCustomTitle] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [unitPrice, setUnitPrice] = useState("");
  const [discount, setDiscount] = useState("0");
  const [preview, setPreview] = useState("");
  const [customMessage, setCustomMessage] = useState("");
  const [submitting, setSubmitting] = useState("");

  const selectedProduct = useMemo(() => products.find((product) => product.id === productId), [products, productId]);

  async function saveDraft(event: FormEvent) {
    event.preventDefault();
    setSubmitting("save");
    onError("");
    try {
      const updated = await updateOffer(offer.id, {
        title,
        note,
        expires_at: expiresAt ? new Date(expiresAt).toISOString() : null,
      });
      await onReplace(updated);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed to save offer");
    } finally {
      setSubmitting("");
    }
  }

  async function addItem(event: FormEvent) {
    event.preventDefault();
    setSubmitting("item");
    onError("");
    try {
      const payload: Record<string, unknown> = {
        quantity: Number(quantity),
        discount_amount: Number(discount || 0),
      };
      if (productId) {
        payload.product_id = productId;
        if (unitPrice) payload.unit_price = Number(unitPrice);
      } else {
        payload.title = customTitle;
        payload.unit_price = Number(unitPrice);
      }
      const updated = await addOfferItem(offer.id, payload);
      await onReplace(updated);
      setCustomTitle("");
      setQuantity("1");
      setUnitPrice("");
      setDiscount("0");
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed to add item");
    } finally {
      setSubmitting("");
    }
  }

  async function loadPreview() {
    setSubmitting("preview");
    onError("");
    try {
      const response = await previewOffer(offer.id);
      setPreview(response.text);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed to preview offer");
    } finally {
      setSubmitting("");
    }
  }

  async function send() {
    setSubmitting("send");
    onError("");
    try {
      const updated = await sendOffer(offer.id, customMessage);
      await onReplace(updated, true);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed to send offer");
    } finally {
      setSubmitting("");
    }
  }

  async function setStatus(status: string) {
    setSubmitting(status);
    onError("");
    try {
      const updated = await updateOfferStatus(offer.id, status);
      await onReplace(updated, true);
      await onActivity();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed to update offer status");
    } finally {
      setSubmitting("");
    }
  }

  return (
    <div className="space-y-4">
      <form onSubmit={saveDraft} className="rounded-md border border-slate-200 bg-slate-50 p-3">
        <div className="grid gap-3 md:grid-cols-2">
          <input className="rounded-md border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100" value={title} onChange={(event) => setTitle(event.target.value)} disabled={readonly} />
          <input className="rounded-md border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100" type="datetime-local" value={expiresAt} onChange={(event) => setExpiresAt(event.target.value)} disabled={readonly} />
        </div>
        <textarea className="mt-3 min-h-20 w-full rounded-md border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100" value={note} onChange={(event) => setNote(event.target.value)} disabled={readonly} placeholder="Offer note" />
        {!readonly && <button disabled={submitting === "save"} className="mt-3 rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">Save draft</button>}
      </form>

      <div className="overflow-x-auto rounded-md border border-slate-200">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="bg-slate-100 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-3 py-2">Item</th>
              <th className="px-3 py-2">SKU</th>
              <th className="px-3 py-2">Qty</th>
              <th className="px-3 py-2">Price</th>
              <th className="px-3 py-2">Discount</th>
              <th className="px-3 py-2">Total</th>
              <th className="px-3 py-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            {offer.items.map((item) => <OfferItemRow key={item.id} offer={offer} item={item} readonly={readonly} onReplace={onReplace} onError={onError} />)}
          </tbody>
        </table>
        {!offer.items.length && <div className="p-3"><EmptyState message="No items yet." /></div>}
      </div>

      {!readonly && (
        <form onSubmit={addItem} className="rounded-md border border-slate-200 bg-slate-50 p-3">
          <div className="grid gap-3 md:grid-cols-5">
            <select className="rounded-md border border-slate-300 px-3 py-2 text-sm md:col-span-2" value={productId} onChange={(event) => {
              setProductId(event.target.value);
              const product = products.find((item) => item.id === event.target.value);
              setUnitPrice(product?.price_kzt ? String(product.price_kzt) : "");
            }}>
              <option value="">Custom item</option>
              {products.map((product) => <option key={product.id} value={product.id}>{product.name} / {product.sku}</option>)}
            </select>
            <input className="rounded-md border border-slate-300 px-3 py-2 text-sm" value={quantity} onChange={(event) => setQuantity(event.target.value)} placeholder="Qty" type="number" step="0.01" />
            <input className="rounded-md border border-slate-300 px-3 py-2 text-sm" value={unitPrice} onChange={(event) => setUnitPrice(event.target.value)} placeholder="Price" type="number" step="0.01" />
            <input className="rounded-md border border-slate-300 px-3 py-2 text-sm" value={discount} onChange={(event) => setDiscount(event.target.value)} placeholder="Discount" type="number" step="0.01" />
          </div>
          {!productId && <input className="mt-3 w-full rounded-md border border-slate-300 px-3 py-2 text-sm" value={customTitle} onChange={(event) => setCustomTitle(event.target.value)} placeholder="Custom item title" />}
          {selectedProduct && <div className="mt-2 text-xs text-slate-500">Selected: {selectedProduct.name}, default price {selectedProduct.price_kzt || 0} KZT</div>}
          <button disabled={submitting === "item"} className="mt-3 rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">Add item</button>
        </form>
      )}

      <div className="rounded-md bg-slate-100 p-3 text-sm">
        <div>Subtotal: {formatMoney(offer.subtotal_amount)} {offer.currency}</div>
        <div>Discount: {formatMoney(offer.discount_amount)} {offer.currency}</div>
        <div className="font-semibold">Total: {formatMoney(offer.total_amount)} {offer.currency}</div>
      </div>

      {offer.status === "draft" && (
        <div className="rounded-md border border-slate-200 p-3">
          <div className="mb-2 flex flex-wrap gap-2">
            <button type="button" disabled={submitting === "preview"} onClick={loadPreview} className="rounded-md border border-slate-300 px-3 py-2 text-sm">Preview Telegram text</button>
            <button type="button" disabled={submitting === "send" || !offer.items.length} onClick={send} className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">Send to client</button>
          </div>
          <textarea className="mb-2 min-h-16 w-full rounded-md border border-slate-300 px-3 py-2 text-sm" value={customMessage} onChange={(event) => setCustomMessage(event.target.value)} placeholder="Optional custom message before offer" />
          {preview && <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-md bg-slate-950 p-3 text-sm text-white">{preview}</pre>}
        </div>
      )}

      {offer.status === "sent" && (
        <div className="flex flex-wrap gap-2">
          <button disabled={!!submitting} onClick={() => setStatus("accepted")} className="rounded-md bg-emerald-700 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">Mark accepted</button>
          <button disabled={!!submitting} onClick={() => setStatus("declined")} className="rounded-md border border-red-200 px-3 py-2 text-sm text-red-700 disabled:opacity-50">Mark declined</button>
          <button disabled={!!submitting} onClick={() => setStatus("expired")} className="rounded-md border border-slate-300 px-3 py-2 text-sm disabled:opacity-50">Mark expired</button>
        </div>
      )}
    </div>
  );
}

function OfferItemRow({ offer, item, readonly, onReplace, onError }: { offer: Offer; item: Offer["items"][number]; readonly: boolean; onReplace: (offer: Offer) => Promise<void>; onError: (message: string) => void }) {
  const [quantity, setQuantity] = useState(String(item.quantity));
  const [unitPrice, setUnitPrice] = useState(String(item.unit_price));
  const [discount, setDiscount] = useState(String(item.discount_amount));
  const [submitting, setSubmitting] = useState("");

  async function save() {
    setSubmitting("save");
    try {
      const updated = await updateOfferItem(offer.id, item.id, {
        quantity: Number(quantity),
        unit_price: Number(unitPrice),
        discount_amount: Number(discount),
      });
      await onReplace(updated);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed to update item");
    } finally {
      setSubmitting("");
    }
  }

  async function remove() {
    setSubmitting("delete");
    try {
      const updated = await deleteOfferItem(offer.id, item.id);
      await onReplace(updated);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed to delete item");
    } finally {
      setSubmitting("");
    }
  }

  return (
    <tr className="border-t border-slate-100">
      <td className="px-3 py-2 font-medium">{item.title}</td>
      <td className="px-3 py-2">{item.sku || "-"}</td>
      <td className="px-3 py-2"><input disabled={readonly} className="w-20 rounded border border-slate-300 px-2 py-1 disabled:bg-slate-100" value={quantity} onChange={(event) => setQuantity(event.target.value)} type="number" step="0.01" /></td>
      <td className="px-3 py-2"><input disabled={readonly} className="w-24 rounded border border-slate-300 px-2 py-1 disabled:bg-slate-100" value={unitPrice} onChange={(event) => setUnitPrice(event.target.value)} type="number" step="0.01" /></td>
      <td className="px-3 py-2"><input disabled={readonly} className="w-24 rounded border border-slate-300 px-2 py-1 disabled:bg-slate-100" value={discount} onChange={(event) => setDiscount(event.target.value)} type="number" step="0.01" /></td>
      <td className="px-3 py-2">{formatMoney(item.total_amount)}</td>
      <td className="px-3 py-2">
        {!readonly && (
          <div className="flex gap-2">
            <button type="button" disabled={!!submitting} onClick={save} className="rounded border border-slate-300 px-2 py-1 text-xs">Save</button>
            <button type="button" disabled={!!submitting} onClick={remove} className="rounded border border-red-200 px-2 py-1 text-xs text-red-700">Delete</button>
          </div>
        )}
      </td>
    </tr>
  );
}

function OfferStatusBadge({ status }: { status: string }) {
  const tone = {
    draft: "bg-slate-100 text-slate-700",
    sent: "bg-blue-50 text-blue-700",
    accepted: "bg-emerald-50 text-emerald-700",
    declined: "bg-red-50 text-red-700",
    expired: "bg-amber-50 text-amber-700",
  }[status] || "bg-slate-100 text-slate-700";
  return <span className={`rounded px-2 py-1 text-xs font-medium ${tone}`}>{status}</span>;
}

function formatMoney(value?: number) {
  return new Intl.NumberFormat("ru-KZ", { maximumFractionDigits: 0 }).format(value || 0);
}

function toInputDateTime(value: string) {
  const date = new Date(value);
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 16);
}
