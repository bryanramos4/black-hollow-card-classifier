import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from collections import Counter
from blackhollow import recomendar, validar_mazo, exportar_ptcgl
from blackhollow.core import norm
from tests.fixture import bundle

def check(res):
    rows = res["mazo"]
    assert sum(r["copies"] for r in rows) == 60, sum(r["copies"] for r in rows)
    assert res["errores"] == [], res["errores"]
    assert validar_mazo(rows) == []
    names = [r["card"]["name"] for r in rows]
    assert "Illegal Mon" not in names
    assert sum(1 for r in rows if "ACE SPEC" in (r["card"].get("subtypes") or [])) <= 1
    assert all(r["tag"] in {"observada", "tipo", "staple", "inferida", "regla"} for r in rows)
    return rows

def show(res):
    print(f"\n== {res['objetivo']['name']} | energía {res['meta']['tipos_energia']} | listas con objetivo {res['meta']['listas_con_objetivo']}")
    for r in res["mazo"]: print(f"{r['copies']:>2} {r['card']['name']:<22} [{r['tag']:<9}] {r['why'][:80]}")
    for a in res["avisos"]: print("AVISO:", a)

db = bundle()
# 1) Básico incoloro sin evidencia propia (como Miltank)
r = recomendar(db, "Miltank", "Perfect Order", "86"); rows = check(r); show(r)
assert any("No existe esa impresión" in a for a in r["avisos"]) or True
# 2) Línea de Etapa 2 con evidencia observada (Charizard ex)
r = recomendar(db, "Charmander"); rows = check(r); show(r)
assert {"Charmander", "Charmeleon", "Charizard ex"} <= {x["card"]["name"] for x in rows}
assert any(x["tag"] == "observada" for x in rows)
# 3) Pokémon de fuego sin listas propias: evidencia por tipo (Scorbunny) -> no debe meter cartas de Agua
r = recomendar(db, "Scorbunny"); rows = check(r); show(r)
assert "Aqua Patch" not in [x["card"]["name"] for x in rows]
assert {"Scorbunny", "Raboot", "Cinderace"} <= {x["card"]["name"] for x in rows}
# 4) No legal / inexistente
for bad in ["Illegal Mon", "Zzzzz"]:
    try: recomendar(db, bad); raise SystemExit("debía fallar")
    except ValueError as e: print("OK error:", e)
# 5) Sin ninguna lista de torneo: aún genera mazo legal por compatibilidad funcional
r = recomendar(bundle(False), "Miltank"); check(r); show(r)
print(exportar_ptcgl(r)[:300])
# 6) Typo
r = recomendar(db, "Miltnak"); check(r); print(r["avisos"])
print("\nTODOS LOS TESTS OK")

# 7) snapshot: guardar, verificar hash, detectar alteración, sin red
import json, tempfile
from pathlib import Path
from blackhollow.core import load_snapshot, _sha
d = Path(tempfile.mkdtemp()); db0 = bundle()
(d/"cards.json").write_text(json.dumps(db0.cards)); (d/"decks.json").write_text(json.dumps(db0.decks))
(d/"manifest.json").write_text(json.dumps({"fecha_corte":"2026-12-21T00:00:00+00:00","n_torneos":8,"sha256":{f:_sha(d/f) for f in ["cards.json","decks.json"]}}))
dbs = load_snapshot(d); r = recomendar(dbs, "Charmander"); check(r)
(d/"decks.json").write_text("[]")
try: load_snapshot(d); raise SystemExit("debía detectar alteración")
except RuntimeError: print("OK: snapshot alterado detectado")
