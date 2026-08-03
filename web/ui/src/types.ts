export interface Baseline {
  key: string;
  label: string;
  value: number | null;
  scramble_auc: number | null;
  note: string | null;
}

export interface GameSummary {
  game_id: string;
  white: string;
  black: string;
  white_rating: number | null;
  black_rating: number | null;
  result: string;
  time_control: string;
  has_evals: boolean;
  source_carries_evals: boolean;
  entered_scramble: boolean;
  max_clock_swing: number;
  was_losing_and_saved: boolean | null;
}

export interface Position {
  ply: number;
  fen: string;
  played_uci: string | null;
  stm_clock: number | null;
  opp_clock: number | null;
  eval_cp: number | null;
}

export interface GameDetail {
  game_id: string;
  white: string;
  black: string;
  white_rating: number | null;
  black_rating: number | null;
  result: string;
  time_control: string;
  base_seconds: number;
  increment: number;
  has_evals: boolean;
  positions: Position[];
}

export interface Reply {
  uci: string;
  san: string;
  probability: number;
}

export interface Candidate {
  uci: string;
  san: string;
  eval_cp: number | null;
  mate: number | null;
  practical_score: number;
  trap_value: number;
  trap_ev: number;
  trap_mass: number;
  is_engine_top: boolean;
  replies: Reply[];
  reply_entropy: number;
  top_reply_probability: number;
}

export interface Analysis {
  fen: string;
  candidates: Candidate[];
  is_scramble: boolean;
  maia_clock_caveat: string | null;
}

export interface AnalysisRequest {
  fen: string;
  stm_rating: number;
  opp_rating: number;
  stm_clock: number;
  opp_clock: number;
  base_seconds: number;
  increment: number;
  ply: number;
}

export interface RunSummary {
  name: string;
  path: string;
  escapes: number;
  controls: number;
}

export interface RunPosition {
  fen: string;
  played_uci: string;
  stm_rating: number;
  opp_rating: number;
  stm_clock: number;
  opp_clock: number;
  base_seconds: number;
  increment: number;
  pressure: number;
  eval_cp: number;
  group: string;
  time_control: string;
  ply: number;
  game_id: number;
  clock_advantage: number;
  stratum: number | null;
}
