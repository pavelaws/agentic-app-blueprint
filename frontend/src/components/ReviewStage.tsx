import { useState } from "react";
import { api, type Review } from "../api";

// Confidence bar with the approval threshold drawn as a line. Values under it need a human.
function Confidence({ value, threshold }: { value: number; threshold: number }) {
  const low = value < threshold;
  return (
    <div className={`confidence ${low ? "confidence--low" : ""}`}>
      <div
        className="confidence__track"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={1}
        aria-valuenow={value}
        aria-label={`Confidence ${Math.round(value * 100)} percent`}
      >
        <div className="confidence__fill" style={{ width: `${value * 100}%` }} />
        <div className="confidence__threshold" style={{ left: `${threshold * 100}%` }} />
      </div>
      <span className="confidence__value">{Math.round(value * 100)}</span>
    </div>
  );
}

export function ReviewStage({ sessionId, review, onSubmitted }: {
  sessionId: string;
  review: Review;
  onSubmitted: () => void;
}) {
  const flagged = new Map(review.review_items.map((r) => [r.target, r.reasons]));
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Flagged rows first, so attention goes where the model was unsure.
  const rows = [...review.mappings].sort(
    (a, b) => Number(flagged.has(b.target)) - Number(flagged.has(a.target)),
  );
  const unresolved = [...flagged.keys()].filter((t) => {
    const m = review.mappings.find((x) => x.target === t);
    return !(edits[t]?.trim() || (m?.value !== null && m?.value !== ""));
  });

  async function decide(approved: boolean) {
    setBusy(true);
    setError(null);
    try {
      const cleanEdits = Object.fromEntries(Object.entries(edits).filter(([, v]) => v.trim() !== ""));
      await api.review(sessionId, approved, cleanEdits, comment);
      onSubmitted();
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <section className="stage">
      <h2 className="stage__title">Check the values before the report is built</h2>
      <p className="stage__lead">
        {flagged.size === 0
          ? "Nothing was flagged. Confirm the values to build the report."
          : `${flagged.size} ${flagged.size === 1 ? "value needs" : "values need"} your attention. Values below the line on the confidence bar were not trusted automatically.`}
      </p>

      {review.issues.length > 0 && (
        <ul className="notice notice--warn">
          {review.issues.map((issue) => (
            <li key={issue}>{issue}</li>
          ))}
        </ul>
      )}

      <div className="table-wrap">
        <table className="review">
          <thead>
            <tr>
              <th scope="col">Field</th>
              <th scope="col">Value</th>
              <th scope="col">Taken from</th>
              <th scope="col">Confidence</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((m) => {
              const reasons = flagged.get(m.target);
              const current = m.value === null ? "" : String(m.value);
              return (
                <tr key={m.target} className={reasons ? "review__row--flagged" : undefined}>
                  <th scope="row">
                    <span className="field-name">{m.target.replace(/_/g, " ")}</span>
                    {reasons && <span className="field-reason">{reasons.join(", ")}</span>}
                  </th>
                  <td>
                    <input
                      className="value-input"
                      aria-label={`Value for ${m.target}`}
                      value={edits[m.target] ?? current}
                      placeholder={reasons ? "Enter a value" : undefined}
                      onChange={(e) => setEdits({ ...edits, [m.target]: e.target.value })}
                    />
                  </td>
                  <td className="source">{m.source ?? "No source found"}</td>
                  <td>
                    <Confidence value={m.confidence} threshold={review.confidence_threshold} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <label className="comment">
        <span>Comment for the audit trail</span>
        <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={2} />
      </label>

      {error && (
        <p className="notice notice--error" role="alert">
          {error}
        </p>
      )}

      <div className="actions">
        <button
          className="button button--primary"
          disabled={busy || unresolved.length > 0}
          onClick={() => decide(true)}
        >
          Approve and build report
        </button>
        <button className="button button--quiet" disabled={busy} onClick={() => decide(false)}>
          Reject run
        </button>
        {unresolved.length > 0 && (
          <span className="hint">Fill in {unresolved.map((t) => t.replace(/_/g, " ")).join(", ")} to approve.</span>
        )}
      </div>
    </section>
  );
}
