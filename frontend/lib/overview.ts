type Entry = { id: string; label: string; minor: string; reference: string | null };
type Overview = {currency: "INR"; coverage: "synthetic"; start: string; end: string; net_minor: string; entries: Entry[]};
const integer = (n: unknown): n is string => typeof n === "string" && /^-?\d+$/.test(n);
export function isOverview(value: unknown): value is Overview {
  if (!value || typeof value !== "object") return false;
  const v = value as Partial<Overview>;
  return v.currency === "INR" && v.coverage === "synthetic" && v.start === "2026-12-01" &&
    v.end === "2026-12-31" && integer(v.net_minor) && Array.isArray(v.entries) &&
    v.entries.every(e => e && typeof e.id === "string" && typeof e.label === "string" && integer(e.minor) &&
      (e.reference === null || typeof e.reference === "string"));
}
export function rupees(minor: string) {
  const digits = minor.replace(/^-/, "").padStart(3,"0");
  return (minor.startsWith("-") ? "−" : "") + "₹" + BigInt(digits.slice(0,-2)).toLocaleString("en-IN") + "." + digits.slice(-2);
}
