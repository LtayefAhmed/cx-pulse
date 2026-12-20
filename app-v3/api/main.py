"""CX PULSE - API FastAPI + application web sur un seul port (127.0.0.1:8000)."""
import csv
import datetime as dt
import io
import json
import os
import queue
import threading
import time
from pathlib import Path

from fastapi import Body, FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, ORJSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import extra as X
from . import service as S
from .store import APP, DIR, MODE

app = FastAPI(title="CX PULSE", version="1.0", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None, default_response_class=ORJSONResponse)
app.add_middleware(GZipMiddleware, minimum_size=1200)
STATE = Path(os.environ.get("CXP_STATE", DIR.parent / f"etat_{MODE}"))
STATE.mkdir(parents=True, exist_ok=True)
_lock = threading.Lock()
FKEYS = ("product", "offer", "segment", "value", "gov", "deleg", "site", "sous", "risque", "action", "evalue", "q", "segs", "act_from", "act_to", "ct_from", "ct_to", "ct_fam", "sig", "type", "qoe_max", "churn_min")


@app.exception_handler(S.Bad)
async def bad(_: Request, e: S.Bad):
    return JSONResponse({"error": str(e)}, status_code=404)


# Fond de carte de la page « Carte 3D » : seule adresse externe admise. absente par défaut (fond sombre), CXP_TILES=1 l'autorise.
TILES = " https://tiles.openfreemap.org" if os.environ.get("CXP_TILES", "0") == "1" else ""
CSP = (f"default-src 'self'; img-src 'self' data: blob:{TILES}; style-src 'self' 'unsafe-inline'; font-src 'self' data:{TILES}; worker-src 'self' blob:; child-src 'self' blob:; "
       f"connect-src 'self' blob: data:{TILES}; frame-ancestors 'none'")


@app.middleware("http")
async def headers(req: Request, call_next):
    t = time.perf_counter()
    r = await call_next(req)
    r.headers["Server-Timing"] = f"app;dur={(time.perf_counter() - t) * 1000:.1f}"
    r.headers["X-CXP-Mode"] = MODE
    r.headers["Content-Security-Policy"] = CSP
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store" if req.url.path.startswith("/api") else r.headers.get("Cache-Control", "no-cache")
    return r


def flt(req: Request):
    return {k: v for k, v in req.query_params.items() if k in FKEYS and v not in ("", "0", "false")}


@app.get("/api/health")
def health():
    return {"ok": True, "mode": MODE}


@app.get("/api/meta")
def meta():
    return S.meta()


@app.get("/api/map")
def map_(req: Request, layer: str = "qoe", level: str = "gov", parent: str | None = None, m: int | None = None):
    return S.map_layer(layer, level, parent, flt(req), m)


@app.get("/api/zone/{level}/{zid}")
def zone(req: Request, level: str, zid: str, m: int | None = None):
    return S.zone(level, zid, flt(req), m)


@app.get("/api/customers/facets")
def customer_facets(req: Request):
    return S.customer_facets(flt(req))


@app.get("/api/customers")
def customers(req: Request, sort: str = "priority", page: int = 1, size: int = 25):
    return S.customers(flt(req), sort, page, size)


@app.get("/api/customer/{ms}")
def customer(ms: str):
    return S.customer(ms)


@app.get("/api/priorities/{kind}")
def priorities(req: Request, kind: str, page: int = 1, size: int = 25):
    f = flt(req)
    if kind == "clients":
        return {**S.customers({**f, "evalue": 1}, "priority", page, size), **S.PRULE}
    if kind == "sites":
        return S.priorities_sites(f, size)
    if kind == "segments":
        return S.priorities_segments(f)
    raise S.Bad("Liste inconnue")


@app.get("/api/search")
def search(q: str = ""):
    return S.search(q)


@app.get("/api/executive")
def executive(req: Request, m: int = S.BASE):
    return S.executive(flt(req), m)


@app.get("/api/compare")
def compare(req: Request, a: str, b: str, m: int | None = None):
    def z(t):
        lv, _, i = t.partition(":")
        return {"level": lv, "id": i}
    return S.compare(z(a), z(b), flt(req), m)


@app.post("/api/simulate")
def simulate(body: dict = Body(...)):
    return S.simulate(body.get("sites") or [], body.get("famille", ""), body.get("gain", 50))


def csv_bytes(kind, f):
    if kind == "clients":
        rows = []
        page = 1
        while len(rows) < 20000:
            r = S.customers({**f, "evalue": 1} if not f.get("q") else f, "priority", page, 400)["rows"]
            rows += r
            if len(r) < 400:
                break
            page += 1
        cols = ["msisdn", "product", "offer", "segment", "value_band", "gov_name", "deleg_name", "site_code", "qoe", "churn_nov", "churn_pct", "priority", "pourquoi", "action_label", "next_label"]
    elif kind == "sites":
        rows = S.priorities_sites(f, 500)["rows"]
        cols = ["id", "gov_name", "deleg_name", "clients", "sous", "departs", "qos", "rec", "rec_n", "cause_label", "incidents", "heures_panne", "p", "action_label"]
    elif kind == "segments":
        rows = S.priorities_segments(f)["rows"]
        cols = ["product", "segment", "value_band", "n", "risque", "departs", "part_sous", "qoe", "contacts", "action_label"]
    else:
        raise S.Bad("Export inconnu")
    s = io.StringIO()
    w = csv.DictWriter(s, cols, extrasaction="ignore", delimiter=";")
    w.writeheader()
    w.writerows(rows)
    return s.getvalue().encode("utf-8-sig"), len(rows)


@app.post("/api/export")
def export(body: dict = Body(...)):
    if body.get("confirm") is not True:
        return JSONResponse({"error": "Export non confirmé par l'utilisateur"}, status_code=400)
    f = {k: v for k, v in (body.get("filters") or {}).items() if k in FKEYS and v}
    data, n = csv_bytes(body.get("kind", "clients"), f)
    name = f"cxpulse_{body.get('kind', 'clients')}_{'fictif_' if MODE != 'reel' else ''}{dt.datetime.now():%Y%m%d_%H%M}.csv"
    return Response(data, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Rows": str(n)})


def _state(name):
    p = STATE / f"{name}.json"
    return json.load(open(p, encoding="utf8")) if p.exists() else []


@app.get("/api/actions")
def actions():
    return _state("actions")


@app.post("/api/actions")
def add_action(body: dict = Body(...)):
    if body.get("confirm") is not True:
        return JSONResponse({"error": "Action non confirmée par l'utilisateur"}, status_code=400)
    with _lock:
        a = _state("actions")
        a.insert(0, {"id": len(a) + 1, "titre": str(body.get("titre", ""))[:160], "cible": str(body.get("cible", ""))[:120], "type": str(body.get("type", ""))[:40], "n": body.get("n"),
                     "statut": "Validée" if body.get("statut") == "Validée" else "À valider", "cree": dt.datetime.now().isoformat(timespec="minutes")})
        json.dump(a[:200], open(STATE / "actions.json", "w", encoding="utf8"), ensure_ascii=False)
    return a[0]


@app.patch("/api/actions/{aid}")
def set_action(aid: int, body: dict = Body(...)):
    if body.get("statut") not in ("À valider", "Validée", "En cours", "Terminée"):
        raise S.Bad("Statut inconnu")
    with _lock:
        a = _state("actions")
        for x in a:
            if x["id"] == aid:
                x["statut"] = body["statut"]
        json.dump(a, open(STATE / "actions.json", "w", encoding="utf8"), ensure_ascii=False)
    return {"ok": True}


@app.post("/api/agent")
def agent(body: dict = Body(...)):
    from .agent import ask
    return ask(body.get("messages") or [], body.get("context") or {})


@app.post("/api/agent/stream")
def agent_stream(body: dict = Body(...)):
    """Même assistant, une ligne JSON par étape réelle (outil appelé, fin d'outil, réponse)."""
    from .agent import ask
    box = queue.Queue()

    def work():
        try:
            box.put({"type": "reponse", "data": ask(body.get("messages") or [], body.get("context") or {}, box.put)})
        except S.Bad as e:
            box.put({"type": "erreur", "message": str(e)})
        except Exception as e:                                     # noqa: BLE001
            box.put({"type": "erreur", "message": f"L'assistant a rencontré une erreur ({type(e).__name__})."})
        box.put(None)
    threading.Thread(target=work, daemon=True).start()

    def lines():
        while (x := box.get()) is not None:
            yield json.dumps(x, ensure_ascii=False, default=str) + "\n"
    return StreamingResponse(lines(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


@app.get("/api/insights")
def insights():
    return X.insights()


@app.get("/api/risk")
def risk(req: Request, seuil: float = 0.3, page: int = 1, size: int = 20):
    return X.risk(flt(req), seuil, page, size)


@app.get("/api/diagnostic")
def diagnostic(req: Request):
    return X.diagnostic(flt(req))


@app.get("/api/segments")
def segments(req: Request):
    return X.segments(flt(req))


@app.get("/api/neighbours/{ms}")
def neighbours(ms: str):
    return X.neighbours(ms)


@app.get("/api/model")
def model():
    return X.model()


@app.get("/api/geo/{name}")
def geo(name: str):
    if name not in ("gouvernorats", "delegations"):
        raise S.Bad("Fond de carte inconnu")
    return FileResponse(APP / "geo" / f"{name}.geojson", media_type="application/json")


DIST = APP / "web" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"error": "Route inconnue"}, status_code=404)
        p = (DIST / path).resolve()
        if path and p.is_file() and Path(DIST).resolve() in p.parents:
            return FileResponse(p)
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
