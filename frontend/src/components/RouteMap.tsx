import L from "leaflet";
import { useEffect, useRef } from "react";
import { AnalyzedRoute, HeatmapFrame, RISK_COLORS } from "../types";

interface Props {
  routes: AnalyzedRoute[];
  selectedRouteId: string | null;
  onSelectRoute: (routeId: string) => void;
  origin?: { display_name: string; latitude: number; longitude: number };
  destination?: { display_name: string; latitude: number; longitude: number };
  heatmapFrame?: HeatmapFrame;
  heatmapMode: "risk" | "wind" | "precip";
  showHeatmap: boolean;
  showCheckpoints: boolean;
}

const windColor = (mph: number): [string, number] => {
  if (mph < 6) return ["#38bdf8", 0.16];
  if (mph < 12) return ["#2dd4bf", 0.24];
  if (mph < 18) return ["#a3e635", 0.30];
  if (mph < 25) return ["#facc15", 0.36];
  if (mph < 35) return ["#f97316", 0.44];
  return ["#ef4444", 0.52];
};

const precipColor = (inHr: number): [string, number] => {
  if (inHr <= 0.001) return ["#64748b", 0.08];
  if (inHr < 0.05) return ["#38bdf8", 0.28];
  if (inHr < 0.15) return ["#3b82f6", 0.38];
  if (inHr < 0.4) return ["#6366f1", 0.46];
  return ["#a855f7", 0.55];
};

const formatEta = (iso: string) => {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
};

export function RouteMap({
  routes,
  selectedRouteId,
  onSelectRoute,
  origin,
  destination,
  heatmapFrame,
  heatmapMode,
  showHeatmap,
  showCheckpoints,
}: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const routeLayerRef = useRef<L.LayerGroup | null>(null);
  const checkpointLayerRef = useRef<L.LayerGroup | null>(null);
  const heatLayerRef = useRef<L.LayerGroup | null>(null);
  const canvasRendererRef = useRef<L.Canvas | null>(null);

  // Initialize Leaflet map once with keyless Esri World Street Map tiles.
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: [39.5, -98.35],
      zoom: 4,
      zoomControl: true,
      preferCanvas: false,
    });
    L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
      { maxZoom: 18, attribution: "Tiles &copy; Esri" }
    ).addTo(map);

    // Keep heavy heatmap circles on a dedicated non-interactive canvas pane for 60 fps playback.
    const heatPane = map.createPane("heatmapPane");
    heatPane.style.zIndex = "350";
    heatPane.style.pointerEvents = "none";
    canvasRendererRef.current = L.canvas({ pane: "heatmapPane", padding: 0.5 });
    heatLayerRef.current = L.layerGroup().addTo(map);
    routeLayerRef.current = L.layerGroup().addTo(map);
    checkpointLayerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Draw all 3 route polylines + origin/destination markers.
  useEffect(() => {
    const map = mapRef.current;
    const group = routeLayerRef.current;
    if (!map || !group) return;
    group.clearLayers();

    if (routes.length === 0) return;

    const bounds = L.latLngBounds([]);

    // Draw non-selected routes first so the selected route sits crisply on top.
    const ordered = [...routes].sort((a, b) =>
      a.route_id === selectedRouteId ? 1 : b.route_id === selectedRouteId ? -1 : 0
    );

    ordered.forEach((rt) => {
      const isSelected = rt.route_id === selectedRouteId;
      const latlngs: [number, number][] = rt.geometry.coordinates.map(([lon, lat]) => [
        lat,
        lon,
      ]);
      latlngs.forEach((pt) => bounds.extend(pt));

      const color = rt.recommended
        ? "#10b981"
        : isSelected
          ? "#38bdf8"
          : "#64748b";

      const line = L.polyline(latlngs, {
        color,
        weight: isSelected ? 5 : 3,
        opacity: isSelected ? 0.95 : 0.45,
        dashArray: isSelected ? undefined : "6 6",
      });
      line.on("click", () => onSelectRoute(rt.route_id));
      line.bindTooltip(
        `<strong>${rt.label}</strong>${rt.recommended ? " ★" : ""}<br/>${rt.summary.distance_miles} mi · Avg risk ${rt.summary.avg_risk_score}/5`,
        { sticky: true }
      );
      line.addTo(group);
    });

    if (origin) {
      L.circleMarker([origin.latitude, origin.longitude], {
        radius: 8,
        color: "#0f172a",
        fillColor: "#38bdf8",
        fillOpacity: 1,
        weight: 2.5,
      })
        .bindPopup(`<strong>Origin:</strong> ${origin.display_name}`)
        .addTo(group);
    }

    if (destination) {
      L.circleMarker([destination.latitude, destination.longitude], {
        radius: 8,
        color: "#0f172a",
        fillColor: "#f43f5e",
        fillOpacity: 1,
        weight: 2.5,
      })
        .bindPopup(`<strong>Destination:</strong> ${destination.display_name}`)
        .addTo(group);
    }

    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [48, 48] });
    }
  }, [routes, selectedRouteId, origin, destination, onSelectRoute]);

  // Draw ETA-aligned checkpoints for the selected route.
  useEffect(() => {
    const group = checkpointLayerRef.current;
    if (!group) return;
    group.clearLayers();
    if (!showCheckpoints) return;

    const selected = routes.find((r) => r.route_id === selectedRouteId);
    if (!selected) return;

    selected.checkpoints.forEach((cp) => {
      const color = RISK_COLORS[cp.risk.score] ?? "#10b981";
      const marker = L.circleMarker([cp.latitude, cp.longitude], {
        radius: cp.risk.score >= 3 ? 7.5 : 5.5,
        color: "#0f172a",
        fillColor: color,
        fillOpacity: 0.95,
        weight: 1.5,
      });

      const ruleHtml = cp.risk.load_rule_applied
        ? `<div style="margin-top:4px;color:#fbbf24;font-weight:600;">⚠ ${cp.risk.load_rule_applied}</div>`
        : "";

      marker.bindPopup(
        `<div style="min-width:195px;font-size:12px;line-height:1.45;">
          <div style="font-weight:700;font-size:13px;margin-bottom:3px;">
            Mile ${cp.mile_marker} · <span style="color:${color}">${cp.risk.level}</span>
          </div>
          <div><strong>ETA:</strong> ${formatEta(cp.eta_iso)}</div>
          <div><strong>Temp:</strong> ${cp.weather.temperature_f}°F</div>
          <div><strong>Wind:</strong> ${cp.weather.wind_mph} mph (${cp.risk.wind_level})</div>
          <div><strong>Rain:</strong> ${cp.weather.rain_in_hr} in/hr (${cp.risk.rain_level})</div>
          <div><strong>Snow:</strong> ${cp.weather.snow_in_hr} in/hr (${cp.risk.snow_level})</div>
          ${ruleHtml}
        </div>`
      );
      marker.addTo(group);
    });
  }, [routes, selectedRouteId, showCheckpoints]);

  // Smooth Canvas-rendered weather heatmap layer updating instantaneously at 60 fps.
  useEffect(() => {
    const group = heatLayerRef.current;
    const renderer = canvasRendererRef.current;
    if (!group || !renderer) return;
    group.clearLayers();
    if (!showHeatmap || !heatmapFrame) return;

    heatmapFrame.points.forEach(([lat, lon, score, wind, rain, snow]) => {
      let color = RISK_COLORS[score] ?? "#10b981";
      let opacity = score === 1 ? 0.16 : score === 2 ? 0.26 : score === 3 ? 0.36 : 0.46;
      let radiusMeters = 32000 + score * 9000;

      if (heatmapMode === "wind") {
        [color, opacity] = windColor(wind);
        radiusMeters = 28000 + Math.min(wind, 55) * 900;
      } else if (heatmapMode === "precip") {
        const total = rain + snow;
        [color, opacity] = precipColor(total);
        radiusMeters = 26000 + Math.min(total, 1.5) * 30000;
      }

      L.circle([lat, lon], {
        pane: "heatmapPane",
        renderer,
        radius: radiusMeters,
        stroke: false,
        fillColor: color,
        fillOpacity: opacity,
        interactive: false,
      }).addTo(group);
    });
  }, [heatmapFrame, heatmapMode, showHeatmap]);

  return <div ref={containerRef} className="h-full w-full" />;
}
