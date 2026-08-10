export function LoadingState() {
  return <div className="rounded-md border border-slate-200 bg-white p-5 text-sm text-slate-500">Loading data...</div>;
}

export function ErrorState({ message }: { message: string }) {
  return <div className="rounded-md border border-red-200 bg-red-50 p-5 text-sm text-red-700">{message}</div>;
}

export function EmptyState({ message }: { message: string }) {
  return <div className="rounded-md border border-slate-200 bg-white p-5 text-sm text-slate-500">{message}</div>;
}
