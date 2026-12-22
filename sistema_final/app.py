import streamlit as st
import os, sys
_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _AQUI)                                  # que `import blackhollow` funcione aunque la app esté en una subcarpeta
os.chdir(_AQUI)   # rutas relativas (data/, results/) desde la carpeta de la app, esté donde esté
from pathlib import Path
import json
from blackhollow import load_snapshot, recomendar, exportar_ptcgl, buscar_versiones, etiqueta_carta, evoluciones_de, cargar_utilidad, entrenar_modelo_final, calificar
from blackhollow.core import TYPES

st.set_page_config(page_title="The Black Hollow", page_icon="🃏", layout="wide")
st.title("🃏 The Black Hollow — mazo alrededor de tu Pokémon")
st.caption("Formato Standard. Mazos de 60 cartas pensados para jugar y divertirse, no necesariamente para ganar torneos.")

@st.cache_resource(show_spinner="Cargando datos…")
def get_db():
    return load_snapshot()          # solo lectura local: la app nunca llama a las APIs

db = get_db()

@st.cache_resource(show_spinner="Preparando el calificador de utilidad (solo la primera vez, unos 30 segundos)…")
def get_modelo():
    """Modelo de utilidad competitiva (entrenado con este mismo snapshot). Si no existe o no se puede abrir, se vuelve a ajustar (unos segundos)."""
    ruta = Path("data/modelo/utilidad.joblib"); b = None
    if ruta.exists():
        try: b = cargar_utilidad(str(ruta))
        except Exception: b = None
        if b is not None and b.get("sha256") and b["sha256"].get("decks.json") != db.manifest["sha256"].get("decks.json"): b = None
    if b is None:
        try: b = entrenar_modelo_final(db)
        except Exception as e: return None, f"No se pudo preparar el calificador de utilidad ({type(e).__name__})."
    return b, None
modelo_util, aviso_util = get_modelo()
with st.sidebar:
    st.subheader("Datos")
    st.write(f"Catálogo Standard: **{len(db.cards)}** impresiones")
    st.write(f"Listas de torneo: **{len(db.decks)}** ({db.n_tournaments} torneos)")
    st.write(f"Datos fijados al: **{db.fetched_at[:10]}**")
    st.caption("Snapshot congelado: no cambia aunque cambien las fuentes.")
    if aviso_util: st.warning(aviso_util)
    mp = Path("results/utilidad/metricas_utilidad.json")
    if mp.exists():
        with st.expander("Cómo se evaluó la utilidad (Bajo/Medio/Alto)"):
            mj = json.loads(mp.read_text())
            st.write(f"Se probó con **Pokémon que el modelo nunca vio** ({mj['n_pokemon_ejemplo']} Pokémon, {mj['n_parejas']} parejas Pokémon-carta).")
            st.dataframe([{"Modelo": k, "Macro-F1": round(v["macro_f1"], 3), "Exactitud": round(v["accuracy"], 3)} for k, v in mj["metricas"].items()],
                         hide_index=True, use_container_width=True)
            st.caption("Macro-F1 promedia el acierto en Bajo, Medio y Alto por igual. 'Mayoría' y 'Regla popularidad' son comparaciones simples.")

c1, c2 = st.columns([3, 2])
texto = c1.text_input("1) Escribe el Pokémon (o parte del nombre)", "Miltank")
energia = c2.selectbox("Energía (opcional)", ["Automática"] + TYPES)
if len(texto.strip()) < 2:
    st.info("Escribe al menos 2 letras."); st.stop()
versiones = buscar_versiones(db, texto)
if not versiones:
    st.warning(f"No hay cartas '{texto}' legales hoy en Standard (snapshot del {db.fetched_at[:10]}). "
               "Puede estar rotada, ser muy nueva o estar mal escrita.")
    st.stop()
# Paso 1: la carta (mismo nombre y mismos ataques = misma carta aunque cambie el arte o la expansión)
def clave_carta(c): return (c["name"], tuple(a["name"] for a in c.get("attacks") or []))
grupos = {}
for c in versiones: grupos.setdefault(clave_carta(c), []).append(c)
if len(grupos) > 400:
    st.info(f"Hay {len(grupos)} cartas distintas que coinciden con '{texto}'. Escribe más letras del nombre para acotar."); st.stop()
def etiqueta_grupo(k, cs):
    c = cs[0]; return f"{etiqueta_carta(c).split(' — ')[0]} · {'/'.join(c.get('types') or ['?'])} · {c.get('hp', '?')} PS · ataques: {', '.join(k[1]) or 'ninguno'} ({len(cs)} impresión/es)"
opciones = {etiqueta_grupo(k, cs): cs for k, cs in grupos.items()}
carta_cs = opciones[st.selectbox(f"2) Elige la carta ({len(opciones)} distintas)", list(opciones))]
# Paso 2: la impresión (expansión y número)
imp = {f"{c['set']['name']} {c['number']}  [{c['id']}]": c for c in carta_cs}
elegida = imp[st.selectbox(f"3) Elige la impresión ({len(imp)})", list(imp))]
if elegida.get("images", {}).get("small"): st.image(elegida["images"]["small"], width=160)
# Paso 4 (solo si la carta evoluciona de varias formas, como Eevee): qué evolución quiere jugar
evolucion = None
evs = evoluciones_de(db, elegida)
if len(evs) >= 2:
    ops = ["Automática (la más jugada en torneos: " + evs[0] + ")"] + evs
    sel = st.selectbox(f"4) {elegida['name']} puede evolucionar de {len(evs)} formas: ¿cuál quieres jugar?", ops)
    evolucion = None if sel == ops[0] else sel
if st.button("Generar mazo", type="primary"):
    try:
        res = recomendar(db, elegida["name"], carta_id=elegida["id"], energia=None if energia == "Automática" else energia, evolucion=evolucion)
    except ValueError as e:
        st.error(str(e)); st.stop()
    if modelo_util: res = calificar(db, modelo_util, res)
    t = res["objetivo"]
    st.subheader(f"{t['name']} — {t['set']['name']} {t['number']}")
    if t.get("images", {}).get("small"): st.image(t["images"]["small"], width=160)
    for a in res["avisos"]: st.warning(a)
    if res["errores"]: st.error("Reglas incumplidas: " + "; ".join(res["errores"]))
    else: st.success("Mazo legal en Standard: 60 cartas, máx. 4 copias por nombre, al menos 1 Básico.")
    uicon = {"Alto": "🟢 Alto", "Medio": "🟡 Medio", "Bajo": "🔴 Bajo"}
    if modelo_util:
        rs = res.get("resumen_utilidad", {})
        st.info(f"Utilidad competitiva de las cartas recomendadas: **{rs.get('Alto', 0)} altas · {rs.get('Medio', 0)} medias · {rs.get('Bajo', 0)} bajas**")
        tiene_real = any(r.get("util_real") for r in res["mazo"])
        st.caption("Hay mazos reales de este Pokémon: junto a la calificación del modelo se muestra cuánto aparece cada carta en ellos." if tiene_real else
                   "Este Pokémon no tiene mazos de torneo en el snapshot: la calificación es una estimación del modelo con lo aprendido de otros Pokémon.")
    icon = {"observada": "🟢 observada", "tipo": "🟡 por tipo", "staple": "🔵 muy usada", "inferida": "🟣 inferida", "regla": "⚪ regla del juego"}
    for sec, lab in [("Pokémon", "Pokémon"), ("Trainer", "Entrenador"), ("Energy", "Energía")]:
        rows = [r for r in res["mazo"] if r["card"]["supertype"] == sec]
        st.markdown(f"**{lab} ({sum(r['copies'] for r in rows)})**")
        try:
            cc = {"Por qué": st.column_config.TextColumn("Por qué", width="large"),
                  "Por qué (utilidad)": st.column_config.TextColumn("Por qué (utilidad)", width="large")}
        except Exception:
            cc = None
        st.dataframe([{"Copias": r["copies"], "Carta": r["card"]["name"],
                       "Impresión": f"{r['card']['set']['name']} {r['card']['number']}",
                       "Evidencia": icon[r["tag"]], "Por qué": r["why"],
                       **({"Utilidad": uicon.get(r.get("util"), "—"), "Por qué (utilidad)": r.get("util_why", "")} if modelo_util else {})} for r in rows],
                     hide_index=True, use_container_width=True, column_config=cc)
    if modelo_util:
        with st.expander("Ver la explicación completa de la utilidad de cada carta"):
            for r in res["mazo"]:
                if r.get("util"):
                    st.markdown(f"**{r['card']['name']}** — {uicon.get(r['util'])}: {r.get('util_why','')}")
    m = res["meta"]
    st.caption(f"Fuente: {m['listas_totales']} listas de {m['torneos']} torneos (Limitless) · {m['formato']} · datos del {m['fecha_datos'][:10]}")
    st.download_button("Descargar para Pokémon TCG Live", exportar_ptcgl(res), file_name="mazo_black_hollow.txt")
