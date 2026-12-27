# Weather-Aware Truck Routing

A React + Django web app that helps a truck driver choose the safest route, using the weather
forecast **at the time the truck will actually be at each point**, the **load weight**, and the
**travel time**.

**Live app:** https://truck-weather-routing-wi6l.onrender.com · **Walkthrough:** https://www.loom.com/share/0db8f2d51b78402c96287cdf34510174

## What it does

1. The driver enters an origin, a destination, a departure time, the load weight, and how often
   to check the weather (every 10, 25 or 50 miles).
2. The app finds **up to 3 truck routes** (heavy-goods-vehicle profile).
3. Along each route it places a **checkpoint every N miles** and works out the truck's
   **arrival time** at each one.
4. It looks up the **hourly forecast for that place at that hour** (wind, rain, snow).
5. Each checkpoint gets a **risk level** from the brief's rules, including the load rules.
6. The routes are compared and one is **recommended**, with a one-line reason.
7. The map shows all routes, colour-coded checkpoints (click one for its ETA, weather and risk),
   route summary labels, and a **weather heatmap** over the trip corridor with a
   **0–48 hour slider** (and a play button). A 🚚 shows where the truck would be at that hour on
   the selected route.

## How it works

### Routes

Routes and place search come from [openrouteservice](https://openrouteservice.org) (at its new
address, `api.heigit.org`) with the `driving-hgv` (truck) profile. Its free API only gives alternative routes for trips under 100 km, which is too short
for trucking, so the app builds the alternatives itself: it asks for the fastest route, plus routes
through a point **beside the middle of the trip, on the left and on the right** (12%, then 25% of
the trip length). Copies of a route it already has (90% of the points within half a mile) and
silly detours (more than 1.8× the fastest time) are dropped. If no distinct alternative exists,
fewer than 3 routes are shown.

### Arrival times at checkpoints

The routing API returns driving steps, each with its own duration. Each step's time is shared out
between its points by distance, so a slow city street and a fast interstate keep their own
speeds. The arrival time at any mile is then found between the two nearest points. This is more
accurate than spreading the total trip time evenly over the distance.

### Weather

[Open-Meteo](https://open-meteo.com) (free, no key) gives hourly `wind_speed_10m` (mph), `rain`
(in/hr) and `snowfall` (in/hr). Each checkpoint uses the hour **nearest to its ETA**.

**The page fetches the forecast, the server does the logic.** Open-Meteo's free limit counts
requests per internet address, and free hosting (Render) shares one outgoing address between
many apps, whose requests use up the same daily limit. During testing, the hosted app hit that
limit while the same request from a home connection worked. So a trip is planned in three steps:

1. `POST /api/trips`: the server finds the routes, the checkpoints and their arrival times, and
   answers with the places and hours that need a forecast.
2. The page fetches that forecast from Open-Meteo, so every viewer uses their own limit.
3. `POST /api/trips/<id>/assess`: the page sends the forecast back; the server checks it, applies
   the risk rules, and returns the routes, the recommendation and the heatmap.

To keep requests small, checkpoints close together share one forecast place (snapped to 0.1°,
about 7 miles, which is about the forecast's own detail; routes on the same road share places).
A trip needs at most 300 checkpoint places plus 250 heatmap places, under Open-Meteo's 600 places
a minute. Chicago → Denver with a checkpoint every 25 miles needs about 350.

### Risk rules

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | < 25 mph | 25–34 | 35–44 | 45–54 | ≥ 55 mph |
| Rain | < 0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | > 1.00 |
| Snow | < 0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | > 3.0 |

Load rules (applied to the wind level): ≥ 55 mph → No Travel for any load; 45–54 mph with
more than 30,000 lb → No Travel; 35–44 mph with more than 40,000 lb → Severe.

A checkpoint's risk is the **worst** of its wind (after the load rules), rain and snow levels.
Boundary values go to the higher level (0.25 in/hr of rain is High), except where the brief says
"> 1.00" / "> 3.0": exactly 1.00 in/hr of rain is still Severe.

Each checkpoint stands for the road up to the next checkpoint, so the stretches add up to the
whole route. That is how "Severe miles" and "High miles" are counted. The average risk (0 = Low,
4 = No Travel) is weighted by those miles.

### Recommendation

Routes are compared in this order, best first:

0. **Fewest No Travel miles** (my addition, see below)
1. Fewest Severe miles
2. Fewest High miles
3. Lowest average risk
4. Shortest travel time

The brief's list starts at Severe, but a No Travel stretch is worse than a Severe one: a route
that must not be driven should never be preferred over one that can be. The app also explains
the choice, comparing it with the fastest route ("Fewest Severe miles: 0 mi vs 40 mi on Route 1
(fastest).") or, if the fastest route wins, with the next best one.

### Heatmap

The server builds a grid of points (about 150–400, whatever the trip length) within a corridor
around all routes and fetches **every hour from departure to +48 h at once**. Each point gets a
smooth 0–4 score: it glides between levels (30 mph of wind is 1.5) but is never lower than the
real risk level, so the load rules show on the map too. On the map, each hour is a property
(`s0` … `s48`) of the same points, so the slider only changes **which property the heatmap layer
reads**. No data is reloaded and nothing waits for the network, which keeps the slider and the
play button smooth. Blob sizes are worked out from the grid spacing, so neighbouring points
always blend into one surface at every zoom.

## Running it on your computer

You need Python 3.12+ and Node.js 20+, and a free API key from
[openrouteservice.org](https://openrouteservice.org/dev/#/signup).

**1. Backend** (terminal 1):

```bash
cd backend
python -m venv .venv
# Windows:    .venv\Scripts\activate
# Mac/Linux:  source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # Windows: copy .env.example .env
# open .env and paste your ORS_API_KEY
python manage.py runserver
```

**2. Frontend** (terminal 2):

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The page calls the Django API through Vite's proxy.

### Tests

```bash
cd backend
python manage.py test
```

45 tests cover the risk tables and every boundary, the load rules, distances and arrival times,
checkpoint spacing, the recommendation order, the explanation, duplicate and detour filtering,
input validation, reading and checking the forecast the page sends, and both API steps end to
end. The planner is tested with fake routing and weather services, so the tests need no internet
and no API key. GitHub Actions runs them, plus a lint and build of the frontend,
on every push.

## Deploying (Render, free)

The `Dockerfile` builds the React app, then serves it from Django (WhiteNoise), so the whole app
is **one service with one address**. On [Render](https://render.com): **New → Blueprint**, pick
this repository (it reads `render.yaml`), and paste your `ORS_API_KEY` when asked. `SECRET_KEY`
is generated automatically.

Note: free Render services sleep after 15 minutes without visitors, so the first visit can take
about a minute to wake up.

## Project structure

```
backend/
  config/            Django settings and URLs
  routing/
    risk.py          the brief's risk and load rules
    geo.py           distances, arrival times along a route, checkpoints, corridor grid
    providers.py     openrouteservice (places, truck routes)
    weather.py       reading and checking the forecast the page sends
    planner.py       routes → checkpoints → (forecast) → risk → recommendation, heatmap
    views.py         JSON API: POST /api/trips, POST /api/trips/<id>/assess, GET /api/health
    tests/
frontend/
  src/
    App.tsx          page layout and state
    components/      TripForm, RouteCards, CheckpointTable, MapView, ForecastSlider
    api.ts           the three planning steps
    weather.ts       fetching the forecast from Open-Meteo
    types.ts, risk.ts
```

## Choices and limits

- **Map:** MapLibre GL with free [OpenFreeMap](https://openfreemap.org) tiles: fast WebGL
  drawing, and no map key needed.
- **Wind** uses the sustained 10 m wind speed, as the brief says "wind". Gusts would be stricter.
- **Load weight** is used for the risk rules only. Truck weight limits on roads (bridges) could
  also be passed to the routing API, but the gross weight of the truck isn't known.
- Departures can be up to **10 days ahead**, while forecasts are useful. A checkpoint beyond the
  forecast range would be shown as "No forecast".
- The same trip asked again within an hour reuses its routes, to stay fast and within the
  routing service's daily limit. Trips wait between the two API steps in a small file cache, so
  every server process sees them.
