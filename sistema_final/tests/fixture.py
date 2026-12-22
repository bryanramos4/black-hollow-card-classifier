"""Catálogo y listas SINTÉTICOS con el mismo esquema de pokemontcg.io / Limitless (solo para probar la lógica)."""
import random
from blackhollow.core import DataBundle

L = {"standard": "Legal"}
def S(i, name, code, date): return {"id": i, "name": name, "ptcgoCode": code, "releaseDate": date}
SET_A, SET_B = S("me3", "Perfect Order", "POR", "2026/03/01"), S("sv1", "Old Set", "OLD", "2024/01/01")
_id = [0]
def card(name, supertype, subtypes, set_=SET_A, **kw):
    _id[0] += 1
    c = {"id": f"x{_id[0]}", "name": name, "supertype": supertype, "subtypes": subtypes, "set": set_,
         "number": str(_id[0]), "legalities": dict(L), "regulationMark": "I"}
    c.update(kw); return c
def pk(name, types, subtypes, hp, attacks, **kw):
    return card(name, "Pokémon", subtypes, hp=str(hp), types=types, attacks=[{"name": "A", "cost": c, "text": t} for c, t in attacks], **kw)
def tr(name, kind, text, **kw):
    return card(name, "Trainer", [kind] + kw.pop("extra", []), rules=[text], **kw)

def make():
    cs = []
    for t in ["Fire", "Water", "Psychic", "Grass", "Darkness"]:
        cs.append(card(f"Basic {t} Energy", "Energy", ["Basic"]))
    cs += [pk("Miltank", ["Colorless"], ["Basic"], 110, [(["Colorless", "Colorless"], "Heal"), (["Colorless", "Colorless", "Colorless"], "Hit")])]
    cs += [pk("Charmander", ["Fire"], ["Basic"], 70, [(["Fire"], "Ember")], evolvesTo=["Charmeleon"]),
           pk("Charmeleon", ["Fire"], ["Stage 1"], 90, [(["Fire", "Colorless"], "x")], evolvesFrom="Charmander", evolvesTo=["Charizard ex"]),
           pk("Charizard ex", ["Fire"], ["Stage 2", "ex"], 330, [(["Fire", "Fire", "Colorless"], "Burn")], evolvesFrom="Charmeleon", rules=["Pokémon ex rule: When your Pokémon ex is Knocked Out, your opponent takes 2 Prize cards."]),
           pk("Scorbunny", ["Fire"], ["Basic"], 70, [(["Fire"], "Kick")], evolvesTo=["Raboot"]),
           pk("Raboot", ["Fire"], ["Stage 1"], 90, [(["Fire", "Colorless"], "Kick")], evolvesFrom="Scorbunny", evolvesTo=["Cinderace"]),
           pk("Cinderace", ["Fire"], ["Stage 2"], 160, [(["Fire", "Colorless"], "Blaze")], evolvesFrom="Raboot"),
           pk("Squirtle", ["Water"], ["Basic"], 70, [(["Water"], "Splash")]),
           pk("Duskull", ["Psychic"], ["Basic"], 60, [(["Psychic"], "Hit")]),
           pk("Fezandipiti ex", ["Darkness"], ["Basic", "ex"], 210, [(["Darkness", "Colorless", "Colorless"], "Cruel Arrow")],
              abilities=[{"name": "Flip the Script", "text": "Once during your turn, you may draw 3 cards."}],
              rules=["Pokémon ex rule: When your Pokémon ex is Knocked Out, your opponent takes 2 Prize cards."]),
           pk("Dunsparce", ["Colorless"], ["Basic"], 60, [(["Colorless"], "Gnaw")], abilities=[{"name": "Dig", "text": "Search your deck for a Pokémon and put it into your hand."}]),
           pk("Radiant Greninja", ["Water"], ["Basic", "Radiant"], 130, [(["Water", "Colorless"], "Shuriken")])]
    cs += [tr("Ultra Ball", "Item", "Discard 2 cards. Search your deck for a Pokémon and put it into your hand."),
           tr("Nest Ball", "Item", "Search your deck for a Basic Pokémon and put it onto your Bench."),
           tr("Rare Candy", "Item", "Evolve 1 Basic Pokémon to a Stage 2 Pokémon."),
           tr("Switch", "Item", "Switch your Active Pokémon with 1 of your Benched Pokémon."),
           tr("Prime Catcher", "Item", "Switch in 1 of your opponent's Benched Pokémon to the Active Spot.", extra=["ACE SPEC"]),
           tr("Maximum Belt", "Pokémon Tool", "Attacks of the Pokémon this card is attached to do 50 more damage.", extra=["ACE SPEC"]),
           tr("Hero's Cape", "Pokémon Tool", "The Pokémon this card is attached to gets +100 HP.", extra=["ACE SPEC"]),
           tr("Choice Band", "Pokémon Tool", "Attacks do 30 more damage."),
           tr("Boss's Orders", "Supporter", "Switch in 1 of your opponent's Benched Pokémon to the Active Spot."),
           tr("Professor's Research", "Supporter", "Discard your hand and draw 7 cards."),
           tr("Fire Starter", "Supporter", "Attach a basic Fire Energy from your discard pile to 1 of your Fire Pokémon."),
           tr("Aqua Patch", "Item", "Attach a basic Water Energy from your discard pile to 1 of your Water Pokémon."),
           tr("Battle Cage", "Stadium", "Prevent damage to Benched Pokémon."),
           tr("Old Stadium", "Stadium", "Each player draws 1 more card.")]
    # un Pokémon que NO es legal: no debe aparecer
    bad = pk("Illegal Mon", ["Fire"], ["Basic"], 100, [(["Fire"], "x")]); bad["legalities"] = {"standard": "Banned"}
    cs.append(bad)
    return cs

def decks(seed=1, n=160):
    rnd = random.Random(seed); out = []
    for i in range(n):
        d = {}
        arche = rnd.choice(["fire", "fire", "water", "psy"])
        if arche == "fire":
            d.update({"charmander": 4, "charmeleon": 2, "charizard ex": 3, "rare candy": 3, "fire energy": 8, "fire starter": rnd.choice([0, 2, 3])})
        elif arche == "water":
            d.update({"squirtle": 4, "water energy": 10, "aqua patch": 3})
        else:
            d.update({"duskull": 4, "psychic energy": 10})
        d.update({"ultra ball": 4, "nest ball": rnd.choice([2, 3, 4]), "boss's orders": 3, "professor's research": 4,
                  "fezandipiti ex": 1, "battle cage": rnd.choice([0, 1, 2]), "hero's cape": rnd.choice([0, 1]), "switch": 2})
        tot = sum(d.values()); d["fire energy" if arche == "fire" else "water energy"] = d.get("fire energy", d.get("water energy", 0)) + (60 - tot)
        out.append({k: v for k, v in d.items() if v})
    return out

def bundle(with_decks=True):
    return DataBundle(make(), decks() if with_decks else [], "2026-12-21T00:00:00+00:00", 8).index()
