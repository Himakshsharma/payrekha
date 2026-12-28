import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LogOut, Moon, Sun } from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { post } from "../lib/api";

const PAGES = [
  ["/", "Payments"],
  ["/limits", "Limits"],
  ["/statement", "Statement"],
  ["/security", "Security test"],
] as const;
const SIDES = "mx-auto w-full max-w-[75rem] px-4 sm:px-5";
const ICON = "grid size-11 place-items-center rounded-[3px] text-white hover:bg-white/15";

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
    <button className={ICON} onClick={change} aria-label={dark ? "Light colours" : "Dark colours"}>
      {dark ? <Sun size={20} aria-hidden /> : <Moon size={20} aria-hidden />}
    </button>
  );
}

function Header() {
  const client = useQueryClient();
  const signOut = useMutation({
    mutationFn: () => post("/auth/logout"),
    onSettled: () => {
      client.clear();
      window.location.assign("/");
    },
  });
  return (
    <header>
      <a
        href="#main"
        className="sr-only bg-paper px-4 py-2 text-ink focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-20"
      >
        Skip to content
      </a>
      <div className="bg-[var(--bar)] text-white">
        <div className={`flex min-h-16 items-center ${SIDES}`}>
          <span className="text-[1.45rem] font-bold">PayRekha</span>
          <span className="ml-3.5 max-sm:hidden">Agent payment control</span>
          <div className="ml-auto flex">
            <ThemeButton />
            <button className={ICON} onClick={() => signOut.mutate()} aria-label="Sign out">
              <LogOut size={20} aria-hidden />
            </button>
          </div>
        </div>
      </div>
      <nav aria-label="Main" className="overflow-x-auto border-b border-rule bg-wash">
        <ul className="mx-auto flex max-w-[75rem] sm:px-5">
          {PAGES.map(([path, label]) => (
            <li key={path}>
              <NavLink
                to={path}
                className={({ isActive }) =>
                  `flex h-[2.9rem] items-center px-[0.7rem] font-semibold whitespace-nowrap sm:px-[1.1rem] ${isActive ? "bg-paper text-blue shadow-[inset_0_3px_var(--tab)]" : "hover:bg-rule"}`
                }
              >
                {label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
    </header>
  );
}

export function Page({ children }: { children: ReactNode }) {
  return (
    <>
      <Header />
      <main id="main" className={`pr py-5 pb-12 ${SIDES}`}>
        {children}
        <p className="soft pt-10!">
          Made by Himaksh Sharma. The shops are made up and no real money moves.
        </p>
      </main>
    </>
  );
}

/** A form on the left and its answer in a box on the right. */
export function Columns({ children }: { children: ReactNode }) {
  return (
    <div className="grid items-start gap-x-9 gap-y-7 pt-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      {children}
    </div>
  );
}

export function Box({
  look = "",
  head,
  label,
  children,
}: {
  look?: string;
  head: string;
  label: string;
  children: ReactNode;
}) {
  return (
    <section id="result" className="border border-rule" aria-label={label} aria-live="polite">
      <h2 className={`cap ${look}`}>{head}</h2>
      <div className="body">{children}</div>
    </section>
  );
}
