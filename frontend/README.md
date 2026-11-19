# eDNA — biodiversity explorer

A React + TypeScript interface for exploring marine fish eDNA datasets: which species were
detected, what could not be identified, and how diverse each sample is.

## Running locally

```bash
npm install
npm run dev
```

The development server runs on `http://localhost:3000`. If you open it through a tunnel or
preview hostname, add that hostname with `VITE_ALLOWED_HOSTS=your.host.example` when starting the
server.

```bash
npm run build      # typecheck + production build
npm run typecheck  # TypeScript only
npm run preview    # serve the production build
```

## Backend configuration

All requests go through `src/api.ts`, which reads the backend base URL from `VITE_API_URL`.

```bash
# .env
VITE_API_URL=http://localhost:8000
```

If the variable is not set, the app falls back to `http://localhost:8000`.

Every read function follows the same rule:

1. request the live endpoint at `VITE_API_URL` + path;
2. if that fails (network error, timeout, or a 5xx response), load the same path from
   `/snapshot/` (no notice is shown, so keep this folder empty when demoing the live backend);
3. if the saved copy is also unavailable, the screen shows its empty or error state.

## Saved results (`public/snapshot/`)

Export real responses from the backend into `public/snapshot/` (from the repo root:
`uv run python -m src.api.export --out frontend/public/snapshot`), keeping this layout:

```
public/snapshot/
├── summary.json
├── datasets.json
├── performance.json
└── datasets/
    └── <dataset_id>/
        ├── overview.json
        ├── species.json
        ├── unknowns.json
        ├── biodiversity.json
        ├── report-summary.json
        ├── status.json                  # optional; done is assumed when absent
        └── species/
            └── <Species_name_with_underscores>.json
```

Species names in file names use underscores for spaces (`Mugil_curema.json`). These files are
only a fallback: the app contains no built-in data, and screens stay in their loading or empty
states until either the backend or the snapshot directory provides results.

Uploads (`POST /api/datasets`) and report downloads (`report.pdf`, `report.csv`) always go to the
live backend and have no saved copy.

## Structure

```
src/
├── api.ts              # the only data-access module
├── types.ts            # API types
├── motion.ts           # easing, durations, variants, chart colours
├── screens/            # one component per route
├── components/         # TopBar, NumberTile, SpeciesCard, SampleMap, states, skeletons…
├── hooks/
└── lib/
```

Routes are code-split with `React.lazy`. Data comes from `GET /api/summary`,
`/api/datasets`, `/api/datasets/:id/*`, `/api/species/:name`, `/api/performance` and
`/api/datasets/:id/report-summary`, as typed in `src/types.ts`.
