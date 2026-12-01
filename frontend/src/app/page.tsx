"use client";

import React, { useEffect, useState, useCallback } from "react";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface DocSummary {
  id: string;
  filename: string;
  file_type: string;
  status: string;
  progress_pct: number;
  page_count: number;
  needs_review: boolean;
  error_message?: string;
  processing_time_ms?: number;
  invoices_count: number;
  validation_errors_count: number;
}

export default function DashboardPage() {
  const [docs, setDocs] = useState<DocSummary[]>([]);
  const [selectedDoc, setSelectedDoc] = useState<any>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchMode, setSearchMode] = useState("hybrid");
  const [uploading, setUploading] = useState(false);
  const [crossSrc, setCrossSrc] = useState("");
  const [crossTgt, setCrossTgt] = useState("");
  const [crossReport, setCrossReport] = useState<any>(null);
  const [editValues, setEditValues] = useState<Record<string, any>>({});

  const fetchDocs = useCallback(async () => {
    const res = await fetch(`${API_URL}/api/v1/documents`);
    if (res.ok) setDocs(await res.json());
  }, []);

  useEffect(() => {
    fetchDocs();
    const interval = setInterval(fetchDocs, 3000);
    return () => clearInterval(interval);
  }, [fetchDocs]);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files?.length) return;
    setUploading(true);
    const fd = new FormData();
    Array.from(e.target.files).forEach((f) => fd.append("files", f));
    await fetch(`${API_URL}/api/v1/documents/upload`, { method: "POST", body: fd });
    setUploading(false);
    fetchDocs();
  };

  const inspectDoc = async (id: string) => {
    const res = await fetch(`${API_URL}/api/v1/documents/${id}`);
    if (res.ok) {
      const data = await res.json();
      setSelectedDoc(data);
      if (data.invoices?.[0]) setEditValues(data.invoices[0]);
    }
  };

  const handleSaveCorrection = async () => {
    if (!selectedDoc || !editValues.id) return;
    await fetch(`${API_URL}/api/v1/documents/${selectedDoc.id}/correct`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        invoice_id: editValues.id,
        invoice_number: editValues.invoice_number,
        invoice_date: editValues.invoice_date,
        supplier_name: editValues.supplier_name,
        customer_name: editValues.customer_name,
        subtotal: editValues.subtotal !== "" ? Number(editValues.subtotal) : null,
        tax: editValues.tax !== "" ? Number(editValues.tax) : null,
        total: editValues.total !== "" ? Number(editValues.total) : null,
        currency: editValues.currency,
        reviewer_note: "Corrected via Web UI",
      }),
    });
    await inspectDoc(selectedDoc.id);
    fetchDocs();
  };

  const handleReprocess = async (id: string) => {
    await fetch(`${API_URL}/api/v1/documents/${id}/reprocess`, { method: "POST" });
    fetchDocs();
  };

  const handleSearch = async () => {
    if (!searchQuery.trim()) return fetchDocs();
    const res = await fetch(`${API_URL}/api/v1/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: searchQuery, mode: searchMode }),
    });
    if (res.ok) {
      const data = await res.json();
      const ids = new Set(data.results.map((r: any) => r.document_id));
      setDocs((prev) => prev.filter((d) => ids.has(d.id)));
    }
  };

  const handleCrossVerify = async () => {
    if (!crossSrc || !crossTgt) return;
    const res = await fetch(`${API_URL}/api/v1/cross-verify`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_document_id: crossSrc, target_document_id: crossTgt }),
    });
    if (res.ok) setCrossReport(await res.json());
  };

  const badge = (status: string) => {
    const map: Record<string, string> = {
      completed: "bg-emerald-100 text-emerald-800",
      needs_review: "bg-amber-100 text-amber-800",
      failed: "bg-rose-100 text-rose-800",
      processing: "bg-blue-100 text-blue-800",
      queued: "bg-slate-200 text-slate-700",
    };
    return map[status] || "bg-slate-100 text-slate-700";
  };

  return (
    <main className="max-w-7xl mx-auto p-6 space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b pb-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">AI Document Intelligence</h1>
          <p className="text-sm text-slate-500">Multi-format OCR, LLM Extraction, Validation & Cross-Verification</p>
        </div>
        <label className="cursor-pointer bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-lg text-sm font-medium">
          {uploading ? "Uploading..." : "Upload Documents (PDF/IMG/XLSX/CSV)"}
          <input type="file" multiple className="hidden" onChange={handleUpload} />
        </label>
      </header>

      {/* Search Bar */}
      <section className="flex gap-2">
        <input
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Search invoices by supplier, number, or semantic meaning..."
          className="flex-1 border rounded-lg px-3 py-2 text-sm bg-white"
        />
        <select
          value={searchMode}
          onChange={(e) => setSearchMode(e.target.value)}
          className="border rounded-lg px-3 py-2 text-sm bg-white"
        >
          <option value="hybrid">Hybrid Search</option>
          <option value="keyword">Keyword</option>
          <option value="semantic">Semantic</option>
        </select>
        <button onClick={handleSearch} className="bg-slate-900 text-white px-4 py-2 rounded-lg text-sm">
          Search
        </button>
      </section>

      {/* Main Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Document Queue */}
        <section className="lg:col-span-5 bg-white rounded-xl border p-4 space-y-3">
          <h2 className="font-semibold text-slate-800">Processed Documents ({docs.length})</h2>
          <div className="divide-y max-h-[540px] overflow-y-auto">
            {docs.map((d) => (
              <div
                key={d.id}
                onClick={() => inspectDoc(d.id)}
                className="py-3 px-2 hover:bg-slate-50 cursor-pointer flex items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <p className="text-sm font-medium truncate">{d.filename}</p>
                  <p className="text-xs text-slate-500">
                    {d.file_type.toUpperCase()} • {d.page_count} pg • {d.invoices_count} inv
                    {d.processing_time_ms ? ` • ${d.processing_time_ms}ms` : ""}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${badge(d.status)}`}>
                    {d.status} ({d.progress_pct}%)
                  </span>
                  {d.status === "failed" && (
                    <button
                      onClick={(e) => { e.stopPropagation(); handleReprocess(d.id); }}
                      className="text-xs text-indigo-600 underline"
                    >
                      Retry
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Inspector & Manual Review */}
        <section className="lg:col-span-7 bg-white rounded-xl border p-4 space-y-4">
          {!selectedDoc ? (
            <p className="text-sm text-slate-500 py-12 text-center">Select a document to inspect extracted fields and validation flags.</p>
          ) : (
            <>
              <div className="flex items-center justify-between border-b pb-2">
                <h2 className="font-semibold">{selectedDoc.filename}</h2>
                <span className={`text-xs px-2 py-1 rounded-full ${badge(selectedDoc.status)}`}>{selectedDoc.status}</span>
              </div>

              {selectedDoc.validation_errors?.length > 0 && (
                <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 space-y-1">
                  <p className="text-xs font-semibold text-amber-900">Validation Flags</p>
                  {selectedDoc.validation_errors.map((err: any) => (
                    <p key={err.id} className="text-xs text-amber-800">
                      [{err.rule_code}] {err.message}
                    </p>
                  ))}
                </div>
              )}

              {editValues.id && (
                <div className="grid grid-cols-2 gap-3 text-sm">
                  {["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"].map((field) => (
                    <label key={field} className="flex flex-col gap-1">
                      <span className="text-xs text-slate-500 capitalize">{field.replace("_", " ")}</span>
                      <input
                        value={editValues[field] ?? ""}
                        onChange={(e) => setEditValues({ ...editValues, [field]: e.target.value })}
                        className="border rounded px-2 py-1 text-sm"
                      />
                    </label>
                  ))}
                  <div className="col-span-2 flex justify-end">
                    <button onClick={handleSaveCorrection} className="bg-emerald-600 text-white px-4 py-1.5 rounded-lg text-sm">
                      Save Manual Correction & Re-Validate
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </section>
      </div>

      {/* Cross-Verification Panel (PDF-PDF / PDF-Excel) */}
      <section className="bg-white rounded-xl border p-4 space-y-3">
        <h2 className="font-semibold text-slate-800">Cross-Verification (PDF-to-PDF & PDF-to-Excel)</h2>
        <div className="flex flex-wrap gap-3">
          <select value={crossSrc} onChange={(e) => setCrossSrc(e.target.value)} className="border rounded-lg px-3 py-2 text-sm flex-1">
            <option value="">Select Source Document...</option>
            {docs.map((d) => <option key={d.id} value={d.id}>{d.filename} ({d.file_type})</option>)}
          </select>
          <select value={crossTgt} onChange={(e) => setCrossTgt(e.target.value)} className="border rounded-lg px-3 py-2 text-sm flex-1">
            <option value="">Select Target Document...</option>
            {docs.map((d) => <option key={d.id} value={d.id}>{d.filename} ({d.file_type})</option>)}
          </select>
          <button onClick={handleCrossVerify} className="bg-indigo-600 text-white px-4 py-2 rounded-lg text-sm">
            Run Cross-Verify
          </button>
        </div>
        {crossReport && (
          <pre className="bg-slate-900 text-slate-100 text-xs p-3 rounded-lg overflow-x-auto">
            {JSON.stringify(crossReport.verification, null, 2)}
          </pre>
        )}
      </section>
    </main>
  );
}
