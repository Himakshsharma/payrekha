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
    <main className="min-h-dvh bg-kraft p-4 sm:p-10">
      <form
        onSubmit={submit}
        className="nb mx-auto mt-[6vh] grid max-w-xl gap-6 bg-(--label) p-8 shadow-md outline-1 -outline-offset-8 outline-(--margin) sm:p-12"
      >
        <h1 className="font-hand text-5xl font-bold text-ball">PayRekha</h1>
        <p>
          Subject: <span className="hand">Can an AI agent be trusted with money?</span>
        </p>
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
        <p className="faint small">
          The email and password for the local demo are in the README. No real money is used.
        </p>
      </form>
    </main>
  );
}
