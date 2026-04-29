# =============================================================================
#  SmartCampusAI — Sistema Inteligente de Asignación de Salones (CSP)
#  PASO 1: Carga y limpieza de datos
#  PASO 2: Solver CSP con heurística MRV
# =============================================================================

import pandas as pd
import random

# =============================================================================
# SECCIÓN 1 — CARGA Y LIMPIEZA DE SALONES
# =============================================================================

def cargar_salones(ruta: str) -> list[dict]:
    """
    Carga el archivo Excel de salones, limpia los datos y
    devuelve una lista de diccionarios listos para el solver.
    """
    df = pd.read_excel(ruta)
    df.columns = df.columns.str.strip().str.lower()

    df = df.rename(columns={
        "código":             "id",
        "bloque":             "bloque",
        "capacidad":          "capacidad_raw",
        "tipología":          "tipologia",
        "tiene_videobeam":    "tiene_videobeam",
        "tiene_computadores": "tiene_computadores",
        "es_laboratorio":     "es_laboratorio",
    })

    df["capacidad"] = (
        df["capacidad_raw"]
        .astype(str)
        .str.replace("\xa0", " ", regex=False)
        .str.extract(r"(\d+)")[0]
        .astype(int)
    )

    def normalizar_bool(serie):
        return (
            serie.astype(str).str.strip().str.lower()
            .map({"si": True, "sí": True, "no": False})
        )

    df["tiene_videobeam"]    = normalizar_bool(df["tiene_videobeam"])
    df["tiene_computadores"] = normalizar_bool(df["tiene_computadores"])
    df["es_laboratorio"]     = normalizar_bool(df["es_laboratorio"])

    nulos = df[["id", "capacidad", "tiene_videobeam",
                "tiene_computadores", "es_laboratorio"]].isnull().sum()
    if nulos.any():
        print("⚠️  ADVERTENCIA — Salones con valores nulos:")
        print(nulos[nulos > 0])

    df = df.drop(columns=["capacidad_raw"])
    salones = df.to_dict(orient="records")

    print(f"✅ Salones cargados: {len(salones)}")
    return salones


# =============================================================================
# SECCIÓN 2 — CARGA Y LIMPIEZA DE CLASES
# =============================================================================

def cargar_clases(ruta: str) -> list[dict]:
    """
    Carga el archivo Excel de clases, limpia los datos y
    devuelve una lista de diccionarios listos para el solver.
    """
    df = pd.read_excel(ruta)
    df.columns = df.columns.str.strip().str.lower()

    df = df.rename(columns={
        "programa":               "programa",
        "materia":                "materia",
        "grupo":                  "grupo",
        "profesor":               "profesor",
        "tipo":                   "tipo",
        "horario":                "horario",
        "duración":               "duracion",
        "requiere_videobeam":     "requiere_videobeam",
        "requiere_computadores":  "requiere_computadores",
        "requiere_laboratorio":   "requiere_laboratorio",
        "cantidad estudiantes":   "estudiantes",
    })

    def normalizar_bool(serie):
        return (
            serie.astype(str).str.strip().str.lower()
            .map({"si": True, "sí": True, "no": False})
        )

    df["requiere_videobeam"]    = normalizar_bool(df["requiere_videobeam"])
    df["requiere_computadores"] = normalizar_bool(df["requiere_computadores"])
    df["requiere_laboratorio"]  = normalizar_bool(df["requiere_laboratorio"])

    df["estudiantes"] = pd.to_numeric(df["estudiantes"], errors="coerce").astype("Int64")

    df["horario"] = (
        df["horario"].astype(str).str.strip()
        .str.replace("-", "–", regex=False)
    )

    df["clave"] = df["materia"] + " | " + df["grupo"]

    duplicados = df[df.duplicated(subset=["clave"], keep=False)]
    if not duplicados.empty:
        print(f"⚠️  ADVERTENCIA — {len(duplicados)} filas con clave duplicada (materia + grupo):")
        print(duplicados[["clave", "profesor", "horario"]].to_string())

    nulos = df[["materia", "grupo", "profesor", "tipo",
                "horario", "estudiantes"]].isnull().sum()
    if nulos.any():
        print("⚠️  ADVERTENCIA — Clases con nulos en columnas críticas:")
        print(nulos[nulos > 0])

    clases = df.to_dict(orient="records")
    print(f"✅ Clases cargadas:  {len(clases)}")
    return clases


# =============================================================================
# SECCIÓN 3 — FUNCIONES AUXILIARES DE HORARIO
# =============================================================================

def parsear_horario(horario_str: str) -> tuple[float, float]:
    """
    Convierte "7:00-10:00" en (7.0, 10.0) como horas decimales.
    Soporta em dash (–) y guión normal (-).
    """
    horario_str = horario_str.strip()
    sep = "–" if "–" in horario_str else "-"
    partes = horario_str.split(sep)

    def a_decimal(t):
        h, m = map(int, t.strip().split(":"))
        return h + m / 60

    return a_decimal(partes[0]), a_decimal(partes[1])


def horarios_se_solapan(h1: str, h2: str) -> bool:
    """
    Devuelve True si dos franjas horarias se solapan en el tiempo.
    Dos clases que terminan y empiezan en el mismo punto NO se solapan.
    """
    inicio1, fin1 = parsear_horario(h1)
    inicio2, fin2 = parsear_horario(h2)
    return inicio1 < fin2 and inicio2 < fin1


# =============================================================================
# SECCIÓN 4 — VALIDACIÓN DE DISPONIBILIDAD DEL PROFESOR
# =============================================================================

def profesor_disponible(clase: dict) -> bool:
    """
    Valida si el horario de la clase cae en la franja permitida
    según el tipo de profesor.

    Planta:      7:00-12:00  y  14:00-18:30
    Catedrático: 6:00-9:00   |  12:00-14:00  |  18:00-22:00
    """
    inicio, _ = parsear_horario(clase["horario"])
    tipo = clase["tipo"].strip().lower()

    if "planta" in tipo:
        return (7 <= inicio < 12) or (14 <= inicio <= 18.5)

    if "catedr" in tipo:
        return (6 <= inicio <= 9) or (12 <= inicio < 14) or (18 <= inicio <= 22)

    print(f"⚠️  Tipo de profesor desconocido: '{clase['tipo']}' en '{clase['materia']}'")
    return True


# =============================================================================
# SECCIÓN 5 — VALIDACIÓN DE RESTRICCIONES ESTÁTICAS
# =============================================================================

def es_valida_asignacion(clase: dict, salon: dict) -> bool:
    """
    Verifica todas las restricciones estáticas entre una clase y un salón:
        1. Disponibilidad del profesor (franja horaria)
        2. Capacidad suficiente
        3. Videobeam
        4. Computadores
        5. Laboratorio
    """
    if not profesor_disponible(clase):
        return False
    if salon["capacidad"] < clase["estudiantes"]:
        return False
    if clase["requiere_videobeam"] and not salon["tiene_videobeam"]:
        return False
    if clase["requiere_computadores"] and not salon["tiene_computadores"]:
        return False
    if clase["requiere_laboratorio"] and not salon["es_laboratorio"]:
        return False
    return True


# =============================================================================
# SECCIÓN 6 — HEURÍSTICA MRV
# =============================================================================

def calcular_valores_restantes(clase: dict, salones: list[dict]) -> int:
    """
    MRV — Minimum Remaining Values.

    Cuenta cuántos salones del total podrían recibir esta clase
    considerando solo las restricciones estáticas.
    Cuanto menor el número, más prioritaria es la clase.
    """
    return sum(1 for s in salones if es_valida_asignacion(clase, s))


def ordenar_clases_por_mrv(clases: list[dict], salones: list[dict]) -> list[dict]:
    """
    Ordena las clases de MÁS restrictiva a MENOS restrictiva usando MRV.

    Criterio principal:  pocas opciones de salón → va primero
    Criterio secundario: más estudiantes → va primero (desempate)
    Criterio terciario:  requiere laboratorio → va primero (desempate)
    """
    def prioridad(clase):
        mrv     = calcular_valores_restantes(clase, salones)
        alumnos = int(clase["estudiantes"])
        es_lab  = 1 if clase["requiere_laboratorio"] else 0
        return (mrv, -alumnos, -es_lab)

    return sorted(clases, key=prioridad)


# =============================================================================
# SECCIÓN 7 — SOLVER CSP CON MRV
# =============================================================================

def resolver_csp(clases: list[dict], salones: list[dict]) -> dict:
    """
    Solver CSP con heurística MRV.

    Estrategia:
        1. Ordenar clases por MRV (más restrictivas primero)
        2. Para cada clase, buscar el salón válido con MENOR desperdicio
           de capacidad (minimizar sillas vacías)
        3. Controlar conflictos de horario con detección de solapamiento real
        4. Si ningún salón es válido → marcar como "No asignado"

    Retorna un dict con:
        "asignadas"    → lista de clases con salón asignado
        "no_asignadas" → lista de clases sin salón disponible
    """

    # ── 7.1 Ordenar clases por MRV ───────────────────────────────────────────
    print("\n⏳ Ordenando clases por heurística MRV...")
    clases_ordenadas = ordenar_clases_por_mrv(clases, salones)
    print("✅ Orden MRV calculado")

    # ── 7.2 Estado del solver ────────────────────────────────────────────────
    # { salon_id: [horario1, horario2, ...] }
    ocupacion_salones: dict[str, list[str]] = {s["id"]: [] for s in salones}
    # { profesor: [horario1, horario2, ...] }
    ocupacion_profesores: dict[str, list[str]] = {}

    asignadas    = []
    no_asignadas = []

    # ── 7.3 Iterar sobre cada clase en orden MRV ─────────────────────────────
    for clase in clases_ordenadas:

        horario_clase = clase["horario"]
        profesor      = clase["profesor"]

        # Paso A: filtrar por restricciones estáticas
        candidatos = [s for s in salones if es_valida_asignacion(clase, s)]

        # Paso B: filtrar salones con solapamiento horario real
        candidatos = [
            s for s in candidatos
            if not any(
                horarios_se_solapan(horario_clase, h)
                for h in ocupacion_salones[s["id"]]
            )
        ]

        # Paso C: filtrar si el profesor ya tiene otra clase solapada
        if profesor in ocupacion_profesores:
            candidatos = [
                s for s in candidatos
                if not any(
                    horarios_se_solapan(horario_clase, h)
                    for h in ocupacion_profesores[profesor]
                )
            ]

        # Sin candidatos → no asignado
        if not candidatos:
            no_asignadas.append({
                **clase,
                "salon_asignado":  "No asignado",
                "capacidad_salon": None,
                "desperdicio":     None,
                "bloque_salon":    None,
            })
            continue

        # Paso D: elegir el candidato con menor desperdicio de capacidad
        mejor_salon = min(
            candidatos,
            key=lambda s: s["capacidad"] - int(clase["estudiantes"])
        )

        # Paso E: registrar la asignación en el estado del solver
        ocupacion_salones[mejor_salon["id"]].append(horario_clase)

        if profesor not in ocupacion_profesores:
            ocupacion_profesores[profesor] = []
        ocupacion_profesores[profesor].append(horario_clase)

        desperdicio = mejor_salon["capacidad"] - int(clase["estudiantes"])

        asignadas.append({
            **clase,
            "salon_asignado":  mejor_salon["id"],
            "bloque_salon":    mejor_salon["bloque"],
            "capacidad_salon": mejor_salon["capacidad"],
            "desperdicio":     desperdicio,
        })

    return {"asignadas": asignadas, "no_asignadas": no_asignadas}


# =============================================================================
# SECCIÓN 8 — REPORTE DE RESULTADOS
# =============================================================================

def mostrar_resultados(resultado: dict) -> None:
    """
    Imprime un resumen claro de las asignaciones realizadas por el solver.
    """
    asignadas    = resultado["asignadas"]
    no_asignadas = resultado["no_asignadas"]
    total        = len(asignadas) + len(no_asignadas)
    pct_exito    = len(asignadas) / total * 100 if total > 0 else 0

    print("\n" + "=" * 60)
    print("  RESULTADOS DEL SOLVER CSP")
    print("=" * 60)
    print(f"  Total de clases:        {total}")
    print(f"  Asignadas:           {len(asignadas)}  ({pct_exito:.1f}%)")
    print(f"  No asignadas:        {len(no_asignadas)}  ({100 - pct_exito:.1f}%)")

    if asignadas:
        desperdicios = [a["desperdicio"] for a in asignadas]
        print(f"\n  Desperdicio promedio:   {sum(desperdicios)/len(desperdicios):.1f} sillas vacías")
        print(f"  Desperdicio mínimo:     {min(desperdicios)} sillas vacías")
        print(f"  Desperdicio máximo:     {max(desperdicios)} sillas vacías")

    print("\n── Muestra de asignaciones (primeras 5) ────────────────────")
    for a in asignadas[:5]:
        print(f"  {a['materia'][:30]:30s} {a['grupo']:7s} "
              f"-> Salon {a['salon_asignado']:6s} "
              f"| {a['horario']:15s} "
              f"| Desperdicio: {a['desperdicio']} sillas")

    if no_asignadas:
        print(f"\n── Clases sin salon disponible ({len(no_asignadas)}) ──────────────")
        for n in no_asignadas:
            reqs = []
            if n["requiere_laboratorio"]:  reqs.append("Lab")
            if n["requiere_computadores"]: reqs.append("PC")
            if n["requiere_videobeam"]:    reqs.append("VB")
            req_str = ", ".join(reqs) if reqs else "ninguna"
            print(f"  X  {n['materia'][:30]:30s} {n['grupo']:7s} "
                  f"| {n['horario']:15s} "
                  f"| {n['estudiantes']} est. "
                  f"| Reqs: {req_str}")

    print("=" * 60)


# =============================================================================
# SECCIÓN 9 — PROGRAMA PRINCIPAL
# =============================================================================

if __name__ == "__main__":

    print("=" * 60)
    print("  SmartCampusAI — Paso 1 + 2: Datos y Solver MRV")
    print("=" * 60)

    salones = cargar_salones("Salones.xlsx")
    clases  = cargar_clases("Clases.xlsx")

    resultado = resolver_csp(clases, salones)

    mostrar_resultados(resultado)

    print("\n✅ Paso 2 completado — solver MRV ejecutado correctamente")
    print("   Siguiente: Paso 3 — Exportar resultados a Excel")