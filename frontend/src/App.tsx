import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Application, type Session, type WorkflowEvent } from "./api";
import { ReviewStage } from "./components/ReviewStage";
import { Steps, stepLabel, type StepState } from "./components/Steps";
import { UploadStage } from "./components/UploadStage";

export default function App() {
  const [user, setUser] = useState<string>("");
  const [apps, setApps] = useState<Application[]>([]);
  const [appId, setAppId] = useState<string>("");
  const [loadError, setLoadError] = useState<string | null>(null);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [steps, setSteps] = useState<Record<string, StepState>>({});
  const source = useRef<EventSource | null>(null);

  useEffect(() => {
    Promise.all([api.me(), api.applications()])
      .then(([me, list]) => {
        setUser(me.user);
        setApps(list);
        setAppId(list[0]?.id ?? "");
      })
      .catch((err: Error) => setLoadError(err.message));
  }, []);

  const app = apps.find((a) => a.id === appId);

  const follow = useCallback((id: string) => {
    source.current?.close();
    const es = api.events(id);
    source.current = es;
    es.onmessage = (msg) => {
      const event: WorkflowEvent = JSON.parse(msg.data);
      if (event.node) {
        const next: StepState | undefined = {
          node_started: "active" as const,
          node_completed: "done" as const,
          awaiting_review: "paused" as const,
          node_failed: "failed" as const,
        }[event.type];
        if (next) setSteps((prev) => ({ ...prev, [event.node!]: next }));
      }
      if (event.type === "status") {
        es.close();
        api.session(id).then(setSession);
      }
    };
    // The stream ends when the run pauses or finishes; fetch the final state either way.
    es.onerror = () => {
      es.close();
      api.session(id).then(setSession).catch(() => undefined);
    };
  }, []);

  useEffect(() => () => source.current?.close(), []);

  function start(id: string) {
    setSessionId(id);
    setSession(null);
    setSteps({});
    follow(id);
  }

  function resumed() {
    if (!sessionId) return;
    setSession(null);
    follow(sessionId);
  }

  function reset() {
    source.current?.close();
    setSessionId(null);
    setSession(null);
    setSteps({});
  }

  const status = session?.status ?? (sessionId ? "running" : null);
  const activeNode = app?.workflow.find((n) => steps[n] === "active");

  return (
    <div className="shell">
      <header className="masthead">
        <div className="masthead__title">
          <h1>{app?.name ?? "Agentic application"}</h1>
          {app && <span className="masthead__version">version {app.version}</span>}
        </div>
        <div className="masthead__meta">
          {apps.length > 1 && (
            <label className="app-picker">
              <span className="visually-hidden">Application</span>
              <select value={appId} onChange={(e) => { setAppId(e.target.value); reset(); }} disabled={!!sessionId}>
                {apps.map((a) => (
                  <option key={a.id} value={a.id}>{a.name}</option>
                ))}
              </select>
            </label>
          )}
          {user && <span className="masthead__user">{user}</span>}
        </div>
      </header>

      {loadError && (
        <p className="notice notice--error shell__notice" role="alert">
          Could not load applications. {loadError}
        </p>
      )}

      {app && (
        <div className="workspace">
          <aside className="rail">
            <Steps nodes={app.workflow} states={steps} />
          </aside>

          <main className="sheet">
            {!sessionId && <UploadStage app={app} onStarted={start} />}

            {status === "running" && (
              <section className="stage" aria-live="polite">
                <h2 className="stage__title">Working on your report</h2>
                <p className="stage__lead">
                  {activeNode ? `${stepLabel(activeNode)}.` : "Starting."} You can leave this page; the
                  run continues and waits for you at review.
                </p>
              </section>
            )}

            {status === "awaiting_review" && session?.review && sessionId && (
              <ReviewStage sessionId={sessionId} review={session.review} onSubmitted={resumed} />
            )}

            {status === "completed" && sessionId && (
              <section className="stage">
                <h2 className="stage__title">Your report is ready</h2>
                <p className="stage__lead">
                  Built from the approved values only. Every prompt, value and decision is kept in the audit trail.
                </p>
                <div className="actions">
                  <a className="button button--primary" href={api.outputUrl(sessionId)}>Download report</a>
                  <button className="button button--quiet" onClick={reset}>Start another report</button>
                </div>
              </section>
            )}

            {status === "rejected" && (
              <section className="stage">
                <h2 className="stage__title">Run rejected</h2>
                <p className="stage__lead">No report was built. Your decision is recorded in the audit trail.</p>
                <div className="actions">
                  <button className="button button--primary" onClick={reset}>Start another report</button>
                </div>
              </section>
            )}

            {status === "failed" && (
              <section className="stage">
                <h2 className="stage__title">The run stopped</h2>
                <p className="notice notice--error" role="alert">{session?.error}</p>
                <p className="stage__lead">Check the files match the expected formats, then start again.</p>
                <div className="actions">
                  <button className="button button--primary" onClick={reset}>Start again</button>
                </div>
              </section>
            )}
          </main>
        </div>
      )}
    </div>
  );
}
