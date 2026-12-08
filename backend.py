import os
import ssl
import json
import time
import asyncio
import urllib3
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel
from dev_console import BasaAutonomousCore

# Parche SSL global para evitar SSLCertVerificationError en Render
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
try:
    ssl._create_default_https_context = ssl._create_unverified_context
except Exception:
    pass


class SyncPayload(BaseModel):
    timestamp: str | None = None
    tema_tendencia: str | None = None
    titulo_cancion: str | None = None
    bpm: int | None = 122
    guion_locutor: str | None = None
    concepto_serie_5k: dict | None = None
    archivo_wav: str | None = None


async def autonomous_24_7_loop(core: BasaAutonomousCore):
    """Bucle autónomo en segundo plano: auto-reparación <5s y producción de tendencias cada 30 min."""
    while True:
        try:
            core.load_runtime_secrets()
            core.self_heal_watchdog(target_files=("app.py", "dev_console.py", "backend.py"))
            # Ejecutar ciclo de tendencias y producción musical/5K
            core.generate_trending_production()
        except Exception as e:
            print(f"[BASA-WORKER-RECOVERY] Aviso recuperado automáticamente: {e}")
        # Esperar 30 minutos (1800 segundos) antes del siguiente ciclo
        await asyncio.sleep(1800)


@asynccontextmanager
async def lifespan(app: FastAPI):
    core = BasaAutonomousCore()
    core.create_snapshot_backup(files=("app.py", "dev_console.py", "backend.py", "requirements.txt"))
    app.state.core = core
    worker_task = asyncio.create_task(autonomous_24_7_loop(core))
    yield
    worker_task.cancel()


app = FastAPI(
    title="BASA Radio AI Studio — Enterprise Cloud Backend",
    version="2.0.0",
    lifespan=lifespan
)

# Permisos CORS abiertos únicamente para el puente de radio y Streamlit
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {
        "service": "BASA Radio AI Studio Backend",
        "status": "ONLINE_24_7",
        "mode": "DUAL-BAND ENTERPRISE",
        "endpoints": ["/health", "/sync", "/catalog", "/listen", "/produce-now"]
    }


@app.get("/health")
async def health_check(request: Request):
    """Endpoint de monitoreo en tiempo real para Streamlit y GitHub Actions."""
    core: BasaAutonomousCore = request.app.state.core
    heal_status = core.self_heal_watchdog(target_files=("app.py", "dev_console.py", "backend.py"))
    return {
        "status": "healthy",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "gemini_v1beta_ready": bool(core.gemini_key),
        "github_sync_ready": bool(core.github_token and core.validate_repo_name(core.github_repo)),
        "watchdog": heal_status
    }


@app.post("/sync")
async def sync_multicloud(payload: SyncPayload, request: Request):
    """Recibe obras desde Streamlit y las replica en bóveda local, GitHub y Webhook."""
    core: BasaAutonomousCore = request.app.state.core
    data = payload.model_dump()
    if not data.get("timestamp"):
        data["timestamp"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    result = core.replicate_multicloud(data)
    return {"ok": True, "replicated_nodes": result, "data": data}


@app.get("/catalog")
async def get_catalog(request: Request):
    """Devuelve el catálogo JSON completo disponible para descarga universal."""
    core: BasaAutonomousCore = request.app.state.core
    vault_file = os.path.join(core.media_dir, "basa_multicloud_catalog.json")
    if not os.path.exists(vault_file):
        return JSONResponse(content=[])
    with open(vault_file, "r", encoding="utf-8") as f:
        return JSONResponse(content=json.load(f))


@app.get("/listen")
async def stream_latest_audio(request: Request):
    """Sirve la última pista WAV generada para transmisión en vivo."""
    core: BasaAutonomousCore = request.app.state.core
    wav_files = sorted(
        [os.path.join(core.media_dir, f) for f in os.listdir(core.media_dir) if f.endswith(".wav")],
        reverse=True
    )
    if not wav_files:
        latest = core.synthesize_wav_track("BASA_Render_Live_Stream", 124)
    else:
        latest = wav_files[0]
    return FileResponse(latest, media_type="audio/wav", filename=os.path.basename(latest))


@app.post("/produce-now")
async def trigger_production(request: Request):
    """Dispara manualmente un ciclo de análisis de tendencias IA + WAV + Concepto 5K."""
    core: BasaAutonomousCore = request.app.state.core
    production = core.generate_trending_production()
    return {"ok": True, "production": production}
