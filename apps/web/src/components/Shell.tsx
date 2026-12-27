import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LogOut, Moon, Sun } from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { post } from "../lib/api";

const PAGES = [
  ["/", "Try it"],
  ["/limits", "My limits"],
  ["/proof", "Proof"],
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
      className="grid size-11 place-items-center rounded-lg text-soft hover:bg-wash"
      onClick={change}
      aria-label={dark ? "Light colours" : "Dark colours"}
    >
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
    <header className="mb-6 flex flex-wrap items-center gap-x-6 sm:mb-10">
      <a
        href="#main"
        className="sr-only rounded bg-ink px-4 py-2 text-paper focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-20"
      >
        Skip to content
      </a>
      <span className="text-[1.65rem] font-extrabold">PayRekha</span>
      <nav aria-label="Main" className="max-sm:order-1 max-sm:w-full">
        <ul className="flex gap-6">
          {PAGES.map(([path, label]) => (
            <li key={path}>
              <NavLink
                to={path}
                className={({ isActive }) =>
                  `flex min-h-11 items-center border-b-[3px] font-semibold whitespace-nowrap ${isActive ? "border-blue" : "border-transparent text-soft hover:text-ink"}`
                }
              >
                {label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <div className="ml-auto flex">
        <ThemeButton />
        <button
          className="grid size-11 place-items-center rounded-lg text-soft hover:bg-wash"
          onClick={() => signOut.mutate()}
          aria-label="Sign out"
        >
          <LogOut size={20} aria-hidden />
        </button>
      </div>
    </header>
  );
}

const SIDES = "px-5 sm:px-10 xl:px-13";

/** Choices on the left, one large coloured result on the right. */
export function Split({
  children,
  look = "",
  label,
  panel,
}: {
  children: ReactNode;
  look?: string;
  label: string;
  panel: ReactNode;
}) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[14fr_16fr]">
      <div className={`min-w-0 py-6 pb-12 ${SIDES}`}>
        <Header />
        <main id="main" className="pr">
          {children}
        </main>
      </div>
      <section id="result" className={`panel min-w-0 ${look}`} aria-label={label}>
        <div className="top-0 px-5 py-10 sm:px-10 lg:sticky xl:px-16 xl:py-[4.4rem]">{panel}</div>
      </section>
    </div>
  );
}

export function Page({ children }: { children: ReactNode }) {
  return (
    <div className={`max-w-[80rem] py-6 pb-16 ${SIDES}`}>
      <Header />
      <main id="main">{children}</main>
    </div>
  );
}
