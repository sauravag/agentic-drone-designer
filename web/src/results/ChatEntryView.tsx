/**
 * One saved chat message. Every string is the server's, shown as text: a question or answer keeps its line breaks,
 * and markup in it shows as its characters. The what-if table, warnings, rounds line and proposal come formatted.
 */
import type { ChatEntry, ChatProposal } from "../api/types";
import { AgentLine } from "../thread/Thread";
import { REVIEW_LATER, WHAT_IFS_CAPTION } from "./chatCopy";
import { DataTableView } from "./DataTableView";

const AGENT_ROLE = "agent";

function ProposalNote({ proposal }: { proposal: ChatProposal }) {
  return (
    <div className="chat-proposal">
      <p>{proposal.text}</p>
      <p className="chat-meta">{REVIEW_LATER}</p>
    </div>
  );
}

export function ChatEntryView({ entry }: { entry: ChatEntry }) {
  if (entry.role !== AGENT_ROLE) return <p className="chat-designer">{entry.text}</p>;
  return (
    <AgentLine>
      <p className="chat-agent-text">{entry.text}</p>
      {entry.what_ifs !== null && <DataTableView table={entry.what_ifs} caption={WHAT_IFS_CAPTION} />}
      {entry.stray_text !== null && <p className="chat-warning">{entry.stray_text}</p>}
      {entry.rounds_text !== null && <p className="chat-meta">{entry.rounds_text}</p>}
      {entry.proposal !== null && <ProposalNote proposal={entry.proposal} />}
    </AgentLine>
  );
}
