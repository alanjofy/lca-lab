# LCA Lab — Setup & Run Guide
## Full Stack: FastAPI Backend + React Frontend

---

## Project Structure

```
your-project/
│
├── lca_backend/
│   ├── main.py              ← FastAPI backend
│   └── requirements.txt
│
├── lca_frontend/
│   ├── index.html
│   ├── vite.config.js
│   ├── package.json
│   └── src/
│       ├── main.jsx
│       └── App.jsx          ← Full React UI
│
├── ingest.py                ← XML → Database ingestion
└── lca.db                   ← SQLite database (auto-created)
```

---

## Step 1 — Ingest Your XML Data

First, populate the database from your OEKOBAUDAT XML files.

```bash
# Basic ingestion
python ingest.py --data-dir ./your_oekobaudat_folder

# Reset DB and rebuild from scratch
python ingest.py --data-dir ./your_oekobaudat_folder --reset

# Expected folder structure inside --data-dir:
#   processes/       ← EPD process XML files
#   flows/           ← Flow XML files
#   flowproperties/  ← (optional)
```

Wait for it to finish — for 10,000+ files this takes a few minutes.
You'll see a summary table showing row counts when done.

---

## Step 2 — Run the Backend

```bash
cd lca_backend

# Install dependencies (once)
pip install -r requirements.txt

# Start the API server
uvicorn main:app --reload --port 8000

# The API will be at: http://localhost:8000
# Interactive API docs at: http://localhost:8000/docs
```

**Important:** Make sure `lca.db` is accessible. By default the backend
looks for `../lca.db`. Override with an environment variable:

```bash
LCA_DB=/full/path/to/lca.db uvicorn main:app --reload --port 8000
```

---

## Step 3 — Run the Frontend

```bash
cd lca_frontend

# Install dependencies (once)
npm install

# Start dev server
npm run dev

# Open: http://localhost:3000
```

---

## Step 4 — Build for Web Deployment

### Backend (Production)
```bash
# Install a production server
pip install gunicorn

# Run with multiple workers
gunicorn main:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

### Frontend (Production Build)
```bash
cd lca_frontend
npm run build
# Output goes to lca_frontend/dist/
# Deploy dist/ to Nginx, Vercel, Netlify, or any static host
```

### Docker (Optional)
```bash
# Build and run everything with Docker Compose
# (create docker-compose.yml as needed)
docker build -t lca-backend ./lca_backend
docker run -p 8000:8000 -v $(pwd)/lca.db:/app/lca.db lca-backend
```

---

## API Endpoints

| Method | URL | Description |
|--------|-----|-------------|
| GET | `/api/stats` | Database statistics |
| GET | `/api/products` | Search/list products |
| GET | `/api/products/{uuid}` | Single product detail |
| GET | `/api/categories` | Category tree |
| GET | `/api/indicators` | All impact indicators |
| GET | `/api/compare?uuids=a,b` | Compare 2 products |
| POST | `/api/calculate` | LCA calculator (BOM) |

Full interactive docs: http://localhost:8000/docs

---

## What the Frontend Includes

| Page | Features |
|------|----------|
| **Products** | Search, filter by category, paginated results |
| **Product Detail** | Full LCIA table, material content, circularity signals |
| **Calculator** | Build a BOM, calculate total LCA impacts, GWP bar chart |
| **Compare** | Side-by-side GWP comparison of 2 products |
| **Categories** | Browse OEKOBAUDAT classification tree |

---

## Next Steps to Build

1. **PostgreSQL migration** — swap SQLite for Postgres for multi-user web
2. **Authentication** — add user accounts with FastAPI + JWT
3. **Excel/PDF export** — export results as reports
4. **Sankey diagrams** — visualize lifecycle flows
5. **Electron wrapper** — package as desktop app
