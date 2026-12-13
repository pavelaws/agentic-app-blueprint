// The workflow as a sequence, read straight from the application manifest.

export type StepState = "waiting" | "active" | "done" | "paused" | "failed";

// Plain-language names for built-in nodes. Unknown nodes fall back to a readable form.
const LABELS: Record<string, string> = {
  ingest: "Read files",
  extract: "Extract facts",
  discover_template: "Read template",
  semantic_mapping: "Match data to fields",
  validate: "Check values",
  human_review: "Your review",
  generate: "Build report",
  persist: "Save record",
};

export const stepLabel = (node: string) =>
  LABELS[node] ?? node.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

const STATE_TEXT: Record<StepState, string> = {
  waiting: "Not started",
  active: "In progress",
  done: "Done",
  paused: "Waiting for you",
  failed: "Failed",
};

export function Steps({ nodes, states }: { nodes: string[]; states: Record<string, StepState> }) {
  return (
    <ol className="steps" aria-label="Workflow progress">
      {nodes.map((node, i) => {
        const state = states[node] ?? "waiting";
        return (
          <li key={node} className={`step step--${state}`} aria-current={state === "active" ? "step" : undefined}>
            <span className="step__index">{i + 1}</span>
            <span className="step__label">{stepLabel(node)}</span>
            <span className="visually-hidden">{STATE_TEXT[state]}</span>
          </li>
        );
      })}
    </ol>
  );
}
