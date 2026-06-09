import { useState, useEffect, useCallback } from "react";

const API = "http://localhost:8000/api";

const MODULES = ["A1-A3","A4","A5","B1","B2","B3","B4","B5","B6","B7","C1","C2","C3","C4","D"];

const KEY_INDICATORS = ["GWP-total","ODP","AP","EP-freshwater","EP-marine","EP-terrestrial","POCP","ADPE","ADPF","WDP"];

// ── Styles ────────────────────────────────────────────────────────────────────
const css = `
  @import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@300;400;500&family=Syne:wght@400;600;700;800&display=swap');

  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

  :root {
    --bg:       #0a0c0f;
    --surface:  #111418;
    --border:   #1e2530;
    --accent:   #00e5a0;
    --accent2:  #0088ff;
    --warn:     #ff6b35;
    --text:     #e8edf2;
    --muted:    #5a6577;
    --mono:     'DM Mono', monospace;
    --sans:     'Syne', sans-serif;
  }

  html, body { height: 100%; background: var(--bg); color: var(--text); font-family: var(--sans); }

  #root { display: flex; flex-direction: column; min-height: 100vh; }

  /* Scrollbar */
  ::-webkit-scrollbar { width: 4px; height: 4px; }
  ::-webkit-scrollbar-track { background: var(--bg); }
  ::-webkit-scrollbar-thumb { background: var(--border); border-radius: 2px; }

  /* Layout */
  .app { display: grid; grid-template-columns: 220px 1fr; grid-template-rows: 56px 1fr; min-height: 100vh; }
  .topbar { grid-column: 1/-1; display: flex; align-items: center; padding: 0 24px; gap: 16px;
    border-bottom: 1px solid var(--border); background: var(--surface); z-index: 10; }
  .sidebar { border-right: 1px solid var(--border); padding: 20px 0; display: flex; flex-direction: column; gap: 2px; background: var(--surface); }
  .main { overflow-y: auto; padding: 32px; }

  /* Logo */
  .logo { font-size: 18px; font-weight: 800; letter-spacing: -0.5px; color: var(--text); }
  .logo span { color: var(--accent); }
  .logo-sub { font-family: var(--mono); font-size: 10px; color: var(--muted); letter-spacing: 2px; margin-left: 4px; }

  /* Nav */
  .nav-item { display: flex; align-items: center; gap: 10px; padding: 10px 20px;
    font-size: 13px; font-weight: 600; letter-spacing: 0.3px; cursor: pointer;
    color: var(--muted); transition: all 0.15s; border-left: 2px solid transparent; }
  .nav-item:hover { color: var(--text); background: rgba(255,255,255,0.03); }
  .nav-item.active { color: var(--accent); border-left-color: var(--accent); background: rgba(0,229,160,0.05); }
  .nav-icon { font-size: 16px; }

  /* Stats bar */
  .statsbar { display: flex; gap: 32px; margin-left: auto; }
  .stat { text-align: right; }
  .stat-val { font-family: var(--mono); font-size: 16px; font-weight: 500; color: var(--accent); }
  .stat-label { font-family: var(--mono); font-size: 9px; color: var(--muted); letter-spacing: 1.5px; text-transform: uppercase; }

  /* Page titles */
  .page-title { font-size: 28px; font-weight: 800; letter-spacing: -1px; margin-bottom: 6px; }
  .page-sub { font-family: var(--mono); font-size: 12px; color: var(--muted); margin-bottom: 28px; }

  /* Cards */
  .card { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 20px; }
  .card-grid { display: grid; gap: 16px; }
  .card-grid-2 { grid-template-columns: 1fr 1fr; }
  .card-grid-3 { grid-template-columns: 1fr 1fr 1fr; }
  .card-grid-4 { grid-template-columns: repeat(4, 1fr); }

  /* Inputs */
  input, select { background: var(--bg); border: 1px solid var(--border); color: var(--text);
    padding: 10px 14px; border-radius: 6px; font-family: var(--mono); font-size: 13px;
    outline: none; transition: border 0.15s; width: 100%; }
  input:focus, select:focus { border-color: var(--accent); }
  input::placeholder { color: var(--muted); }

  /* Buttons */
  .btn { display: inline-flex; align-items: center; gap: 8px; padding: 10px 20px;
    border-radius: 6px; font-family: var(--sans); font-size: 13px; font-weight: 700;
    letter-spacing: 0.3px; cursor: pointer; border: none; transition: all 0.15s; }
  .btn-primary { background: var(--accent); color: #000; }
  .btn-primary:hover { background: #00ffb3; }
  .btn-ghost { background: transparent; border: 1px solid var(--border); color: var(--muted); }
  .btn-ghost:hover { border-color: var(--accent); color: var(--accent); }
  .btn-danger { background: transparent; border: 1px solid var(--warn); color: var(--warn); }
  .btn-sm { padding: 6px 12px; font-size: 12px; }

  /* Table */
  .table-wrap { overflow-x: auto; border-radius: 8px; border: 1px solid var(--border); }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th { background: var(--surface); padding: 10px 14px; text-align: left;
    font-family: var(--mono); font-size: 10px; letter-spacing: 1.5px; text-transform: uppercase;
    color: var(--muted); border-bottom: 1px solid var(--border); white-space: nowrap; }
  td { padding: 10px 14px; border-bottom: 1px solid rgba(30,37,48,0.6);
    font-family: var(--mono); font-size: 12px; }
  tr:last-child td { border-bottom: none; }
  tr:hover td { background: rgba(255,255,255,0.02); }
  .td-name { max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .td-link { color: var(--accent); cursor: pointer; }
  .td-link:hover { text-decoration: underline; }

  /* Tags / badges */
  .badge { display: inline-block; padding: 2px 8px; border-radius: 4px; font-family: var(--mono); font-size: 10px; font-weight: 500; }
  .badge-green { background: rgba(0,229,160,0.1); color: var(--accent); border: 1px solid rgba(0,229,160,0.2); }
  .badge-blue  { background: rgba(0,136,255,0.1); color: var(--accent2); border: 1px solid rgba(0,136,255,0.2); }
  .badge-muted { background: rgba(90,101,119,0.15); color: var(--muted); border: 1px solid rgba(90,101,119,0.2); }

  /* Impact grid */
  .impact-grid { display: grid; grid-template-columns: 200px repeat(auto-fill, minmax(70px, 1fr)); gap: 0; }
  .ig-header { background: var(--surface); border: 1px solid var(--border); padding: 8px 10px;
    font-family: var(--mono); font-size: 10px; color: var(--muted); letter-spacing: 1px; }
  .ig-cell { border: 1px solid var(--border); padding: 8px 10px; font-family: var(--mono); font-size: 11px; }
  .ig-label { font-weight: 500; color: var(--text); }
  .ig-positive { color: var(--warn); }
  .ig-negative { color: var(--accent); }
  .ig-zero { color: var(--muted); }

  /* GWP bar */
  .gwp-bar-wrap { display: flex; align-items: center; gap: 10px; }
  .gwp-bar { height: 4px; background: var(--accent); border-radius: 2px; min-width: 2px; }
  .gwp-val { font-family: var(--mono); font-size: 11px; color: var(--muted); white-space: nowrap; }

  /* Search bar */
  .search-row { display: flex; gap: 12px; margin-bottom: 20px; align-items: center; }
  .search-wrap { position: relative; flex: 1; }
  .search-wrap input { padding-left: 36px; }
  .search-icon { position: absolute; left: 12px; top: 50%; transform: translateY(-50%); color: var(--muted); font-size: 14px; }

  /* Pagination */
  .pagination { display: flex; gap: 8px; align-items: center; margin-top: 16px; justify-content: flex-end; }
  .page-info { font-family: var(--mono); font-size: 12px; color: var(--muted); }

  /* Detail page */
  .detail-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 24px; }
  .detail-meta { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 24px; }
  .meta-item { background: var(--surface); border: 1px solid var(--border); border-radius: 6px; padding: 14px; }
  .meta-label { font-family: var(--mono); font-size: 10px; color: var(--muted); letter-spacing: 1.5px; text-transform: uppercase; margin-bottom: 4px; }
  .meta-value { font-size: 14px; font-weight: 600; }

  /* Calculator */
  .bom-row { display: grid; grid-template-columns: 1fr 100px 80px 36px; gap: 8px; align-items: center; margin-bottom: 8px; }
  .calc-totals { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 12px; margin-top: 20px; }
  .total-card { background: var(--surface); border: 1px solid var(--border); border-radius: 6px; padding: 14px; }
  .total-code { font-family: var(--mono); font-size: 11px; color: var(--muted); margin-bottom: 4px; }
  .total-val { font-family: var(--mono); font-size: 18px; font-weight: 500; color: var(--accent); }
  .total-name { font-size: 11px; color: var(--muted); margin-top: 2px; }

  /* Loading / empty */
  .loading { display: flex; align-items: center; justify-content: center; height: 200px;
    font-family: var(--mono); font-size: 13px; color: var(--muted); }
  .empty { text-align: center; padding: 60px; color: var(--muted); font-family: var(--mono); font-size: 13px; }

  /* Modules toggle */
  .module-toggle { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 16px; }
  .mod-btn { padding: 4px 10px; border-radius: 4px; font-family: var(--mono); font-size: 11px;
    cursor: pointer; border: 1px solid var(--border); background: transparent; color: var(--muted); transition: all 0.1s; }
  .mod-btn.active { background: rgba(0,229,160,0.1); border-color: var(--accent); color: var(--accent); }

  /* Section label */
  .section-label { font-family: var(--mono); font-size: 10px; letter-spacing: 2px; text-transform: uppercase;
    color: var(--muted); margin-bottom: 12px; padding-bottom: 8px; border-bottom: 1px solid var(--border); }

  /* Animate in */
  @keyframes fadeUp { from { opacity:0; transform: translateY(12px); } to { opacity:1; transform: translateY(0); } }
  .fade-up { animation: fadeUp 0.25s ease forwards; }

  /* Responsive */
  @media (max-width: 768px) {
    .app { grid-template-columns: 1fr; grid-template-rows: 56px auto 1fr; }
    .sidebar { display: flex; flex-direction: row; overflow-x: auto; padding: 8px; border-right: none; border-bottom: 1px solid var(--border); }
    .card-grid-2, .card-grid-3, .card-grid-4 { grid-template-columns: 1fr; }
    .main { padding: 16px; }
  }
`;

// ── Utility ───────────────────────────────────────────────────────────────────
function fmt(val) {
  if (val === null || val === undefined) return "—";
  const n = parseFloat(val);
  if (isNaN(n)) return "—";
  if (n === 0) return "0";
  if (Math.abs(n) < 0.001) return n.toExponential(2);
  if (Math.abs(n) >= 1000) return n.toLocaleString("en", { maximumFractionDigits: 1 });
  return n.toLocaleString("en", { maximumFractionDigits: 4 });
}

function useApi(url) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (!url) return;
    setLoading(true);
    fetch(API + url)
      .then(r => r.json())
      .then(d => { setData(d); setLoading(false); })
      .catch(e => { setError(e.message); setLoading(false); });
  }, [url]);
  return { data, loading, error };
}

// ── Components ────────────────────────────────────────────────────────────────

function Topbar({ stats }) {
  return (
    <div className="topbar">
      <div className="logo">LCA<span>•</span>Lab <span className="logo-sub">OEKOBAUDAT</span></div>
      {stats && (
        <div className="statsbar">
          <div className="stat"><div className="stat-val">{stats.products?.toLocaleString()}</div><div className="stat-label">Products</div></div>
          <div className="stat"><div className="stat-val">{stats.impacts?.toLocaleString()}</div><div className="stat-label">Impact rows</div></div>
          <div className="stat"><div className="stat-val">{stats.normalized?.toLocaleString()}</div><div className="stat-label">Normalised</div></div>
        </div>
      )}
    </div>
  );
}

function Sidebar({ page, setPage }) {
  const nav = [
    { id: "products",   icon: "⬡", label: "Products" },
    { id: "calculator", icon: "⚖", label: "Calculator" },
    { id: "compare",    icon: "≡", label: "Compare" },
    { id: "categories", icon: "◫", label: "Categories" },
  ];
  return (
    <div className="sidebar">
      {nav.map(n => (
        <div key={n.id} className={`nav-item${page === n.id ? " active" : ""}`} onClick={() => setPage(n.id)}>
          <span className="nav-icon">{n.icon}</span> {n.label}
        </div>
      ))}
    </div>
  );
}

// ── Products Page ─────────────────────────────────────────────────────────────
function ProductsPage({ onSelect }) {
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [page, setPage] = useState(0);
  const limit = 50;
  const { data: catData } = useApi("/categories");
  const catList = catData ? Object.values(catData).flatMap(l1 => Object.values(l1).flatMap(l2 => Object.keys(l2))) : [];

  const [url, setUrl] = useState(`/products?limit=${limit}&offset=0`);
  const { data, loading } = useApi(url);

  const doSearch = useCallback(() => {
    let u = `/products?limit=${limit}&offset=${page * limit}`;
    if (q) u += `&q=${encodeURIComponent(q)}`;
    if (category) u += `&category=${encodeURIComponent(category)}`;
    setUrl(u);
  }, [q, category, page]);

  useEffect(() => { doSearch(); }, [page]);

  return (
    <div className="fade-up">
      <div className="page-title">Product Library</div>
      <div className="page-sub">// Search and browse all EPD datasets</div>

      <div className="search-row">
        <div className="search-wrap">
          <span className="search-icon">⌕</span>
          <input placeholder="Search products..." value={q} onChange={e => setQ(e.target.value)}
            onKeyDown={e => e.key === "Enter" && (setPage(0), doSearch())} />
        </div>
        <select value={category} onChange={e => setCategory(e.target.value)} style={{ width: 220 }}>
          <option value="">All categories</option>
          {catList.map(c => <option key={c} value={c}>{c}</option>)}
        </select>
        <button className="btn btn-primary btn-sm" onClick={() => { setPage(0); doSearch(); }}>Search</button>
      </div>

      {loading ? <div className="loading">Loading products...</div> : (
        <>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Product Name</th>
                  <th>Category</th>
                  <th>Manufacturer</th>
                  <th>Location</th>
                  <th>Year</th>
                  <th>Standard</th>
                </tr>
              </thead>
              <tbody>
                {data?.items?.map(p => (
                  <tr key={p.uuid}>
                    <td className="td-name td-link" onClick={() => onSelect(p.uuid)}>{p.name_en || p.name_de}</td>
                    <td><span className="badge badge-muted">{p.category_l2 || "—"}</span></td>
                    <td style={{ color: "var(--muted)", fontSize: 11 }}>{p.manufacturer || "—"}</td>
                    <td><span className="badge badge-blue">{p.location || "—"}</span></td>
                    <td style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--muted)" }}>{p.reference_year || "—"}</td>
                    <td><span className="badge badge-green">{p.standard ? "EN 15804" : "—"}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="pagination">
            <span className="page-info">{data?.total?.toLocaleString()} results</span>
            <button className="btn btn-ghost btn-sm" disabled={page === 0} onClick={() => setPage(p => p - 1)}>← Prev</button>
            <span className="page-info">Page {page + 1}</span>
            <button className="btn btn-ghost btn-sm" disabled={(page + 1) * limit >= (data?.total || 0)} onClick={() => setPage(p => p + 1)}>Next →</button>
          </div>
        </>
      )}
    </div>
  );
}

// ── Product Detail Page ───────────────────────────────────────────────────────
function ProductDetail({ uuid, onBack, onAddToCalc }) {
  const { data, loading } = useApi(`/products/${uuid}`);
  const [activeModules, setActiveModules] = useState(["A1-A3", "A4", "A5", "C1", "C2", "C3", "C4", "D"]);

  const toggleModule = (m) => setActiveModules(prev => prev.includes(m) ? prev.filter(x => x !== m) : [...prev, m]);

  if (loading) return <div className="loading">Loading product data...</div>;
  if (!data) return <div className="empty">Product not found.</div>;

  const { process: proc, impact_pivot, impact_units, materials, circularity } = data;

  const keyImpacts = KEY_INDICATORS.filter(k => impact_pivot[k]);

  return (
    <div className="fade-up">
      <div className="detail-header">
        <div>
          <button className="btn btn-ghost btn-sm" onClick={onBack} style={{ marginBottom: 12 }}>← Back</button>
          <div className="page-title">{proc.name_en}</div>
          <div className="page-sub">// UUID: {proc.uuid}</div>
        </div>
        <button className="btn btn-primary btn-sm" onClick={() => onAddToCalc(proc)}>+ Add to Calculator</button>
      </div>

      <div className="detail-meta">
        {[
          ["Manufacturer", proc.manufacturer],
          ["Location", proc.location],
          ["Declared Unit", proc.declared_unit],
          ["Standard", proc.standard],
          ["Valid Until", proc.valid_until],
          ["EPD Type", proc.epd_type],
        ].map(([label, value]) => (
          <div className="meta-item" key={label}>
            <div className="meta-label">{label}</div>
            <div className="meta-value">{value || "—"}</div>
          </div>
        ))}
      </div>

      {/* Module selector */}
      <div className="section-label">Lifecycle Modules</div>
      <div className="module-toggle">
        {MODULES.map(m => (
          <button key={m} className={`mod-btn${activeModules.includes(m) ? " active" : ""}`} onClick={() => toggleModule(m)}>{m}</button>
        ))}
      </div>

      {/* Impact table */}
      <div className="section-label" style={{ marginTop: 20 }}>Environmental Indicators</div>
      <div className="table-wrap" style={{ marginBottom: 24 }}>
        <table>
          <thead>
            <tr>
              <th>Indicator</th>
              <th>Unit</th>
              {activeModules.map(m => <th key={m}>{m}</th>)}
            </tr>
          </thead>
          <tbody>
            {keyImpacts.map(code => {
              const info = impact_units[code];
              return (
                <tr key={code}>
                  <td><strong>{code}</strong><br /><span style={{ fontSize: 10, color: "var(--muted)" }}>{info?.name}</span></td>
                  <td style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--muted)" }}>{info?.unit}</td>
                  {activeModules.map(m => {
                    const v = impact_pivot[code]?.[m];
                    const cls = v === undefined || v === null ? "ig-zero" : v < 0 ? "ig-negative" : "ig-positive";
                    return <td key={m} className={cls}>{fmt(v)}</td>;
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Materials */}
      {materials?.length > 0 && (
        <>
          <div className="section-label">Material Content</div>
          <div className="table-wrap" style={{ marginBottom: 24 }}>
            <table>
              <thead><tr><th>Material</th><th>Weight %</th><th>Mass (kg)</th><th>Recycled</th><th>Packaging</th></tr></thead>
              <tbody>
                {materials.map((m, i) => (
                  <tr key={i}>
                    <td>{m.material_name}</td>
                    <td>{fmt(m.weight_perc)}%</td>
                    <td>{fmt(m.mass_kg)} kg</td>
                    <td>{m.is_recycled ? <span className="badge badge-green">Yes</span> : "—"}</td>
                    <td>{m.is_packaging ? <span className="badge badge-blue">Yes</span> : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Circularity */}
      {circularity?.length > 0 && (
        <>
          <div className="section-label">Circularity Signals</div>
          <div className="card-grid card-grid-4">
            {["SM","MFR","MER","CRU"].map(sig => {
              const row = circularity.filter(c => c.signal_type === sig);
              const total = row.reduce((a, b) => a + (b.value || 0), 0);
              return (
                <div className="card" key={sig} style={{ textAlign: "center" }}>
                  <div style={{ fontFamily: "var(--mono)", fontSize: 22, fontWeight: 500, color: total > 0 ? "var(--accent)" : "var(--muted)" }}>{fmt(total)}</div>
                  <div style={{ fontFamily: "var(--mono)", fontSize: 10, color: "var(--muted)", marginTop: 4 }}>{sig}</div>
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}

// ── Calculator Page ───────────────────────────────────────────────────────────
function CalculatorPage({ bomItems, setBomItems }) {
  const [searchQ, setSearchQ] = useState("");
  const [searchRes, setSearchRes] = useState([]);
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [calcName, setCalcName] = useState("My Assembly");

  const searchProducts = async () => {
    if (!searchQ) return;
    const r = await fetch(`${API}/products?q=${encodeURIComponent(searchQ)}&limit=10`);
    const d = await r.json();
    setSearchRes(d.items || []);
  };

  const addItem = (product) => {
    if (bomItems.find(b => b.uuid === product.uuid)) return;
    setBomItems(prev => [...prev, { uuid: product.uuid, name: product.name_en, quantity: 1, unit: "piece" }]);
    setSearchRes([]);
    setSearchQ("");
  };

  const removeItem = (uuid) => setBomItems(prev => prev.filter(b => b.uuid !== uuid));

  const updateQty = (uuid, qty) => setBomItems(prev => prev.map(b => b.uuid === uuid ? { ...b, quantity: parseFloat(qty) || 1 } : b));

  const calculate = async () => {
    if (!bomItems.length) return;
    setLoading(true);
    const r = await fetch(`${API}/calculate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: calcName, items: bomItems.map(b => ({ uuid: b.uuid, quantity: b.quantity, unit: b.unit })) })
    });
    const d = await r.json();
    setResults(d);
    setLoading(false);
  };

  const modules = results ? Object.keys(results.totals["GWP-total"] || {}) : [];

  return (
    <div className="fade-up">
      <div className="page-title">LCA Calculator</div>
      <div className="page-sub">// Build a Bill of Materials and calculate total lifecycle impacts</div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="section-label">Assembly Name</div>
        <input value={calcName} onChange={e => setCalcName(e.target.value)} style={{ marginBottom: 16, maxWidth: 400 }} />

        <div className="section-label">Add Products</div>
        <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
          <input placeholder="Search to add product..." value={searchQ} onChange={e => setSearchQ(e.target.value)}
            onKeyDown={e => e.key === "Enter" && searchProducts()} style={{ maxWidth: 400 }} />
          <button className="btn btn-ghost btn-sm" onClick={searchProducts}>Search</button>
        </div>

        {searchRes.length > 0 && (
          <div style={{ background: "var(--bg)", border: "1px solid var(--border)", borderRadius: 6, marginBottom: 12 }}>
            {searchRes.map(p => (
              <div key={p.uuid} onClick={() => addItem(p)}
                style={{ padding: "10px 14px", cursor: "pointer", borderBottom: "1px solid var(--border)", fontSize: 13 }}
                onMouseEnter={e => e.currentTarget.style.background = "rgba(255,255,255,0.03)"}
                onMouseLeave={e => e.currentTarget.style.background = "transparent"}>
                <strong>{p.name_en}</strong> <span style={{ color: "var(--muted)", fontSize: 11 }}>{p.category_l2}</span>
              </div>
            ))}
          </div>
        )}

        {/* BOM table */}
        {bomItems.length > 0 && (
          <>
            <div className="section-label">Bill of Materials</div>
            {bomItems.map(item => (
              <div key={item.uuid} className="bom-row">
                <div style={{ fontSize: 13, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{item.name}</div>
                <input type="number" min="0.001" step="any" value={item.quantity}
                  onChange={e => updateQty(item.uuid, e.target.value)} />
                <select value={item.unit} onChange={e => setBomItems(prev => prev.map(b => b.uuid === item.uuid ? { ...b, unit: e.target.value } : b))}>
                  <option value="piece">piece</option>
                  <option value="kg">kg</option>
                  <option value="m2">m²</option>
                  <option value="m3">m³</option>
                  <option value="m">m</option>
                </select>
                <button className="btn btn-danger btn-sm" onClick={() => removeItem(item.uuid)}>✕</button>
              </div>
            ))}
            <button className="btn btn-primary" style={{ marginTop: 12 }} onClick={calculate} disabled={loading}>
              {loading ? "Calculating..." : "⚖ Calculate LCA"}
            </button>
          </>
        )}

        {bomItems.length === 0 && <div className="empty" style={{ padding: 20 }}>Add products above to start building your BOM</div>}
      </div>

      {/* Results */}
      {results && (
        <div className="fade-up">
          <div className="section-label">Results — {results.name}</div>
          <div className="calc-totals">
            {KEY_INDICATORS.filter(k => results.totals[k]).map(code => {
              const mods = results.totals[code];
              const total = Object.values(mods).reduce((a, b) => a + (b || 0), 0);
              return (
                <div className="total-card" key={code}>
                  <div className="total-code">{code}</div>
                  <div className="total-val">{fmt(total)}</div>
                  <div className="total-name">Total across all modules</div>
                </div>
              );
            })}
          </div>

          {/* Module breakdown for GWP */}
          {results.totals["GWP-total"] && (
            <div className="card" style={{ marginTop: 20 }}>
              <div className="section-label">GWP-total by Module (kg CO₂-eq)</div>
              {Object.entries(results.totals["GWP-total"]).map(([mod, val]) => {
                const max = Math.max(...Object.values(results.totals["GWP-total"]).map(Math.abs));
                const pct = max > 0 ? Math.abs(val) / max * 100 : 0;
                return (
                  <div key={mod} style={{ display: "grid", gridTemplateColumns: "60px 1fr 120px", gap: 12, alignItems: "center", marginBottom: 8 }}>
                    <span style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--muted)" }}>{mod}</span>
                    <div style={{ background: "var(--border)", borderRadius: 2, height: 6 }}>
                      <div style={{ width: `${pct}%`, height: "100%", background: val < 0 ? "var(--accent)" : "var(--warn)", borderRadius: 2 }} />
                    </div>
                    <span style={{ fontFamily: "var(--mono)", fontSize: 12, color: val < 0 ? "var(--accent)" : "var(--text)", textAlign: "right" }}>{fmt(val)}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ── Compare Page ──────────────────────────────────────────────────────────────
function ComparePage() {
  const [uuidA, setUuidA] = useState("");
  const [uuidB, setUuidB] = useState("");
  const [results, setResults] = useState(null);
  const [searchA, setSearchA] = useState(""); const [resA, setResA] = useState([]);
  const [searchB, setSearchB] = useState(""); const [resB, setResB] = useState([]);

  const doSearch = async (q, setRes) => {
    if (!q) return;
    const r = await fetch(`${API}/products?q=${encodeURIComponent(q)}&limit=8`);
    const d = await r.json();
    setRes(d.items || []);
  };

  const compare = async () => {
    if (!uuidA || !uuidB) return;
    const r = await fetch(`${API}/compare?uuids=${uuidA},${uuidB}`);
    const d = await r.json();
    setResults(d);
  };

  const ProductPicker = ({ label, search, setSearch, setUuid, res, setRes, selectedUuid }) => (
    <div className="card">
      <div className="section-label">{label}</div>
      <div style={{ display: "flex", gap: 8 }}>
        <input placeholder="Search product..." value={search} onChange={e => setSearch(e.target.value)}
          onKeyDown={e => e.key === "Enter" && doSearch(search, setRes)} />
        <button className="btn btn-ghost btn-sm" onClick={() => doSearch(search, setRes)}>Find</button>
      </div>
      {res.length > 0 && (
        <div style={{ marginTop: 8, border: "1px solid var(--border)", borderRadius: 6, background: "var(--bg)" }}>
          {res.map(p => (
            <div key={p.uuid} onClick={() => { setUuid(p.uuid); setRes([]); setSearch(p.name_en); }}
              style={{ padding: "8px 12px", cursor: "pointer", fontSize: 12, borderBottom: "1px solid var(--border)" }}>
              {p.name_en}
            </div>
          ))}
        </div>
      )}
      {selectedUuid && <div style={{ marginTop: 8 }}><span className="badge badge-green">✓ Selected</span></div>}
    </div>
  );

  return (
    <div className="fade-up">
      <div className="page-title">Product Compare</div>
      <div className="page-sub">// Side-by-side environmental impact comparison</div>

      <div className="card-grid card-grid-2" style={{ marginBottom: 20 }}>
        <ProductPicker label="Product A" search={searchA} setSearch={setSearchA} setUuid={setUuidA} res={resA} setRes={setResA} selectedUuid={uuidA} />
        <ProductPicker label="Product B" search={searchB} setSearch={setSearchB} setUuid={setUuidB} res={resB} setRes={setResB} selectedUuid={uuidB} />
      </div>

      <button className="btn btn-primary" disabled={!uuidA || !uuidB} onClick={compare}>Compare Products</button>

      {results?.length === 2 && (
        <div className="fade-up" style={{ marginTop: 24 }}>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Module</th>
                  <th>{results[0].product.name_en}</th>
                  <th>{results[1].product.name_en}</th>
                  <th>Difference</th>
                </tr>
              </thead>
              <tbody>
                {MODULES.map(mod => {
                  const a = results[0].gwp[mod];
                  const b = results[1].gwp[mod];
                  if (a === undefined && b === undefined) return null;
                  const diff = (a || 0) - (b || 0);
                  return (
                    <tr key={mod}>
                      <td><strong>{mod}</strong></td>
                      <td style={{ fontFamily: "var(--mono)" }}>{fmt(a)}</td>
                      <td style={{ fontFamily: "var(--mono)" }}>{fmt(b)}</td>
                      <td style={{ fontFamily: "var(--mono)", color: diff > 0 ? "var(--warn)" : "var(--accent)" }}>
                        {diff > 0 ? "+" : ""}{fmt(diff)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div style={{ marginTop: 8, fontFamily: "var(--mono)", fontSize: 11, color: "var(--muted)" }}>
            * GWP-total comparison (kg CO₂-eq). Green = A better, Orange = B better.
          </div>
        </div>
      )}
    </div>
  );
}

// ── Categories Page ───────────────────────────────────────────────────────────
function CategoriesPage({ onCategorySelect }) {
  const { data, loading } = useApi("/categories");
  if (loading) return <div className="loading">Loading categories...</div>;
  if (!data) return null;

  return (
    <div className="fade-up">
      <div className="page-title">Category Browser</div>
      <div className="page-sub">// Explore products by OEKOBAUDAT classification</div>
      <div className="card-grid" style={{ gap: 16 }}>
        {Object.entries(data).map(([l0, l1obj]) => (
          <div className="card" key={l0}>
            <div style={{ fontSize: 16, fontWeight: 700, marginBottom: 12, color: "var(--accent)" }}>{l0}</div>
            {Object.entries(l1obj).map(([l1, l2obj]) => (
              <div key={l1} style={{ marginBottom: 10 }}>
                <div style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--muted)", marginBottom: 4 }}>{l1}</div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                  {Object.entries(l2obj).map(([l2, cnt]) => (
                    <span key={l2} className="badge badge-muted" style={{ cursor: "pointer" }}
                      onClick={() => onCategorySelect(l2)}>
                      {l2} ({cnt})
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

// ── App ───────────────────────────────────────────────────────────────────────
export default function App() {
  const [page, setPage] = useState("products");
  const [selectedUuid, setSelectedUuid] = useState(null);
  const [bomItems, setBomItems] = useState([]);
  const { data: stats } = useApi("/stats");

  const handleSelectProduct = (uuid) => { setSelectedUuid(uuid); };
  const handleBack = () => setSelectedUuid(null);
  const handleAddToCalc = (proc) => {
    setBomItems(prev => prev.find(b => b.uuid === proc.uuid) ? prev :
      [...prev, { uuid: proc.uuid, name: proc.name_en, quantity: 1, unit: "piece" }]);
    setPage("calculator");
  };
  const handleCategorySelect = (cat) => { setPage("products"); };

  return (
    <>
      <style>{css}</style>
      <div className="app">
        <Topbar stats={stats} />
        <Sidebar page={page} setPage={(p) => { setPage(p); setSelectedUuid(null); }} />
        <main className="main">
          {page === "products" && !selectedUuid && <ProductsPage onSelect={handleSelectProduct} />}
          {page === "products" && selectedUuid && <ProductDetail uuid={selectedUuid} onBack={handleBack} onAddToCalc={handleAddToCalc} />}
          {page === "calculator" && <CalculatorPage bomItems={bomItems} setBomItems={setBomItems} />}
          {page === "compare" && <ComparePage />}
          {page === "categories" && <CategoriesPage onCategorySelect={handleCategorySelect} />}
        </main>
      </div>
    </>
  );
}
