import pandas as pd

# =====================================================
# 1. CARGA DE DATOS DE SALONES
# =====================================================
df = pd.read_excel("Salones.xlsx")

# Limpiar nombres de columnas
df.columns = df.columns.str.strip().str.lower()

# =====================================================
# 2. LIMPIEZA Y PREPARACIÓN DE SALONES
# =====================================================

# Limpiar espacios raros
df["capacidad"] = df["capacidad"].astype(str).str.replace("\xa0", " ")

# Extraer capacidad numérica
df["capacidad_num"] = df["capacidad"].str.extract(r"(\d+)").astype(int)

# Convertir "si"/"no" a booleanos
df["tiene_videobeam"] = df["tiene_videobeam"].astype(str).str.strip().str.lower().map({"si": True, "no": False})
df["tiene_computadores"] = df["tiene_computadores"].astype(str).str.strip().str.lower().map({"si": True, "no": False})
df["es_laboratorio"] = df["es_laboratorio"].astype(str).str.strip().str.lower().map({"si": True, "no": False})

# Renombrar columnas
df = df.rename(columns={
    "código": "id",
    "bloque": "bloque",
    "tipología": "tipologia"
})

# Convertir a lista
classrooms = df.to_dict(orient="records")

print("Ejemplo de salón:")
print(classrooms[0])


# =====================================================
# 3. CARGA DE DATOS DE CLASES
# =====================================================
df_classes = pd.read_excel("Clases.xlsx")

# Limpiar nombres
df_classes.columns = df_classes.columns.str.strip().str.lower()

# =====================================================
# 4. LIMPIEZA Y PREPARACIÓN DE CLASES
# =====================================================

# Convertir "sí"/"no" a booleanos
df_classes["requiere_videobeam"] = (
    df_classes["requiere_videobeam"]
    .astype(str).str.strip().str.lower()
    .map({"sí": True, "si": True, "no": False})
)

df_classes["requiere_computadores"] = (
    df_classes["requiere_computadores"]
    .astype(str).str.strip().str.lower()
    .map({"sí": True, "si": True, "no": False})
)

df_classes["requiere_laboratorio"] = (
    df_classes["requiere_laboratorio"]
    .astype(str).str.strip().str.lower()
    .map({"sí": True, "si": True, "no": False})
)

# Asegurar que estudiantes sea número
df_classes["cantidad estudiantes"] = df_classes["cantidad estudiantes"].astype(int)

# Renombrar columnas clave
df_classes = df_classes.rename(columns={
    "materia": "id",
    "horario": "time",
    "duración": "duration",
    "cantidad estudiantes": "students"
})

# Convertir a lista
classes = df_classes.to_dict(orient="records")

print("\nEjemplo de clase:")
print(classes[0])


# =====================================================
# 5. FUNCIONES AUXILIARES (HORARIOS)
# =====================================================

# Extraer hora inicial (ej: "12:00–13:30" → 12)
def get_start_hour(time_str):
    hora = time_str.split("–")[0]
    return int(hora.split(":")[0])


# Validar disponibilidad del profesor
def profesor_disponible(clase):

    hora = get_start_hour(clase["time"])
    tipo = clase["tipo"].lower()

    # --- Profesores de planta ---
    if "planta" in tipo:
        if (7 <= hora < 12) or (14 <= hora <= 18):
            return True
        return False

    # --- Profesores catedráticos ---
    if "catedr" in tipo:
        if (6 <= hora <= 9) or (12 <= hora < 14) or (18 <= hora <= 21):
            return True
        return False

    return False


# =====================================================
# 6. FUNCIÓN DE VALIDACIÓN (CSP)
# =====================================================
def is_valid(clase, salon):

    # --- Restricción profesor ---
    if not profesor_disponible(clase):
        return False

    # --- Capacidad ---
    if salon["capacidad_num"] < clase["students"]:
        return False

    # --- Videobeam ---
    if clase["requiere_videobeam"] and not salon["tiene_videobeam"]:
        return False

    # --- Computadores ---
    if clase["requiere_computadores"] and not salon["tiene_computadores"]:
        return False

    # --- Laboratorio ---
    if clase["requiere_laboratorio"] and not salon["es_laboratorio"]:
        return False

    return True


# =====================================================
# 7. PRUEBA
# =====================================================
clase = classes[0]
salon = classrooms[0]

print("\n¿Asignación válida?")
print(is_valid(clase, salon))

# =====================================================
# 8. SOLVER CSP BÁSICO (CON CONTROL DE CONFLICTOS)
# =====================================================

salones_ocupados = {}     # (salon_id, hora)
profesores_ocupados = {} # (profesor, hora)

assignments = {}

for clase in classes:
    asignado = False

    hora = clase["time"]
    profesor = clase["profesor"]

    for salon in classrooms:

        # 1. Validaciones básicas (capacidad, equipos, profesor horario)
        if not is_valid(clase, salon):
            continue

        # 2. Validar que el salón no esté ocupado en ese horario
        if (salon["id"], hora) in salones_ocupados:
            continue

        # 3. Validar que el profesor no tenga otra clase en ese horario
        if (profesor, hora) in profesores_ocupados:
            continue

        # ✅ ASIGNAR
        assignments[(clase["id"], clase["grupo"])] = salon["id"]

        salones_ocupados[(salon["id"], hora)] = True
        profesores_ocupados[(profesor, hora)] = True

        asignado = True
        break

    if not asignado:
        assignments[(clase["id"], clase["grupo"])] = "No asignado"


# =====================================================
# 9. RESULTADOS
# =====================================================
print("\nAsignaciones finales:\n")

for k, v in assignments.items():
    print(f"{k} → {v}")