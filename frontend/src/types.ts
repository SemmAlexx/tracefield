export type Source = {
  id: string;
  name: string;
  kind: string;
  versionId: string;
  version: number;
  digest: string;
  created: string;
  summary: { rows: number; cells: number; fields: string[]; tables: string[] };
};
export type Finding = {
  id: string;
  locator: string;
  field: string;
  rule: string;
  masked: string;
  matchLength: number;
  start: number;
  end: number;
};
export type Result = {
  sourceId: string;
  name: string;
  kind: string;
  version: number;
  versionId: string;
  digest: string;
  reused: boolean;
  summary: Source["summary"];
  findings: Finding[];
  change: {
    comparedWith: string | null;
    added: number;
    removed: number;
    retained: number;
  };
};
export type Run = {
  id: string;
  state: string;
  createdAt: string;
  finishedAt: string | null;
  ruleHash: string;
  sources: Source[];
  results: Result[];
  events: {
    sourceId: string;
    label: string;
    operation: string;
    durationMs: number;
    rows: number;
    findings: number;
    digest: string;
  }[];
  reason: string;
  counts: {
    scanned: number;
    reused: number;
    rows: number;
    cells: number;
    findings: number;
    readCells?: number;
  };
  evidenceHash?: string;
  durationMs?: number;
  cancelRequested?: boolean;
};
export type Review = {
  id: string;
  version: number;
  decision: string;
  note?: string;
  updated: string;
};
export type Workspace = {
  sources: Source[];
  runs: Run[];
  reviews: Record<string, Review>;
  contract: {
    version: string;
    hash: string;
    rules: { id: string; label: string; description: string }[];
  };
  runtime: { python: string; database: string; scope: string };
};
export type Archive = {
  readOnly: true;
  defaultRunId: string;
  workspace: Workspace;
  curation: { scope: string; actualNativeEvidence: boolean };
};
