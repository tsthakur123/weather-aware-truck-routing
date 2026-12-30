export type RiskLevel = "Low" | "Moderate" | "High" | "Severe" | "No Travel";

export interface CheckpointWeather {
  time: string | null;
  temperature_f: number;
  rain_in_hr: number;
  snow_in_hr: number;
  wind_mph: number;
}

export interface CheckpointRisk {
  score: number;
  level: RiskLevel;
  wind_level: RiskLevel;
  rain_level: RiskLevel;
  snow_level: RiskLevel;
  load_rule_applied: string | null;
}

export interface Checkpoint {
  index: number;
  latitude: number;
  longitude: number;
  mile_marker: number;
  eta_minutes: number;
  eta_iso: string;
  weather: CheckpointWeather;
  risk: CheckpointRisk;
}

export interface RouteSummary {
  distance_miles: number;
  duration_minutes: number;
  avg_risk_score: number;
  max_risk_score: number;
  max_risk_level: RiskLevel;
  low_miles: number;
  moderate_miles: number;
  high_miles: number;
  severe_miles: number;
  no_travel_miles: number;
  load_rules_triggered: string[];
}

export interface AnalyzedRoute {
  route_id: string;
  label: string;
  rank: number;
  recommended: boolean;
  recommendation_reason: string;
  summary: RouteSummary;
  geometry: {
    type: "LineString";
    coordinates: [number, number][];
  };
  checkpoints: Checkpoint[];
}

export interface HeatmapFrame {
  hour_offset: number;
  timestamp: string;
  /** [lat, lon, risk_score_1_to_5, wind_mph, rain_in_hr, snow_in_hr] */
  points: [number, number, number, number, number, number][];
}

export interface AnalyzeResponse {
  query: {
    origin: { query: string; display_name: string; latitude: number; longitude: number };
    destination: { query: string; display_name: string; latitude: number; longitude: number };
    departure_time: string;
    load_weight_lb: number;
    sample_interval_miles: number;
  };
  recommended_route_id: string;
  routes: AnalyzedRoute[];
  heatmap_frames: HeatmapFrame[];
  meta: {
    external_api_calls: { geocoding: number; routing: number; weather: number };
    total_external_calls: number;
    response_time_ms: number;
  };
}

export const RISK_COLORS: Record<number, string> = {
  1: "#10b981", // Low - emerald
  2: "#facc15", // Moderate - yellow
  3: "#f97316", // High - orange
  4: "#ef4444", // Severe - red
  5: "#a855f7", // No Travel - purple
};

export const RISK_BADGE_CLASSES: Record<RiskLevel, string> = {
  Low: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
  Moderate: "bg-yellow-500/20 text-yellow-200 border-yellow-500/40",
  High: "bg-orange-500/20 text-orange-300 border-orange-500/40",
  Severe: "bg-red-500/20 text-red-300 border-red-500/40",
  "No Travel": "bg-purple-500/20 text-purple-200 border-purple-500/40",
};
