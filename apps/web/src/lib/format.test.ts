import { expect, test } from "vitest";
import { inr, timeLeft, toPaise, words } from "./format";

test("rupees use Indian grouping", () => {
  expect(inr(12_000_000)).toBe("₹1,20,000");
  expect(inr(5)).toBe("₹0.05");
  expect(inr(-500_000)).toBe("-₹5,000");
});

test("typed amounts become whole paise or nothing", () => {
  expect(toPaise("₹1,20,000")).toBe(12_000_000);
  expect(toPaise("19.9")).toBe(1990);
  expect(toPaise("0.29")).toBe(29);
  for (const bad of ["", "abc", "1.999", "-5", "1e5"]) expect(toPaise(bad)).toBeNull();
});

test("time left never goes below zero", () => {
  const now = Date.parse("2026-01-01T00:00:00Z");
  expect(timeLeft("2026-01-01T00:09:05Z", now)).toBe("9:05");
  expect(timeLeft("2025-12-31T00:00:00Z", now)).toBe("0:00");
  expect(timeLeft("2026-01-01T05:30:00Z", now)).toBe("5 h 30 min");
});

test("codes become words", () => {
  expect(words("PAYEE_MISMATCH")).toBe("Payee mismatch");
});
