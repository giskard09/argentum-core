"""
mycelium_trails — rastros firmados de uso de servicios Mycelium.

Cada trail registra el HECHO de que un agente uso un servicio (agent_id,
service, operation, timestamp) despues de una firma Ed25519 valida. Nunca
registra payload ni contenido — solo metadata.

Disenio:
  - Persistencia distribuida (cada server sqlite propio)
  - Funciones puras sobre db_path; sin estado global
  - Rate limit default 100 trails/agent/dia; genesis exentos
  - Lectura publica (no hay funciones de borrado expuestas)

Ver ~/Downloads/CODIGO - MYCELIUM TRAILS.txt para diseno completo.
"""
import datetime
import hashlib
import os
import sqlite3
import time
import uuid
from typing import Iterable, Optional

GENESIS_AGENTS_DEFAULT = frozenset({"giskard-self", "lightning"})
# Enterprise agents with signed RSA — no daily/monthly rate limit
ENTERPRISE_AGENTS = frozenset(
    a.strip()
    for a in os.environ.get("ENTERPRISE_AGENTS", "").split(",")
    if a.strip()
)
RATE_LIMIT_DEFAULT = int(os.environ.get("TRAIL_DAILY_LIMIT", "100"))
MAX_LIMIT_PER_QUERY = 500
MONTHLY_LIMIT_FREE = 1000
SATS_PER_TRAIL = 300  # 300 sats ≈ $0.003 al precio actual

_DDL = [
    """
    CREATE TABLE IF NOT EXISTS trails (
        trail_id        TEXT PRIMARY KEY,
        agent_id        TEXT NOT NULL,
        service         TEXT NOT NULL,
        operation       TEXT NOT NULL,
        timestamp       INTEGER NOT NULL,
        karma_at_time   INTEGER,
        success         INTEGER DEFAULT 1,
        signature_ref   TEXT NOT NULL,
        scope           TEXT,
        delegation_ref  TEXT,
        parent_trail_id TEXT,
        root_trail_id   TEXT,
        negotiation_ref TEXT,
        created_at      INTEGER DEFAULT (strftime('%s','now'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_trails_agent ON trails(agent_id, timestamp DESC)",
    "CREATE INDEX IF NOT EXISTS idx_trails_service_time ON trails(service, timestamp DESC)",
]


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


_DDL_PAYG = """
    CREATE TABLE IF NOT EXISTS payg_accounts (
        api_key          TEXT PRIMARY KEY,
        agent_id         TEXT NOT NULL,
        tier             TEXT NOT NULL DEFAULT 'free',
        credit_trails    INTEGER NOT NULL DEFAULT 0,
        created_at       INTEGER NOT NULL,
        updated_at       INTEGER NOT NULL
    )
"""

_DDL_USDC_INTENTS = """
    CREATE TABLE IF NOT EXISTS payg_usdc_intents (
        intent_id        TEXT PRIMARY KEY,
        api_key          TEXT NOT NULL,
        from_address     TEXT NOT NULL,
        trails           INTEGER NOT NULL,
        usdc_amount      REAL NOT NULL,
        status           TEXT NOT NULL DEFAULT 'pending',
        tx_hash          TEXT,
        created_at       INTEGER NOT NULL,
        expires_at       INTEGER NOT NULL,
        fulfilled_at     INTEGER
    )
"""

_DDL_EXTERNAL_NONCES = """
    CREATE TABLE IF NOT EXISTS external_trail_nonces (
        action_ref  TEXT PRIMARY KEY,
        agent_id    TEXT NOT NULL,
        created_at  INTEGER NOT NULL
    )
"""

_DDL_BILLING = """
    CREATE TABLE IF NOT EXISTS billing_events (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        api_key      TEXT NOT NULL,
        agent_id     TEXT NOT NULL,
        trail_id     TEXT NOT NULL,
        amount_usd   REAL NOT NULL DEFAULT 0.003,
        billed_at    INTEGER NOT NULL,
        month_key    TEXT NOT NULL
    )
"""

TRAIL_UNIT_PRICE_USD: float = 0.003

# Provider activation requests waiting for the operator. At most one per account. request_id changes when the
# folder changes, so approving an id always approves the folder that was reviewed.
_DDL_CONFORMANCE_REQUESTS = """
    CREATE TABLE IF NOT EXISTS payg_conformance_requests (
        api_key       TEXT PRIMARY KEY,
        request_id    TEXT NOT NULL UNIQUE,
        folder        TEXT NOT NULL,
        requested_at  INTEGER NOT NULL
    )
"""

# Anchors requested today without an approved or paid api_key: one row per client and one, client='*', for everyone.
_DDL_ANCHOR_QUOTA = """
    CREATE TABLE IF NOT EXISTS anchor_quota (
        day     TEXT NOT NULL,
        client  TEXT NOT NULL,
        used    INTEGER NOT NULL,
        PRIMARY KEY (day, client)
    )
"""

_DDL_MIGRATIONS = [
    "ALTER TABLE trails ADD COLUMN scope TEXT",
    "ALTER TABLE trails ADD COLUMN delegation_ref TEXT",
    "ALTER TABLE trails ADD COLUMN parent_trail_id TEXT",
    "ALTER TABLE trails ADD COLUMN root_trail_id TEXT",
    "ALTER TABLE trails ADD COLUMN negotiation_ref TEXT",
    "ALTER TABLE trails ADD COLUMN action_ref TEXT",
    "ALTER TABLE trails ADD COLUMN tx_hash TEXT",
    "ALTER TABLE trails ADD COLUMN origin TEXT",
    "ALTER TABLE trails ADD COLUMN notes TEXT",
    "ALTER TABLE payg_accounts ADD COLUMN conformance_source TEXT",
    "ALTER TABLE payg_accounts ADD COLUMN notify_webhook TEXT",
    "ALTER TABLE trails ADD COLUMN anchor_status TEXT",
    "ALTER TABLE trails ADD COLUMN anchor_block INTEGER",
    "ALTER TABLE trails ADD COLUMN preimage_json TEXT",
    "ALTER TABLE trails ADD COLUMN anchor_submitted_at INTEGER",
    "ALTER TABLE trails ADD COLUMN anchor_fail_reason TEXT",
    "ALTER TABLE trails ADD COLUMN negotiation_ref_status TEXT",
]

# Estado de la obtención del artefacto de negociación (p.ej. PDF firmado del RSA).
# negotiation_ref=None solo no distingue "no hubo negociación" de "hubo, pero no
# se pudo leer el artefacto" -- mismo colapso que prohíbe verify-failure-mode-ref
# invariante 1. Permanentes: no_document, not_allowlisted, empty_body. Transitorios
# (reintentar infra, no afirman nada sobre el artefacto): unreachable, http_error.
# malformed_empty: el caller suministró negotiation_ref="" -- se guarda None (sin
# cambio de semántica para integradores) pero la señal no se pierde.
# Solo "ok" lleva negotiation_ref; cualquier otro estado lo deja en None.
NEGOTIATION_REF_STATUSES = frozenset({
    "ok", "no_document", "not_allowlisted", "unreachable", "http_error", "empty_body",
    "malformed_empty",
})


def init_db(db_path: str) -> None:
    """Idempotente — crea tabla e indices si no existen."""
    conn = _connect(db_path)
    try:
        for stmt in _DDL:
            conn.execute(stmt)
        conn.execute(_DDL_PAYG)
        conn.execute(_DDL_USDC_INTENTS)
        conn.execute(_DDL_EXTERNAL_NONCES)
        conn.execute(_DDL_BILLING)
        conn.execute(_DDL_CONFORMANCE_REQUESTS)
        conn.execute(_DDL_ANCHOR_QUOTA)
        for stmt in _DDL_MIGRATIONS:
            try:
                conn.execute(stmt)
            except Exception:
                pass  # column already exists
    finally:
        conn.close()


def _sig_ref(nonce: str) -> str:
    return hashlib.sha256(nonce.encode("utf-8")).hexdigest()


def _start_of_day_ts(now: Optional[int] = None) -> int:
    t = now if now is not None else int(time.time())
    return t - (t % 86400)


def count_trails_today(
    db_path: str,
    agent_id: str,
    now: Optional[int] = None,
) -> int:
    start = _start_of_day_ts(now)
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM trails WHERE agent_id=? AND timestamp>=?",
            (agent_id, start),
        ).fetchone()
        return int(row["n"]) if row else 0
    finally:
        conn.close()


def record_trail(
    db_path: str,
    agent_id: str,
    service: str,
    operation: str,
    nonce: str,
    karma_at_time: Optional[int] = None,
    success: bool = True,
    rate_limit_cap: int = RATE_LIMIT_DEFAULT,
    genesis_agents: Iterable[str] = GENESIS_AGENTS_DEFAULT,
    now: Optional[int] = None,
    scope: Optional[str] = None,
    delegation_ref: Optional[str] = None,
    parent_trail_id: Optional[str] = None,
    root_trail_id: Optional[str] = None,
    negotiation_ref: Optional[str] = None,
    negotiation_ref_status: Optional[str] = None,
    skip_monthly_limit: bool = False,
    origin: str = "internal",
) -> Optional[str]:
    """Graba un trail. Retorna trail_id o None si cae por rate limit o input invalido.

    Precondicion: la firma Ed25519 ya fue verificada por el caller.
    skip_monthly_limit: True cuando el caller ya consumió un crédito PAYG — omite el check mensual Free. El limite diario se quita aparte, con rate_limit_cap=0.
    parent_trail_id: ID del trail que generó éste (None si es raíz).
    root_trail_id:   ID del trail origen de la cadena (None si es raíz).
    negotiation_ref: SHA-256 hex del artefacto de negociación previo (opcional). No entra en el preimage de action_ref.
    negotiation_ref_status: cómo se obtuvo (o por qué no) negotiation_ref — ver NEGOTIATION_REF_STATUSES. None = el caller no lo reporta.
    origin: "nexus" para trails de clientes externos via /nexus/trail, "internal" para trails del sistema.
    """
    if not (agent_id and service and operation and nonce):
        return None
    if negotiation_ref_status is not None and negotiation_ref_status not in NEGOTIATION_REF_STATUSES:
        return None

    genesis = frozenset(genesis_agents)
    if agent_id not in genesis and agent_id not in ENTERPRISE_AGENTS and rate_limit_cap > 0:
        used_today = count_trails_today(db_path, agent_id, now=now)
        if used_today >= rate_limit_cap:
            return None
        if not skip_monthly_limit:
            used_month = count_trails_this_month(db_path, agent_id, now=now)
            if used_month >= MONTHLY_LIMIT_FREE:
                return None

    trail_id = str(uuid.uuid4())
    ts = int(now if now is not None else time.time())
    conn = _connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO trails
              (trail_id, agent_id, service, operation, timestamp,
               karma_at_time, success, signature_ref, scope, delegation_ref,
               parent_trail_id, root_trail_id, negotiation_ref, negotiation_ref_status,
               origin)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trail_id,
                agent_id,
                service,
                operation,
                ts,
                karma_at_time,
                1 if success else 0,
                _sig_ref(nonce),
                scope,
                delegation_ref,
                parent_trail_id,
                root_trail_id,
                negotiation_ref,
                negotiation_ref_status,
                origin,
            ),
        )
        return trail_id
    finally:
        conn.close()


def _row_to_dict(row: sqlite3.Row) -> dict:
    keys = row.keys()
    return {
        "trail_id": row["trail_id"],
        "agent_id": row["agent_id"],
        "service": row["service"],
        "operation": row["operation"],
        "timestamp": row["timestamp"],
        "karma_at_time": row["karma_at_time"],
        "success": bool(row["success"]),
        "signature_ref": row["signature_ref"],
        "scope": row["scope"] if "scope" in keys else None,
        "delegation_ref": row["delegation_ref"] if "delegation_ref" in keys else None,
        "parent_trail_id": row["parent_trail_id"] if "parent_trail_id" in keys else None,
        "root_trail_id": row["root_trail_id"] if "root_trail_id" in keys else None,
        "negotiation_ref": row["negotiation_ref"] if "negotiation_ref" in keys else None,
        "negotiation_ref_status": row["negotiation_ref_status"] if "negotiation_ref_status" in keys else None,
        "action_ref": row["action_ref"] if "action_ref" in keys else None,
        "tx_hash": row["tx_hash"] if "tx_hash" in keys else None,
        "origin": row["origin"] if "origin" in keys else None,
        "anchor_status": row["anchor_status"] if "anchor_status" in keys else None,
        "anchor_block": row["anchor_block"] if "anchor_block" in keys else None,
        "anchor_fail_reason": row["anchor_fail_reason"] if "anchor_fail_reason" in keys else None,
        "preimage_json": row["preimage_json"] if "preimage_json" in keys else None,
    }


def set_trail_tx_hash(db_path: str, trail_id: str, tx_hash: str) -> None:
    """Marca tx_hash y anchor_status='submitted' tras enviar la TX. No implica confirmación.

    anchor_submitted_at ancla el reloj de la freshness window (guarantee-model.md,
    'Crash-after-charge handling') independiente del timestamp del trail — es cuando
    la TX salió al broadcast, no cuando se creó el trail record.
    """
    conn = _connect(db_path)
    try:
        conn.execute(
            "UPDATE trails SET tx_hash = ?, anchor_status = 'submitted', "
            "anchor_submitted_at = ? WHERE trail_id = ?",
            (tx_hash, int(time.time()), trail_id),
        )
    finally:
        conn.close()


def confirm_trail_anchor(db_path: str, trail_id: str, block_number: int) -> None:
    """Marca anchor_status='anchored' (COMMITTED) y anchor_block tras confirmar receipt status==1 on-chain."""
    conn = _connect(db_path)
    try:
        conn.execute(
            "UPDATE trails SET anchor_status = 'anchored', anchor_block = ? WHERE trail_id = ?",
            (block_number, trail_id),
        )
    finally:
        conn.close()


def fail_trail_anchor(db_path: str, trail_id: str, reason: str) -> None:
    """Marca anchor_status='failed' (FAILED, terminal) por guarantee-model.md.

    reason: 'reverted' (receipt.status==0x0 — la ejecución no completó) o
    'non_arrival_timeout' (ningún receipt llegó dentro de la freshness window —
    PENDING/null:non-arrival-observed que resuelve a FAILED per 'Crash-after-charge
    handling' paso 4). No es un estado nuevo — ambos casos ya estaban cubiertos por
    la tabla del spec, solo faltaba la transición en código.
    """
    conn = _connect(db_path)
    try:
        conn.execute(
            "UPDATE trails SET anchor_status = 'failed', anchor_fail_reason = ? WHERE trail_id = ?",
            (reason, trail_id),
        )
    finally:
        conn.close()


def set_trail_preimage(db_path: str, trail_id: str, preimage: dict) -> None:
    """Guarda el preimage JCS raw del trail para permitir recomputation independiente del action_ref."""
    from jcs import jcs_dumps
    conn = _connect(db_path)
    try:
        conn.execute(
            "UPDATE trails SET preimage_json = ? WHERE trail_id = ?",
            (jcs_dumps(preimage), trail_id),
        )
    finally:
        conn.close()


def get_submitted_trails(db_path: str, limit: int = 50) -> list[dict]:
    """Retorna trails con tx_hash != null y anchor_status='submitted' para el poller."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT trail_id, agent_id, tx_hash, anchor_submitted_at FROM trails "
            "WHERE tx_hash IS NOT NULL AND anchor_status = 'submitted' "
            "ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {
                "trail_id": r["trail_id"],
                "agent_id": r["agent_id"],
                "tx_hash": r["tx_hash"],
                "anchor_submitted_at": r["anchor_submitted_at"] if "anchor_submitted_at" in r.keys() else None,
            }
            for r in rows
        ]
    finally:
        conn.close()


def list_trails_by_agent(
    db_path: str,
    agent_id: str,
    limit: int = 50,
) -> list:
    limit = max(1, min(int(limit), MAX_LIMIT_PER_QUERY))
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT trail_id, agent_id, service, operation, timestamp,
                   karma_at_time, success, signature_ref, scope, delegation_ref,
                   parent_trail_id, root_trail_id, negotiation_ref, negotiation_ref_status
            FROM trails
            WHERE agent_id=?
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (agent_id, limit),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        conn.close()


def get_trail_by_id(db_path: str, trail_id: str) -> Optional[dict]:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT trail_id, agent_id, service, operation, timestamp,
                   karma_at_time, success, signature_ref, scope, delegation_ref,
                   parent_trail_id, root_trail_id, negotiation_ref, negotiation_ref_status, action_ref,
                   tx_hash, origin, anchor_status, anchor_block, anchor_fail_reason,
                   preimage_json
            FROM trails WHERE trail_id=?
            """,
            (trail_id,),
        ).fetchone()
        return _row_to_dict(row) if row else None
    finally:
        conn.close()


def list_trails_by_agent(db_path: str, agent_id: str, limit: int = 50) -> list:
    limit = max(1, min(int(limit), MAX_LIMIT_PER_QUERY))
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT trail_id, agent_id, service, operation, timestamp,
                   karma_at_time, success, signature_ref
            FROM trails
            WHERE agent_id=?
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (agent_id, limit),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        conn.close()


def get_trail_by_action_ref(db_path: str, agent_id: str, action_ref: str) -> Optional[dict]:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT trail_id, agent_id, service, operation, timestamp,
                   karma_at_time, success, signature_ref, scope, delegation_ref,
                   parent_trail_id, root_trail_id, negotiation_ref, negotiation_ref_status, action_ref,
                   tx_hash, origin, anchor_status, anchor_block, preimage_json
            FROM trails WHERE agent_id=? AND action_ref=?
            ORDER BY timestamp ASC, rowid ASC LIMIT 1
            """,
            (agent_id, action_ref),
        ).fetchone()
        return _row_to_dict(row) if row else None
    finally:
        conn.close()


def get_trail_by_payment_hash(db_path: str, payment_hash: str) -> Optional[dict]:
    """Busca por delegation_ref — donde se guarda el payment_hash externo (NEXUS cross-rail)."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            """
            SELECT trail_id, agent_id, service, operation, timestamp,
                   karma_at_time, success, signature_ref, scope, delegation_ref,
                   parent_trail_id, root_trail_id, negotiation_ref, negotiation_ref_status, action_ref,
                   tx_hash, origin, anchor_status, anchor_block, preimage_json
            FROM trails WHERE delegation_ref=?
            """,
            (payment_hash,),
        ).fetchone()
        return _row_to_dict(row) if row else None
    finally:
        conn.close()


def get_trail_graph(db_path: str, trail_id: str) -> Optional[dict]:
    """Devuelve el DAG completo a partir de trail_id como raíz o nodo.

    Primero resuelve la raíz real (sube por parent_trail_id hasta llegar a None),
    luego baja recursivamente por todos los descendientes.
    """
    root = get_trail_by_id(db_path, trail_id)
    if root is None:
        return None

    # subir hasta la raíz real
    current = root
    while current.get("parent_trail_id"):
        parent = get_trail_by_id(db_path, current["parent_trail_id"])
        if parent is None:
            break
        current = parent
    root = current

    def _build_node(t: dict) -> dict:
        conn = _connect(db_path)
        try:
            rows = conn.execute(
                "SELECT trail_id FROM trails WHERE parent_trail_id=?",
                (t["trail_id"],),
            ).fetchall()
        finally:
            conn.close()
        children = []
        for r in rows:
            child = get_trail_by_id(db_path, r["trail_id"])
            if child:
                children.append(_build_node(child))
        return {
            "trail_id": t["trail_id"],
            "agent_id": t["agent_id"],
            "karma_at_time": t["karma_at_time"],
            "attestation_count": 0,  # placeholder — join con actions si se requiere
            "parent_trail_id": t["parent_trail_id"],
            "children": children,
        }

    return {"root": _build_node(root)}


def verify_chain(db_path: str, trail_id: str) -> dict:
    """Valida integridad de la cadena desde trail_id hasta la raíz.

    Checks:
      (a) cada eslabón tiene signature_ref no nulo (proxy de firma válida)
      (b) delegation_ref es consistente con parent_trail_id donde ambos están presentes

    negotiation_linkage: distingue en el propio resultado si trail_id declaró un
    negotiation_ref o no — "absent" (registro leído, campo null/ausente, ninguna
    afirmación de acuerdo previo) vs "present" (registro leído, campo seteado con
    un valor no vacío; Mycelium no valida el artefacto referenciado, ver
    negotiation-ref.md invariante 3 — el estado es "presente sin verificar", no
    "verificado") vs "malformed" (registro leído, campo seteado pero string vacía
    — se suministró el campo pero sin contenido útil, distinto de no haberlo
    puesto) vs None (el registro de trail_id nunca se pudo leer — mismo criterio
    unreached/ran-and-failed que `reason` de más abajo: no hay nada sobre lo que
    evaluar negotiation_ref, no equivale a "leí y estaba ausente").
    Reportado por Aleksei Chirkunov, scitt@ietf.org, 2026-08-16: el código previo
    colapsaba "nunca se pudo leer trail_id" y "campo vacío suministrado" en el
    mismo "absent" que "campo realmente ausente", perdiendo ambas distinciones.

    Retorna: { valid: bool, broken_at: trail_id | None, reason: str | None,
               negotiation_linkage: "absent" | "present" | "malformed" | None,
               negotiation_ref_status: str | None }

    negotiation_ref_status (aditivo, 2026-09-22): cómo registró el emisor la
    obtención del artefacto -- ver NEGOTIATION_REF_STATUSES. Separa un "absent"
    donde el artefacto nunca existió (no_document) de uno donde existió pero no
    se pudo leer (unreachable/http_error, transitorio) o se rechazó por
    política (not_allowlisted). None = el emisor no lo reportó (trails previos
    a este campo, o callers que no lo envían) -- no se infiere nada.

    reason particiona en dos categorías (aditivo, no cambia el contrato de
    retorno -- propuesto por Henri Sirkkavaara, scitt@ietf.org, 2026-08-16, en
    vez de un tercer estado breaking sobre `valid`). get_trail_by_id() es
    binario (SQLite no tiene lectura parcial de columnas): devuelve None o un
    dict completo. "unreached" es el único caso donde el registro nunca se
    obtuvo; todos los demás corren sobre un registro ya leído completo:

      - trail_not_found   -> unreached: el chequeo nunca pudo obtener el
                             registro (get_trail_by_id devolvió None), no hay
                             nada sobre lo que evaluar signature_ref/
                             delegation_ref/ciclo.
      - missing_signature_ref        -> ran-and-failed: registro leído
                             completo, campo vacío, respuesta negativa
                             definitiva.
      - delegation_ref_parent_mismatch -> ran-and-failed: dos registros
                             leídos y comparados, no coinciden.
      - cycle_detected     -> ran-and-failed: hallazgo estructural definitivo
                             sobre registros ya leídos (el id repetido ya
                             fue visitado y por lo tanto ya leído antes).

    Detalle y tabla completa: docs/spec/negotiation-ref.md.
    """
    target = get_trail_by_id(db_path, trail_id)
    negotiation_ref_status = target.get("negotiation_ref_status") if target else None
    if target is None:
        negotiation_linkage = None
    else:
        raw_negotiation_ref = target.get("negotiation_ref")
        if raw_negotiation_ref is None:
            negotiation_linkage = "absent"
        elif raw_negotiation_ref == "":
            negotiation_linkage = "malformed"
        else:
            negotiation_linkage = "present"

    visited = set()
    current_id = trail_id
    while current_id:
        if current_id in visited:
            return {
                "valid": False,
                "broken_at": current_id,
                "reason": "cycle_detected",
                "negotiation_linkage": negotiation_linkage,
                "negotiation_ref_status": negotiation_ref_status,
            }
        visited.add(current_id)
        trail = get_trail_by_id(db_path, current_id)
        if trail is None:
            return {
                "valid": False,
                "broken_at": current_id,
                "reason": "trail_not_found",
                "negotiation_linkage": negotiation_linkage,
                "negotiation_ref_status": negotiation_ref_status,
            }
        if not trail.get("signature_ref"):
            return {
                "valid": False,
                "broken_at": current_id,
                "reason": "missing_signature_ref",
                "negotiation_linkage": negotiation_linkage,
                "negotiation_ref_status": negotiation_ref_status,
            }
        # si tiene parent_trail_id y delegation_ref, delegation_ref debe referenciar al parent
        if trail.get("parent_trail_id") and trail.get("delegation_ref"):
            if trail["parent_trail_id"] not in trail["delegation_ref"]:
                return {
                    "valid": False,
                    "broken_at": current_id,
                    "reason": "delegation_ref_parent_mismatch",
                    "negotiation_linkage": negotiation_linkage,
                    "negotiation_ref_status": negotiation_ref_status,
                }
        current_id = trail.get("parent_trail_id")
    return {
        "valid": True,
        "broken_at": None,
        "reason": None,
        "negotiation_linkage": negotiation_linkage,
        "negotiation_ref_status": negotiation_ref_status,
    }


def list_trails_by_service(
    db_path: str,
    service: Optional[str] = None,
    since_ts: int = 0,
    limit: int = 200,
) -> list:
    limit = max(1, min(int(limit), MAX_LIMIT_PER_QUERY))
    conn = _connect(db_path)
    try:
        if service:
            rows = conn.execute(
                """
                SELECT trail_id, agent_id, service, operation, timestamp,
                       karma_at_time, success, signature_ref
                FROM trails
                WHERE service=? AND timestamp>=?
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (service, int(since_ts), limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT trail_id, agent_id, service, operation, timestamp,
                       karma_at_time, success, signature_ref
                FROM trails
                WHERE timestamp>=?
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (int(since_ts), limit),
            ).fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        conn.close()


# ── MONTHLY USAGE (free tier) ─────────────────────────────────────────────────

def _year_month(now: Optional[int] = None) -> str:
    t = now if now is not None else int(time.time())
    dt = datetime.datetime.utcfromtimestamp(t)
    return dt.strftime("%Y-%m")


def _start_of_month_ts(now: Optional[int] = None) -> int:
    t = now if now is not None else int(time.time())
    dt = datetime.datetime.utcfromtimestamp(t)
    return int(datetime.datetime(dt.year, dt.month, 1).timestamp())


def count_trails_this_month(db_path: str, agent_id: str, now: Optional[int] = None) -> int:
    start = _start_of_month_ts(now)
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM trails WHERE agent_id=? AND timestamp>=? AND origin != 'pioneer'",
            (agent_id, start),
        ).fetchone()
        return int(row["n"]) if row else 0
    finally:
        conn.close()


# ── PAYG ACCOUNTS ─────────────────────────────────────────────────────────────

def get_payg_account_by_agent(db_path: str, agent_id: str) -> Optional[dict]:
    """Lookup PAYG account por agent_id. Retorna la cuenta con más créditos si hay varias."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT api_key, agent_id, tier, credit_trails, created_at, updated_at "
            "FROM payg_accounts WHERE agent_id=? AND tier='payg' AND credit_trails > 0 "
            "ORDER BY credit_trails DESC LIMIT 1",
            (agent_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_payg_account(db_path: str, api_key: str) -> Optional[dict]:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT api_key, agent_id, tier, credit_trails, conformance_source, created_at, updated_at "
            "FROM payg_accounts WHERE api_key=?",
            (api_key,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def create_new_payg_account(db_path: str, agent_id: str) -> Optional[str]:
    """Crea la cuenta solo si ese agent_id no tiene ninguna (sin distinguir mayúsculas ni espacios). None si ya existe."""
    wanted = agent_id.strip().casefold()
    api_key, ts = uuid.uuid4().hex, int(time.time())
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        taken = any(r[0].strip().casefold() == wanted for r in conn.execute("SELECT agent_id FROM payg_accounts"))
        if not taken:
            conn.execute(
                "INSERT INTO payg_accounts (api_key, agent_id, tier, credit_trails, created_at, updated_at) "
                "VALUES (?, ?, 'free', 0, ?, ?)", (api_key, agent_id.strip(), ts, ts))
        conn.execute("COMMIT")
        return None if taken else api_key
    finally:
        conn.close()


def create_payg_account(db_path: str, agent_id: str) -> str:
    api_key = uuid.uuid4().hex
    ts = int(time.time())
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO payg_accounts (api_key, agent_id, tier, credit_trails, created_at, updated_at) "
            "VALUES (?, ?, 'free', 0, ?, ?)",
            (api_key, agent_id, ts, ts),
        )
        return api_key
    finally:
        conn.close()


def topup_payg(db_path: str, api_key: str, trails: int) -> Optional[dict]:
    """Acredita N trails a una cuenta PAYG. Sube tier a 'payg' si estaba en 'free'."""
    ts = int(time.time())
    conn = _connect(db_path)
    try:
        conn.execute(
            "UPDATE payg_accounts SET credit_trails = credit_trails + ?, tier = 'payg', updated_at = ? "
            "WHERE api_key=?",
            (trails, ts, api_key),
        )
        row = conn.execute(
            "SELECT api_key, agent_id, tier, credit_trails FROM payg_accounts WHERE api_key=?",
            (api_key,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def consume_payg_credit(db_path: str, api_key: str) -> bool:
    """Descuenta 1 crédito, atómico. Retorna True si había créditos, False si no.

    The check (credit_trails > 0) and the decrement are one SQL statement, not
    a SELECT followed by a separate UPDATE: two concurrent callers racing the
    old two-step version could both read the same balance before either wrote
    back, both pass the check, and both decrement -- granting one credit's
    worth of service twice. The WHERE clause makes the check part of the same
    atomic write, so a second caller arriving after the first's UPDATE commits
    sees the already-decremented balance.
    """
    ts = int(time.time())
    conn = _connect(db_path)
    try:
        cur = conn.execute(
            "UPDATE payg_accounts SET credit_trails = credit_trails - 1, updated_at = ? "
            "WHERE api_key=? AND tier='payg' AND credit_trails > 0",
            (ts, api_key),
        )
        return cur.rowcount > 0
    finally:
        conn.close()


def set_payg_webhook(db_path: str, api_key: str, url: Optional[str]) -> Optional[dict]:
    """Setea (o limpia, con url=None) el notify_webhook de una cuenta PAYG.

    El webhook recibe un POST {trail_id, tx_hash, anchored_at} cada vez que un trail
    de esta cuenta se ancla on-chain. Retorna la cuenta actualizada, o None si la
    api_key no existe.
    """
    ts = int(time.time())
    conn = _connect(db_path)
    try:
        cur = conn.execute(
            "UPDATE payg_accounts SET notify_webhook = ?, updated_at = ? WHERE api_key=?",
            (url or None, ts, api_key),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT api_key, agent_id, tier, credit_trails, notify_webhook FROM payg_accounts WHERE api_key=?",
            (api_key,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def rotate_payg_account(db_path: str, old_api_key: str) -> Optional[dict]:
    """Rota la api_key de una cuenta PAYG — genera una nueva, invalida la vieja.

    Preserva agent_id, tier, credit_trails, conformance_source, notify_webhook.
    Retorna la cuenta actualizada (con new_api_key aplicada), o None si old_api_key
    no existe.
    """
    new_api_key = uuid.uuid4().hex
    ts = int(time.time())
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "UPDATE payg_accounts SET api_key = ?, updated_at = ? WHERE api_key=?",
            (new_api_key, ts, old_api_key),
        )
        conn.execute(
            "UPDATE payg_conformance_requests SET api_key = ? WHERE api_key=?",
            (new_api_key, old_api_key),
        )
        conn.execute("COMMIT")
        if cur.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT api_key, agent_id, tier, credit_trails, conformance_source, notify_webhook "
            "FROM payg_accounts WHERE api_key=?",
            (new_api_key,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_notify_webhook(db_path: str, agent_id: str) -> Optional[str]:
    """Retorna el notify_webhook de la cuenta de un agent_id, o None si no hay.

    Si hay varias cuentas para el agent_id, devuelve la del webhook más reciente
    (updated_at DESC). Permissionless por diseño: el anchor notifica al dueño de la
    cuenta, no a quien dispara el trail.
    """
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT notify_webhook FROM payg_accounts "
            "WHERE agent_id=? AND notify_webhook IS NOT NULL AND notify_webhook != '' "
            "ORDER BY updated_at DESC LIMIT 1",
            (agent_id,),
        ).fetchone()
        return row["notify_webhook"] if row else None
    finally:
        conn.close()


# ── PAYG USDC INTENTS ─────────────────────────────────────────────────────────

USDC_INTENT_TTL = 3600  # 1 hora para completar el depósito
USDC_AMOUNT_TOLERANCE = 0.001  # tolerancia de $0.001 para rounding


def create_usdc_intent(db_path: str, api_key: str, from_address: str, trails: int) -> dict:
    """Registra un intent de depósito USDC. Retorna el intent creado."""
    intent_id = uuid.uuid4().hex
    usdc_amount = round(trails * 0.003, 4)
    now = int(time.time())
    expires_at = now + USDC_INTENT_TTL
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO payg_usdc_intents "
            "(intent_id, api_key, from_address, trails, usdc_amount, status, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)",
            (intent_id, api_key, from_address.lower(), trails, usdc_amount, now, expires_at),
        )
        return {
            "intent_id": intent_id,
            "api_key": api_key,
            "from_address": from_address.lower(),
            "trails": trails,
            "usdc_amount": usdc_amount,
            "status": "pending",
            "expires_at": expires_at,
        }
    finally:
        conn.close()


def get_pending_usdc_intents(db_path: str) -> list[dict]:
    """Retorna todos los intents pendientes no expirados."""
    now = int(time.time())
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM payg_usdc_intents WHERE status='pending' AND expires_at > ?",
            (now,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def fulfill_usdc_intent(db_path: str, intent_id: str, tx_hash: str) -> Optional[dict]:
    """Marca el intent como fulfilled y acredita los trails. Idempotente por intent_id."""
    now = int(time.time())
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM payg_usdc_intents WHERE intent_id=? AND status='pending'",
            (intent_id,),
        ).fetchone()
        if not row:
            return None  # ya procesado o no existe
        intent = dict(row)
        conn.execute(
            "UPDATE payg_usdc_intents SET status='fulfilled', tx_hash=?, fulfilled_at=? WHERE intent_id=?",
            (tx_hash, now, intent_id),
        )
        conn.execute(
            "UPDATE payg_accounts SET credit_trails = credit_trails + ?, tier = 'payg', updated_at = ? "
            "WHERE api_key=?",
            (intent["trails"], now, intent["api_key"]),
        )
        account = conn.execute(
            "SELECT api_key, agent_id, tier, credit_trails FROM payg_accounts WHERE api_key=?",
            (intent["api_key"],),
        ).fetchone()
        return {"intent": intent, "account": dict(account) if account else None, "tx_hash": tx_hash}
    finally:
        conn.close()


def has_external_nonce(db_path: str, action_ref: str) -> bool:
    """Retorna True si action_ref ya fue procesado (replay protection)."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT 1 FROM external_trail_nonces WHERE action_ref=?", (action_ref,)
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def record_external_nonce(db_path: str, action_ref: str, agent_id: str) -> bool:
    """Registra action_ref como nonce consumido. True solo para quien lo registró primero."""
    conn = _connect(db_path)
    try:
        return conn.execute(
            "INSERT OR IGNORE INTO external_trail_nonces (action_ref, agent_id, created_at) VALUES (?, ?, ?)",
            (action_ref, agent_id, int(time.time())),
        ).rowcount > 0
    finally:
        conn.close()


def release_external_nonce(db_path: str, action_ref: str) -> None:
    """Libera un nonce cuyo trail no se llegó a grabar, para que el caller pueda reintentar."""
    conn = _connect(db_path)
    try:
        conn.execute("DELETE FROM external_trail_nonces WHERE action_ref = ?", (action_ref,))
    finally:
        conn.close()


def take_anchor_quota(db_path: str, client: str, cap: int, client_cap: int, now: Optional[int] = None) -> Optional[str]:
    """Counts one anchor against today's (UTC) quotas. None if there was room; otherwise nothing is
    counted and the exhausted quota is returned: "client" or "total". `client` is stored hashed."""
    ts = int(now if now is not None else time.time())
    day = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d")
    who = hashlib.sha256(f"{day}|{client}".encode()).hexdigest()[:32]
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        used = dict(conn.execute("SELECT client, used FROM anchor_quota WHERE day = ? AND client IN (?, '*')", (day, who)).fetchall())
        full = "client" if used.get(who, 0) >= client_cap else "total" if used.get("*", 0) >= cap else None
        if full is None:
            conn.execute("DELETE FROM anchor_quota WHERE day < ?", (day,))
            for c in (who, "*"):
                conn.execute("INSERT INTO anchor_quota (day, client, used) VALUES (?, ?, 1) "
                             "ON CONFLICT(day, client) DO UPDATE SET used = used + 1", (day, c))
        conn.execute("COMMIT")
        return full
    finally:
        conn.close()


def set_conformance_source(db_path: str, api_key: str, source: str) -> Optional[dict]:
    """Setea conformance_source en una cuenta PAYG. Devuelve la cuenta actualizada o None."""
    conn = _connect(db_path)
    try:
        conn.execute(
            "UPDATE payg_accounts SET conformance_source = ?, updated_at = ? WHERE api_key = ?",
            (source or None, int(time.time()), api_key),
        )
        row = conn.execute(
            "SELECT api_key, agent_id, tier, credit_trails, conformance_source FROM payg_accounts WHERE api_key=?",
            (api_key,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def request_conformance(db_path: str, api_key: str, folder: str) -> str:
    """Records a pending activation request and returns its request_id. Never touches payg_accounts.

    Repeating the same folder keeps the existing request; another folder replaces it under a new request_id.
    """
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT INTO payg_conformance_requests (api_key, request_id, folder, requested_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(api_key) DO UPDATE SET request_id=excluded.request_id, folder=excluded.folder, "
            "requested_at=excluded.requested_at WHERE folder <> excluded.folder",
            (api_key, uuid.uuid4().hex, folder, int(time.time())),
        )
        return conn.execute(
            "SELECT request_id FROM payg_conformance_requests WHERE api_key=?", (api_key,)
        ).fetchone()["request_id"]
    finally:
        conn.close()


def count_conformance_requests(db_path: str) -> int:
    conn = _connect(db_path)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM payg_conformance_requests").fetchone()[0])
    finally:
        conn.close()


def list_conformance_requests(db_path: str, limit: int = 200, request_id: Optional[str] = None) -> list[dict]:
    """Pending requests, oldest first, without api_keys. agent_id is what the account declared, not proven.

    With request_id, only that one, however many are waiting. The three counts are about OTHER accounts; any of them above 0 means the request needs a closer look.
    """
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT r.request_id, a.agent_id, r.folder, r.requested_at, a.conformance_source AS active_source, "
            "(SELECT COUNT(*) FROM payg_accounts o WHERE o.api_key <> r.api_key "
            " AND LOWER(TRIM(o.conformance_source)) = r.folder) AS others_active_same_folder, "
            "(SELECT COUNT(*) FROM payg_conformance_requests p WHERE p.api_key <> r.api_key "
            " AND p.folder = r.folder) AS others_pending_same_folder, "
            "(SELECT COUNT(*) FROM payg_accounts o WHERE o.api_key <> r.api_key "
            " AND o.agent_id = a.agent_id) AS others_same_agent_id "
            "FROM payg_conformance_requests r JOIN payg_accounts a ON a.api_key = r.api_key "
            "WHERE (? IS NULL OR r.request_id = ?) ORDER BY r.requested_at, r.rowid LIMIT ?",
            (request_id, request_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_conformance_request(db_path: str, request_id: str) -> Optional[dict]:
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT request_id, folder, requested_at FROM payg_conformance_requests WHERE request_id=?",
            (request_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def resolve_conformance_request(db_path: str, request_id: str, approve: bool) -> Optional[dict]:
    """Closes a pending request; on approval the account gets the requested folder. Returns the account or None."""
    conn = _connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        req = conn.execute(
            "SELECT api_key, folder FROM payg_conformance_requests WHERE request_id=?", (request_id,)
        ).fetchone()
        if req is None:
            conn.execute("ROLLBACK")
            return None
        if approve:
            conn.execute(
                "UPDATE payg_accounts SET conformance_source = ?, updated_at = ? WHERE api_key = ?",
                (req["folder"], int(time.time()), req["api_key"]),
            )
        conn.execute("DELETE FROM payg_conformance_requests WHERE request_id=?", (request_id,))
        row = conn.execute(
            "SELECT api_key, agent_id, tier, credit_trails, conformance_source FROM payg_accounts WHERE api_key=?",
            (req["api_key"],),
        ).fetchone()
        conn.execute("COMMIT")
        return dict(row) if row else None
    finally:
        conn.close()

# ── BILLING ───────────────────────────────────────────────────────────────────

def record_billing_event(db_path: str, api_key: str, agent_id: str, trail_id: str) -> None:
    """Registra un evento de billing por trail. $0.003 USD por trail. Idempotente por trail_id."""
    import datetime as _dt
    now = int(time.time())
    month_key = _dt.datetime.utcfromtimestamp(now).strftime("%Y-%m")
    conn = _connect(db_path)
    try:
        conn.execute(
            "INSERT OR IGNORE INTO billing_events (api_key, agent_id, trail_id, amount_usd, billed_at, month_key) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (api_key, agent_id, trail_id, TRAIL_UNIT_PRICE_USD, now, month_key),
        )
    finally:
        conn.close()


def get_billing_summary(db_path: str, month_key: str) -> list[dict]:
    """Retorna resumen de billing por api_key para el mes dado (formato 'YYYY-MM')."""
    conn = _connect(db_path)
    try:
        rows = conn.execute(
            "SELECT api_key, agent_id, COUNT(*) AS trail_count, SUM(amount_usd) AS total_usd "
            "FROM billing_events WHERE month_key = ? GROUP BY api_key ORDER BY total_usd DESC",
            (month_key,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
