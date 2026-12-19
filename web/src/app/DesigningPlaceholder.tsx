import { useEffect, useRef } from "react";

export interface DesigningPlaceholderProps {
  jobId: string;
}

/**
 * Stands in for the live run until Phase 3 streams its progress. Its heading takes the focus on mount: the Design
 * button that had it is gone, so the start is announced and Tab carries on from here.
 */
export function DesigningPlaceholder({ jobId }: DesigningPlaceholderProps): JSX.Element {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus();
  }, []);
  return (
    <div className="designing" role="status">
      <h2 ref={heading} tabIndex={-1}>Designing</h2>
      <p>
        Design started (job <code className="mono">{jobId}</code>). Live progress arrives in the next update.
      </p>
    </div>
  );
}
