"""Genera un mazo para CADA Pokémon del snapshot y resume fallos. Uso: python tests/smoke_all.py [data/snapshot]"""
import sys, os, traceback; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from collections import Counter
from blackhollow import load_snapshot, recomendar
from blackhollow.core import is_pokemon

if len(sys.argv) > 1: db = load_snapshot(sys.argv[1])
else:
    from tests.fixture import bundle; db = bundle()
names = sorted({c["name"] for c in db.canon.values() if is_pokemon(c)})
fails, ok, kinds = [], 0, Counter()
for n in names:
    try:
        r = recomendar(db, n)
        if r["errores"] or sum(x["copies"] for x in r["mazo"]) != 60: fails.append((n, "; ".join(r["errores"]) or "no suma 60")); kinds["ilegal"] += 1
        else: ok += 1
        if any("Energía extra" in a for a in r["avisos"]): kinds["relleno_con_energia"] += 1
    except Exception as e:
        fails.append((n, f"{type(e).__name__}: {e}")); kinds["excepcion"] += 1
print(f"Pokémon probados: {len(names)} | OK: {ok} | fallos: {len(fails)} | {dict(kinds)}")
for n, why in fails[:40]: print(" -", n, "->", why)
sys.exit(1 if fails else 0)
