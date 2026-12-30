# Weather-Aware Truck Routing (Spotter Labs Full Stack Assessment)

**Live Demo:** https://weather-aware-truck-routing-rouge-beta.vercel.app/

A fast, cab-friendly **React + TypeScript + Django REST Framework** web app that helps truck drivers choose the safest route among **3 drivable route options** based on **ETA-aligned forecast weather**, **load weight**, and **travel time** — complete with a smooth **Canvas-rendered weather heatmap** and **0–48 hour forecast playback slider**.

## Architecture
- **Backend (`backend/`):** Django `6.1` + DRF + `django-cors-headers` + `gunicorn` + `whitenoise`
  - **Offline US Geocoder:** `29,738` US cities bundled in `data/us_cities.json` (`0` runtime geocoding calls) with SHA-1-cached Nominatim fallback.
  - **3-Route Generator (OSRM):** Queries `alternatives=3` and automatically synthesizes perpendicular-offset via-point routes so 3 distinct drivable options are always compared.
  - **Batch Weather (Open-Meteo, zero API key):** Fetches 72-hour hourly wind (`mph`), rain (`in/hr`), snow (`in/hr`), and temp (`°F`) for **all checkpoints in 1 HTTP call per route** and pre-computes **49 hourly heatmap frames (`0–48h`)** so slider scrubbing runs at 60 fps with zero network lag.
- **Frontend (`frontend/`):** React + TypeScript + Vite + Tailwind CSS + Leaflet (keyless **Esri World Street Map** basemap + Canvas heatmap layer).

## Exact Risk & Load Rules
| Condition | Low (1) | Moderate (2) | High (3) | Severe (4) | No Travel (5) |
| --- | --- | --- | --- | --- | --- |
| Wind (mph) | `<25` | `25–34` | `35–44` | `45–54` | `≥55` |
| Rain (in/hr) | `<0.10` | `0.10–0.25` | `0.25–0.50` | `0.50–1.00` | `>1.00` |
| Snow (in/hr) | `<0.5` | `0.5–1.0` | `1.0–2.0` | `2.0–3.0` | `>3.0` |

**Load weight rules:** `≥55 mph → No Travel` (any load) · `45–54 mph + >30,000 lb → No Travel` · `35–44 mph + >40,000 lb → Severe`.

**Route ranking order:** Fewest `No Travel` miles → Fewest `Severe` miles → Fewest `High` miles → Lowest average risk → Shortest travel time.

## Run Locally

### Backend (port `8000`)
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py runserver 127.0.0.1:8000
```

### Frontend (port `5173`)
```bash
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173` (Vite proxies `/api` to `http://127.0.0.1:8000` automatically).

## Testing & Build
```bash
cd backend && ruff check . && pytest -v
cd frontend && npm run build
```

## Deployment
- **Backend (Render):** Includes `render.yaml` (`gunicorn config.wsgi:application`).
- **Frontend (Vercel):** Includes `frontend/vercel.json`. Set `VITE_API_BASE_URL` to your deployed backend URL.
