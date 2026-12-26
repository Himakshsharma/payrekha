import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LogOut, Moon, Sun } from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { post } from "../lib/api";
import { inr } from "../lib/format";
import { useApprovals, useLedger } from "../lib/queries";

const PAGES = [
  ["/", "Live demo"],
  ["/mandate", "Mandate"],
  ["/approvals", "Approvals"],
  ["/attacks", "Attack lab"],
  ["/ledger", "Ledger"],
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
      className="grid size-11 place-items-center rounded-md hover:bg-ink/10"
      onClick={change}
      aria-label={dark ? "Use the light theme" : "Use the dark theme"}
    >
      {dark ? <Sun size={20} aria-hidden /> : <Moon size={20} aria-hidden />}
    </button>
  );
}

/** The words in the header hang from the line, the way Devanagari letters hang from theirs. */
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
        className="sr-only rounded bg-ink px-4 py-2 text-ground focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-20"
      >
        Skip to content
      </a>
      <header className="border-t-[5px] border-line px-4 lg:px-8">
        <div className="mx-auto flex max-w-[90rem] flex-wrap items-start gap-x-3 md:gap-x-8">
          <p className="-mt-[0.1em] text-2xl leading-none md:text-[1.875rem] font-extrabold tracking-tight [font-stretch:112%]">
            PayRekha
          </p>
          <nav
            aria-label="Main"
            className="order-3 -mx-4 w-screen overflow-x-auto px-4 md:order-none md:mx-0 md:w-auto md:px-0"
          >
            <ul className="flex gap-1">
              {PAGES.map(([path, label]) => (
                <li key={path}>
                  <NavLink
                    to={path}
                    className={({ isActive }) =>
                      `flex min-h-11 items-center gap-2 rounded-b-md px-3 whitespace-nowrap ${isActive ? "bg-line font-bold text-white dark:text-[#10292b]" : "font-medium hover:bg-ink/10"}`
                    }
                  >
                    {label}
                    {path === "/approvals" && waiting > 0 && (
                      <span className="rounded bg-haldi-fill px-1.5 text-[0.9375rem] font-bold text-[#10292b]">
                        {waiting}
                        <span className="sr-only"> waiting</span>
                      </span>
                    )}
                  </NavLink>
                </li>
              ))}
            </ul>
          </nav>
          <div className="ml-auto flex items-center gap-1">
            <p className="text-right md:mr-2 leading-tight">
              <span className="amount text-lg">{wallet === undefined ? "…" : inr(wallet)}</span>
              <span className="block text-[0.9375rem] text-muted">Simulated money</span>
            </p>
            <ThemeButton />
            <button
              className="grid size-11 place-items-center rounded-md hover:bg-ink/10"
              onClick={() => signOut.mutate()}
              aria-label="Sign out"
            >
              <LogOut size={20} aria-hidden />
            </button>
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-[94rem] px-4 py-8 lg:px-8">
        <Outlet />
      </main>
    </>
  );
}
