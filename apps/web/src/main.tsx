import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Loading, Problem } from "./components/ui";
import { ApiError, get, rememberCsrf, type User } from "./lib/api";
import { EventsProvider } from "./lib/events";
import { Limits } from "./pages/Limits";
import { Login } from "./pages/Login";
import { Payments } from "./pages/Payments";
import { Security } from "./pages/Security";
import { Statement } from "./pages/Statement";
import "./styles.css";

const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 5_000,
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status < 500),
    },
  },
});

function App() {
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const user = await get<User>("/auth/me").catch((error: unknown) => {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      });
      if (user) rememberCsrf(user.csrf_token);
      return user;
    },
    staleTime: Infinity,
  });
  if (me.isPending)
    return (
      <div className="mx-auto max-w-xl p-8">
        <Loading />
      </div>
    );
  if (me.isError)
    return (
      <div className="mx-auto max-w-xl p-8">
        <Problem error={me.error} retry={() => void me.refetch()} />
      </div>
    );
  if (me.data === null) return <Login />;
  return (
    <EventsProvider>
      <BrowserRouter>
        <Routes>
          <Route index element={<Payments />} />
          <Route path="limits" element={<Limits />} />
          <Route path="statement" element={<Statement />} />
          <Route path="security" element={<Security />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </EventsProvider>
  );
}

const root = document.getElementById("root");
if (root)
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={client}>
        <App />
      </QueryClientProvider>
    </StrictMode>,
  );
