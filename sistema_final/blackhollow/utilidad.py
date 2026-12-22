"""Utilidad competitiva por carta (Bajo / Medio / Alto) para cada carta que recomienda el sistema.

Qué se clasifica: la pareja (Pokémon elegido, carta recomendada).
Etiqueta (se define a partir de los mazos de torneo, ANTES de entrenar, con cortes fijos):
    f = proporción de mazos de ese Pokémon que llevan la carta
    Bajo  : f < 10 %      Medio : 10 % <= f < 50 %      Alto : f >= 50 %
Predictores (NUNCA incluyen los mazos del propio Pokémon, para evitar fuga de la etiqueta):
    - atributos de la carta (tipo de carta, función por texto, costos, HP...)
    - atributos del Pokémon elegido (tipo, etapa, ex/Mega...)
    - relación Pokémon-carta (mismo tipo, requisitos del texto, compatibilidad)
    - popularidad de la carta en los mazos de OTROS Pokémon
    - uso de la carta en los K Pokémon más parecidos (vecinos), siempre de otras familias
Evaluación: validación cruzada agrupada por FAMILIA evolutiva: el Pokémon de prueba nunca se vio al entrenar
(es el mismo caso que un Pokémon sin torneos, como Miltank).
"""
from __future__ import annotations
import json, re, time
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np

from .core import (norm, is_pokemon, is_trainer, is_energy, is_basic_energy, trainer_kind, roles_of, card_text,
                   mentioned_types, requisitos_ok, _costs, _line, TYPES)

TIERS = ["Bajo", "Medio", "Alto"]
CORTES = (0.10, 0.50)
MIN_LISTAS = 15            # mínimo de mazos de un Pokémon para usarlo como ejemplo de entrenamiento
K_VECINOS = 5
USAR_ATRIB_POKEMON = False   # ablación: con 53 Pokémon de ejemplo, estos atributos hacen que el modelo memorice
USAR_VECINOS = False         # ablación: los vecinos no mejoraron (macro-F1 0,62 -> 0,65 al quitarlos)
UNIVERSO_MIN = 0.01        # cartas candidatas: las usadas en >=1 % de los mazos (el mismo conjunto del que elige el recomendador)
UNIVERSAL = 0.40           # Pokémon presentes en >40 % de los mazos son apoyo universal, no "protagonistas"
ROLES_ES = {"busca_pokemon": "busca Pokémon", "roba": "roba cartas", "acelera_energia": "acelera energía",
            "recupera": "recupera cartas", "retira": "cambia el Pokémon Activo", "gust": "arrastra un rival al Activo"}
ROLES_LIST = list(ROLES_ES)

def tier_de(f: float) -> int:
    return 0 if f < CORTES[0] else (1 if f < CORTES[1] else 2)

# ----------------------------------------------------------------------------- familias y protagonistas
def _familia(db, n: str) -> str:
    c, k = db.canon[n], 0
    while c.get("evolvesFrom") and norm(c["evolvesFrom"]) in db.canon and k < 4:
        c = db.canon[norm(c["evolvesFrom"])]; k += 1
    return norm(c["name"])

def _rango_etapa(c) -> int:
    st = c.get("subtypes") or []
    return 2 if "Stage 2" in st else (1 if "Stage 1" in st else 0)

def _protagonistas(db, deck: dict) -> set:
    out = set()
    for n, k in deck.items():
        c = db.canon.get(n)
        if not c or not is_pokemon(c) or k < 2: continue
        st = set(c.get("subtypes") or [])
        if not (st & {"ex", "MEGA"} or k >= 3): continue
        if db.p_global.get(n, 0) >= UNIVERSAL: continue
        out.add(n)
    return out

# ----------------------------------------------------------------------------- atributos
_CF_CACHE: dict = {}
def _card_feats(c) -> dict:
    cid = c["id"]
    if cid in _CF_CACHE: return _CF_CACHE[cid]
    st = set(c.get("subtypes") or []); t = card_text(c); costs = _costs(c)
    lens = [len(x) for x in costs] or [0]
    kind = trainer_kind(c) if is_trainer(c) else "pokemon"
    r = roles_of(c)
    f = {"k_pokemon": kind == "pokemon", "k_supporter": kind == "supporter", "k_item": kind == "item",
         "k_tool": kind == "tool", "k_stadium": kind == "stadium", "ace": "ACE SPEC" in st,
         "c_basic": is_pokemon(c) and "Basic" in st, "c_stage1": "Stage 1" in st, "c_stage2": "Stage 2" in st,
         "c_ex": "ex" in st, "c_mega": "MEGA" in st, "c_tera": "Tera" in st,
         "c_hp": float(c.get("hp") or 0), "c_retreat": float(len(c.get("retreatCost") or [])),
         "c_nat": float(len(c.get("attacks") or [])), "c_maxcost": float(max(lens)), "c_mincost": float(min(lens)),
         "c_ability": bool(c.get("abilities")), "c_len_texto": float(len(t)),
         "c_prize2": bool(is_pokemon(c) and any("prize" in x.lower() for x in (c.get("rules") or [])))}
    for ro in ROLES_LIST: f["r_" + ro] = ro in r
    ty = (c.get("types") or [None])[0]
    for tp in TYPES + ["Colorless"]: f["ct_" + tp] = ty == tp
    _CF_CACHE[cid] = f
    return f

def _pokemon_feats(chain, rep) -> tuple[dict, set]:
    deck_types = {t for ch in chain for t in (ch.get("types") or [])}
    st = set(rep.get("subtypes") or [])
    lens = [len(x) for ch in chain for x in _costs(ch)] or [0]
    f = {"p_stage": float(_rango_etapa(rep)), "p_chain": float(len(chain)), "p_ex": "ex" in st, "p_mega": "MEGA" in st,
         "p_tera": "Tera" in st, "p_hp": float(rep.get("hp") or 0), "p_maxcost": float(max(lens)),
         "p_ability": any(ch.get("abilities") for ch in chain), "p_prize2": any("prize" in x.lower() for x in (rep.get("rules") or []))}
    for tp in TYPES + ["Colorless"]: f["pt_" + tp] = tp in deck_types
    return f, deck_types

def _rel_feats(chain, deck_types: set, c) -> dict:
    t = card_text(c)
    mt = mentioned_types(c)
    has_s2 = any("Stage 2" in (x.get("subtypes") or []) for x in chain)
    has_s1 = any({"Stage 1", "Stage 2"} & set(x.get("subtypes") or []) for x in chain)
    colored = [set(x) - {"Colorless"} for x in _costs(c)] if is_pokemon(c) else []
    ty = (c.get("types") or [None])[0]
    return {"x_mismo_tipo": bool(is_pokemon(c) and ty in deck_types),
            "x_menciona_tipo_ok": bool(mt & deck_types), "x_menciona_tipo_conflicto": bool(mt and not (mt & deck_types)),
            "x_requisitos_ok": requisitos_ok(c, chain) if is_trainer(c) else True,
            "x_exige_s2_sin": bool(re.search(r"Stage 2", t) and not has_s2),
            "x_exige_evol_sin": bool(re.search(r"\bevolve\b", t, re.I) and not has_s1),
            "x_ataque_usable": bool((not colored) or any(cs <= deck_types for cs in colored)) if is_pokemon(c) else True}

# ----------------------------------------------------------------------------- conjunto de datos
class Datos:
    """Todo lo necesario para entrenar/predecir, calculado una sola vez desde el snapshot."""
    def __init__(self, db):
        self.db = db
        cards = [n for n, c in db.canon.items() if (is_pokemon(c) or is_trainer(c))]
        count = Counter(n for d in db.decks for n in d if n in db.canon)
        self.cards = [n for n in cards if count[n] >= 1 and db.p_global.get(n, 0) >= UNIVERSO_MIN]
        self.cidx = {n: i for i, n in enumerate(self.cards)}
        N = len(db.decks)
        A = np.zeros((N, len(self.cards)), dtype=bool)
        for i, d in enumerate(db.decks):
            for n in d:
                j = self.cidx.get(n)
                if j is not None: A[i, j] = True
        self.A = A
        fams = defaultdict(list); fam_count = defaultdict(Counter)
        for i, d in enumerate(db.decks):
            ps = _protagonistas(db, d)
            for n in ps: fam_count[_familia(db, n)][n] += 1
            for fm in {_familia(db, n) for n in ps}: fams[fm].append(i)
        self.fam_decks = {f: v for f, v in fams.items() if len(v) >= MIN_LISTAS}
        self.fams = sorted(self.fam_decks)
        # Pokémon representativo de cada familia: la etapa más alta entre los muy usados
        self.rep = {}
        for f in self.fams:
            cnt = fam_count[f]; mx = max(cnt.values())
            cand = [n for n, k in cnt.items() if k >= 0.6 * mx]
            self.rep[f] = max(cand, key=lambda n: (_rango_etapa(db.canon[n]), cnt[n]))
        tot = A.sum(0).astype(float)
        self.F, self.G, self.nlistas = [], [], []
        for f in self.fams:
            idx = self.fam_decks[f]; s = A[idx].sum(0)
            self.F.append(s / len(idx)); self.G.append((tot - s) / max(1, N - len(idx))); self.nlistas.append(len(idx))
        self.F, self.G = np.array(self.F), np.array(self.G)
        # atributos de cada familia (para vecinos) y bloque de atributos base por familia
        self.chain, self.pf, self.dt = {}, {}, {}
        for f in self.fams:
            ch = _line(db, db.canon[self.rep[f]], []); self.chain[f] = ch
            self.pf[f], self.dt[f] = _pokemon_feats(ch, db.canon[self.rep[f]])
        self.pkeys = list(self.pf[self.fams[0]])
        XF = np.array([[float(self.pf[f][k]) for k in self.pkeys] for f in self.fams])
        sd = XF.std(0); sd[sd == 0] = 1
        self.XF = (XF - XF.mean(0)) / sd
        self.feat_names = None
        self.base = [self._bloque_base(self.pf[f], self.chain[f], self.dt[f], self.G[i]) for i, f in enumerate(self.fams)]
        self.y = [np.array([tier_de(v) for v in self.F[i]]) for i in range(len(self.fams))]

    def _bloque_base(self, pf, chain, dt, g_row) -> np.ndarray:
        rows, names = [], None
        for j, n in enumerate(self.cards):
            c = self.db.canon[n]
            d = {**_card_feats(c), **(pf if USAR_ATRIB_POKEMON else {}), **_rel_feats(chain, dt, c), "g_otros": float(g_row[j])}
            if names is None: names = list(d)
            rows.append([float(d[k]) for k in names])
        if self.feat_names is None: self.feat_names = names + (["f_vecinos"] if USAR_VECINOS else [])
        return np.array(rows)

    def vecinos(self, i: int, permitidas: np.ndarray, k=K_VECINOS) -> list:
        d = np.sqrt(((self.XF - self.XF[i]) ** 2).sum(1))
        d[i] = np.inf; d[~permitidas] = np.inf
        return list(np.argsort(d)[:k])

    def f_vecinos(self, i: int, permitidas: np.ndarray) -> np.ndarray:
        nn = self.vecinos(i, permitidas)
        return self.F[nn].mean(0) if nn else np.zeros(len(self.cards))

    def matriz(self, fam_idx, permitidas, con_vecinos=None):
        con_vecinos = USAR_VECINOS if con_vecinos is None else con_vecinos
        X, y, g = [], [], []
        for i in fam_idx:
            b = self.base[i]
            if con_vecinos: b = np.hstack([b, self.f_vecinos(i, permitidas)[:, None]])
            X.append(b); y.append(self.y[i]); g += [i] * len(b)
        return np.vstack(X), np.concatenate(y), np.array(g)

# ----------------------------------------------------------------------------- modelos
def _rf(seed=42, rapido=False):
    from sklearn.ensemble import RandomForestClassifier
    return RandomForestClassifier(n_estimators=300 if not rapido else 40, min_samples_leaf=3, class_weight="balanced_subsample",
                                  n_jobs=-1, random_state=seed)

def _modelos(seed=42, rapido=False):
    from sklearn.linear_model import LogisticRegression
    from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier, HistGradientBoostingClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    ne = 40 if rapido else 120
    return {
        "Regresión Logística": make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, class_weight="balanced")),
        "Random Forest": _rf(seed, rapido),
        "Gradient Boosting": GradientBoostingClassifier(n_estimators=ne, max_depth=3, subsample=0.5, random_state=seed),
        "HistGradientBoosting": HistGradientBoostingClassifier(max_iter=ne * 2, learning_rate=0.08, class_weight="balanced", random_state=seed),
    }

def _ajustar(nombre, modelo, X, y):
    if nombre == "Gradient Boosting":
        from sklearn.utils.class_weight import compute_sample_weight
        modelo.fit(X, y, sample_weight=compute_sample_weight("balanced", y))
    else:
        modelo.fit(X, y)
    return modelo

def _metricas(y, p) -> dict:
    from sklearn.metrics import accuracy_score, f1_score, balanced_accuracy_score, precision_recall_fscore_support, confusion_matrix
    pr, rc, f1, sup = precision_recall_fscore_support(y, p, labels=[0, 1, 2], zero_division=0)
    return {"accuracy": float(accuracy_score(y, p)), "macro_f1": float(f1_score(y, p, average="macro", labels=[0, 1, 2], zero_division=0)),
            "balanced_acc": float(balanced_accuracy_score(y, p)),
            "por_clase": {TIERS[k]: {"precision": float(pr[k]), "recall": float(rc[k]), "f1": float(f1[k]), "n": int(sup[k])} for k in range(3)},
            "matriz": confusion_matrix(y, p, labels=[0, 1, 2]).tolist()}

def validar(datos: Datos, seed=42, folds=5, rapido=False, verbose=True) -> dict:
    """Validación cruzada agrupada por familia. Devuelve predicciones fuera de muestra de cada modelo y línea base."""
    from sklearn.model_selection import GroupKFold
    nf = len(datos.fams); fam_ids = np.arange(nf)
    gkf = GroupKFold(n_splits=folds, shuffle=True, random_state=seed)
    modelos_n = list(_modelos(seed, rapido))
    oof = {m: [] for m in modelos_n + ["Mayoría", "Regla popularidad"]}; ys, gs = [], []
    t0 = time.time()
    for k, (tr, te) in enumerate(gkf.split(fam_ids, groups=fam_ids)):
        perm = np.zeros(nf, bool); perm[tr] = True
        Xtr, ytr, _ = datos.matriz(tr, perm); Xte, yte, gte = datos.matriz(te, perm)
        ys.append(yte); gs.append(gte)
        oof["Mayoría"].append(np.full(len(yte), np.bincount(ytr).argmax()))
        gi = datos.feat_names.index("g_otros")
        oof["Regla popularidad"].append(np.array([tier_de(v) for v in Xte[:, gi]]))
        for nombre, mdl in _modelos(seed, rapido).items():
            _ajustar(nombre, mdl, Xtr, ytr); oof[nombre].append(mdl.predict(Xte))
        if verbose: print(f"  pliegue {k + 1}/{folds} listo ({time.time() - t0:.0f}s)")
    y = np.concatenate(ys); g = np.concatenate(gs)
    pred = {m: np.concatenate(v) for m, v in oof.items()}
    return {"y": y, "grupo": g, "pred": pred, "metricas": {m: _metricas(y, p) for m, p in pred.items()}}

def intervalo_bootstrap(y, p, grupo, n=1000, seed=42) -> dict:
    """IC 95 % remuestreando FAMILIAS (no filas): respeta que las cartas de un mismo Pokémon no son independientes."""
    from sklearn.metrics import f1_score, accuracy_score
    rng = np.random.default_rng(seed); ids = np.unique(grupo); idx = {g: np.where(grupo == g)[0] for g in ids}
    ac, mf = [], []
    for _ in range(n):
        s = np.concatenate([idx[g] for g in rng.choice(ids, len(ids))])
        ac.append(accuracy_score(y[s], p[s])); mf.append(f1_score(y[s], p[s], average="macro", labels=[0, 1, 2], zero_division=0))
    q = lambda a: [float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))]
    return {"accuracy": q(ac), "macro_f1": q(mf)}

# ----------------------------------------------------------------------------- entrenamiento final y guardado
MODELO_FINAL = "Random Forest"

def _modelo_final(seed=42):
    return _rf(seed)

def _bundle(D, final, db) -> dict:
    man = getattr(db, "manifest", {}) or {}
    return {"modelo": final, "feat_names": D.feat_names, "cards": D.cards, "G": D.G, "F": D.F, "fams": D.fams, "rep": D.rep,
            "nlistas": D.nlistas, "tot_freq": D.A.mean(0), "cortes": CORTES, "min_listas": MIN_LISTAS,
            "sha256": man.get("sha256", {}), "fecha_corte": getattr(db, "fetched_at", ""), "modelo_nombre": MODELO_FINAL}

def entrenar_modelo_final(db, out_dir="data/modelo", seed=42) -> dict:
    """Solo ajusta el modelo final con todo el snapshot (sin validación cruzada): unos segundos. Lo usa la web si no encuentra el modelo guardado."""
    D = Datos(db); nf = len(D.fams)
    Xf, yf, _ = D.matriz(np.arange(nf), np.ones(nf, bool))
    bundle = _bundle(D, _modelo_final(seed).fit(Xf, yf), db)
    try:
        import joblib
        Path(out_dir).mkdir(parents=True, exist_ok=True); joblib.dump(bundle, Path(out_dir) / "utilidad.joblib")
    except Exception: pass                                    # si el disco es de solo lectura, el modelo queda en memoria
    return bundle

def entrenar_utilidad(db, out_dir="data/modelo", res_dir="results/utilidad", seed=42, rapido=False, verbose=True) -> dict:
    """Evalúa (validación cruzada agrupada por Pokémon), guarda métricas y entrena el modelo final con todo el snapshot."""
    import joblib
    from sklearn.model_selection import GroupKFold
    from sklearn.inspection import permutation_importance
    out, res = Path(out_dir), Path(res_dir); out.mkdir(parents=True, exist_ok=True); res.mkdir(parents=True, exist_ok=True)
    D = Datos(db)
    if verbose: print(f"Pokémon de ejemplo: {len(D.fams)} · cartas candidatas: {len(D.cards)} · parejas: {sum(len(y) for y in D.y)}")
    R = validar(D, seed=seed, rapido=rapido, verbose=verbose)
    ic = {m: intervalo_bootstrap(R["y"], p, R["grupo"], n=300 if rapido else 1000) for m, p in R["pred"].items()}
    # importancia de atributos (permutación) con el modelo final, en pliegues de prueba
    nf = len(D.fams); ids = np.arange(nf); imp = np.zeros(len(D.feat_names)); k = 0
    for tr, te in GroupKFold(n_splits=5, shuffle=True, random_state=seed).split(ids, groups=ids):
        perm = np.zeros(nf, bool); perm[tr] = True
        Xtr, ytr, _ = D.matriz(tr, perm); Xte, yte, _ = D.matriz(te, perm)
        m = _modelo_final(seed).fit(Xtr, ytr)
        imp += permutation_importance(m, Xte, yte, scoring="f1_macro", n_repeats=3 if not rapido else 1, random_state=seed, n_jobs=-1).importances_mean; k += 1
    imp /= k
    importancia = sorted(zip(D.feat_names, imp.tolist()), key=lambda x: -x[1])
    # por tipo de carta (revisión de sesgos entre categorías)
    ki = {n: i for i, n in enumerate(D.feat_names)}
    Xall, yall, _ = D.matriz(np.arange(nf), np.ones(nf, bool))
    # (las predicciones fuera de muestra están en R en el orden por pliegues; para el corte por tipo se reconstruye)
    # modelo final con todo
    perm_all = np.ones(nf, bool)
    Xf, yf, _ = D.matriz(np.arange(nf), perm_all)
    final = _modelo_final(seed).fit(Xf, yf)
    bundle = _bundle(D, final, db)
    joblib.dump(bundle, out / "utilidad.joblib")
    resumen = {"fecha_corte": getattr(db, "fetched_at", ""), "n_pokemon_ejemplo": len(D.fams), "n_cartas_candidatas": len(D.cards),
               "n_parejas": int(sum(len(y) for y in D.y)), "cortes_f": list(CORTES), "min_listas": MIN_LISTAS, "universo_min_p_global": UNIVERSO_MIN,
               "modelo_final": MODELO_FINAL, "semilla": seed,
               "clases_reales": {TIERS[i]: int((R["y"] == i).sum()) for i in range(3)},
               "metricas": {m: {**R["metricas"][m], "ic95_por_pokemon": ic[m]} for m in R["metricas"]},
               "importancia_permutacion": importancia}
    (res / "metricas_utilidad.json").write_text(json.dumps(resumen, indent=1, ensure_ascii=False))
    if verbose:
        print(f"\n{'Modelo':24s} {'Exactitud':>9s} {'Macro-F1':>9s} {'IC95 Macro-F1':>16s} {'Exact. balanc.':>14s}")
        for m, v in resumen["metricas"].items():
            print(f"{m:24s} {v['accuracy']:9.3f} {v['macro_f1']:9.3f} {str(np.round(v['ic95_por_pokemon']['macro_f1'], 3)):>16s} {v['balanced_acc']:14.3f}")
        print("\nAtributos más importantes:", [(n, round(v, 3)) for n, v in importancia[:6]])
        print(f"Modelo guardado en {out / 'utilidad.joblib'}; métricas en {res / 'metricas_utilidad.json'}")
    return resumen

def cargar_utilidad(path="data/modelo/utilidad.joblib"):
    import joblib
    return joblib.load(path)

# ----------------------------------------------------------------------------- predicción y explicación
def _pct(x): return f"{round(100 * x)} %"

def calificar(db, bundle, res) -> dict:
    """Añade a cada carta de la recomendación: utilidad (Bajo/Medio/Alto), probabilidades, y el porqué.
    No modifica el mazo: solo agrega las claves 'util', 'util_p', 'util_real', 'util_why' a cada fila."""
    t = res["objetivo"]; chain = _line(db, t, []); _, dt = _pokemon_feats(chain, t)
    fam = _familia(db, norm(t["name"])); cidx = {n: i for i, n in enumerate(bundle["cards"])}
    fi = bundle["fams"].index(fam) if fam in bundle["fams"] else None
    names = bundle["feat_names"]; modelo = bundle["modelo"]
    real_ok = fi is not None
    for r in res["mazo"]:
        c = r["card"]; n = norm(c["name"])
        if r["tag"] == "regla" or is_energy(c):
            r.update({"util": None, "util_p": None, "util_real": None,
                      "util_why": "Parte obligatoria del mazo (línea evolutiva o energía): no se califica." if r["tag"] == "regla" else ""}); continue
        j = cidx.get(n)
        g = float(bundle["G"][fi][j]) if (real_ok and j is not None) else (float(bundle["tot_freq"][j]) if j is not None else float(db.p_global.get(n, 0)))
        d = {**_card_feats(c), **_rel_feats(chain, dt, c), "g_otros": g}
        x = np.array([[float(d[k]) for k in names]])
        pr = modelo.predict_proba(x)[0]; tier = int(modelo.classes_[int(np.argmax(pr))])
        real = None
        if real_ok and j is not None:
            f = float(bundle["F"][fi][j]); real = {"f": f, "n": int(bundle["nlistas"][fi]), "tier": TIERS[tier_de(f)]}
        elif real_ok:
            real = {"f": 0.0, "n": int(bundle["nlistas"][fi]), "tier": TIERS[0]}
        # explicación en lenguaje llano
        why = []
        if real: why.append(f"En {real['n']} mazos reales donde {t['name']} es el protagonista aparece en {_pct(real['f'])} ({real['tier']})")
        why.append(f"en mazos de otros Pokémon aparece en {_pct(g)}")
        ro = [ROLES_ES[k] for k in ROLES_LIST if d.get("r_" + k)]
        if ro: why.append("función: " + ", ".join(ro))
        if d["x_mismo_tipo"]: why.append("mismo tipo que tu Pokémon")
        if not d["x_requisitos_ok"]: why.append("su texto exige algo que este mazo no tiene (dueño, Tera, etc.)")
        if d["x_menciona_tipo_conflicto"]: why.append("menciona un tipo distinto al de tu Pokémon")
        if d["x_exige_s2_sin"] or d["x_exige_evol_sin"]: why.append("necesita evoluciones que este mazo no tiene")
        if is_pokemon(c) and not d["x_ataque_usable"]: why.append("sus ataques piden energía que este mazo no usa")
        if d["c_prize2"]: why.append("da 2 o más premios si lo derrotan")
        r.update({"util": TIERS[tier], "util_p": {TIERS[int(k)]: float(v) for k, v in zip(modelo.classes_, pr)},
                  "util_real": real, "util_why": (lambda t: t[0].upper() + t[1:] + ".")("; ".join(why))})
    res["resumen_utilidad"] = dict(Counter(r["util"] for r in res["mazo"] if r.get("util")))
    return res
