from datetime import datetime
from pathlib import Path
import sqlite3
import time
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

# ==============================================================================
# 1. CONFIGURACIÓN GENERAL Y CLAVE DE ACCESO
# ==============================================================================
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "BBDD.db"
LOGO_PATH = BASE_DIR / "assets" / "logo_JN2026.png"

CLAVE_ADMIN = "JN2026"

ESTADOS_PARTIDO = ["Programado", "En Curso", "Entre Tiempo", "Finalizado"]

HORARIOS_ELIMINATORIAS = {
    13: "27/11/2026 04:00 pm",
    14: "27/11/2026 04:20 pm",
    15: "27/11/2026 04:40 pm",
    16: "27/11/2026 05:00 pm",
    17: "28/11/2026 02:00 pm",
    18: "28/11/2026 02:20 pm",
    19: "28/11/2026 02:40 pm",
    20: "28/11/2026 03:00 pm",
    21: "28/11/2026 04:00 pm",
    22: "28/11/2026 04:25 pm",
    23: "28/11/2026 04:50 pm",
    24: "28/11/2026 05:15 pm",
}

EXTRA_STAT_COLS = {
    "TACKLES_COMPLETADOS": "INTEGER NOT NULL DEFAULT 0",
    "TACKLES_ERRADOS": "INTEGER NOT NULL DEFAULT 0",
    "RECEPCION_BUENA": "INTEGER NOT NULL DEFAULT 0",
    "RECEPCION_PERDIDA": "INTEGER NOT NULL DEFAULT 0",
    "MAL_MANEJO_BALON": "INTEGER NOT NULL DEFAULT 0",
    "PERDIDA_KNOCK_ON": "INTEGER NOT NULL DEFAULT 0",
}

st.set_page_config(
    page_title="JUEGOS NACIONALES JUVENILES 2026 — RUGBY SEVENS",
    page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else "🏉",
    layout="wide",
)

# Etiqueta superior derecha y ocultamiento de íconos externos en la barra superior
ocultar_barra_css = """
        [data-testid="stToolbar"] a[href*="github.com"],
        [data-testid="stActionButtonIcon"],
        [data-testid="stStatusWidget"],
        #MainMenu {
            display: none !important;
        }
""" if not st.session_state.get("admin_autenticado", False) else ""

st.markdown(
    f"""
    <style>
        .esquina-autor {{
            position: fixed;
            top: 3.3rem;
            right: 1.2rem;
            z-index: 999;
            background-color: rgba(15, 23, 42, 0.88);
            color: #e2e8f0;
            padding: 0.32rem 0.75rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 500;
            border: 1px solid rgba(148, 163, 184, 0.3);
            backdrop-filter: blur(6px);
            display: inline-flex;
            align-items: center;
            gap: 0.4rem;
        }}
        .esquina-autor a {{
            color: #f8fafc;
            text-decoration: none;
            display: inline-flex;
            align-items: center;
            gap: 0.3rem;
            font-weight: 600;
        }}
        .esquina-autor a:hover {{
            text-decoration: underline;
        }}
        .ig-icon {{
            width: 14px;
            height: 14px;
            flex-shrink: 0;
        }}
        {ocultar_barra_css}
    </style>
    <div class="esquina-autor">
        <span>Creado por Willy Carrillo,</span>
        <a href="https://www.instagram.com/wjcm_04/" target="_blank" rel="noopener noreferrer">
            <svg class="ig-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <rect x="2" y="2" width="20" height="20" rx="5" ry="5"></rect>
                <path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z"></path>
                <line x1="17.5" y1="6.5" x2="17.51" y2="6.5"></line>
            </svg>
            <span>@WJCM_04</span>
        </a>
    </div>
    """,
    unsafe_allow_html=True,
)


# ==============================================================================
# 2. CONEXIÓN A SQLITE Y FUNCIONES DE DATOS
# ==============================================================================
def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15, isolation_level=None, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlite3.Row
    return conn


def ensure_stats_columns() -> None:
    try:
        conn = get_connection()
        try:
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(ESTADISTICAS_JUGADOR);")
            existentes = {row["name"].upper() for row in cur.fetchall()}
            if not existentes:
                return
            for col_name, col_def in EXTRA_STAT_COLS.items():
                if col_name.upper() not in existentes:
                    cur.execute(f"ALTER TABLE ESTADISTICAS_JUGADOR ADD COLUMN {col_name} {col_def};")
        finally:
            conn.close()
    except sqlite3.OperationalError:
        pass


def fetch_df(query: str, params: tuple = ()) -> pd.DataFrame:
    conn = get_connection()
    try:
        return pd.read_sql_query(query, conn, params=params)
    finally:
        conn.close()


def execute_query(query: str, params: tuple = ()) -> None:
    conn = get_connection()
    try:
        conn.execute(query, params)
    finally:
        conn.close()


def _es_forfait(texto: object) -> bool:
    return "FORFAIT" in str(texto or "").strip().upper()


def get_standings_por_grupo(grupo: str) -> pd.DataFrame:
    query = """
    WITH partidos_reg AS (
        SELECT
            f.EQUIPO_L AS SIGLAS,
            f.MARCADOR_L AS PF,
            f.MARCADOR_V AS PC
        FROM FIXTURE f
        WHERE UPPER(TRIM(COALESCE(f.ESTADO, ''))) = 'FINALIZADO'
          AND UPPER(TRIM(COALESCE(f.FASE, 'Fase Regular'))) = 'FASE REGULAR'

        UNION ALL

        SELECT
            f.EQUIPO_V AS SIGLAS,
            f.MARCADOR_V AS PF,
            f.MARCADOR_L AS PC
        FROM FIXTURE f
        WHERE UPPER(TRIM(COALESCE(f.ESTADO, ''))) = 'FINALIZADO'
          AND UPPER(TRIM(COALESCE(f.FASE, 'Fase Regular'))) = 'FASE REGULAR'
    ),
    resumen AS (
        SELECT
            e.SIGLAS_EQUIPO,
            e.NOMBRE_EQUIPO,
            e.GRUPO,
            COUNT(p.SIGLAS) AS PJ,
            COALESCE(SUM(CASE WHEN p.PF > p.PC THEN 1 ELSE 0 END), 0) AS PG,
            COALESCE(SUM(CASE WHEN p.PF = p.PC AND p.SIGLAS IS NOT NULL THEN 1 ELSE 0 END), 0) AS PE,
            COALESCE(SUM(CASE WHEN p.PF < p.PC THEN 1 ELSE 0 END), 0) AS PP,
            COALESCE(SUM(p.PF), 0) AS PF,
            COALESCE(SUM(p.PC), 0) AS PC,
            COALESCE(SUM(p.PF) - SUM(p.PC), 0) AS DIF,
            COALESCE(SUM(
                CASE
                    WHEN p.SIGLAS IS NULL THEN 0
                    WHEN p.PF > p.PC THEN 3
                    WHEN p.PF = p.PC THEN 1
                    ELSE 0
                END
            ), 0) AS PTS
        FROM EQUIPOS e
        LEFT JOIN partidos_reg p ON e.SIGLAS_EQUIPO = p.SIGLAS
        WHERE UPPER(TRIM(COALESCE(e.GRUPO, ''))) = ?
        GROUP BY e.SIGLAS_EQUIPO, e.NOMBRE_EQUIPO, e.GRUPO
    )
    SELECT
        ROW_NUMBER() OVER (
            ORDER BY PTS DESC, DIF DESC, PF DESC, NOMBRE_EQUIPO ASC
        ) AS POS,
        SIGLAS_EQUIPO AS SIGLAS,
        NOMBRE_EQUIPO AS EQUIPO,
        PJ,
        PG,
        PE,
        PP,
        PF,
        PC,
        DIF,
        PTS
    FROM resumen
    ORDER BY PTS DESC, DIF DESC, PF DESC, EQUIPO ASC;
    """
    return fetch_df(query, (grupo.upper(),))


def fase_regular_completa_3_partidos(df_a: pd.DataFrame, df_b: pd.DataFrame) -> tuple[bool, str]:
    combinado = pd.concat([df_a, df_b], ignore_index=True)
    if combinado.empty:
        return False, "No hay equipos cargados en Grupo A o Grupo B."

    incompletos = combinado[combinado["PJ"] < 3]
    if not incompletos.empty:
        resumen_faltantes = ", ".join(
            f"{r['SIGLAS']} ({int(r['PJ'])}/3)" for _, r in incompletos.iterrows()
        )
        return False, f"Faltan partidos por finalizar (3 por equipo): {resumen_faltantes}."

    return True, "Todos los equipos completaron sus 3 partidos de Fase Regular."


def _obtener_resultados_partidos_bd() -> dict[int, tuple[str | None, str | None]]:
    """Retorna {id_partido: (ganador_siglas, perdedor_siglas)} para partidos finalizados."""
    df = fetch_df(
        """
        SELECT
            ID_PARTIDO,
            EQUIPO_L,
            EQUIPO_V,
            COALESCE(MARCADOR_L, 0) AS MARCADOR_L,
            COALESCE(MARCADOR_V, 0) AS MARCADOR_V,
            UPPER(TRIM(COALESCE(ESTADO, ''))) AS ESTADO
        FROM FIXTURE;
        """
    )
    resultados: dict[int, tuple[str | None, str | None]] = {}
    if df.empty:
        return resultados

    for _, r in df.iterrows():
        pid = int(r["ID_PARTIDO"])
        if r["ESTADO"] != "FINALIZADO":
            resultados[pid] = (None, None)
            continue
        ml = int(r["MARCADOR_L"])
        mv = int(r["MARCADOR_V"])
        el = str(r["EQUIPO_L"] or "").strip()
        ev = str(r["EQUIPO_V"] or "").strip()
        if ml > mv and el:
            resultados[pid] = (el, ev or None)
        elif mv > ml and ev:
            resultados[pid] = (ev, el or None)
        else:
            resultados[pid] = (None, None)
    return resultados


def construir_llaves_posiciones(df_a: pd.DataFrame, df_b: pd.DataFrame, habilitado: bool) -> dict[str, list[dict]]:
    a = df_a.reset_index(drop=True)
    b = df_b.reset_index(drop=True)

    def sigla_o_vacio(df: pd.DataFrame, idx: int) -> str:
        if habilitado and idx < len(df):
            return str(df.loc[idx, "SIGLAS"])
        return ""

    a1, a2, a3, a4 = sigla_o_vacio(a, 0), sigla_o_vacio(a, 1), sigla_o_vacio(a, 2), sigla_o_vacio(a, 3)
    b1, b2, b3, b4 = sigla_o_vacio(b, 0), sigla_o_vacio(b, 1), sigla_o_vacio(b, 2), sigla_o_vacio(b, 3)

    res = _obtener_resultados_partidos_bd()

    def ganador(pid: int) -> str:
        g, _ = res.get(pid, (None, None))
        return g or ""

    def perdedor(pid: int) -> str:
        _, p = res.get(pid, (None, None))
        return p or ""

    cuartos_de_final = [
        {
            "Fecha": "27/11/2026",
            "Hora": "04:00 pm",
            "Partido": 13,
            "Jornada": 4,
            "Posición Local": "Segundo A",
            "Local": a2,
            "Posición Visitante": "Tercero B",
            "Visitante": b3,
            "Instancia": "CF",
        },
        {
            "Fecha": "27/11/2026",
            "Hora": "04:20 pm",
            "Partido": 14,
            "Jornada": 4,
            "Posición Local": "Segundo B",
            "Local": b2,
            "Posición Visitante": "Tercero A",
            "Visitante": a3,
            "Instancia": "CF",
        },
        {
            "Fecha": "27/11/2026",
            "Hora": "04:40 pm",
            "Partido": 15,
            "Jornada": 4,
            "Posición Local": "Primero A",
            "Local": a1,
            "Posición Visitante": "Cuarto B",
            "Visitante": b4,
            "Instancia": "CF",
        },
        {
            "Fecha": "27/11/2026",
            "Hora": "05:00 pm",
            "Partido": 16,
            "Jornada": 4,
            "Posición Local": "Primero B",
            "Local": b1,
            "Posición Visitante": "Cuarto A",
            "Visitante": a4,
            "Instancia": "CF",
        },
    ]

    jornada_5 = [
        {
            "Fecha": "28/11/2026",
            "Hora": "02:00 pm",
            "Partido": 17,
            "Jornada": 5,
            "Posición Local": "Perdedor 13",
            "Local": perdedor(13),
            "Posición Visitante": "Perdedor 16",
            "Visitante": perdedor(16),
            "Instancia": "5° Al 8°",
        },
        {
            "Fecha": "28/11/2026",
            "Hora": "02:20 pm",
            "Partido": 18,
            "Jornada": 5,
            "Posición Local": "Perdedor 14",
            "Local": perdedor(14),
            "Posición Visitante": "Perdedor 15",
            "Visitante": perdedor(15),
            "Instancia": "5° Al 8°",
        },
        {
            "Fecha": "28/11/2026",
            "Hora": "02:40 pm",
            "Partido": 19,
            "Jornada": 5,
            "Posición Local": "Ganador 13",
            "Local": ganador(13),
            "Posición Visitante": "Ganador 16",
            "Visitante": ganador(16),
            "Instancia": "Semis",
        },
        {
            "Fecha": "28/11/2026",
            "Hora": "03:00 pm",
            "Partido": 20,
            "Jornada": 5,
            "Posición Local": "Ganador 14",
            "Local": ganador(14),
            "Posición Visitante": "Ganador 15",
            "Visitante": ganador(15),
            "Instancia": "Semis",
        },
    ]

    jornada_6_finales = [
        {
            "Fecha": "28/11/2026",
            "Hora": "04:00 pm",
            "Partido": 21,
            "Jornada": 6,
            "Posición Local": "Perdedor 17",
            "Local": perdedor(17),
            "Posición Visitante": "Perdedor 18",
            "Visitante": perdedor(18),
            "Instancia": "7° lugar",
        },
        {
            "Fecha": "28/11/2026",
            "Hora": "04:25 pm",
            "Partido": 22,
            "Jornada": 6,
            "Posición Local": "Ganador 17",
            "Local": ganador(17),
            "Posición Visitante": "Ganador 18",
            "Visitante": ganador(18),
            "Instancia": "5° lugar",
        },
        {
            "Fecha": "28/11/2026",
            "Hora": "04:50 pm",
            "Partido": 23,
            "Jornada": 6,
            "Posición Local": "Perdedor 19",
            "Local": perdedor(19),
            "Posición Visitante": "Perdedor 20",
            "Visitante": perdedor(20),
            "Instancia": "Bronce",
        },
        {
            "Fecha": "28/11/2026",
            "Hora": "05:15 pm",
            "Partido": 24,
            "Jornada": 6,
            "Posición Local": "Ganador 19",
            "Local": ganador(19),
            "Posición Visitante": "Ganador 20",
            "Visitante": ganador(20),
            "Instancia": "Final",
        },
    ]

    return {
        "Cuartos de Final (27/11/2026 — Jornada 4)": cuartos_de_final,
        "5° al 8° y Semifinales (28/11/2026 — Jornada 5)": jornada_5,
        "Finales (28/11/2026 — Jornada 6)": jornada_6_finales,
    }


def sincronizar_eliminatorias_en_fixture() -> tuple[int, int]:
    """Inserta o actualiza en FIXTURE los partidos 13 al 24 según grupos y resultados actuales."""
    df_a = get_standings_por_grupo("A")
    df_b = get_standings_por_grupo("B")
    habilitado_cruces, _ = fase_regular_completa_3_partidos(df_a, df_b)
    llaves = construir_llaves_posiciones(df_a, df_b, habilitado=habilitado_cruces)

    todos_eliminatorios = (
        llaves["Cuartos de Final (27/11/2026 — Jornada 4)"]
        + llaves["5° al 8° y Semifinales (28/11/2026 — Jornada 5)"]
        + llaves["Finales (28/11/2026 — Jornada 6)"]
    )

    fixture_actual = fetch_df("SELECT ID_PARTIDO FROM FIXTURE;")
    ids_existentes = (
        {int(x) for x in fixture_actual["ID_PARTIDO"].dropna().unique()}
        if not fixture_actual.empty
        else set()
    )

    insertados = 0
    actualizados = 0
    conn = get_connection()
    try:
        cur = conn.cursor()
        for p_llave in todos_eliminatorios:
            pid = int(p_llave["Partido"])
            jornada_p = int(p_llave["Jornada"])
            fase_p = str(p_llave["Instancia"])
            loc_s = str(p_llave["Local"] or "").strip()
            vis_s = str(p_llave["Visitante"] or "").strip()

            if not loc_s or not vis_s or loc_s == vis_s:
                continue

            cur.execute("SELECT 1 FROM EQUIPOS WHERE SIGLAS_EQUIPO = ?;", (loc_s,))
            ok_l = cur.fetchone() is not None
            cur.execute("SELECT 1 FROM EQUIPOS WHERE SIGLAS_EQUIPO = ?;", (vis_s,))
            ok_v = cur.fetchone() is not None
            if not (ok_l and ok_v):
                continue

            if pid not in ids_existentes:
                cur.execute(
                    """
                    INSERT INTO FIXTURE (
                        ID_PARTIDO, ID_JORNADA, FASE, GRUPO, EQUIPO_L, EQUIPO_V,
                        MARCADOR_L, MARCADOR_V, ESTADO
                    ) VALUES (?, ?, ?, 'AB', ?, ?, 0, 0, 'Programado');
                    """,
                    (pid, jornada_p, fase_p, loc_s, vis_s),
                )
                insertados += 1
            else:
                cur.execute(
                    """
                    UPDATE FIXTURE
                    SET ID_JORNADA = ?, FASE = ?, EQUIPO_L = ?, EQUIPO_V = ?
                    WHERE ID_PARTIDO = ? AND UPPER(TRIM(COALESCE(ESTADO, ''))) = 'PROGRAMADO';
                    """,
                    (jornada_p, fase_p, loc_s, vis_s, pid),
                )
                if cur.rowcount > 0:
                    actualizados += 1
    finally:
        conn.close()

    return insertados, actualizados


def actualizar_estado_partido_bd(id_partido: int, nuevo_estado: str) -> None:
    execute_query(
        "UPDATE FIXTURE SET ESTADO = ? WHERE ID_PARTIDO = ?;",
        (str(nuevo_estado), int(id_partido)),
    )
    if str(nuevo_estado).upper() == "FINALIZADO":
        sincronizar_eliminatorias_en_fixture()


def upsert_estadistica_jugador(
    id_partido: int,
    id_jugador: int,
    nombre_jugador: str,
    trys: int,
    conversiones: int,
    penales: int,
    amarillas: int,
    rojas: int,
    tackles_comp: int,
    tackles_err: int,
    recep_buena: int,
    recep_perdida: int,
    mal_manejo: int,
    knock_on: int,
) -> int:
    puntos_totales = int(trys) * 5 + int(conversiones) * 2 + int(penales) * 3

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT ID_ESTADISTICA
            FROM ESTADISTICAS_JUGADOR
            WHERE ID_PARTIDO = ? AND ID_JUGADOR = ?;
            """,
            (int(id_partido), int(id_jugador)),
        )
        existe = cur.fetchone()

        if existe:
            cur.execute(
                """
                UPDATE ESTADISTICAS_JUGADOR
                SET NOMBRE = ?,
                    TRYS = ?,
                    CONVERSIONES = ?,
                    PENALES = ?,
                    TRAJETAS_AMARILLAS = ?,
                    TARJETA_ROJAS = ?,
                    PUNTOS_ANOTADOS = ?,
                    TACKLES_COMPLETADOS = ?,
                    TACKLES_ERRADOS = ?,
                    RECEPCION_BUENA = ?,
                    RECEPCION_PERDIDA = ?,
                    MAL_MANEJO_BALON = ?,
                    PERDIDA_KNOCK_ON = ?
                WHERE ID_ESTADISTICA = ?;
                """,
                (
                    nombre_jugador,
                    int(trys),
                    int(conversiones),
                    int(penales),
                    int(amarillas),
                    int(rojas),
                    puntos_totales,
                    int(tackles_comp),
                    int(tackles_err),
                    int(recep_buena),
                    int(recep_perdida),
                    int(mal_manejo),
                    int(knock_on),
                    existe["ID_ESTADISTICA"],
                ),
            )
        else:
            cur.execute(
                """
                INSERT INTO ESTADISTICAS_JUGADOR (
                    ID_JUGADOR, NOMBRE, ID_PARTIDO,
                    TRYS, CONVERSIONES, PENALES,
                    TRAJETAS_AMARILLAS, TARJETA_ROJAS, PUNTOS_ANOTADOS,
                    TACKLES_COMPLETADOS, TACKLES_ERRADOS,
                    RECEPCION_BUENA, RECEPCION_PERDIDA,
                    MAL_MANEJO_BALON, PERDIDA_KNOCK_ON
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    int(id_jugador),
                    nombre_jugador,
                    int(id_partido),
                    int(trys),
                    int(conversiones),
                    int(penales),
                    int(amarillas),
                    int(rojas),
                    puntos_totales,
                    int(tackles_comp),
                    int(tackles_err),
                    int(recep_buena),
                    int(recep_perdida),
                    int(mal_manejo),
                    int(knock_on),
                ),
            )
    finally:
        conn.close()

    return puntos_totales


def registrar_anotacion_rapida(
    id_partido: int,
    id_jugador: int,
    nombre_jugador: str,
    tipo_anotacion: str,  # "TRY" (+5) o "CONVERSION" (+2)
    lado: str,  # "L" o "V"
) -> int:
    puntos_sumar = 5 if tipo_anotacion == "TRY" else 2
    col_marcador = "MARCADOR_L" if lado == "L" else "MARCADOR_V"
    col_stat = "TRYS" if tipo_anotacion == "TRY" else "CONVERSIONES"

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            f"UPDATE FIXTURE SET {col_marcador} = COALESCE({col_marcador}, 0) + ? WHERE ID_PARTIDO = ?;",
            (int(puntos_sumar), int(id_partido)),
        )
        cur.execute(
            """
            SELECT ID_ESTADISTICA
            FROM ESTADISTICAS_JUGADOR
            WHERE ID_PARTIDO = ? AND ID_JUGADOR = ?;
            """,
            (int(id_partido), int(id_jugador)),
        )
        fila = cur.fetchone()
        if fila:
            cur.execute(
                f"""
                UPDATE ESTADISTICAS_JUGADOR
                SET NOMBRE = ?,
                    {col_stat} = COALESCE({col_stat}, 0) + 1,
                    PUNTOS_ANOTADOS = COALESCE(PUNTOS_ANOTADOS, 0) + ?
                WHERE ID_ESTADISTICA = ?;
                """,
                (nombre_jugador, int(puntos_sumar), fila["ID_ESTADISTICA"]),
            )
        else:
            trys_ini = 1 if tipo_anotacion == "TRY" else 0
            conv_ini = 1 if tipo_anotacion == "CONVERSION" else 0
            cur.execute(
                """
                INSERT INTO ESTADISTICAS_JUGADOR (
                    ID_JUGADOR, NOMBRE, ID_PARTIDO, TRYS, CONVERSIONES,
                    PENALES, TRAJETAS_AMARILLAS, TARJETA_ROJAS, PUNTOS_ANOTADOS
                ) VALUES (?, ?, ?, ?, ?, 0, 0, 0, ?);
                """,
                (int(id_jugador), nombre_jugador, int(id_partido), trys_ini, conv_ini, int(puntos_sumar)),
            )
    finally:
        conn.close()

    return puntos_sumar


def _buscar_nombre_jugador(id_jugador: int) -> str:
    df = fetch_df("SELECT NOMBRE FROM JUGADORES WHERE ID_JUGADOR = ?;", (int(id_jugador),))
    if df.empty:
        return ""
    return str(df.iloc[0]["NOMBRE"])


def borrar_anotacion_rapida(
    id_partido: int,
    id_jugador: int,
    tipo_anotacion: str,  # "TRY" (-5) o "CONVERSION" (-2)
    lado: str,  # "L" o "V"
) -> bool:
    puntos_restar = 5 if tipo_anotacion == "TRY" else 2
    col_marcador = "MARCADOR_L" if lado == "L" else "MARCADOR_V"
    col_stat = "TRYS" if tipo_anotacion == "TRY" else "CONVERSIONES"

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            f"""
            SELECT ID_ESTADISTICA, COALESCE({col_stat}, 0) AS CANT_STAT
            FROM ESTADISTICAS_JUGADOR
            WHERE ID_PARTIDO = ? AND ID_JUGADOR = ?;
            """,
            (int(id_partido), int(id_jugador)),
        )
        fila = cur.fetchone()
        if not fila or int(fila["CANT_STAT"]) <= 0:
            return False

        cur.execute(
            f"""
            UPDATE FIXTURE
            SET {col_marcador} = MAX(0, COALESCE({col_marcador}, 0) - ?)
            WHERE ID_PARTIDO = ?;
            """,
            (int(puntos_restar), int(id_partido)),
        )
        cur.execute(
            f"""
            UPDATE ESTADISTICAS_JUGADOR
            SET {col_stat} = MAX(0, COALESCE({col_stat}, 0) - 1),
                PUNTOS_ANOTADOS = MAX(0, COALESCE(PUNTOS_ANOTADOS, 0) - ?)
            WHERE ID_ESTADISTICA = ?;
            """,
            (int(puntos_restar), fila["ID_ESTADISTICA"]),
        )
    finally:
        conn.close()

    jugada_etiqueta = "TRY (+5)" if tipo_anotacion == "TRY" else "CONVERSIÓN (+2)"
    eventos = st.session_state.eventos_partido.get(int(id_partido), [])
    nombre_jug = _buscar_nombre_jugador(id_jugador)
    for idx, ev in enumerate(eventos):
        if ev.get("Jugador") == nombre_jug and ev.get("Jugada") == jugada_etiqueta:
            eventos.pop(idx)
            break

    return True


def render_bloque_estadisticas_post_partido(key_prefix: str) -> None:
    st.subheader("Cargar / Actualizar Estadísticas del Partido (Durante o al Finalizar)")
    st.caption(
        "Usa este bloque cuando el partido esté en curso o ya haya terminado en la Pestaña 3. "
        "Todo lo que guardes aquí se escribe en `ESTADISTICAS_JUGADOR` y se refleja en la última pestaña."
    )

    fixture_df = fetch_df(
        """
        SELECT ID_PARTIDO, ID_JORNADA, FASE, EQUIPO_L, EQUIPO_V, MARCADOR_L, MARCADOR_V, ESTADO
        FROM FIXTURE
        ORDER BY ID_JORNADA ASC, ID_PARTIDO ASC;
        """
    )
    jugadores_df = fetch_df(
        """
        SELECT ID_JUGADOR, SIGLAS_EQUIPO, DORSAL, NOMBRE, POSICION
        FROM JUGADORES
        ORDER BY SIGLAS_EQUIPO ASC, DORSAL ASC, NOMBRE ASC;
        """
    )

    if fixture_df.empty or jugadores_df.empty:
        st.info("Asegúrate de tener partidos en FIXTURE y jugadores en JUGADORES.")
        return

    mapa_partidos = {
        f"ID {r['ID_PARTIDO']} | Jornada {r['ID_JORNADA']} | {r['EQUIPO_L']} ({r['MARCADOR_L']}) vs ({r['MARCADOR_V']}) {r['EQUIPO_V']} — {r['FASE']}": int(r["ID_PARTIDO"])
        for _, r in fixture_df.iterrows()
    }
    partido_sel = st.selectbox("Selecciona el partido", list(mapa_partidos.keys()), key=f"{key_prefix}_partido")
    id_partido = mapa_partidos[partido_sel]
    fila_p = fixture_df[fixture_df["ID_PARTIDO"] == id_partido].iloc[0]

    equipos_del_juego = {str(fila_p["EQUIPO_L"]), str(fila_p["EQUIPO_V"])}
    jug_filtrados = jugadores_df[jugadores_df["SIGLAS_EQUIPO"].isin(equipos_del_juego)]
    if jug_filtrados.empty:
        jug_filtrados = jugadores_df

    mapa_jug = {
        f"[{r['SIGLAS_EQUIPO']}] #{int(r['DORSAL'])} — {r['NOMBRE']}": (int(r["ID_JUGADOR"]), str(r["NOMBRE"]))
        for _, r in jug_filtrados.iterrows()
    }
    jug_sel = st.selectbox("Selecciona el jugador", list(mapa_jug.keys()), key=f"{key_prefix}_jugador")
    id_jugador, nombre_jugador = mapa_jug[jug_sel]

    prev_df = fetch_df(
        """
        SELECT *
        FROM ESTADISTICAS_JUGADOR
        WHERE ID_PARTIDO = ? AND ID_JUGADOR = ?;
        """,
        (id_partido, id_jugador),
    )
    prev = prev_df.iloc[0] if not prev_df.empty else None

    def get_val(col: str) -> int:
        if prev is None or col not in prev or pd.isna(prev[col]):
            return 0
        return int(prev[col])

    with st.form(f"form_post_partido_{key_prefix}"):
        st.markdown("**Anotaciones y Disciplina**")
        c1, c2, c3, c4, c5 = st.columns(5)
        with c1:
            trys_val = st.number_input("Tries", min_value=0, step=1, value=get_val("TRYS"))
        with c2:
            conv_val = st.number_input("Conversiones", min_value=0, step=1, value=get_val("CONVERSIONES"))
        with c3:
            pen_val = st.number_input("Penales", min_value=0, step=1, value=get_val("PENALES"))
        with c4:
            ama_val = st.number_input("Tarjetas Amarillas", min_value=0, step=1, value=get_val("TRAJETAS_AMARILLAS"))
        with c5:
            roj_val = st.number_input("Tarjetas Rojas", min_value=0, step=1, value=get_val("TARJETA_ROJAS"))

        st.markdown("**Tackles, Recepciones y Pérdidas de Balón**")
        d1, d2, d3, d4, d5, d6 = st.columns(6)
        with d1:
            tc_val = st.number_input("Tackles Completados", min_value=0, step=1, value=get_val("TACKLES_COMPLETADOS"))
        with d2:
            te_val = st.number_input("Tackles Errados", min_value=0, step=1, value=get_val("TACKLES_ERRADOS"))
        with d3:
            rb_val = st.number_input("Recepción Buena", min_value=0, step=1, value=get_val("RECEPCION_BUENA"))
        with d4:
            rp_val = st.number_input("Recepción Perdida", min_value=0, step=1, value=get_val("RECEPCION_PERDIDA"))
        with d5:
            mm_val = st.number_input("Mal Manejo de Balón", min_value=0, step=1, value=get_val("MAL_MANEJO_BALON"))
        with d6:
            ko_val = st.number_input("Pérdida por Knock-On", min_value=0, step=1, value=get_val("PERDIDA_KNOCK_ON"))

        guardar_btn = st.form_submit_button("Guardar estadísticas del jugador", type="primary")

    if guardar_btn:
        pts_anotados = upsert_estadistica_jugador(
            id_partido=id_partido,
            id_jugador=id_jugador,
            nombre_jugador=nombre_jugador,
            trys=int(trys_val),
            conversiones=int(conv_val),
            penales=int(pen_val),
            amarillas=int(ama_val),
            rojas=int(roj_val),
            tackles_comp=int(tc_val),
            tackles_err=int(te_val),
            recep_buena=int(rb_val),
            recep_perdida=int(rp_val),
            mal_manejo=int(mm_val),
            knock_on=int(ko_val),
        )
        st.success(
            f"Estadísticas guardadas para {nombre_jugador} en Jornada {fila_p['ID_JORNADA']} "
            f"(Puntos anotados: {pts_anotados}). Ya están reflejadas en la última pestaña."
        )
        st.rerun()


# ==============================================================================
# 3. CRONÓMETRO EN VIVO Y AUTENTICACIÓN COMPARTIDA
# ==============================================================================
ensure_stats_columns()
sincronizar_eliminatorias_en_fixture()

if "timer_corriendo" not in st.session_state:
    st.session_state.timer_corriendo = False
if "timer_acumulado_seg" not in st.session_state:
    st.session_state.timer_acumulado_seg = 0.0
if "timer_ultimo_inicio" not in st.session_state:
    st.session_state.timer_ultimo_inicio = None
if "eventos_partido" not in st.session_state:
    st.session_state.eventos_partido = {}
if "admin_autenticado" not in st.session_state:
    st.session_state.admin_autenticado = False
if "partido_activo_id" not in st.session_state:
    st.session_state.partido_activo_id = None
if "t3_partido_fijado" not in st.session_state:
    st.session_state.t3_partido_fijado = None


def get_segundos_transcurridos() -> int:
    total = float(st.session_state.timer_acumulado_seg)
    if st.session_state.timer_corriendo and st.session_state.timer_ultimo_inicio is not None:
        total += max(0.0, time.time() - float(st.session_state.timer_ultimo_inicio))
    return int(total)


def get_minuto_actual_texto() -> str:
    seg = get_segundos_transcurridos()
    mins = seg // 60
    secs = seg % 60
    minuto_jugo = mins + 1 if seg > 0 else 1
    return f"{mins:02d}:{secs:02d} (Min. {minuto_jugo}')"


def fijar_partido_actual(id_partido: int) -> None:
    st.session_state.partido_activo_id = int(id_partido)
    st.session_state.t3_partido_fijado = int(id_partido)


def iniciar_cronometro(id_partido: int | None = None) -> None:
    if not st.session_state.timer_corriendo:
        st.session_state.timer_corriendo = True
        st.session_state.timer_ultimo_inicio = time.time()
    elif st.session_state.timer_ultimo_inicio is None:
        st.session_state.timer_ultimo_inicio = time.time()
    if id_partido is not None:
        fijar_partido_actual(int(id_partido))
        actualizar_estado_partido_bd(int(id_partido), "En Curso")


def pausar_cronometro(id_partido: int | None = None) -> None:
    if st.session_state.timer_corriendo and st.session_state.timer_ultimo_inicio is not None:
        st.session_state.timer_acumulado_seg += max(0.0, time.time() - float(st.session_state.timer_ultimo_inicio))
    st.session_state.timer_corriendo = False
    st.session_state.timer_ultimo_inicio = None
    if id_partido is not None:
        actualizar_estado_partido_bd(int(id_partido), "Entre Tiempo")


def reiniciar_cronometro() -> None:
    st.session_state.timer_corriendo = False
    st.session_state.timer_acumulado_seg = 0.0
    st.session_state.timer_ultimo_inicio = None


def render_bloqueo_admin(titulo_seccion: str) -> bool:
    if st.session_state.admin_autenticado:
        col_a, col_b = st.columns([6, 1])
        with col_a:
            st.caption(f"Acceso autorizado — {titulo_seccion}")
        with col_b:
            if st.button("Bloquear", key=f"lock_{titulo_seccion}"):
                st.session_state.admin_autenticado = False
                st.rerun()
        return True

    st.warning(f"'{titulo_seccion}' está protegida. Ingresa la clave autorizada para acceder.")
    with st.form(f"form_clave_{titulo_seccion}"):
        clave_ingresada = st.text_input("Clave de acceso", type="password")
        enviar = st.form_submit_button("Ingresar")

    if enviar:
        if clave_ingresada == CLAVE_ADMIN:
            st.session_state.admin_autenticado = True
            st.rerun()
        else:
            st.error("Clave incorrecta.")
    return False


def obtener_anotadores_partido(id_partido: int) -> pd.DataFrame:
    df_bd = fetch_df(
        """
        SELECT
            COALESCE(j.SIGLAS_EQUIPO, '') AS Equipo,
            COALESCE(j.DORSAL, 0) AS Dorsal,
            COALESCE(j.NOMBRE, e.NOMBRE) AS Jugador,
            COALESCE(e.TRYS, 0) AS Tries,
            COALESCE(e.CONVERSIONES, 0) AS Conversiones,
            COALESCE(e.PUNTOS_ANOTADOS, 0) AS Puntos
        FROM ESTADISTICAS_JUGADOR e
        LEFT JOIN JUGADORES j ON e.ID_JUGADOR = j.ID_JUGADOR
        WHERE e.ID_PARTIDO = ?
          AND (COALESCE(e.TRYS, 0) > 0 OR COALESCE(e.CONVERSIONES, 0) > 0)
          AND UPPER(TRIM(COALESCE(j.NOMBRE, e.NOMBRE, ''))) NOT LIKE '%FORFAIT%'
          AND UPPER(TRIM(COALESCE(j.SIGLAS_EQUIPO, ''))) NOT LIKE '%FORFAIT%'
        ORDER BY Puntos DESC, Tries DESC, Jugador ASC;
        """,
        (int(id_partido),),
    )
    if df_bd.empty:
        return df_bd

    mask = ~(
        df_bd["Jugador"].apply(_es_forfait)
        | df_bd["Equipo"].apply(_es_forfait)
    )
    return df_bd[mask].reset_index(drop=True)


@st.fragment(run_every=1)
def render_marcador_y_reloj_vivo(
    id_partido: int,
    nombre_l: str,
    siglas_l: str,
    nombre_v: str,
    siglas_v: str,
) -> None:
    estado_df = fetch_df(
        """
        SELECT
            COALESCE(f.MARCADOR_L, 0) AS MARCADOR_L,
            COALESCE(f.MARCADOR_V, 0) AS MARCADOR_V,
            COALESCE(f.ESTADO, 'Programado') AS ESTADO,
            COALESCE(el.NOMBRE_EQUIPO, f.EQUIPO_L) AS NOMBRE_L_BD,
            f.EQUIPO_L AS SIGLAS_L_BD,
            COALESCE(ev.NOMBRE_EQUIPO, f.EQUIPO_V) AS NOMBRE_V_BD,
            f.EQUIPO_V AS SIGLAS_V_BD
        FROM FIXTURE f
        LEFT JOIN EQUIPOS el ON f.EQUIPO_L = el.SIGLAS_EQUIPO
        LEFT JOIN EQUIPOS ev ON f.EQUIPO_V = ev.SIGLAS_EQUIPO
        WHERE f.ID_PARTIDO = ?;
        """,
        (int(id_partido),),
    )
    if not estado_df.empty:
        fila_bd = estado_df.iloc[0]
        marcador_l = int(fila_bd["MARCADOR_L"])
        marcador_v = int(fila_bd["MARCADOR_V"])
        estado_actual = str(fila_bd["ESTADO"])
        nom_l_real = str(fila_bd["NOMBRE_L_BD"] or nombre_l)
        sig_l_real = str(fila_bd["SIGLAS_L_BD"] or siglas_l)
        nom_v_real = str(fila_bd["NOMBRE_V_BD"] or nombre_v)
        sig_v_real = str(fila_bd["SIGLAS_V_BD"] or siglas_v)
    else:
        marcador_l, marcador_v, estado_actual = 0, 0, "Programado"
        nom_l_real, sig_l_real, nom_v_real, sig_v_real = nombre_l, siglas_l, nombre_v, siglas_v

    if estado_actual == "En Curso" and not st.session_state.timer_corriendo:
        st.session_state.timer_corriendo = True
        if st.session_state.timer_ultimo_inicio is None:
            st.session_state.timer_ultimo_inicio = time.time()

    m1, m2, m3, m4 = st.columns([2, 1.5, 2, 1.5])
    with m1:
        st.metric(f"LOCAL: {nom_l_real} ({sig_l_real})", marcador_l)
    with m2:
        st.metric("TIEMPO EN VIVO", get_minuto_actual_texto())
    with m3:
        st.metric(f"VISITANTE: {nom_v_real} ({sig_v_real})", marcador_v)
    with m4:
        st.metric("ESTADO", estado_actual)


# ==============================================================================
# 4. ENCABEZADO Y 4 PESTAÑAS (APERTURA DIRECTA EN PESTAÑA 2)
# ==============================================================================
if LOGO_PATH.exists():
    st.sidebar.image(str(LOGO_PATH), use_container_width=True)

col_logo, col_titulo = st.columns([1.2, 8.8], vertical_alignment="center")
with col_logo:
    if LOGO_PATH.exists():
        st.image(str(LOGO_PATH), width=95)
    else:
        st.markdown("### 🏉")

with col_titulo:
    st.title("Juegos Nacionales Juveniles 2026 — Rugby Sevens")

tab1, tab2, tab3, tab4 = st.tabs(
    [
        "1. Jugadores y Estadísticas Post-Partido",
        "2. Posiciones por Grupo y Cruces",
        "3. Partidos en Vivo",
        "4. Estadísticas por Jugador",
    ]
)

if "forzar_tab2_en_carga" not in st.session_state:
    st.session_state.forzar_tab2_en_carga = True

if st.session_state.forzar_tab2_en_carga:
    st.session_state.forzar_tab2_en_carga = False
    components.html(
        """
        <script>
            (function () {
                const targets = [window.parent.document, document];
                let intentos = 0;

                const activarPestana2 = () => {
                    intentos += 1;
                    for (const doc of targets) {
                        try {
                            const tabs = doc.querySelectorAll('button[data-baseweb="tab"], [role="tab"]');
                            if (tabs && tabs.length >= 2) {
                                const tab2 = tabs[1];
                                if (tab2.getAttribute("aria-selected") !== "true") {
                                    tab2.click();
                                }
                                return;
                            }
                        } catch (e) {}
                    }
                    if (intentos < 15) {
                        setTimeout(activarPestana2, 150);
                    }
                };

                setTimeout(activarPestana2, 100);
            })();
        </script>
        """,
        height=0,
    )


# ==============================================================================
# 5. PESTAÑA 1: EDICIÓN DE JUGADORES + ESTADÍSTICAS POST-PARTIDO (CON CLAVE)
# ==============================================================================
with tab1:
    if render_bloqueo_admin("Gestión de Jugadores y Estadísticas Post-Partido"):
        st.subheader("Modificar Dorsal, Nombre o Posición de Jugadores")

        equipos_df = fetch_df(
            "SELECT SIGLAS_EQUIPO, NOMBRE_EQUIPO, GRUPO FROM EQUIPOS ORDER BY GRUPO ASC, NOMBRE_EQUIPO ASC;"
        )

        if equipos_df.empty:
            st.error("No hay equipos en la tabla EQUIPOS.")
        else:
            mapa_equipos = {
                f"[{r['GRUPO']}] {r['SIGLAS_EQUIPO']} — {r['NOMBRE_EQUIPO']}": r["SIGLAS_EQUIPO"]
                for _, r in equipos_df.iterrows()
            }
            equipo_sel_label = st.selectbox("Selecciona el equipo", list(mapa_equipos.keys()), key="t1_eq")
            siglas_eq = mapa_equipos[equipo_sel_label]

            jugadores_df = fetch_df(
                """
                SELECT ID_JUGADOR, SIGLAS_EQUIPO, DORSAL, NOMBRE, POSICION
                FROM JUGADORES
                WHERE SIGLAS_EQUIPO = ?
                ORDER BY DORSAL ASC, ID_JUGADOR ASC;
                """,
                (siglas_eq,),
            )

            if jugadores_df.empty:
                st.info("Este equipo no tiene jugadores registrados.")
            else:
                st.dataframe(jugadores_df, use_container_width=True, hide_index=True)

                mapa_jugadores = {
                    f"#{int(r['DORSAL'])} — {r['NOMBRE']} (Pos: {r['POSICION'] or 'Sin definir'})": int(r["ID_JUGADOR"])
                    for _, r in jugadores_df.iterrows()
                }
                jug_sel_label = st.selectbox("Selecciona el jugador a editar", list(mapa_jugadores.keys()), key="t1_jug")
                id_jug = mapa_jugadores[jug_sel_label]
                fila_jug = jugadores_df[jugadores_df["ID_JUGADOR"] == id_jug].iloc[0]

                with st.form("form_editar_jugador_t1"):
                    c_nom, c_dor, c_pos = st.columns([3, 1, 2])
                    with c_nom:
                        nuevo_nombre = st.text_input("Nombre y Apellido", value=str(fila_jug["NOMBRE"]))
                    with c_dor:
                        nuevo_dorsal = st.number_input(
                            "Dorsal",
                            min_value=0,
                            max_value=99,
                            step=1,
                            value=int(fila_jug["DORSAL"]),
                        )
                    with c_pos:
                        nueva_posicion = st.text_input(
                            "Posición",
                            value="" if pd.isna(fila_jug["POSICION"]) else str(fila_jug["POSICION"]),
                            placeholder="Ej. Pilar, Medio Scrum, Wing...",
                        )

                    guardar_jug = st.form_submit_button("Guardar cambios del jugador", type="primary")

                if guardar_jug:
                    if not nuevo_nombre.strip():
                        st.error("El nombre no puede quedar vacío.")
                    else:
                        try:
                            nombre_limpio = nuevo_nombre.strip()
                            pos_limpia = nueva_posicion.strip() if nueva_posicion.strip() else None
                            conn = get_connection()
                            try:
                                conn.execute(
                                    """
                                    UPDATE JUGADORES
                                    SET NOMBRE = ?, DORSAL = ?, POSICION = ?
                                    WHERE ID_JUGADOR = ?;
                                    """,
                                    (nombre_limpio, int(nuevo_dorsal), pos_limpia, int(id_jug)),
                                )
                                conn.execute(
                                    "UPDATE ESTADISTICAS_JUGADOR SET NOMBRE = ? WHERE ID_JUGADOR = ?;",
                                    (nombre_limpio, int(id_jug)),
                                )
                            finally:
                                conn.close()
                            st.success("Jugador actualizado correctamente.")
                            st.rerun()
                        except sqlite3.IntegrityError as exc:
                            st.error(f"No se pudo guardar (posible dorsal duplicado en {siglas_eq}): {exc}")

        st.markdown("---")
        render_bloque_estadisticas_post_partido("t1_post")


# ==============================================================================
# 6. PESTAÑA 2: POSICIONES POR GRUPO Y CRUCES / FASES AUTOMÁTICOS
# ==============================================================================
with tab2:
    st.subheader("Tabla de Posiciones por Grupo (Fase Regular)")

    df_grupo_a = get_standings_por_grupo("A")
    df_grupo_b = get_standings_por_grupo("B")

    st.markdown("### Grupo A")
    if df_grupo_a.empty:
        st.info("No hay equipos asignados al Grupo A.")
    else:
        st.dataframe(df_grupo_a, use_container_width=True, hide_index=True)

    st.markdown("### Grupo B")
    if df_grupo_b.empty:
        st.info("No hay equipos asignados al Grupo B.")
    else:
        st.dataframe(df_grupo_b, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.subheader("Cruces y Fases Eliminatorias")

    habilitado_cruces, mensaje_estado_reg = fase_regular_completa_3_partidos(df_grupo_a, df_grupo_b)
    if habilitado_cruces:
        st.success(mensaje_estado_reg)
    else:
        st.info(
            f"{mensaje_estado_reg} Mientras tanto, las llaves muestran la posición de cruce y los partidos se completan conforme avanzan los resultados."
        )

    llaves = construir_llaves_posiciones(df_grupo_a, df_grupo_b, habilitado=habilitado_cruces)

    for nombre_bloque, lista_partidos in llaves.items():
        st.markdown(f"#### {nombre_bloque}")
        st.dataframe(pd.DataFrame(lista_partidos), use_container_width=True, hide_index=True)

    st.info("**28/11/2026 — 06:00 pm:** Premiación  |  **29/11/2026:** Salida de las Delegaciones - Todo el Día *(Sujeto a modificación)*.")

    st.markdown("---")
    if render_bloqueo_admin("Sincronización de Cruces y FIXTURE"):
        if st.button("Sincronizar Partidos 13 al 24 en FIXTURE", type="primary"):
            insertados, actualizados = sincronizar_eliminatorias_en_fixture()
            if insertados > 0 or actualizados > 0:
                st.success(f"Sincronización completada: {insertados} partidos nuevos y {actualizados} actualizados.")
                st.rerun()
            else:
                st.info("Los partidos eliminatorios ya están sincronizados con los resultados disponibles.")


# ==============================================================================
# 7. PESTAÑA 3: PARTIDOS EN VIVO (PÚBLICA EN TIEMPO, MARCADOR, ANOTADORES Y JUGADORES)
# ==============================================================================
with tab3:
    st.subheader("Resultados en Vivo, Jugadores y Anotadores del Partido")

    fixture_df = fetch_df(
        """
        SELECT
            f.ID_PARTIDO,
            f.ID_JORNADA,
            f.FASE,
            f.GRUPO,
            f.EQUIPO_L,
            el.NOMBRE_EQUIPO AS NOMBRE_L,
            f.EQUIPO_V,
            ev.NOMBRE_EQUIPO AS NOMBRE_V,
            COALESCE(f.MARCADOR_L, 0) AS MARCADOR_L,
            COALESCE(f.MARCADOR_V, 0) AS MARCADOR_V,
            COALESCE(f.ESTADO, 'Programado') AS ESTADO
        FROM FIXTURE f
        LEFT JOIN EQUIPOS el ON f.EQUIPO_L = el.SIGLAS_EQUIPO
        LEFT JOIN EQUIPOS ev ON f.EQUIPO_V = ev.SIGLAS_EQUIPO
        ORDER BY f.ID_JORNADA ASC, f.ID_PARTIDO ASC;
        """
    )

    if fixture_df.empty:
        st.warning("No hay partidos cargados en FIXTURE.")
    else:
        todos_los_ids = [int(x) for x in fixture_df["ID_PARTIDO"].tolist()]

        col_f1, col_f2 = st.columns(2)
        jornadas_disp = ["Todas"] + [int(j) for j in sorted(fixture_df["ID_JORNADA"].dropna().unique())]
        with col_f1:
            filtro_jornada = st.selectbox(
                "Filtrar por Jornada",
                jornadas_disp,
                index=0,
                format_func=lambda j: "Todas las jornadas" if j == "Todas" else f"Jornada {j}",
                key="t3_filtro_jornada",
            )
        with col_f2:
            filtro_estado = st.selectbox(
                "Filtrar por Estado",
                ["Todos"] + ESTADOS_PARTIDO,
                index=0,
                key="t3_filtro_estado",
            )

        df_filtrado = fixture_df.copy()
        if filtro_jornada != "Todas":
            df_filtrado = df_filtrado[df_filtrado["ID_JORNADA"] == int(filtro_jornada)]
        if filtro_estado != "Todos":
            df_filtrado = df_filtrado[df_filtrado["ESTADO"] == filtro_estado]

        df_selector = fixture_df if df_filtrado.empty else df_filtrado
        if df_filtrado.empty:
            st.info("No hay partidos que cumplan ambos filtros. Mostrando todos.")

        ids_disponibles = [int(x) for x in df_selector["ID_PARTIDO"].tolist()]

        def _formatear_opcion_partido(r: pd.Series) -> str:
            pid = int(r["ID_PARTIDO"])
            nom_l = r["NOMBRE_L"] or r["EQUIPO_L"]
            nom_v = r["NOMBRE_V"] or r["EQUIPO_V"]
            horario = HORARIOS_ELIMINATORIAS.get(pid, "")
            extra_hora = f" ({horario})" if horario else ""
            estado_txt = str(r["ESTADO"] or "Programado")
            return (
                f"Jornada {int(r['ID_JORNADA'])} | Partido {pid} | "
                f"{r['EQUIPO_L']} ({nom_l}) vs {r['EQUIPO_V']} ({nom_v}) — "
                f"{r['FASE']}{extra_hora} [{estado_txt}]"
            )

        etiquetas_por_id = {
            int(r["ID_PARTIDO"]): _formatear_opcion_partido(r)
            for _, r in df_selector.iterrows()
        }

        if st.session_state.t3_partido_fijado not in ids_disponibles:
            if st.session_state.partido_activo_id in ids_disponibles:
                st.session_state.t3_partido_fijado = int(st.session_state.partido_activo_id)
            else:
                st.session_state.t3_partido_fijado = int(ids_disponibles[0])

        idx_actual = ids_disponibles.index(int(st.session_state.t3_partido_fijado))

        id_partido = int(
            st.selectbox(
                "Selecciona el partido",
                options=ids_disponibles,
                index=idx_actual,
                format_func=lambda pid: etiquetas_por_id.get(pid, f"Partido {pid}"),
                key="t3_partido_selector_estable",
            )
        )
        fijar_partido_actual(int(id_partido))

        p = fixture_df[fixture_df["ID_PARTIDO"] == int(id_partido)].iloc[0]
        jornada_act = int(p["ID_JORNADA"])
        fase_act = str(p["FASE"] or "")
        siglas_l = str(p["EQUIPO_L"])
        siglas_v = str(p["EQUIPO_V"])
        nombre_l = str(p["NOMBRE_L"] or siglas_l)
        nombre_v = str(p["NOMBRE_V"] or siglas_v)
        horario_act = HORARIOS_ELIMINATORIAS.get(int(id_partido), "")

        st.markdown(f"### Jornada {jornada_act} — {nombre_l} ({siglas_l}) vs {nombre_v} ({siglas_v})")
        sub_info = [f for f in [fase_act, horario_act] if f]
        if sub_info:
            st.caption(" | ".join(sub_info))

        st.markdown("---")
        render_marcador_y_reloj_vivo(
            id_partido=int(id_partido),
            nombre_l=nombre_l,
            siglas_l=siglas_l,
            nombre_v=nombre_v,
            siglas_v=siglas_v,
        )

        st.markdown("### Quiénes Han Anotado en el Partido")
        eventos_actuales = [
            ev for ev in st.session_state.eventos_partido.get(int(id_partido), [])
            if not (_es_forfait(ev.get("Jugador")) or _es_forfait(ev.get("Equipo")) or _es_forfait(ev.get("Jugada")))
        ]
        anotadores_bd = obtener_anotadores_partido(int(id_partido))
        if eventos_actuales:
            st.dataframe(pd.DataFrame(eventos_actuales), use_container_width=True, hide_index=True)
        elif not anotadores_bd.empty:
            st.dataframe(anotadores_bd, use_container_width=True, hide_index=True)
        else:
            st.caption("Aún no se han registrado anotaciones en este partido.")

        st.markdown("### Quiénes Juegan Este Partido")
        jug_l_df = fetch_df(
            "SELECT DORSAL, NOMBRE, POSICION FROM JUGADORES WHERE SIGLAS_EQUIPO = ? ORDER BY DORSAL ASC, NOMBRE ASC;",
            (siglas_l,),
        )
        jug_v_df = fetch_df(
            "SELECT DORSAL, NOMBRE, POSICION FROM JUGADORES WHERE SIGLAS_EQUIPO = ? ORDER BY DORSAL ASC, NOMBRE ASC;",
            (siglas_v,),
        )
        col_jl, col_jv = st.columns(2)
        with col_jl:
            st.markdown(f"**Local: {nombre_l} ({siglas_l})**")
            if jug_l_df.empty:
                st.caption("Sin jugadores registrados.")
            else:
                st.dataframe(jug_l_df, use_container_width=True, hide_index=True)
        with col_jv:
            st.markdown(f"**Visitante: {nombre_v} ({siglas_v})**")
            if jug_v_df.empty:
                st.caption("Sin jugadores registrados.")
            else:
                st.dataframe(jug_v_df, use_container_width=True, hide_index=True)

        st.markdown("---")
        if render_bloqueo_admin("Controles de Partido en Vivo"):
            st.subheader(f"Control en Vivo — Jornada {jornada_act}: {nombre_l} ({siglas_l}) vs {nombre_v} ({siglas_v})")

            c_t1, c_t2, c_t3, c_t4 = st.columns(4)
            with c_t1:
                if st.button("▶ Iniciar / Reanudar", type="primary", use_container_width=True):
                    iniciar_cronometro(id_partido=int(id_partido))
                    st.rerun()
            with c_t2:
                if st.button("⏸ Entre Tiempo / Pausar", use_container_width=True):
                    pausar_cronometro(id_partido=int(id_partido))
                    fijar_partido_actual(int(id_partido))
                    st.rerun()
            with c_t3:
                if st.button("🔄 Reiniciar Cronómetro", use_container_width=True):
                    reiniciar_cronometro()
                    fijar_partido_actual(int(id_partido))
                    st.rerun()
            with c_t4:
                if st.button("🏁 Finalizar Partido", use_container_width=True):
                    reiniciar_cronometro()
                    actualizar_estado_partido_bd(int(id_partido), "Finalizado")
                    pos_actual = todos_los_ids.index(int(id_partido))
                    siguiente_id = todos_los_ids[(pos_actual + 1) % len(todos_los_ids)]
                    fijar_partido_actual(int(siguiente_id))
                    st.rerun()

            st.caption(
                "Al presionar **Iniciar / Reanudar** pasa automáticamente a **En Curso** y el cronómetro continúa desde el tiempo acumulado. "
                "Al presionar **Finalizar Partido** se actualizan automáticamente los cruces siguientes y pasa al siguiente partido del fixture."
            )

            st.markdown("---")
            st.subheader("Registrar o Borrar Try (+5) y Conversión (+2) por Dorsal")

            jug_l_ctrl_df = fetch_df(
                "SELECT ID_JUGADOR, DORSAL, NOMBRE FROM JUGADORES WHERE SIGLAS_EQUIPO = ? ORDER BY DORSAL ASC;",
                (siglas_l,),
            )
            jug_v_ctrl_df = fetch_df(
                "SELECT ID_JUGADOR, DORSAL, NOMBRE FROM JUGADORES WHERE SIGLAS_EQUIPO = ? ORDER BY DORSAL ASC;",
                (siglas_v,),
            )

            st.session_state.eventos_partido.setdefault(int(id_partido), [])

            col_l, col_v = st.columns(2)

            with col_l:
                st.markdown(f"### 🏠 {nombre_l} ({siglas_l})")
                if jug_l_ctrl_df.empty:
                    st.warning(f"No hay jugadores registrados para {siglas_l}.")
                else:
                    opts_l = {
                        f"#{int(r['DORSAL'])} — {r['NOMBRE']}": (int(r["ID_JUGADOR"]), str(r["NOMBRE"]), int(r["DORSAL"]))
                        for _, r in jug_l_ctrl_df.iterrows()
                    }
                    lista_l = list(opts_l.keys())

                    sel_try_l = st.selectbox(
                        f"Jugador TRY ({nombre_l} — {siglas_l})",
                        lista_l,
                        key=f"t3_try_jug_l_{id_partido}",
                    )
                    id_jtl, nom_jtl, dor_jtl = opts_l[sel_try_l]
                    b_tl1, b_tl2 = st.columns(2)
                    with b_tl1:
                        if st.button("🏉 +1 TRY (5 pts)", key=f"btn_try_l_{id_partido}", use_container_width=True):
                            minuto_str = get_minuto_actual_texto()
                            registrar_anotacion_rapida(int(id_partido), id_jtl, nom_jtl, "TRY", "L")
                            st.session_state.eventos_partido[int(id_partido)].insert(
                                0,
                                {
                                    "Hora": datetime.now().strftime("%H:%M:%S"),
                                    "Cronómetro": minuto_str,
                                    "Equipo": siglas_l,
                                    "Dorsal": dor_jtl,
                                    "Jugador": nom_jtl,
                                    "Jugada": "TRY (+5)",
                                },
                            )
                            fijar_partido_actual(int(id_partido))
                            st.rerun()
                    with b_tl2:
                        if st.button("🗑 Borrar TRY (-5)", key=f"btn_del_try_l_{id_partido}", use_container_width=True):
                            fijar_partido_actual(int(id_partido))
                            if borrar_anotacion_rapida(int(id_partido), id_jtl, "TRY", "L"):
                                st.rerun()
                            else:
                                st.warning("Ese jugador no tiene tries registrados en este partido.")

                    st.markdown("")
                    sel_conv_l = st.selectbox(
                        f"Jugador CONVERSIÓN ({nombre_l} — {siglas_l})",
                        lista_l,
                        key=f"t3_conv_jug_l_{id_partido}",
                    )
                    id_jcl, nom_jcl, dor_jcl = opts_l[sel_conv_l]
                    b_cl1, b_cl2 = st.columns(2)
                    with b_cl1:
                        if st.button("🎯 +1 CONVERSIÓN (2 pts)", key=f"btn_conv_l_{id_partido}", use_container_width=True):
                            minuto_str = get_minuto_actual_texto()
                            registrar_anotacion_rapida(int(id_partido), id_jcl, nom_jcl, "CONVERSION", "L")
                            st.session_state.eventos_partido[int(id_partido)].insert(
                                0,
                                {
                                    "Hora": datetime.now().strftime("%H:%M:%S"),
                                    "Cronómetro": minuto_str,
                                    "Equipo": siglas_l,
                                    "Dorsal": dor_jcl,
                                    "Jugador": nom_jcl,
                                    "Jugada": "CONVERSIÓN (+2)",
                                },
                            )
                            fijar_partido_actual(int(id_partido))
                            st.rerun()
                    with b_cl2:
                        if st.button("🗑 Borrar CONV (-2)", key=f"btn_del_conv_l_{id_partido}", use_container_width=True):
                            fijar_partido_actual(int(id_partido))
                            if borrar_anotacion_rapida(int(id_partido), id_jcl, "CONVERSION", "L"):
                                st.rerun()
                            else:
                                st.warning("Ese jugador no tiene conversiones registradas en este partido.")

            with col_v:
                st.markdown(f"### ✈️ {nombre_v} ({siglas_v})")
                if jug_v_ctrl_df.empty:
                    st.warning(f"No hay jugadores registrados para {siglas_v}.")
                else:
                    opts_v = {
                        f"#{int(r['DORSAL'])} — {r['NOMBRE']}": (int(r["ID_JUGADOR"]), str(r["NOMBRE"]), int(r["DORSAL"]))
                        for _, r in jug_v_ctrl_df.iterrows()
                    }
                    lista_v = list(opts_v.keys())

                    sel_try_v = st.selectbox(
                        f"Jugador TRY ({nombre_v} — {siglas_v})",
                        lista_v,
                        key=f"t3_try_jug_v_{id_partido}",
                    )
                    id_jtv, nom_jtv, dor_jtv = opts_v[sel_try_v]
                    b_tv1, b_tv2 = st.columns(2)
                    with b_tv1:
                        if st.button("🏉 +1 TRY (5 pts)", key=f"btn_try_v_{id_partido}", use_container_width=True):
                            minuto_str = get_minuto_actual_texto()
                            registrar_anotacion_rapida(int(id_partido), id_jtv, nom_jtv, "TRY", "V")
                            st.session_state.eventos_partido[int(id_partido)].insert(
                                0,
                                {
                                    "Hora": datetime.now().strftime("%H:%M:%S"),
                                    "Cronómetro": minuto_str,
                                    "Equipo": siglas_v,
                                    "Dorsal": dor_jtv,
                                    "Jugador": nom_jtv,
                                    "Jugada": "TRY (+5)",
                                },
                            )
                            fijar_partido_actual(int(id_partido))
                            st.rerun()
                    with b_tv2:
                        if st.button("🗑 Borrar TRY (-5)", key=f"btn_del_try_v_{id_partido}", use_container_width=True):
                            fijar_partido_actual(int(id_partido))
                            if borrar_anotacion_rapida(int(id_partido), id_jtv, "TRY", "V"):
                                st.rerun()
                            else:
                                st.warning("Ese jugador no tiene tries registrados en este partido.")

                    st.markdown("")
                    sel_conv_v = st.selectbox(
                        f"Jugador CONVERSIÓN ({nombre_v} — {siglas_v})",
                        lista_v,
                        key=f"t3_conv_jug_v_{id_partido}",
                    )
                    id_jcv, nom_jcv, dor_jcv = opts_v[sel_conv_v]
                    b_cv1, b_cv2 = st.columns(2)
                    with b_cv1:
                        if st.button("🎯 +1 CONVERSIÓN (2 pts)", key=f"btn_conv_v_{id_partido}", use_container_width=True):
                            minuto_str = get_minuto_actual_texto()
                            registrar_anotacion_rapida(int(id_partido), id_jcv, nom_jcv, "CONVERSION", "V")
                            st.session_state.eventos_partido[int(id_partido)].insert(
                                0,
                                {
                                    "Hora": datetime.now().strftime("%H:%M:%S"),
                                    "Cronómetro": minuto_str,
                                    "Equipo": siglas_v,
                                    "Dorsal": dor_jcv,
                                    "Jugador": nom_jcv,
                                    "Jugada": "CONVERSIÓN (+2)",
                                },
                            )
                            fijar_partido_actual(int(id_partido))
                            st.rerun()
                    with b_cv2:
                        if st.button("🗑 Borrar CONV (-2)", key=f"btn_del_conv_v_{id_partido}", use_container_width=True):
                            fijar_partido_actual(int(id_partido))
                            if borrar_anotacion_rapida(int(id_partido), id_jcv, "CONVERSION", "V"):
                                st.rerun()
                            else:
                                st.warning("Ese jugador no tiene conversiones registradas en este partido.")


# ==============================================================================
# 8. PESTAÑA 4: ESTADÍSTICAS POR JUGADOR (SQLITE ESTADISTICAS_JUGADOR)
# ==============================================================================
with tab4:
    st.subheader("Estadísticas por Jugador")

    acum_df = fetch_df(
        """
        SELECT
            e.ID_JUGADOR,
            COALESCE(j.SIGLAS_EQUIPO, '') AS EQUIPO,
            COALESCE(j.DORSAL, 0) AS DORSAL,
            COALESCE(j.NOMBRE, e.NOMBRE) AS JUGADOR,
            COUNT(DISTINCT e.ID_PARTIDO) AS PARTIDOS,
            COALESCE(SUM(e.TRYS), 0) AS TRYS,
            COALESCE(SUM(e.CONVERSIONES), 0) AS CONVERSIONES,
            COALESCE(SUM(e.PENALES), 0) AS PENALES,
            COALESCE(SUM(e.PUNTOS_ANOTADOS), 0) AS PUNTOS_ANOTADOS,
            COALESCE(SUM(e.TACKLES_COMPLETADOS), 0) AS TACKLES_COMPLETADOS,
            COALESCE(SUM(e.TACKLES_ERRADOS), 0) AS TACKLES_ERRADOS,
            COALESCE(SUM(e.RECEPCION_BUENA), 0) AS RECEPCION_BUENA,
            COALESCE(SUM(e.RECEPCION_PERDIDA), 0) AS RECEPCION_PERDIDA,
            COALESCE(SUM(e.MAL_MANEJO_BALON), 0) AS MAL_MANEJO_BALON,
            COALESCE(SUM(e.PERDIDA_KNOCK_ON), 0) AS PERDIDA_KNOCK_ON,
            COALESCE(SUM(e.TRAJETAS_AMARILLAS), 0) AS TRAJETAS_AMARILLAS,
            COALESCE(SUM(e.TARJETA_ROJAS), 0) AS TARJETA_ROJAS
        FROM ESTADISTICAS_JUGADOR e
        LEFT JOIN JUGADORES j ON e.ID_JUGADOR = j.ID_JUGADOR
        GROUP BY e.ID_JUGADOR, j.SIGLAS_EQUIPO, j.DORSAL, j.NOMBRE, e.NOMBRE
        ORDER BY PUNTOS_ANOTADOS DESC, TRYS DESC, TACKLES_COMPLETADOS DESC, JUGADOR ASC;
        """
    )

    st.markdown("### Acumulado General por Jugador")
    if acum_df.empty:
        st.info("Aún no hay estadísticas cargadas en ESTADISTICAS_JUGADOR.")
    else:
        st.dataframe(acum_df, use_container_width=True, hide_index=True)

    st.markdown("### Detalle por Partido")
    detalle_df = fetch_df(
        """
        SELECT
            e.ID_ESTADISTICA,
            e.ID_PARTIDO,
            f.ID_JORNADA,
            f.FASE,
            f.EQUIPO_L || ' vs ' || f.EQUIPO_V AS PARTIDO,
            e.ID_JUGADOR,
            e.NOMBRE,
            e.TRYS,
            e.CONVERSIONES,
            e.PENALES,
            e.PUNTOS_ANOTADOS,
            e.TACKLES_COMPLETADOS,
            e.TACKLES_ERRADOS,
            e.RECEPCION_BUENA,
            e.RECEPCION_PERDIDA,
            e.MAL_MANEJO_BALON,
            e.PERDIDA_KNOCK_ON,
            e.TRAJETAS_AMARILLAS,
            e.TARJETA_ROJAS
        FROM ESTADISTICAS_JUGADOR e
        LEFT JOIN FIXTURE f ON e.ID_PARTIDO = f.ID_PARTIDO
        ORDER BY e.ID_ESTADISTICA DESC;
        """
    )
    if not detalle_df.empty:
        st.dataframe(detalle_df, use_container_width=True, hide_index=True)