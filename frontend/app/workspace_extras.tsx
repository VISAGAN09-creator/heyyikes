"use client";
import {useState, type FormEvent} from "react";
import {formatMoney, type Conversation} from "../lib/api";

type CallFn = (path: string, options?: RequestInit) => Promise<Response>;
type TxEntry = {
  id: string;
  label: string;
  minor: string;
  date?: string | null;
  account_id?: string | null;
  reference?: string | null;
};

export function TransactionsPanel({
  entries,
  call,
  refresh,
}: {
  entries: TxEntry[];
  call: CallFn;
  refresh: () => void;
}) {
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [status, setStatus] = useState("");

  const filtered = entries.filter((e) => {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return e.label.toLowerCase().includes(q) || (e.reference ?? "").toLowerCase().includes(q);
  });

  async function saveCorrection(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const category = String(form.get("category") ?? "").trim() || null;
    const merchant = String(form.get("merchant") ?? "").trim() || null;
    const saveRule = form.get("save_rule") === "on";
    const res = await call(`transactions/${encodeURIComponent(id)}`, {
      method: "PATCH",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({category, merchant, save_merchant_rule: saveRule}),
    });
    if (!res.ok) {
      setStatus("Could not save correction.");
      return;
    }
    setStatus("Correction audited and saved.");
    setEditing(null);
    refresh();
  }

  return (
    <section className="card mt-6" aria-label="Transactions explorer">
      <h2>Transactions &amp; audited corrections</h2>
      <label className="block text-sm mt-2">Filter by narration or reference
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search…"
          className="block w-full border p-1.5 mt-1"
        />
      </label>
      {status && <p role="status" className="text-sm mt-2">{status}</p>}
      <ul className="mt-2">
        {filtered.map((tx) => (
          <li key={tx.id} className="block">
            <div className="flex items-center justify-between gap-3">
              <div>
                <strong>{tx.label}</strong>
                <small>{tx.date ?? "undated"} · {tx.reference ?? tx.id}</small>
              </div>
              <div className="flex items-center gap-3">
                <span className="tabular-nums">{formatMoney(tx.minor, "INR")}</span>
                <button type="button" onClick={() => setEditing(editing === tx.id ? null : tx.id)}>
                  {editing === tx.id ? "Close" : "Correct"}
                </button>
              </div>
            </div>
            {editing === tx.id && (
              <form onSubmit={(e) => void saveCorrection(e, tx.id)} className="mt-2 grid gap-2 md:grid-cols-3 text-sm">
                <input name="category" placeholder="Category (e.g. groceries)" className="border p-1" />
                <input name="merchant" placeholder="Normalized merchant" className="border p-1" />
                <label className="flex items-center gap-2">
                  <input type="checkbox" name="save_rule" /> Save merchant rule
                </label>
                <div><button type="submit">Save correction</button></div>
              </form>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ChatPanel({
  conversations,
  call,
  refresh,
}: {
  conversations: Conversation[];
  call: CallFn;
  refresh: () => void;
}) {
  const [notice, setNotice] = useState("");
  const [activeId, setActiveId] = useState<string | null>(null);
  const [reply, setReply] = useState<{reply: string; citations: string[]; caveats: string[]} | null>(null);
  const [busy, setBusy] = useState(false);

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const message = String(new FormData(form).get("message") ?? "").trim();
    if (!message) return;
    setBusy(true);
    setNotice("");
    try {
      const res = await call("agent/chat", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({message, conversation_id: activeId}),
      });
      if (!res.ok) {
        setNotice("Could not process assistant request.");
        return;
      }
      const data = await res.json();
      setActiveId(data.conversation_id);
      setReply({reply: data.reply, citations: data.citations ?? [], caveats: data.caveats ?? []});
      form.reset();
      refresh();
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    const res = await call(`agent/conversations/${encodeURIComponent(id)}`, {
      method: "DELETE",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({confirm: true}),
    });
    if (res.ok) {
      if (activeId === id) {
        setActiveId(null);
        setReply(null);
      }
      setNotice("Conversation deleted.");
      refresh();
    } else {
      setNotice("Could not delete conversation.");
    }
  }

  return (
    <section className="card mt-6" aria-label="Agent chat">
      <h2>Financial agent chat</h2>
      <p className="text-sm mt-1">
        Read-only assistant backed by verified financial tools (local deterministic mock provider active).
      </p>
      <form onSubmit={(e) => void ask(e)} className="mt-3 flex flex-wrap gap-2">
        <input
          name="message"
          aria-label="Ask Heyyikes"
          placeholder="Ask about expenses, income, categories, recurring payments, or a what-if…"
          className="flex-1 min-w-[14rem] border p-1.5"
          required
        />
        <button type="submit" disabled={busy}>Ask</button>
        {activeId && (
          <button type="button" onClick={() => {setActiveId(null); setReply(null);}}>New chat</button>
        )}
      </form>
      {notice && <p role="status" className="text-sm mt-2">{notice}</p>}
      {reply && (
        <div className="mt-3 p-3 bg-[#f5f3ed] border border-[#c9cdc4] rounded text-sm space-y-1">
          <p>{reply.reply}</p>
          {reply.citations.length > 0 && <small>Evidence IDs: {reply.citations.join(", ")}</small>}
          {reply.caveats.map((c, i) => <small key={i}>Caveat: {c}</small>)}
        </div>
      )}
      {conversations.length === 0 ? <p className="text-sm mt-2">No saved conversations.</p> : (
        <ul className="mt-2">
          {conversations.map((c) => (
            <li key={c.id}>
              <span>{c.title} <small>{c.id.slice(0, 8)}</small></span>
              <div className="flex gap-3">
                <button type="button" onClick={() => setActiveId(c.id)}>Continue</button>
                <button type="button" onClick={() => void remove(c.id)}>Delete</button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function SettingsPanel({
  subject,
  expires,
  call,
}: {
  subject: string;
  expires: number;
  call: CallFn;
}) {
  const [exporting, setExporting] = useState(false);

  async function exportJson() {
    setExporting(true);
    try {
      const res = await call("export");
      if (!res.ok) return;
      const url = URL.createObjectURL(await res.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = "heyyikes-export.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } finally {
      setExporting(false);
    }
  }

  return (
    <section className="card mt-6" aria-label="Settings and privacy">
      <h2>Settings, privacy &amp; export</h2>
      <p className="text-sm mt-1">
        Signed in as <strong>{subject}</strong> · Session expires {new Date(expires * 1000).toLocaleTimeString()}.
      </p>
      <p className="text-sm mt-1">
        Local synthetic test plan active (up to 100 statements, 5 PDFs per batch, 2 MiB each). No payment or cloud LLM processing is active.
      </p>
      <button type="button" className="mt-3" disabled={exporting} onClick={() => void exportJson()}>
        {exporting ? "Exporting…" : "Export JSON snapshot"}
      </button>
    </section>
  );
}
