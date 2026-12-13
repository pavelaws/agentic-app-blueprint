import { useState } from "react";
import { api, type Application } from "../api";

const formatList = (formats: string[]) => {
  const dotted = formats.map((f) => `.${f}`);
  return dotted.length > 1 ? `${dotted.slice(0, -1).join(", ")} or ${dotted.at(-1)}` : dotted[0];
};

export function UploadStage({
  app,
  onStarted,
}: {
  app: Application;
  onStarted: (sessionId: string) => void;
}) {
  const [files, setFiles] = useState<Record<string, File>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const missing = app.inputs.filter((i) => i.required && !files[i.id]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { session_id } = await api.start(app.id, files);
      onStarted(session_id);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="stage" onSubmit={submit}>
      <h2 className="stage__title">Add your files</h2>
      <p className="stage__lead">{app.description}</p>

      <div className="drops">
        {app.inputs.map((input) => {
          const file = files[input.id];
          const accept = input.formats.map((f) => `.${f}`).join(",");
          return (
            <label key={input.id} className={`drop ${file ? "drop--filled" : ""}`}>
              <span className="drop__name">
                {input.label}
                {!input.required && <span className="drop__optional"> (optional)</span>}
              </span>
              <span className="drop__file">{file ? file.name : `Choose a ${formatList(input.formats)} file`}</span>
              <input
                type="file"
                accept={accept}
                required={input.required}
                onChange={(e) => {
                  const chosen = e.target.files?.[0];
                  setFiles((prev) => {
                    const next = { ...prev };
                    if (chosen) next[input.id] = chosen;
                    else delete next[input.id];
                    return next;
                  });
                }}
              />
            </label>
          );
        })}
      </div>

      {error && (
        <p className="notice notice--error" role="alert">
          {error}
        </p>
      )}

      <div className="actions">
        <button className="button button--primary" type="submit" disabled={busy || missing.length > 0}>
          {busy ? "Starting report" : "Start report"}
        </button>
        {missing.length > 0 && (
          <span className="hint">Still needed: {missing.map((m) => m.label.toLowerCase()).join(", ")}</span>
        )}
      </div>
    </form>
  );
}
