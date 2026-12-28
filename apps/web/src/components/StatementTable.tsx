import { inr, when } from "../lib/format";
import type { Row } from "../lib/statement";
import { Status } from "./ui";

export function StatementTable({ rows, pick }: { rows: Row[]; pick: (id: string) => void }) {
  return (
    <table className="statement">
      <thead>
        <tr>
          <th className="late">Time</th>
          <th>Details</th>
          <th className="n">Amount</th>
          <th>Status</th>
          <th className="n">Balance</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.key}>
            <td className="late">{when(row.at)}</td>
            <td className="wrap">
              {row.paymentId ? (
                <button type="button" onClick={() => pick(row.paymentId ?? "")}>
                  {row.title}
                </button>
              ) : (
                row.title
              )}
              <small>{row.item}</small>
            </td>
            <td className="n">{inr(row.amount)}</td>
            <td>
              <Status value={row.status} />
            </td>
            <td className="n">{inr(row.balance)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
