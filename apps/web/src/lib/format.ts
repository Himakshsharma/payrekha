const rupees = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

/** 12000000 paise becomes ₹1,20,000. */
export function inr(paise: number): string {
  const sign = paise < 0 ? "-" : "";
  return `${sign}₹${rupees.format(Math.abs(paise) / 100)}`;
}

/** Rupees typed by the user to integer paise, or null when it is not a clean amount. */
export function toPaise(text: string): number | null {
  const clean = text.replace(/[₹,\s]/g, "");
  const match = /^(\d{1,10})(?:\.(\d{1,2}))?$/.exec(clean);
  if (!match) return null;
  return Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
}

export function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function timeLeft(iso: string, now: number): string {
  const seconds = Math.max(0, Math.floor((new Date(iso).getTime() - now) / 1000));
  const minutes = Math.floor(seconds / 60);
  if (minutes >= 60 * 48) return `${Math.floor(minutes / 1440)} days`;
  if (minutes >= 60) return `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
}

export function words(code: string): string {
  const text = code.toLowerCase().replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
