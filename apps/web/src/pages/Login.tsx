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
    <main className="grid min-h-dvh lg:grid-cols-[14fr_16fr]">
      <form
        onSubmit={submit}
        className="pr grid content-start gap-5 px-5 py-6 sm:px-10 lg:px-13 lg:py-[12vh]"
      >
        <h1 className="headline">PayRekha</h1>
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
      <div className="panel px-5 py-10 max-lg:order-first sm:px-10 lg:px-16 lg:py-[12vh]">
        <p className="answer pt-0!">The AI shops. You stay in charge of the money.</p>
      </div>
    </main>
  );
}
