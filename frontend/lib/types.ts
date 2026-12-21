export type Lang = "he" | "en";
export type Catalog = Record<string, string>;

export type DecisionType = "approve" | "edit" | "reject" | "select" | "cancel" | "answer";

export type Decision = {
  type: DecisionType;
  args?: Record<string, unknown>;
  value?: string;
  job_id?: string;
};

export type JobCard = {
  job_id?: string;
  title?: string;
  company?: string;
  url?: string;
  score?: number;
  origin?: "rag" | "tavily" | "web" | "board";
};

export type ActionCard = {
  tool?: string;
  preview?: string;
  args?: Record<string, unknown>;
};

export type Pending = {
  type?: string;
  question?: string;
  jobs?: JobCard[];
  preview?: boolean;
  actions?: ActionCard[];
  issues?: string[];
  allowed_decisions?: DecisionType[];
};

export type ChatMessage = { role: "user" | "assistant"; content: string };

export type ThreadState = {
  thread_id: string;
  status: string;
  pending: Pending | null;
  messages: ChatMessage[];
  answer: string;
};

export type AuditRow = {
  tool_name: string;
  outcome: string;
  thread_id?: string;
  ts?: string;
};

export type SavedThread = {
  thread_id: string;
  title: string;
  updated_at: string;
  pending?: string;
};

export type InboxItem = {
  thread_id: string;
  title: string;
  pending?: Pending | null;
};

export type InboxProposal = {
  proposal_key: string;
  kind: string;
  job_id: string;
  company: string;
  title: string;
  summary: string;
  draft_trigger?: boolean;
};

export type Inbox = {
  waiting: InboxItem[];
  stale_applications: ApplicationRow[];
  proposals: InboxProposal[];
};

export type MemoryFactRow = {
  memory_key: string;
  kind: string;
  content: string;
  domain?: string;
};

export type MemoryConflict = {
  memory_key: string;
  old_content: string;
  new_content: string;
};

export type ThreadList = {
  profile_id: string;
  threads: SavedThread[];
};

export type Usage = {
  cost_usd: number;
  model_calls: number;
  run_count: number;
};

export type ApplicationRow = {
  job_id: string;
  company: string;
  title: string;
  status: string;
  draft_ref?: string | null;
  updated_at?: string;
};

export type StreamEvent = { event: string; data: Record<string, unknown> };
