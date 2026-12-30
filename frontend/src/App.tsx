import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  CloudRain,
  Layers,
  Loader2,
  Navigation,
  Pause,
  Play,
  Route,
  Truck,
  Wind,
} from "lucide-react";
import { FormEvent, useEffect, useMemo, useState } from "react";
import { RouteMap } from "./components/RouteMap";
import { AnalyzeResponse, RISK_BADGE_CLASSES, RISK_COLORS } from "./types";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "";

const PRESETS = [
  { label: "Portland → Boise (Storm)", origin: "Portland, OR", destination: "Boise, ID", weight: 42000 },
  { label: "SF → Seattle (Rain/Wind)", origin: "San Francisco, CA", destination: "Seattle, WA", weight: 38000 },
  { label: "Seattle → Salt Lake", origin: "Seattle, WA", destination: "Salt Lake City, UT", weight: 35000 },
];

const formatDuration = (minutes: number) => {
  const h = Math.floor(minutes / 60);
  const m = Math.round(minutes % 60);
  return h > 0 ? `${h}h ${m}m` : `${m}m`;
};

const defaultDepartureLocal = () => {
  const d = new Date(Date.now() + 60 * 60 * 1000);
  d.setMinutes(0, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`;
};

export default function App() {
  const [origin, setOrigin] = useState("Portland, OR");
  const [destination, setDestination] = useState("Boise, ID");
  const [departure, setDeparture] = useState(defaultDepartureLocal);
  const [loadWeight, setLoadWeight] = useState(42000);
  const [intervalMiles, setIntervalMiles] = useState<10 | 25 | 50>(25);

  const [data, setData] = useState<AnalyzeResponse | null>(null);
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [hourOffset, setHourOffset] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [showHeatmap, setShowHeatmap] = useState(true);
  const [showCheckpoints, setShowCheckpoints] = useState(true);
  const [heatmapMode, setHeatmapMode] = useState<"risk" | "wind" | "precip">("wind");

  const maxHour = data ? Math.max(0, data.heatmap_frames.length - 1) : 48;
  const currentFrame = data?.heatmap_frames[Math.min(hourOffset, maxHour)];
  const frameStats = useMemo(() => {
    if (!currentFrame?.points.length) return { maxWind: 0, maxPrecip: 0 };
    let maxWind = 0;
    let maxPrecip = 0;
    for (const [, , , wind, rain, snow] of currentFrame.points) {
      if (wind > maxWind) maxWind = wind;
      const p = rain + snow;
      if (p > maxPrecip) maxPrecip = p;
    }
    return { maxWind: Math.round(maxWind * 10) / 10, maxPrecip: Math.round(maxPrecip * 100) / 100 };
  }, [currentFrame]);

  useEffect(() => {
    if (!playing || !data) return;
    const id = window.setInterval(() => {
      setHourOffset((prev) => (prev >= maxHour ? 0 : prev + 1));
    }, 350);
    return () => window.clearInterval(id);
  }, [playing, data, maxHour]);

  const runAnalysis = async (
    o = origin,
    d = destination,
    w = loadWeight,
    step = intervalMiles,
    dep = departure
  ) => {
    setLoading(true);
    setError(null);
    setPlaying(false);
    try {
      const isoDep = new Date(dep).toISOString();
      const res = await fetch(`${API_BASE}/api/v1/routes/analyze/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          origin: o,
          destination: d,
          departure_time: isoDep,
          load_weight_lb: w,
          sample_interval_miles: step,
        }),
      });
      const payload = await res.json();
      if (!res.ok) {
        setError(payload.error || "Unable to analyze routes.");
        return;
      }
      setData(payload);
      setSelectedRouteId(payload.recommended_route_id);
      setHourOffset(0);
    } catch (err) {
      setError(`Network error: ${String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void runAnalysis();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void runAnalysis();
  };

  const weightAlert = useMemo(() => {
    if (loadWeight > 40000) return "Heavy (>40k lb): 35–44 mph wind escalates to Severe";
    if (loadWeight > 30000) return "Medium-Heavy (>30k lb): 45–54 mph wind escalates to No Travel";
    return null;
  }, [loadWeight]);

  return (
    <div className="flex h-screen w-screen flex-col md:flex-row overflow-hidden bg-slate-950 text-slate-100">
      {/* Left Dispatch Sidebar */}
      <aside className="flex w-full md:w-[390px] shrink-0 flex-col border-b md:border-b-0 md:border-r border-slate-800 bg-slate-900/95 overflow-y-auto">
        <div className="border-b border-slate-800 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500/20 text-emerald-400">
              <Truck className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold leading-tight tracking-tight">
                Weather-Aware Routing
              </h1>
              <p className="text-xs text-slate-400">
                Spotter AI · 3-Route Safety &amp; Forecast Console
              </p>
            </div>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3 border-b border-slate-800 p-4">
          <div className="grid grid-cols-2 gap-2.5">
            <label className="block text-xs text-slate-300">
              Origin
              <input
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none"
                value={origin}
                onChange={(e) => setOrigin(e.target.value)}
                placeholder="Chicago, IL"
                required
              />
            </label>
            <label className="block text-xs text-slate-300">
              Destination
              <input
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none"
                value={destination}
                onChange={(e) => setDestination(e.target.value)}
                placeholder="Denver, CO"
                required
              />
            </label>
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <label className="block text-xs text-slate-300">
              Departure
              <input
                type="datetime-local"
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-2 text-xs text-white focus:border-emerald-500 focus:outline-none"
                value={departure}
                onChange={(e) => setDeparture(e.target.value)}
                required
              />
            </label>
            <label className="block text-xs text-slate-300">
              Load Weight (lb)
              <input
                type="number"
                min={0}
                max={120000}
                step={1000}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-sm text-white focus:border-emerald-500 focus:outline-none"
                value={loadWeight}
                onChange={(e) => setLoadWeight(Number(e.target.value))}
                required
              />
            </label>
          </div>

          {weightAlert && (
            <div className="flex items-center gap-1.5 rounded-md border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-200">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>{weightAlert}</span>
            </div>
          )}

          <div className="flex items-center justify-between gap-2">
            <span className="text-xs text-slate-400">Sample every</span>
            <div className="flex gap-1">
              {([10, 25, 50] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setIntervalMiles(m)}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                    intervalMiles === m
                      ? "bg-emerald-500 text-slate-950"
                      : "border border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-500"
                  }`}
                >
                  {m} mi
                </button>
              ))}
            </div>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-500 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-60"
          >
            {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Navigation className="h-4 w-4" />}
            {loading ? "Analyzing 3 Routes & Weather..." : "Analyze Safest Route"}
          </button>

          <div className="flex flex-wrap gap-1.5 pt-1">
            {PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => {
                  setOrigin(p.origin);
                  setDestination(p.destination);
                  setLoadWeight(p.weight);
                  void runAnalysis(p.origin, p.destination, p.weight, intervalMiles, departure);
                }}
                className="rounded-full border border-slate-700 px-2.5 py-0.5 text-[11px] text-slate-300 hover:border-emerald-500/60 hover:text-emerald-300"
              >
                {p.label}
              </button>
            ))}
          </div>
        </form>

        {error && (
          <div className="m-4 rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-200">
            {error}
          </div>
        )}

        {/* Ranked Route Cards */}
        <div className="flex-1 space-y-2.5 p-4">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span className="font-semibold uppercase tracking-wider">Route Options</span>
            {data && (
              <span className="font-mono text-[11px]">
                {data.meta.response_time_ms} ms · {data.meta.total_external_calls} calls
              </span>
            )}
          </div>

          {data?.routes.map((rt) => {
            const isSelected = rt.route_id === selectedRouteId;
            const s = rt.summary;
            const total = Math.max(1, s.distance_miles);
            return (
              <button
                key={rt.route_id}
                type="button"
                onClick={() => setSelectedRouteId(rt.route_id)}
                className={`w-full rounded-xl border p-3.5 text-left transition ${
                  isSelected
                    ? "border-emerald-500 bg-slate-800/90 shadow-lg shadow-emerald-500/10"
                    : "border-slate-800 bg-slate-950/70 hover:border-slate-600"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-1.5">
                      <span className="text-sm font-bold text-white">{rt.label}</span>
                      {rt.recommended && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-bold uppercase text-emerald-300">
                          <CheckCircle2 className="h-3 w-3" /> Best
                        </span>
                      )}
                    </div>
                    <div className="mt-1 flex items-center gap-3 text-xs text-slate-400">
                      <span className="inline-flex items-center gap-1">
                        <Route className="h-3.5 w-3.5" /> {s.distance_miles} mi
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <Clock className="h-3.5 w-3.5" /> {formatDuration(s.duration_minutes)}
                      </span>
                    </div>
                  </div>
                  <span
                    className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold ${
                      RISK_BADGE_CLASSES[s.max_risk_level]
                    }`}
                  >
                    {s.max_risk_level}
                  </span>
                </div>

                {/* Risk breakdown bar */}
                <div className="mt-3 flex h-2 w-full overflow-hidden rounded-full bg-slate-800">
                  {[
                    [s.low_miles, RISK_COLORS[1]],
                    [s.moderate_miles, RISK_COLORS[2]],
                    [s.high_miles, RISK_COLORS[3]],
                    [s.severe_miles, RISK_COLORS[4]],
                    [s.no_travel_miles, RISK_COLORS[5]],
                  ].map(([mi, col], idx) =>
                    Number(mi) > 0 ? (
                      <div
                        key={idx}
                        style={{
                          width: `${(Number(mi) / total) * 100}%`,
                          backgroundColor: String(col),
                        }}
                      />
                    ) : null
                  )}
                </div>

                <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-slate-400">
                  <span>Avg risk: <strong className="text-slate-200">{s.avg_risk_score}/5</strong></span>
                  <span>No Travel: <strong className="text-purple-300">{s.no_travel_miles} mi</strong></span>
                  <span>Severe: <strong className="text-red-300">{s.severe_miles} mi</strong></span>
                  <span>High: <strong className="text-orange-300">{s.high_miles} mi</strong></span>
                </div>
              </button>
            );
          })}
        </div>
      </aside>

      {/* Full-Bleed Map + Floating 0-48 hr Heatmap Slider */}
      <main className="relative flex-1 min-h-[360px]">
        <RouteMap
          routes={data?.routes ?? []}
          selectedRouteId={selectedRouteId}
          onSelectRoute={setSelectedRouteId}
          origin={data?.query.origin}
          destination={data?.query.destination}
          heatmapFrame={currentFrame}
          heatmapMode={heatmapMode}
          showHeatmap={showHeatmap}
          showCheckpoints={showCheckpoints}
        />

        {/* Top-right layer toggles */}
        <div className="absolute right-4 top-4 z-[1000] flex gap-2">
          <button
            type="button"
            onClick={() => setShowHeatmap((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium backdrop-blur transition ${
              showHeatmap
                ? "border-emerald-500/60 bg-slate-900/90 text-emerald-300"
                : "border-slate-700 bg-slate-900/75 text-slate-300"
            }`}
          >
            <CloudRain className="h-3.5 w-3.5" /> Heatmap
          </button>
          <button
            type="button"
            onClick={() => setShowCheckpoints((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium backdrop-blur transition ${
              showCheckpoints
                ? "border-emerald-500/60 bg-slate-900/90 text-emerald-300"
                : "border-slate-700 bg-slate-900/75 text-slate-300"
            }`}
          >
            <Layers className="h-3.5 w-3.5" /> Checkpoints
          </button>
        </div>

        {/* Bottom Floating 0–48 hr Forecast Slider */}
        {data && (
          <div className="absolute bottom-5 left-1/2 z-[1000] w-[min(92%,680px)] -translate-x-1/2 rounded-2xl border border-slate-700/80 bg-slate-900/92 px-4 py-3 shadow-2xl backdrop-blur">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setPlaying((p) => !p)}
                  className="flex h-7 w-7 items-center justify-center rounded-full bg-emerald-500 text-slate-950 hover:bg-emerald-400"
                  aria-label={playing ? "Pause forecast playback" : "Play forecast playback"}
                >
                  {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5 ml-0.5" />}
                </button>
                <span className="inline-flex items-center gap-1 font-semibold text-white">
                  <Wind className="h-3.5 w-3.5 text-emerald-400" />
                  +{hourOffset}h Forecast
                </span>
                <span className="font-mono text-slate-400">
                  {currentFrame?.timestamp?.replace("T", " ")} UTC
                </span>
                <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-200">
                  Max {frameStats.maxWind} mph · {frameStats.maxPrecip} in/hr
                </span>
              </div>

              <div className="flex items-center gap-1">
                {(["risk", "wind", "precip"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => setHeatmapMode(m)}
                    className={`rounded-md px-2 py-0.5 text-[11px] font-medium capitalize transition ${
                      heatmapMode === m
                        ? "bg-emerald-500 text-slate-950"
                        : "border border-slate-700 text-slate-300 hover:border-slate-500"
                    }`}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>

            {heatmapMode === "risk" && (
              <div className="mt-1.5 flex flex-wrap items-center gap-3 text-[10px] text-slate-400">
                {(["Low", "Moderate", "High", "Severe", "No Travel"] as const).map((lvl, idx) => (
                  <span key={lvl} className="inline-flex items-center gap-1">
                    <span
                      className="h-2 w-2 rounded-full"
                      style={{ backgroundColor: RISK_COLORS[idx + 1] }}
                    />
                    {lvl}
                  </span>
                ))}
              </div>
            )}

            <input
              type="range"
              min={0}
              max={maxHour}
              value={hourOffset}
              onChange={(e) => {
                setPlaying(false);
                setHourOffset(Number(e.target.value));
              }}
              className="mt-2.5 w-full accent-emerald-500"
            />
          </div>
        )}
      </main>
    </div>
  );
}
