import { useMutation, useQueryClient } from "@tanstack/react-query";
import { post, type Mandate } from "../lib/api";
import { Problem } from "./ui";

/** Shown when the guard, not the owner, paused the agent. Only the owner can let it go on. */
export function Paused({ mandate }: { mandate: Mandate | undefined }) {
  const client = useQueryClient();
  const resume = useMutation({
    mutationFn: () => post(`/mandates/${mandate?.id}/resume`),
    onSuccess: () => client.invalidateQueries({ queryKey: ["mandates"] }),
  });
  if (mandate?.paused_by !== "GUARD") return null;
  return (
    <div className="need my-3">
      <strong>PayRekha paused the agent.</strong> It tried three times to pay in a way that an
      honest agent rarely does. Until you decide, even a correct bill is not paid.
      <div className="pt-3">
        <button
          className="button button-main"
          disabled={resume.isPending}
          onClick={() => resume.mutate()}
        >
          Let the agent go on
        </button>
      </div>
      <Problem error={resume.error} />
    </div>
  );
}
