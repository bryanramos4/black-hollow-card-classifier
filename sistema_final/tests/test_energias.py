"""Pokémon con ataques de varios tipos de energía: el mazo debe poder pagar al menos un ataque del Pokémon elegido,
y si algún ataque no se puede pagar, debe haber un aviso. Necesita data/snapshot."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from blackhollow import load_snapshot, recomendar, buscar_versiones

db = load_snapshot()
def energias(res): return {r["card"]["name"].replace("Basic ", "").replace(" Energy", ""): r["copies"] for r in res["mazo"] if r["card"]["supertype"] == "Energy"}
def carta(n): return next(c for c in buscar_versiones(db, n) if c["name"] == n)

# 1) Dragapult ex: dos tipos
r = recomendar(db, "Dragapult ex", carta_id=carta("Dragapult ex")["id"])
assert set(energias(r)) == {"Psychic", "Fire"}, energias(r)
# 2) Pokémon cuyo ÚNICO ataque pide 3 tipos: el mazo lleva los 3, parejos
for n, tipos in [("Pikachu ex", {"Grass", "Lightning", "Metal"}), ("Eevee ex", {"Fire", "Water", "Lightning"})]:
    r = recomendar(db, n, carta_id=carta(n)["id"]); e = energias(r)
    assert set(e) == tipos and min(e.values()) >= 4 and sum(x["copies"] for x in r["mazo"]) == 60, (n, e)
# 3) Ataque de 3 tipos que no cabe: aviso explícito
r = recomendar(db, "Lapras ex", carta_id=carta("Lapras ex")["id"])
assert any("Larimar Rain" in a and "Metal" in a for a in r["avisos"]), r["avisos"]
# 4) Todos los Pokémon: 60 cartas, sin errores y, si falta pagar un ataque, siempre hay aviso
vistos = set()
for c in db.cards:
    if c.get("supertype") != "Pokémon" or c["name"] in vistos: continue
    vistos.add(c["name"]); r = recomendar(db, c["name"], carta_id=c["id"])
    assert sum(x["copies"] for x in r["mazo"]) == 60 and not r["errores"], c["name"]
    tipos = set(energias(r)); atks = [a for a in (c.get("attacks") or []) if a.get("cost") or a.get("damage")]
    malos = [a for a in atks if {t for t in a.get("cost", []) if t not in ("Colorless", "Free")} - tipos]
    assert len(malos) < len(atks) or not atks, f"{c['name']}: ningún ataque se puede pagar"
    if malos: assert any("necesita Energía" in a for a in r["avisos"]), c["name"]
print("TODOS LOS TESTS DE ENERGÍAS OK:", len(vistos), "Pokémon")

# 5) Ramas de evolución (Eevee): cada evolución arma su línea y su energía, sin mezclar las otras
from blackhollow import evoluciones_de
eevee = carta("Eevee"); evs = evoluciones_de(db, eevee); assert len(evs) >= 8, evs
for ev in evs:
    r = recomendar(db, "Eevee", carta_id=eevee["id"], evolucion=ev)
    nombres = {x["card"]["name"] for x in r["mazo"]}
    assert ev in nombres and "Eevee" in nombres and sum(x["copies"] for x in r["mazo"]) == 60 and not r["errores"], ev
    otras = {e for e in evs if e != ev and e.split()[0] != ev.split()[0] and e in nombres}
    assert not otras, (ev, otras)
r1 = recomendar(db, "Eevee", carta_id=db.canon["eevee"]["id"], evolucion="Umbreon ex"); r2 = recomendar(db, "Umbreon ex", carta_id=db.canon["umbreon ex"]["id"])
assert energias(r1) == energias(r2), (energias(r1), energias(r2))   # mismo mazo de energía entrando por Eevee o por (la versión estándar de) Umbreon ex
print("RAMAS DE EVOLUCIÓN OK:", len(evs), "evoluciones de Eevee")

# 6) Nidoran♀ y Nidoran♂ son cartas distintas: cada una evoluciona solo a la suya
for base, evo in [("Team Rocket's Nidoran♀", "Team Rocket's Nidorina"), ("Team Rocket's Nidoran♂", "Team Rocket's Nidorino")]:
    c = next(x for x in buscar_versiones(db, "Nidoran") if x["name"] == base)
    assert evoluciones_de(db, c) == [evo], (base, evoluciones_de(db, c))
    r = recomendar(db, base, carta_id=c["id"]); nombres = {x["card"]["name"] for x in r["mazo"]}
    assert evo in nombres and base in nombres and not r["errores"], base
print("NIDORAN OK")

# 7) Pokémon de apoyo con evolución: el Básico nunca tiene menos copias que su evolución, y las versiones comparten tipo de mazo
for n in ["Haunter", "Seaking", "Miltank"]:
    c = next(x for x in buscar_versiones(db, n) if x["name"] == n); r = recomendar(db, n, carta_id=c["id"])
    cop = {x["card"]["name"]: x["copies"] for x in r["mazo"]}
    for x in r["mazo"]:
        if x["why"].startswith("Evolución de "):
            base = x["why"].split("Evolución de ")[1].split(" (")[0]
            assert cop[base] >= x["copies"], (n, base, cop[base], x["copies"])
c = next(x for x in buscar_versiones(db, "Haunter") if x["name"] == "Haunter"); r = recomendar(db, "Haunter", carta_id=c["id"])
assert {"Toxel", "Toxtricity"} <= {x["card"]["name"] for x in r["mazo"]}, "Toxtricity debe acompañar a Toxel"
assert all(x["card"]["types"][0] == "Darkness" for x in r["mazo"] if x["card"]["name"] in ("Toxel", "Toxtricity"))
print("APOYOS CON EVOLUCIÓN OK")
