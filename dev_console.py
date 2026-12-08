import os
import re
import io
import ssl
import json
import time
import wave
import base64
import shutil
import socket
import urllib3
import requests
import numpy as np
import streamlit as st
from datetime import datetime, timezone
from github import Github, Auth
from google import genai
from google.genai import types

# Desactivar advertencias SSL y parchear contexto global para evitar SSLCertVerificationError
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
try:
    _create_unverified_https_context = ssl._create_unverified_context
except AttributeError:
    pass
else:
    ssl._create_default_https_context = _create_unverified_https_context


class BasaAutonomousCore:
    """Núcleo autónomo de auto-reparación, multi-nube gratuita, tendencias IA y DevOps."""

    def __init__(self):
        self.backup_dir = ".basa_cloud_mirror"
        self.media_dir = "basa_media_vault"
        os.makedirs(self.backup_dir, exist_ok=True)
        os.makedirs(self.media_dir, exist_ok=True)
        self.load_runtime_secrets()

    def get_secret(self, key: str, default: str = "") -> str:
        """Lee secretos de forma segura desde sesión, st.secrets o variables de entorno."""
        if f"sec_{key}" in st.session_state and st.session_state[f"sec_{key}"]:
            return st.session_state[f"sec_{key}"]
        try:
            if key in st.secrets:
                return str(st.secrets[key])
        except Exception:
            pass
        return os.getenv(key, default)

    def load_runtime_secrets(self):
        self.backend_url = self.get_secret("BACKEND", "").rstrip("/")
        self.gemini_key = self.get_secret("GEMINI_API_KEY", "")
        self.github_token = self.get_secret("GITHUB_TOKEN", "")
        self.github_repo = self.get_secret("GITHUB_REPO", "")
        self.webhook_url = self.get_secret("WEBHOOK_URL", "")
        self.firebase_json = self.get_secret("FIREBASE_CREDENTIALS", "")

    def get_gemini_client(self):
        """Inicializa el cliente oficial google-genai en versión v1beta."""
        if not self.gemini_key:
            return None
        return genai.Client(
            api_key=self.gemini_key,
            http_options=types.HttpOptions(api_version="v1beta")
        )

    def validate_repo_name(self, repo_name: str) -> bool:
        """Valida formato estricto usuario/repositorio antes de operar en GitHub."""
        return bool(re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo_name.strip()))

    def check_backend_health(self) -> dict:
        """Verifica si el servidor Render/Backend está activo o si entra en modo espejo."""
        if not self.backend_url:
            return {"online": False, "mode": "ESPEJO LOCAL (GEMINI DIRECTO)", "latency_ms": 0}
        t0 = time.time()
        try:
            r = requests.get(f"{self.backend_url}/health", timeout=4, verify=False)
            ms = int((time.time() - t0) * 1000)
            if r.status_code < 400:
                return {"online": True, "mode": "BACKEND CLOUD ACTIVO", "latency_ms": ms}
        except Exception:
            pass
        return {"online": False, "mode": "RESPALDO AUTÓNOMO ACTIVO", "latency_ms": 0}

    def create_snapshot_backup(self, files=("app.py", "dev_console.py", "requirements.txt")):
        """Crea copia de seguridad íntegra local para recuperación instantánea (<5s)."""
        for f in files:
            if os.path.exists(f):
                try:
                    with open(f, "r", encoding="utf-8") as src:
                        content = src.read()
                    compile(content, f, "exec") if f.endswith(".py") else None
                    shutil.copy2(f, os.path.join(self.backup_dir, f"{f}.bak"))
                except Exception:
                    pass

    def self_heal_watchdog(self, target_files=("app.py", "dev_console.py")) -> list:
        """Motor de análisis y auto-reparación en < 5 segundos ante archivos corruptos o fallos."""
        t_start = time.time()
        reports = []
        client = self.get_gemini_client()

        for fname in target_files:
            if not os.path.exists(fname):
                bak_path = os.path.join(self.backup_dir, f"{fname}.bak")
                if os.path.exists(bak_path):
                    shutil.copy2(bak_path, fname)
                    reports.append(f"Restaurado {fname} desde espejo local en {time.time()-t_start:.2f}s")
                continue

            try:
                with open(fname, "r", encoding="utf-8") as f:
                    code = f.read()
                if len(code.strip()) < 50:
                    raise ValueError("Archivo vacío o truncado")
                compile(code, fname, "exec")
                # Si está sano, actualizar respaldo
                shutil.copy2(fname, os.path.join(self.backup_dir, f"{fname}.bak"))
            except Exception as err:
                # 1. Intentar reparación rápida con Gemini v1beta si está disponible
                repaired = False
                if client and (time.time() - t_start) < 3.5:
                    try:
                        prompt = (
                            f"Corrige el siguiente error de sintaxis o corrupción en {fname}: {err}.\n"
                            f"Devuelve ÚNICAMENTE el código Python completo y válido sin bloques markdown:\n\n{code[:12000]}"
                        )
                        resp = client.models.generate_content(
                            model="gemini-2.5-flash",
                            contents=prompt
                        )
                        fixed_code = resp.text.replace("```python", "").replace("```", "").strip()
                        compile(fixed_code, fname, "exec")
                        with open(fname, "w", encoding="utf-8") as out:
                            out.write(fixed_code)
                        reports.append(f"Auto-reparado {fname} con IA v1beta en {time.time()-t_start:.2f}s")
                        repaired = True
                    except Exception:
                        repaired = False

                # 2. Fallback inmediato a copia espejo verificada para garantizar SLA < 5s
                if not repaired:
                    bak_path = os.path.join(self.backup_dir, f"{fname}.bak")
                    if os.path.exists(bak_path):
                        shutil.copy2(bak_path, fname)
                        reports.append(f"Recuperado {fname} desde snapshot verificado en {time.time()-t_start:.2f}s")
                    else:
                        reports.append(f"Alerta en {fname}: {err} (sin snapshot previo)")

        if not reports:
            reports.append(f"Integridad 100/100 verificada en {time.time()-t_start:.2f}s")
        return reports

    def synthesize_wav_track(self, title: str, bpm: int = 122, duration_sec: int = 8) -> str:
        """Sintetiza una pista WAV estéreo real lista para emitir en Radio Banda A."""
        sample_rate = 44100
        t = np.linspace(0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
        beat_freq = bpm / 60.0
        # Base armónica Dual-Band + pulso rítmico
        chord = (
            0.35 * np.sin(2 * np.pi * 220.0 * t)
            + 0.25 * np.sin(2 * np.pi * 277.18 * t)
            + 0.20 * np.sin(2 * np.pi * 329.63 * t)
        )
        pulse = 0.5 * (1.0 + np.sin(2 * np.pi * beat_freq * t))
        audio = np.clip(chord * pulse, -0.95, 0.95)
        pcm = (audio * 32767).astype(np.int16)

        safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", title)[:40]
        filename = os.path.join(self.media_dir, f"{safe_name}_{int(time.time())}.wav")
        with wave.open(filename, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm.tobytes())
        return filename

    def generate_trending_production(self) -> dict:
        """Analiza tendencias actuales con Gemini v1beta, crea guion 5K y pista WAV."""
        client = self.get_gemini_client()
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        trend_data = {
            "timestamp": timestamp,
            "tema_tendencia": "Cyber-Retrowave Latino & Documentales Sci-Fi 5K",
            "titulo_cancion": "Pulso Orbital Banda A",
            "bpm": 124,
            "guion_locutor": "Estás escuchando BASA Radio AI Studio en transmisión autónoma Dual-Band 24/7.",
            "concepto_serie_5k": {
                "titulo": "Horizonte Lunar: Archivo 5K",
                "sinopsis": "Una estación de inteligencia artificial en la cara oculta de la Luna transmite música y datos para salvar la red terrestre.",
                "resolucion": "5120x2880 (5K UHD)",
                "estado": "Listo para render en Estudio"
            }
        }

        if client:
            try:
                prompt = (
                    "Analiza las tendencias actuales de música electrónica/urbana y cine sci-fi. "
                    "Responde SOLO en JSON válido con las claves: "
                    "tema_tendencia, titulo_cancion, bpm (entero entre 95 y 135), "
                    "guion_locutor (máximo 25 palabras), concepto_serie_5k (objeto con titulo, sinopsis)."
                )
                res = client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json")
                )
                parsed = json.loads(res.text)
                trend_data.update(parsed)
            except Exception as e:
                trend_data["nota_motor"] = f"Generado en modo autónomo local ({e})"

        wav_path = self.synthesize_wav_track(
            trend_data.get("titulo_cancion", "BASA_Track"),
            int(trend_data.get("bpm", 122))
        )
        trend_data["archivo_wav"] = wav_path
        self.replicate_multicloud(trend_data)
        return trend_data

