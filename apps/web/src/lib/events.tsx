import { useQueryClient } from "@tanstack/react-query";
import type { Payment } from "./api";
import {
  createContext,
  useContext,
  useEffect,
  useEffectEvent,
  useRef,
  type ReactNode,
} from "react";

export interface AgentStep {
  run_id: string;
  kind: "started" | "tool_call" | "tool_result" | "finished" | "error";
  text?: string;
  tool?: string;
  args?: Record<string, unknown>;
  output?: unknown;
  agent?: string;
  replay?: boolean;
  recorded_at?: string;
  guarded?: boolean;
  /** Only in replays: the decision as it was recorded. */
  payment?: Payment;
}
export type LiveEvent =
  | { type: "agent_step"; data: AgentStep }
  | { type: "payment"; data: { id: string; status: string } }
  | { type: "mandate"; data: { id: string } }
  | { type: "attack_progress"; data: { run_id: string; done: number; total: number } }
  | { type: "attack_done"; data: { run_id: string } };

type Listener = (event: LiveEvent) => void;
const Listeners = createContext<Set<Listener> | null>(null);

const REFRESH: Partial<Record<LiveEvent["type"], string[]>> = {
  payment: ["payments", "payment", "approvals", "mandates", "ledger", "audit"],
  mandate: ["mandates", "audit"],
  attack_progress: ["attack-run"],
  attack_done: ["attack-run"],
};

/** One connection for the whole app. It refreshes queries, so a missed event does no harm. */
export function EventsProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const listeners = useRef(new Set<Listener>());
  useEffect(() => {
    const source = new EventSource("/v1/events");
    source.addEventListener("ready", () => void client.invalidateQueries());
    source.onmessage = (message: MessageEvent<string>) => {
      const event = JSON.parse(message.data) as LiveEvent;
      for (const key of REFRESH[event.type] ?? [])
        void client.invalidateQueries({ queryKey: [key] });
      for (const listener of listeners.current) listener(event);
    };
    return () => source.close();
  }, [client]);
  // eslint-disable-next-line react-hooks/refs -- the set itself never changes
  return <Listeners.Provider value={listeners.current}>{children}</Listeners.Provider>;
}

export function useLiveEvent(listener: Listener): void {
  const listeners = useContext(Listeners);
  const latest = useEffectEvent(listener);
  useEffect(() => {
    const call: Listener = (event) => latest(event);
    listeners?.add(call);
    return () => void listeners?.delete(call);
  }, [listeners]);
}
