"""Pruebas del módulo de utilidad. Requiere data/snapshot (si no existe, se omite)."""
import sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if not Path("data/snapshot/manifest.json").exists():
    print("OMITIDO: no hay data/snapshot"); raise SystemExit(0)
import numpy as np
from blackhollow import load_snapshot, recomendar, cargar_utilidad, calificar
import blackhollow.utilidad as U
db = load_snapshot()
D = U.Datos(db)
# 1) la popularidad usada como predictor EXCLUYE los mazos del propio Pokémon (sin fuga)
i = int(np.argmax(D.nlistas)); tot = D.A.mean(0)
assert not np.allclose(D.G[i], tot), "g_otros debe diferir de la popularidad global"
# 2) la etiqueta sale solo de los mazos del Pokémon con cortes fijos
assert set(np.unique(np.concatenate(D.y))) <= {0, 1, 2}
for fi in range(len(D.fams)):
    assert all(U.tier_de(v) == t for v, t in zip(D.F[fi], D.y[fi]))
# 3) ningún predictor es la etiqueta
assert "f_vecinos" not in D.feat_names and not any(n.startswith("p_") for n in D.feat_names)
# 4) calificar: toda carta no obligatoria recibe Bajo/Medio/Alto y probabilidades que suman 1
b = cargar_utilidad("data/modelo/utilidad.joblib")
for nombre in ["Miltank", "Dragapult ex", "Rattata"]:
    r = calificar(db, b, recomendar(db, nombre))
    for x in r["mazo"]:
        if x["tag"] == "regla" or x["card"]["supertype"] == "Energy": assert x["util"] is None
        else:
            assert x["util"] in U.TIERS and abs(sum(x["util_p"].values()) - 1) < 1e-6 and x["util_why"]
print("TODOS LOS TESTS DE UTILIDAD OK")
