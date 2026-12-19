export interface DesigningPlaceholderProps {
  jobId: string;
}

/** Stands in for the live run until Phase 3 streams its progress. */
export function DesigningPlaceholder({ jobId }: DesigningPlaceholderProps): JSX.Element {
  return (
    <div className="designing" role="status">
      <p>
        Design started (job <code className="mono">{jobId}</code>). Live progress arrives in the next update.
      </p>
    </div>
  );
}
