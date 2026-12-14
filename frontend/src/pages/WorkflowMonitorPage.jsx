import { workflowMonitorStages } from "../data/mockData";

export default function WorkflowMonitorPage() {
  return (
    <section className="content-card">
      <h2>Workflow Monitor</h2>
      <p className="muted">Order processing lifecycle and execution stages.</p>
      <div className="workflow-list">
        {workflowMonitorStages.map(([title, description, status], i) => (
          <div className="workflow-step" key={title}>
            <div className="step-number">{i + 1}</div>
            <div className="step-info">
              <strong>{title}</strong>
              <span>{description}</span>
            </div>
            <span className={`status ${status === "Active" ? "processing" : "pending"}`}>
              {status}
            </span>
          </div>
        ))}
      </div>
      <p className="demo-note">
        Workflow stages are currently illustrative. Live AWS execution monitoring will be connected
        after deployment.
      </p>
    </section>
  );
}
