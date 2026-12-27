import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LogOut, Moon, Sun } from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { post } from "../lib/api";
import { inr } from "../lib/format";
import { useApprovals, useLedger } from "../lib/queries";

const PAGES = [
  ["/", "Shopping"],
  ["/mandate", "Permission"],
  ["/approvals", "Needs your yes"],
  ["/attacks", "45 tricks"],
  ["/ledger", "Accounts"],
] as const;

function ThemeButton() {
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === "dark");
  function change() {
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("payrekha-theme", next);
    } catch {
      // Storage can be blocked. The theme still changes for this visit.
    }
    setDark(!dark);
  }
  return (
    <button
      className="grid size-11 place-items-center hover:bg-print/10"
      onClick={change}
      aria-label={dark ? "Write on paper (light)" : "Write on the blackboard (dark)"}
    >
      {dark ? <Sun size={20} aria-hidden /> : <Moon size={20} aria-hidden />}
    </button>
  );
}

/** The cover of the notebook: brown paper, a label and the index. */
export function Shell() {
  const client = useQueryClient();
  const waiting = useApprovals().data?.length ?? 0;
  const wallet = useLedger().data?.balances.USER_WALLET;
  const signOut = useMutation({
    mutationFn: () => post("/auth/logout"),
    onSettled: () => {
      client.clear();
      window.location.assign("/");
    },
  });
  return (
    <>
      <a
        href="#main"
        className="sr-only rounded bg-print px-4 py-2 text-paper focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-20"
      >
        Skip to content
      </a>
      <header className="bg-kraft">
        <div className="mx-auto max-w-[80rem] px-4 lg:px-6">
          <div className="flex flex-wrap items-center justify-between text-(--kraft-ink)">
            <nav aria-label="Main" className="-mx-4 max-w-[calc(100%+2rem)] overflow-x-auto px-4">
              <ul className="flex gap-5">
                {PAGES.map(([path, label]) => (
                  <li key={path}>
                    <NavLink
                      to={path}
                      className={({ isActive }) =>
                        `flex min-h-12 items-center border-b-[3px] text-lg whitespace-nowrap ${isActive ? "border-current" : "border-transparent hover:border-current/40"}`
                      }
                    >
                      {label}
                      {path === "/approvals" && waiting > 0 && ` (${waiting})`}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </nav>
            <div className="ml-auto flex">
              <ThemeButton />
              <button
                className="grid size-11 place-items-center hover:bg-print/10"
                onClick={() => signOut.mutate()}
                aria-label="Sign out"
              >
                <LogOut size={20} aria-hidden />
              </button>
            </div>
          </div>
          <div className="nb cover px-0!">
            <div className="label">
              <div>
                Name <span className="hand name">PayRekha</span>
              </div>
              <div>
                Subject <span className="hand">Can an AI agent be trusted with money?</span>
              </div>
            </div>
            <p className="purse">
              In the wallet
              <strong>{wallet === undefined ? "…" : inr(wallet)}</strong>
              (pretend money)
            </p>
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-[80rem] px-4 py-8 lg:px-6">
        <Outlet />
      </main>
    </>
  );
}
