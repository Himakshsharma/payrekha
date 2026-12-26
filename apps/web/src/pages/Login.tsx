import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Problem, Spinner } from "../components/ui";
import { post, rememberCsrf, type User } from "../lib/api";

export function Login() {
  const client = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const signIn = useMutation({
    mutationFn: () => post<User>("/auth/login", { body: { email, password } }),
    onSuccess: (user) => {
      rememberCsrf(user.csrf_token);
      client.setQueryData(["me"], user);
    },
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    signIn.mutate();
  }
  return (
    <main className="sides min-h-dvh" style={{ "--split": "7fr" } as React.CSSProperties}>
      <div className="outside flex flex-col justify-between gap-12 p-6 sm:p-12">
        <p className="text-2xl font-extrabold [font-stretch:112%]">PayRekha</p>
        <div>
          <h1 className="max-w-[13ch] text-[2.75rem] leading-none font-bold sm:text-[4.5rem]">
            The line your AI agent can’t cross.
          </h1>
          <p className="mt-6 max-w-[52ch] text-xl text-muted">
            You set the limits. The agent can only ask. Fixed rules decide, and every rupee is
            written down twice.
          </p>
        </div>
        <p className="text-muted">Demo project. All money is simulated.</p>
      </div>
      <form onSubmit={submit} className="flex max-w-md flex-col justify-center gap-5 p-6 sm:p-12">
        <h2>Sign in</h2>
        <label>
          Email
          <input
            className="field mt-1"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>
        <label>
          Password
          <input
            className="field mt-1"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        <Problem error={signIn.error} />
        <button className="button button-main" disabled={signIn.isPending}>
          {signIn.isPending && <Spinner />} Sign in
        </button>
        <p className="text-muted">
          For the local demo, use the email and password that the README lists.
        </p>
      </form>
    </main>
  );
}
