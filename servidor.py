#!/usr/bin/env python3
"""BASA Dealer Full Pro - servidor local (solo biblioteca estándar de Python)."""
import argparse, contextlib, datetime, hashlib, hmac, ipaddress, json, os, secrets, socket, sqlite3, time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

AQUI = os.path.dirname(os.path.abspath(__file__))
DATOS = os.environ.get("BASA_DATOS", os.path.join(AQUI, "datos"))
ROLES = ("admin", "operador", "consulta")
SESION = 12 * 3600
fallos = {}

class Error(Exception):
    def __init__(self, code, msg): self.code, self.msg = code, msg

@contextlib.contextmanager
def db():
    c = sqlite3.connect(os.path.join(DATOS, "basa.db"), timeout=15)
    try:
        with c: yield c
    finally: c.close()

def iniciar():
    os.makedirs(os.path.join(DATOS, "respaldos"), exist_ok=True)
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT UNIQUE, salt BLOB, hash BLOB, role TEXT);
        CREATE TABLE IF NOT EXISTS companies(id INTEGER PRIMARY KEY, name TEXT, rev INTEGER, state TEXT);
        CREATE TABLE IF NOT EXISTS access(user INTEGER, company INTEGER, UNIQUE(user,company));
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user INTEGER, expires REAL);
        CREATE TABLE IF NOT EXISTS log(at TEXT, user TEXT, action TEXT);""")

def respaldar():
    destino = os.path.join(DATOS, "respaldos", f"basa-{datetime.date.today()}.db")
    tmp = destino + f".{secrets.token_hex(4)}.tmp"
    with db() as c, contextlib.closing(sqlite3.connect(tmp)) as d:
        c.backup(d)
    os.replace(tmp, destino)

def clave(p, salt): return hashlib.pbkdf2_hmac("sha256", p.encode(), salt, 600_000)
def anotar(c, u, a): c.execute("INSERT INTO log VALUES(?,?,?)", (datetime.datetime.now().isoformat(" ", "seconds"), u, a))

def nuevo_usuario(c, name, password, role):
    name = str(name).strip().lower()
    if not name or len(name) > 40 or "<" in name: raise Error(400, "Usuario inválido.")
    if len(str(password)) < 10: raise Error(400, "La contraseña debe tener al menos 10 caracteres.")
    if role not in ROLES: raise Error(400, "Rol inválido.")
    salt = secrets.token_bytes(16)
    try: return c.execute("INSERT INTO users(name,salt,hash,role) VALUES(?,?,?,?)", (name, salt, clave(str(password), salt), role)).lastrowid
    except sqlite3.IntegrityError: raise Error(400, "Ese usuario ya existe.")

def limpio(x, n=0):
    """Rechaza marcas HTML en cualquier texto guardado."""
    if n > 12: raise Error(400, "Datos inválidos.")
    if isinstance(x, str) and "<" in x: raise Error(400, "No se permite el carácter < en los datos.")
    if isinstance(x, dict):
        for k, v in x.items(): limpio(k, n + 1); limpio(v, n + 1)
    if isinstance(x, list):
        for v in x: limpio(v, n + 1)

class H(BaseHTTPRequestHandler):
    server_version = "BASA"
    timeout = 30
    def log_message(self, *a): pass

    def enviar(self, code, body, tipo="application/json", cookie=None):
        data = body.encode() if isinstance(body, str) else json.dumps(body, allow_nan=False).encode()
        self.send_response(code)
        for k, v in (("Content-Type", tipo + "; charset=utf-8"), ("Content-Length", str(len(data))), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
                     ("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'")):
            self.send_header(k, v)
        if cookie is not None:
            self.send_header("Set-Cookie", f"s={cookie}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESION if cookie else 0}")
        self.end_headers(); self.wfile.write(data)

    def token(self):
        m = SimpleCookie(self.headers.get("Cookie", "")).get("s")
        return hashlib.sha256(m.value.encode()).hexdigest() if m else ""

    def usuario(self, c):
        r = c.execute("SELECT u.id,u.name,u.role FROM sessions s JOIN users u ON u.id=s.user WHERE token=? AND expires>?", (self.token(), time.time())).fetchone()
        if not r: raise Error(401, "Inicia sesión.")
        return dict(zip(("id", "name", "role"), r))

    def empresa(self, c, u, q):
        try: cid = int(q["c"][0])
        except (KeyError, ValueError): raise Error(400, "Falta la empresa.")
        if u["role"] != "admin" and not c.execute("SELECT 1 FROM access WHERE user=? AND company=?", (u["id"], cid)).fetchone():
            raise Error(403, "No tienes acceso a esta empresa.")
        return cid

    def atender(self, metodo):
        try:
            host = urlparse("//" + self.headers.get("Host", "")).hostname or ""
            if host != "localhost":
                try: ipaddress.ip_address(host)
                except ValueError: raise Error(403, "Usa localhost o la dirección IP de la laptop.")
            url = urlparse(self.path); q = parse_qs(url.query); body = {}
            if metodo != "GET":
                if self.headers.get("X-BASA") != "1": raise Error(403, "Solicitud rechazada.")
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    if not 0 <= n <= 8_000_000: raise Error(413, "Datos demasiado grandes.")
                    body = json.loads(self.rfile.read(n) or b"{}", parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
                except (ValueError, RecursionError): raise Error(400, "Datos inválidos.")
                if not isinstance(body, dict): raise Error(400, "Datos inválidos.")
            if metodo == "GET" and url.path == "/":
                with open(os.path.join(AQUI, "index.html"), encoding="utf-8") as f: return self.enviar(200, f.read(), "text/html")
            self.api(metodo, url.path, q, body)
        except Error as e: self.enviar(e.code, {"error": e.msg})
        except Exception as e:
            print("Error interno:", repr(e)); self.enviar(500, {"error": "Error interno del servidor."})

    def api(self, m, ruta, q, b):
        cambio, cookie, res = False, None, {"ok": True}
        with db() as c:
            if m != "GET": c.execute("BEGIN IMMEDIATE")
            hay = c.execute("SELECT 1 FROM users").fetchone()
            if (m, ruta) == ("GET", "/api/estado"):
                if not hay: res = {"setup": True}
                else:
                    u = self.usuario(c)
                    filas = c.execute("SELECT id,name FROM companies WHERE ?='admin' OR id IN (SELECT company FROM access WHERE user=?) ORDER BY id", (u["role"], u["id"])).fetchall()
                    res = {"user": u, "companies": [{"id": i, "name": n} for i, n in filas]}
            elif (m, ruta) == ("POST", "/api/instalar"):
                if hay: raise Error(403, "El sistema ya está configurado.")
                if not ipaddress.ip_address(self.client_address[0]).is_loopback: raise Error(403, "Haz la primera configuración desde la laptop.")
                nuevo_usuario(c, b.get("name", ""), b.get("password", ""), "admin"); cambio = True
            elif (m, ruta) == ("POST", "/api/entrar"):
                ip = self.client_address[0]; n, t = fallos.get(ip, (0, 0))
                if n >= 5 and time.time() - t < 300: raise Error(429, "Demasiados intentos. Espera 5 minutos.")
                r = c.execute("SELECT id,salt,hash FROM users WHERE name=?", (str(b.get("name", "")).strip().lower(),)).fetchone()
                if not r or not hmac.compare_digest(clave(str(b.get("password", "")), r[1]), r[2]):
                    fallos[ip] = (n + 1 if time.time() - t < 300 else 1, time.time()); raise Error(401, "Usuario o contraseña incorrectos.")
                fallos.pop(ip, None); cookie = secrets.token_urlsafe(32)
                c.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
                c.execute("INSERT INTO sessions VALUES(?,?,?)", (hashlib.sha256(cookie.encode()).hexdigest(), r[0], time.time() + SESION))
            else:
                u = self.usuario(c)
                if (m, ruta) == ("POST", "/api/salir"):
                    c.execute("DELETE FROM sessions WHERE token=?", (self.token(),)); cookie = ""
                elif (m, ruta) == ("POST", "/api/empresas"):
                    if u["role"] != "admin": raise Error(403, "Solo el administrador.")
                    nombre = str(b.get("name", "")).strip(); estado = b.get("state"); limpio([nombre, estado])
                    if not nombre or not isinstance(estado, dict): raise Error(400, "Escribe el nombre.")
                    res = {"id": c.execute("INSERT INTO companies(name,rev,state) VALUES(?,1,?)", (nombre, json.dumps(estado))).lastrowid}
                    anotar(c, u["name"], "crea empresa " + nombre); cambio = True
                elif (m, ruta) == ("POST", "/api/usuarios"):
                    if u["role"] != "admin": raise Error(403, "Solo el administrador.")
                    uid = nuevo_usuario(c, b.get("name", ""), b.get("password", ""), b.get("role"))
                    cid = self.empresa(c, u, {"c": [str(b.get("company"))]})
                    c.execute("INSERT INTO access VALUES(?,?)", (uid, cid)); anotar(c, u["name"], f"crea usuario {uid}"); cambio = True
                elif (m, ruta) == ("GET", "/api/datos"):
                    cid = self.empresa(c, u, q)
                    r = c.execute("SELECT rev,state FROM companies WHERE id=?", (cid,)).fetchone()
                    if not r: raise Error(404, "Empresa no encontrada.")
                    res = {"rev": r[0], "state": json.loads(r[1])}
                elif (m, ruta) == ("PUT", "/api/datos"):
                    cid = self.empresa(c, u, q)
                    if u["role"] == "consulta": raise Error(403, "Tu usuario es solo de consulta.")
                    s = b.get("state"); limpio(s)
                    if not isinstance(s, dict) or s.get("v") != 1: raise Error(400, "Datos inválidos.")
                    if c.execute("UPDATE companies SET state=?, rev=rev+1 WHERE id=? AND rev=?", (json.dumps(s, allow_nan=False), cid, b.get("rev"))).rowcount != 1:
                        raise Error(409, "Otro equipo guardó cambios primero. Se recargaron los datos; repite la operación.")
                    res = {"rev": b["rev"] + 1}; anotar(c, u["name"], f"guarda empresa {cid} rev {res['rev']}"); cambio = True
                else: raise Error(404, "No encontrado.")
        if cambio:
            try: respaldar()
            except Exception as e:
                print("AVISO: no se pudo respaldar:", repr(e)); res["aviso"] = "Guardado, pero falló el respaldo."
        self.enviar(200, res, cookie=cookie)

    def do_GET(self): self.atender("GET")
    def do_POST(self): self.atender("POST")
    def do_PUT(self): self.atender("PUT")

if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("--red", action="store_true", help="permitir el celular en tu Wi-Fi"); a.add_argument("--puerto", type=int, default=8000); o = a.parse_args()
    iniciar(); respaldar()
    srv = ThreadingHTTPServer(("0.0.0.0" if o.red else "127.0.0.1", o.puerto), H)
    print(f"En la laptop:   http://localhost:{o.puerto}")
    if o.red:
        try:
            with contextlib.closing(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) as s:
                s.connect(("10.255.255.255", 1)); print(f"En el celular:  http://{s.getsockname()[0]}:{o.puerto}")
        except OSError: print("No pude detectar la IP; búscala en los ajustes de red.")
        print("Usa --red solo en una Wi-Fi privada: la conexión no va cifrada.")
    print("Deja esta ventana abierta. Ctrl+C para detener.")
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
