"""Pruebas de robustez del calificador de utilidad (Bajo / Medio / Alto).

Cada prueba cambia UNA sola cosa y repite la misma medición (misma validación cruzada por Pokémon, mismo modelo, misma métrica):
  1. Sensibilidad al muestreo : se usa solo una parte de las listas de torneo (80 %, 50 %).
  2. Ruido en las listas      : cada carta de cada lista se borra al azar con probabilidad p (errores de captura).
  3. Casos límite             : pares cuya frecuencia real queda cerca de un corte (10 % o 50 %), y errores de dos niveles.
  4. Pocos datos              : Pokémon con pocas listas frente a Pokémon con muchas.
Uso:  from blackhollow.robustez import correr;  correr(db)
"""
from __future__ import annotations
import copy, json, time
from collections import Counter
from pathlib import Path
import numpy as np
from .utilidad import Datos, _rf, _ajustar, _metricas, tier_de, CORTES

def _cv(datos: Datos, seed=42, folds=5):
    """Validación cruzada agrupada por familia (el Pokémon evaluado nunca se vio al entrenar), solo con el modelo final."""
    from sklearn.model_selection import GroupKFold
    nf = len(datos.fams); ids = np.arange(nf)
    ys, ps, gs = [], [], []
    for tr, te in GroupKFold(n_splits=folds, shuffle=True, random_state=seed).split(ids, groups=ids):
        perm = np.zeros(nf, bool); perm[tr] = True
        Xtr, ytr, _ = datos.matriz(tr, perm); Xte, yte, gte = datos.matriz(te, perm)
        m = _rf(seed); _ajustar("Random Forest", m, Xtr, ytr)
        ys.append(yte); ps.append(m.predict(Xte)); gs.append(gte)
    y, p, g = np.concatenate(ys), np.concatenate(ps), np.concatenate(gs)
    return y, p, g

def _variante(db, decks):
    """Copia del snapshot con otras listas (se recalcula la popularidad global)."""
    v = copy.copy(db); v.decks = decks
    cnt = Counter(n for d in decks for n in d); N = max(len(decks), 1)
    v.p_global = {n: k / N for n, k in cnt.items()}
    return v

def _m(y, p):
    r = _metricas(y, p)
    return {"accuracy": float(r["accuracy"]), "macro_f1": float(r["macro_f1"]), "balanced": float(r["balanced_acc"])}

def _resumen(filas):
    mf = np.array([f["macro_f1"] for f in filas]); ac = np.array([f["accuracy"] for f in filas])
    return {"macro_f1_media": float(mf.mean()), "macro_f1_sd": float(mf.std()), "accuracy_media": float(ac.mean()), "repeticiones": len(filas)}

def correr(db, seeds=(1, 2, 3), out_dir="results/robustez", verbose=True) -> dict:
    t0 = time.time(); out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    log = (lambda *a: print(*a, flush=True)) if verbose else (lambda *a: None)
    res = {}
    # ---- base
    D0 = Datos(db); y, p, g = _cv(D0)
    base = _m(y, p); base.update({"pokemon": len(D0.fams), "pares": int(len(y))}); res["base"] = base
    log(f"Base (100 % de las listas): Macro-F1 {base['macro_f1']:.3f} · exactitud {base['accuracy']:.3f} · {base['pokemon']} Pokémon ({time.time()-t0:.0f}s)")
    # ---- 1. muestreo
    res["muestreo"] = {}
    for frac in (0.8, 0.5):
        filas = []
        for s in seeds:
            rng = np.random.default_rng(s); idx = rng.choice(len(db.decks), int(frac * len(db.decks)), replace=False)
            D = Datos(_variante(db, [db.decks[i] for i in sorted(idx)])); yy, pp, _ = _cv(D)
            f = _m(yy, pp); f["pokemon"] = len(D.fams); filas.append(f)
        r = _resumen(filas); r["pokemon_media"] = float(np.mean([f["pokemon"] for f in filas])); res["muestreo"][f"{int(frac*100)} %"] = r
        log(f"Solo {int(frac*100)} % de las listas: Macro-F1 {r['macro_f1_media']:.3f} ± {r['macro_f1_sd']:.3f} ({r['pokemon_media']:.0f} Pokémon) ({time.time()-t0:.0f}s)")
    # ---- 2. ruido
    res["ruido"] = {}
    for pr in (0.02, 0.10):
        filas = []
        for s in seeds:
            rng = np.random.default_rng(100 + s)
            dk = [{n: k for n, k in d.items() if rng.random() >= pr} for d in db.decks]
            D = Datos(_variante(db, dk)); yy, pp, _ = _cv(D)
            f = _m(yy, pp); f["pokemon"] = len(D.fams); filas.append(f)
        r = _resumen(filas); r["pokemon_media"] = float(np.mean([f["pokemon"] for f in filas])); res["ruido"][f"{int(pr*100)} %"] = r
        r["caida_puntos"] = float(100 * (base["macro_f1"] - r["macro_f1_media"]))
        log(f"Ruido {int(pr*100)} % (se borra esa parte de las cartas de cada lista): Macro-F1 {r['macro_f1_media']:.3f} ± {r['macro_f1_sd']:.3f} → caída {r['caida_puntos']:.1f} puntos ({time.time()-t0:.0f}s)")
    # ---- 3. casos límite (sobre la validación base)
    # g viene ordenado por pliegue; se reconstruye la frecuencia real de cada par en el mismo orden
    f_par = np.concatenate([D0.F[gi][: len(D0.cards)] for gi in _orden_grupos(g)])
    cercano = np.zeros(len(f_par), bool)
    for c in CORTES: cercano |= np.abs(f_par - c) <= 0.05
    r_lim = {"pares_limite": int(cercano.sum()), "pares_resto": int((~cercano).sum()),
             "limite": _m(y[cercano], p[cercano]), "resto": _m(y[~cercano], p[~cercano])}
    err = p != y; dos = err & (np.abs(p.astype(int) - y.astype(int)) == 2)
    r_lim["errores_total"] = int(err.sum()); r_lim["errores_de_dos_niveles"] = int(dos.sum())
    r_lim["errores_de_dos_niveles_pct_de_pares"] = float(100 * dos.sum() / len(y))
    r_lim["errores_dentro_de_los_limites_pct"] = float(100 * (err & cercano).sum() / max(1, err.sum()))
    res["limite"] = r_lim
    log(f"Casos límite: {r_lim['pares_limite']} pares cerca de un corte → exactitud {r_lim['limite']['accuracy']:.3f}; resto {r_lim['resto']['accuracy']:.3f}. "
        f"Errores de dos niveles (Bajo↔Alto): {r_lim['errores_de_dos_niveles']} de {len(y)} ({r_lim['errores_de_dos_niveles_pct_de_pares']:.1f} %)")
    # ---- 4. pocos datos
    nl = np.array([D0.nlistas[gi] for gi in g])
    res["pocos_datos"] = {}
    for nombre, m in (("15 a 30 listas", (nl >= 15) & (nl <= 30)), ("31 a 100 listas", (nl > 30) & (nl <= 100)), ("más de 100 listas", nl > 100)):
        if m.sum() >= 30:
            r = _m(y[m], p[m]); r["pokemon"] = int(len(set(g[m]))); r["pares"] = int(m.sum()); res["pocos_datos"][nombre] = r
            log(f"{nombre}: {r['pokemon']} Pokémon · exactitud {r['accuracy']:.3f} · Macro-F1 {r['macro_f1']:.3f}")
    res["parametros"] = {"semillas": list(seeds), "cortes": list(CORTES), "segundos": round(time.time() - t0)}
    (out / "robustez.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
    log(f"Guardado en {out / 'robustez.json'} ({time.time()-t0:.0f}s)")
    return res

def _orden_grupos(g):
    """Grupos en el orden en que aparecen (la validación concatena pliegue por pliegue, y dentro de cada uno, Pokémon por Pokémon)."""
    vistos, orden = set(), []
    for x in g:
        if x not in vistos: vistos.add(x); orden.append(int(x))
    return orden
