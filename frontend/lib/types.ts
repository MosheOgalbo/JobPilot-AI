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

export type StreamEvent = { event: string; data: Record<string, unknown> };
