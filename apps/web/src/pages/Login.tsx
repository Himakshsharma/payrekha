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
    <main className="pr">
      <div className="bg-[var(--bar)] text-white">
        <div className="mx-auto flex min-h-16 max-w-[75rem] items-center px-4 sm:px-5">
          <h1 className="text-[1.45rem] font-bold">PayRekha</h1>
          <span className="ml-3.5 max-sm:hidden">Agent payment control</span>
        </div>
      </div>
      <form onSubmit={submit} className="mx-auto grid max-w-[26rem] gap-4 px-4 py-10">
        <h2 className="headline">Sign in</h2>
        <label>
          Email
          <input
            className="input mt-1"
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
            className="input mt-1"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        <Problem error={signIn.error} />
        <button className="go justify-self-start" disabled={signIn.isPending}>
          {signIn.isPending ? <Spinner /> : "Sign in"}
        </button>
        <p className="soft">
          The email and password for the local demo are in the README. No real money is used.
        </p>
      </form>
    </main>
  );
}
