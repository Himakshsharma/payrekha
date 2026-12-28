import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import {
  get,
  type Approval,
  type AttackRun,
  type Ledger,
  type Mandate,
  type Merchant,
  type Payment,
} from "./api";

export const useMandates = () =>
  useQuery({ queryKey: ["mandates"], queryFn: () => get<Mandate[]>("/mandates") });
export const useMerchants = () =>
  useQuery({ queryKey: ["merchants"], queryFn: () => get<Merchant[]>("/merchants") });
export const usePayments = () =>
  useQuery({ queryKey: ["payments"], queryFn: () => get<Payment[]>("/payments?limit=100") });
export const usePayment = (id: string | null) =>
  useQuery({
    queryKey: ["payment", id],
    queryFn: () => get<Payment>(`/payments/${id}`),
    enabled: id !== null,
    placeholderData: (previous) => previous,
  });
export const useApprovals = () =>
  useQuery({ queryKey: ["approvals"], queryFn: () => get<Approval[]>("/approvals") });
export const useLedger = () =>
  useQuery({ queryKey: ["ledger"], queryFn: () => get<Ledger>("/ledger/entries?limit=200") });
export const useAttackRun = () =>
  useQuery({
    queryKey: ["attack-run"],
    queryFn: () => get<AttackRun | null>("/attack-runs/latest"),
  });

/** The current time, updated every second. */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}
