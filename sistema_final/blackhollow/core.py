"""The Black Hollow — recomendador híbrido de mazos de 60 cartas (Pokémon TCG, formato Standard).

Tres mecanismos, siempre etiquetados en la salida:
  observada  -> coocurrencia en listas de torneo (Limitless)
  tipo       -> coocurrencia en mazos del mismo tipo (evidencia indirecta)
  staple     -> frecuencia global en el formato
  inferida   -> compatibilidad funcional (tipos, costes, roles detectados en el texto)
  regla      -> impuesta por las reglas (línea evolutiva, energía necesaria, mínimo de Básicos)
"""
from __future__ import annotations
import json, re, time, unicodedata, difflib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

API_CARDS = "https://api.pokemontcg.io/v2/cards"
API_LIMITLESS = "https://play.limitlesstcg.com/api"
SELECT = ("id,name,supertype,subtypes,hp,types,evolvesFrom,evolvesTo,rules,abilities,attacks,"
          "retreatCost,set,number,regulationMark,legalities")
TYPES = ["Grass", "Fire", "Water", "Lightning", "Psychic", "Fighting", "Darkness", "Metal", "Dragon", "Fairy"]
BASIC_ENERGY_OF = {t: f"{t} Energy" for t in TYPES}
MIN_DECKS_TARGET = 5        # listas mínimas con la carta para usar evidencia "observada"
MIN_DECKS_TYPE = 10         # listas mínimas del mismo tipo para evidencia "tipo"

# ----------------------------------------------------------------------------- utilidades
def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    s = s.replace("’", "'").replace("`", "'")
    s = re.sub(r"^basic\s+", "", s)
    return re.sub(r"\s+", " ", s).strip()

def _num(n) -> str:
    return str(n).lstrip("0") or "0"

def is_pokemon(c): return c.get("supertype") == "Pokémon"
def is_trainer(c): return c.get("supertype") == "Trainer"
def is_energy(c): return c.get("supertype") == "Energy"
def is_basic_energy(c): return is_energy(c) and "Basic" in (c.get("subtypes") or [])
def is_basic_pokemon(c): return is_pokemon(c) and "Basic" in (c.get("subtypes") or [])
def card_text(c) -> str:
    parts = list(c.get("rules") or [])
    parts += [a.get("text", "") for a in (c.get("abilities") or [])]
    parts += [a.get("text", "") for a in (c.get("attacks") or [])]
    return " ".join(p for p in parts if p)

ROLES = {   # roles estratégicos detectados en el texto (regla -> etiqueta)
    "busca_pokemon": r"search your deck for (up to )?\d* ?(basic )?(.* )?pok[eé]mon",
    "roba": r"\bdraw (\d+|a|that many|cards)",
    "acelera_energia": r"attach (up to )?\d* ?(basic )?.{0,30}energy",
    "recupera": r"(from your discard pile|in your discard pile).{0,40}(into your hand|on the bottom of your deck|into your deck)",
    "retira": r"switch (your|1 of your) active",
    "gust": r"switch in 1 of your opponent'?s benched",
}
def roles_of(c) -> set:
    t = card_text(c).lower()
    return {r for r, rx in ROLES.items() if re.search(rx, t)}

def trainer_kind(c) -> str:
    st = c.get("subtypes") or []
    for k, lab in [("Supporter", "supporter"), ("Stadium", "stadium"), ("Pokémon Tool", "tool"), ("Item", "item")]:
        if k in st: return lab
    return "other"

def mentioned_types(c) -> set:
    return set(re.findall(r"\b(" + "|".join(TYPES) + r") (?:Pok[eé]mon|Energy)", card_text(c)))

# ----------------------------------------------------------------------------- datos
@dataclass
class DataBundle:
    cards: list                       # impresiones legales en Standard
    decks: list                       # [{"name_norm": copies}, ...]
    fetched_at: str = ""
    n_tournaments: int = 0
    by_name: dict = field(default_factory=dict)
    canon: dict = field(default_factory=dict)       # nombre normalizado -> impresión canónica
    p_global: dict = field(default_factory=dict)
    avg_copies: dict = field(default_factory=dict)
    deck_type: list = field(default_factory=list)
    unmatched: Counter = field(default_factory=Counter)
    kids_of: dict = field(default_factory=lambda: defaultdict(list))

    def index(self):
        self.cards = [c for c in self.cards if c.get("legalities", {}).get("standard") == "Legal" or is_basic_energy(c)]
        self.by_name = defaultdict(list)
        for c in self.cards:
            self.by_name[norm(c["name"])].append(c)
        for n, prints in self.by_name.items():
            prints.sort(key=lambda c: (c.get("set", {}).get("releaseDate", ""), c["id"]), reverse=True)
            self.canon[n] = prints[0]
        for n, c in self.canon.items():
            if c.get("evolvesFrom"): self.kids_of[norm(c["evolvesFrom"])].append(c)
        counts, copies = Counter(), defaultdict(list)
        for d in self.decks:
            for n, k in d.items():
                if n in self.canon:
                    counts[n] += 1; copies[n].append(k)
                else:
                    self.unmatched[n] += 1
        N = max(len(self.decks), 1)
        self.p_global = {n: v / N for n, v in counts.items()}
        self.avg_copies = {n: sum(v) / len(v) for n, v in copies.items()}
        self.deck_type = [self._main_type(d) for d in self.decks]
        return self

    def _main_type(self, deck):
        w = Counter()
        for n, k in deck.items():
            c = self.canon.get(n)
            if c and is_pokemon(c) and c.get("types"):
                w[c["types"][0]] += k
        return w.most_common(1)[0][0] if w else None


def _get(url, params=None, retries=8, session=None):
    """GET con reintentos largos (la API de cartas devuelve 502/503/429 de forma intermitente)."""
    import requests
    s = session or requests
    last = None
    for i in range(retries):
        try:
            r = s.get(url, params=params, timeout=60)
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                time.sleep(min(5 * 2 ** i, 60)); continue
            r.raise_for_status()
            return r.json()
        except (requests.ConnectionError, requests.Timeout) as e:
            last = type(e).__name__
            time.sleep(min(5 * 2 ** i, 60))
    raise RuntimeError(f"La fuente no respondió tras {retries} intentos ({last}): {url}")

GH_RAW = "https://raw.githubusercontent.com/PokemonTCG/pokemon-tcg-data/master"
STANDARD_MARKS = {"H", "I", "J", "K"}   # Standard tras la rotación de abril 2026 (G salió). Ajustar aquí si cambia.
GH_DESDE = "2024/03/01"   # Standard actual solo contiene sets recientes; se filtra además por legalidad de cada carta

def fetch_cards_github(ckpt_dir=None) -> list:
    """Catálogo desde el repositorio público de datos (mismo formato que la API, sin caídas por 502)."""
    sets = _get(f"{GH_RAW}/sets/en.json", retries=6)
    sets = [x for x in sets if x.get("releaseDate", "") >= GH_DESDE or x["id"] == "sve"]   # sve = Energías Básicas
    keys = SELECT.split(",")
    out = []
    for i, st in enumerate(sorted(sets, key=lambda x: x["releaseDate"]), 1):
        try:
            cs = _get(f"{GH_RAW}/cards/en/{st['id']}.json", retries=6)
        except Exception as e:
            print(f"  (aviso) no pude leer el set {st['id']}: {e}"); continue
        meta = {k: st.get(k) for k in ("id", "name", "series", "releaseDate", "ptcgoCode")}
        for c in cs:
            if c.get("regulationMark") in STANDARD_MARKS or is_basic_energy(c):
                d = {k: c[k] for k in keys if k in c and k not in ("set", "legalities")}
                d["legalities"] = {"standard": "Legal"}
                d["set"] = meta
                out.append(d)
        print(f"  set {i}/{len(sets)}: {st['name']} -> total {len(out)}", end="\r")
    print()
    return out

def fetch_standard_cards(api_key: str | None = None, ckpt_dir=None, page_size=100) -> list:
    """Descarga por páginas con punto de control: si falla a mitad, al repetir continúa donde quedó."""
    import requests
    s = requests.Session()
    if api_key: s.headers["X-Api-Key"] = api_key
    ck = Path(ckpt_dir) if ckpt_dir else None
    if ck: ck.mkdir(parents=True, exist_ok=True)
    out, page, total = [], 1, None
    while True:
        f = ck / f"page_{page_size}_{page}.json" if ck else None
        if f and f.exists():
            j = json.loads(f.read_text())
        else:
            j = _get(API_CARDS, {"q": "legalities.standard:legal", "pageSize": page_size, "page": page, "select": SELECT}, session=s)
            if f: f.write_text(json.dumps(j, ensure_ascii=False))
        out += j["data"]; total = j.get("totalCount", total)
        print(f"  página {page}: {len(out)}/{total}", end="\r")
        if not j["data"] or len(out) >= (total or 0): break
        page += 1
    print()
    return out

def fetch_prints_by_name(name: str, api_key: str | None = None) -> list:
    import requests
    s = requests.Session()
    if api_key: s.headers["X-Api-Key"] = api_key
    j = _get(API_CARDS, {"q": f'name:"{name}"', "pageSize": 100, "select": SELECT}, session=s)
    return j["data"]

def _parse_decklist(dl) -> dict:
    deck = {}
    if not isinstance(dl, dict): return deck
    for cat, items in dl.items():
        if not isinstance(items, list): continue
        for it in items:
            if isinstance(it, dict) and it.get("name") and it.get("count") is not None:
                n = norm(it["name"]); deck[n] = deck.get(n, 0) + int(it["count"])
    return deck

def fetch_limitless_decks(n_tournaments=40, days=75, min_players=0, pause=0.35) -> tuple[list, int]:
    ts = _get(f"{API_LIMITLESS}/tournaments", {"game": "PTCG", "format": "STANDARD", "limit": 100})
    since = datetime.now(timezone.utc) - timedelta(days=days)
    keep = []
    for t in ts:
        try: d = datetime.fromisoformat(str(t["date"]).replace("Z", "+00:00"))
        except Exception: continue
        if d >= since and (t.get("players") or 0) >= min_players: keep.append(t)
    decks, used, metas = [], 0, []
    for t in keep[:n_tournaments]:
        try: st = _get(f"{API_LIMITLESS}/tournaments/{t['id']}/standings")
        except Exception: continue
        n_ok = 0
        for pl in st:
            d = _parse_decklist(pl.get("decklist"))
            if sum(d.values()) < 55: continue
            rec = pl.get("record") or {}
            decks.append(d); n_ok += 1
            metas.append({"torneo": t["id"], "fecha": str(t.get("date", ""))[:10], "jugadores": t.get("players") or len(st),
                          "puesto": pl.get("placing"), "victorias": rec.get("wins"), "derrotas": rec.get("losses"),
                          "empates": rec.get("ties"), "arquetipo": (pl.get("deck") or {}).get("name")})
        if n_ok: used += 1
        time.sleep(pause)
    fetch_limitless_decks.metas = metas      # listas paralelas a `decks`
    return decks, used

import hashlib
SNAP = "data/snapshot"

def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def build_snapshot(out_dir=SNAP, api_key=None, n_tournaments=40, days=75) -> DataBundle:
    """ACCIÓN EXPLÍCITA (requiere red): descarga catálogo Standard + listas y congela un snapshot con fecha de corte.
    El sistema en uso NUNCA llama a las APIs; solo lee este snapshot."""
    p = Path(out_dir); p.mkdir(parents=True, exist_ok=True)
    try:
        cards = fetch_cards_github()
        if len(cards) < 500: raise RuntimeError(f"catálogo demasiado pequeño ({len(cards)})")
    except Exception as e:
        print("GitHub falló, pruebo la API de pokemontcg.io:", e)
        cards = fetch_standard_cards(api_key, ckpt_dir=p / "_pages")
    try:
        decks, nt = fetch_limitless_decks(n_tournaments, days)
    except Exception as e:
        print("!!! AVISO: no se pudo leer Limitless; el snapshot solo tiene catálogo (sin listas de torneos):", type(e).__name__, e)
        decks, nt = [], 0
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (p / "cards.json").write_text(json.dumps(cards, ensure_ascii=False))
    (p / "decks.json").write_text(json.dumps(decks, ensure_ascii=False))
    metas = getattr(fetch_limitless_decks, "metas", []) if decks else []
    if metas and len(metas) == len(decks): (p / "decks_meta.json").write_text(json.dumps(metas, ensure_ascii=False))
    elif (p / "decks_meta.json").exists(): (p / "decks_meta.json").unlink()
    manifest = {"fecha_corte": stamp, "formato": "Standard", "n_impresiones": len(cards), "n_listas": len(decks),
                "n_torneos": nt, "ventana_dias": days, "marcas_standard": sorted(STANDARD_MARKS), "sha256": {"cards.json": _sha(p / "cards.json"), "decks.json": _sha(p / "decks.json"),
                           **({"decks_meta.json": _sha(p / "decks_meta.json")} if (p / "decks_meta.json").exists() else {})}}
    (p / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    import shutil; shutil.rmtree(p / "_pages", ignore_errors=True)
    print(f"Snapshot {stamp[:10]}: {len(cards)} impresiones | {len(decks)} listas de {nt} torneos -> {p}")
    if metas:
        con = sum(1 for m in metas if m.get("puesto") is not None and m.get("victorias") is not None)
        print(f"Resultados de torneo guardados: {con} de {len(metas)} listas traen puesto y récord.")
    return load_snapshot(out_dir)

def load_snapshot(in_dir=SNAP) -> DataBundle:
    """Solo lectura local, verifica integridad. Sin red."""
    p = Path(in_dir)
    m = json.loads((p / "manifest.json").read_text())
    for f, h in m["sha256"].items():
        if _sha(p / f) != h: raise RuntimeError(f"El snapshot está alterado o incompleto: {f}")
    db = DataBundle(json.loads((p / "cards.json").read_text()), json.loads((p / "decks.json").read_text()),
                    m["fecha_corte"], m["n_torneos"]).index()
    db.manifest = m
    db.metas = json.loads((p / "decks_meta.json").read_text()) if (p / "decks_meta.json").exists() else None
    return db

# alias de compatibilidad
build_data, load_data = build_snapshot, load_snapshot

# ----------------------------------------------------------------------------- reglas
def validar_mazo(rows: list) -> list:
    """rows: [{'card': carta, 'copies': n}]. Devuelve lista de errores (vacía = mazo legal)."""
    errs, total, by_name = [], 0, Counter()
    ace = rad = 0; basics = 0
    for r in rows:
        c, k = r["card"], r["copies"]; total += k; by_name[norm(c["name"])] += k
        st = c.get("subtypes") or []
        if "ACE SPEC" in st: ace += k
        if "Radiant" in st: rad += k
        if is_basic_pokemon(c): basics += k
        if c.get("legalities", {}).get("standard") not in (None, "Legal") and not is_basic_energy(c):
            errs.append(f"{c['name']} no es legal en Standard")
    if total != 60: errs.append(f"El mazo tiene {total} cartas (deben ser 60)")
    for n, k in by_name.items():
        c = next(r["card"] for r in rows if norm(r["card"]["name"]) == n)
        if k > 4 and not is_basic_energy(c): errs.append(f"{c['name']}: {k} copias (máximo 4)")
    if ace > 1: errs.append("Más de una carta ACE SPEC")
    if rad > 1: errs.append("Más de un Pokémon Radiante")
    if basics < 1: errs.append("Falta al menos un Pokémon Básico")
    return errs

# ----------------------------------------------------------------------------- recomendador
def buscar_versiones(db: DataBundle, texto: str) -> list:
    """Todas las cartas Pokémon legales hoy en Standard cuyo nombre contiene el texto (cada impresión por separado).
    Sirve para que la persona ELIJA la versión exacta (p. ej. 'beedrill' -> Beedrill ex, Mega Beedrill ex...)."""
    q = norm(texto)
    if not q: return []
    out = [c for c in db.cards if is_pokemon(c) and q in norm(c["name"])]
    out.sort(key=lambda c: (norm(c["name"]) != q, norm(c["name"]), c.get("set", {}).get("releaseDate", ""), c["id"]))
    return out

def etiqueta_carta(c) -> str:
    st = c.get("set", {})
    etapa = next((x for x in (c.get("subtypes") or []) if x in ("Basic", "Stage 1", "Stage 2", "MEGA")), "")
    extra = ", ".join(x for x in (c.get("subtypes") or []) if x in ("ex", "Tera", "MEGA", "Radiant", "V", "VSTAR"))
    return (f"{c['name']} — {st.get('name', '?')} {c.get('number', '?')} · {'/'.join(c.get('types') or ['?'])} · "
            f"{c.get('hp', '?')} PS · {etapa}{(' ' + extra) if extra else ''}")

def resolver_carta(db: DataBundle, nombre: str, set_: str | None = None, numero: str | None = None, api_key=None):
    warns, n = [], norm(nombre)
    if n not in db.by_name:
        close = difflib.get_close_matches(n, list(db.by_name), n=3, cutoff=0.75)
        if close:
            warns.append(f"No encontré '{nombre}' en Standard; uso '{db.canon[close[0]]['name']}'."); n = close[0]
        else:
            raise ValueError(f"No encontré '{nombre}' entre las cartas legales en Standard del snapshot "
                             f"(fecha de corte {db.fetched_at[:10]}). Puede estar rotada, ser muy nueva o estar mal escrita.")
    prints = db.by_name[n]
    chosen = None
    if set_ or numero:
        s = norm(set_ or "")
        for c in prints:
            st = c.get("set", {})
            set_ok = (not s) or s in {norm(st.get("id", "")), norm(st.get("ptcgoCode", "")), norm(st.get("name", ""))} or s in norm(st.get("name", ""))
            num_ok = (not numero) or _num(c.get("number")) == _num(str(numero).split("/")[0])
            if set_ok and num_ok: chosen = c; break
        if not chosen:
            lst = ", ".join(f"{c['set']['name']} {c['number']}" for c in prints[:6])
            warns.append(f"No existe esa impresión de {prints[0]['name']} en Standard (set/número no coinciden). "
                         f"Impresiones legales: {lst}. Uso la más reciente.")
    return (chosen or prints[0]), warns

def _best_by_name(db, name):
    return db.canon.get(norm(name))

def _raw(n) -> str:
    """Nombre sin tocar símbolos (♀ y ♂ cuentan: Nidoran♀ y Nidoran♂ son cartas distintas)."""
    return str(n).replace("’", "'").strip().lower()

def _tipo1(c): return (c.get("types") or [None])[0]

def _version_de(db, name, ref=None, exigir_de=None, ok=None, pref_tipos=None):
    """Impresión legal de `name` que mejor encaja con la carta `ref` (mismo tipo primero, luego la versión estándar).
    `exigir_de`: nombre exacto de la pre-evolución; `ok`: filtro extra (p. ej. que el mazo pueda pagar sus ataques)."""
    idx = getattr(db, "_idx_nombre", None)
    if idx is None:                                       # índice por nombre (se arma una vez)
        idx = {}
        for x in db.cards:
            if x.get("supertype") == "Pokémon": idx.setdefault(_raw(x["name"]), []).append(x)
        try: db._idx_nombre = idx
        except Exception: pass
    cands = [x for x in idx.get(_raw(name), [])
             if x.get("legalities", {}).get("standard") == "Legal"
             and (exigir_de is None or _raw(x.get("evolvesFrom") or "") == _raw(exigir_de)) and (ok is None or ok(x))]
    if not cands: return None
    canon = db.canon.get(norm(name))
    return max(cands, key=lambda x: ((ref is not None and _tipo1(x) == _tipo1(ref)) or (bool(pref_tipos) and _tipo1(x) in pref_tipos), x is canon))

def _por_nombre(db, name, ref=None):
    v = _version_de(db, name, ref)
    if v: return v
    return _por_nombre_viejo(db, name)

def _por_nombre_viejo(db, name):
    c = db.canon.get(norm(name))
    if c and _raw(c["name"]) == _raw(name): return c
    return next((x for x in db.cards if _raw(x["name"]) == _raw(name)), c)

def _hijos(db, cur):
    kids = [db.canon[norm(x)] for x in (cur.get("evolvesTo") or []) if norm(x) in db.canon]
    kids += [k for k in db.kids_of.get(norm(cur["name"]), []) if k not in kids]
    # solo evoluciona de una carta con el MISMO nombre: Raichu evoluciona de "Pikachu", no de "Pikachu ex"
    kids = [k for k in kids if _raw(k.get("evolvesFrom") or "") == _raw(cur["name"])]
    uno = {}                                              # una sola carta por nombre: la del mismo tipo que su pre-evolución, si no la estándar
    for k in kids:
        n = norm(k["name"]); clave = (_tipo1(k) == _tipo1(cur), k is db.canon.get(n))
        if n not in uno or clave > uno[n][0]: uno[n] = (clave, k)
    kids = [v[1] for v in uno.values()]
    kids.sort(key=lambda c: (db.p_global.get(norm(c["name"]), 0), int(c.get("hp") or 0)), reverse=True)
    return kids

def evoluciones_de(db, carta) -> list:
    """Evoluciones legales en Standard a las que puede pasar esta carta (de más a menos jugada). Más de una = rama (Eevee, Ralts...)."""
    vistos, out = set(), []
    for k in _hijos(db, carta):
        if norm(k["name"]) not in vistos: vistos.add(norm(k["name"])); out.append(k["name"])
    return out

def _line(db, target, warns, evolucion=None):
    chain = [target]; cur = target
    while cur.get("evolvesFrom"):
        par = _por_nombre(db, cur["evolvesFrom"], cur)
        if not par:
            warns.append(f"No hallé en Standard la pre-evolución '{cur['evolvesFrom']}'; la línea puede estar incompleta."); break
        chain.insert(0, par); cur = par
    cur = target
    while True:
        kids = _hijos(db, cur)
        if not kids: break
        elegido = next((k for k in kids if evolucion and norm(k["name"]) == norm(evolucion)), kids[0])
        chain.append(elegido); cur = elegido
    return chain

def _line_copies(chain):
    n = len(chain)
    base = {1: [4], 2: [4, 3], 3: [4, 3, 3]}.get(n, [4] + [3] * (n - 1))
    last = chain[-1]
    prize = any("prize" in r.lower() for r in (last.get("rules") or []))
    if prize: base[-1] = min(base[-1], 3)
    if n == 1 and prize: base = [3]
    for i, c in enumerate(chain):                       # Radiante / ACE SPEC: máximo 1 por mazo
        if {"Radiant", "ACE SPEC"} & set(c.get("subtypes") or []): base[i] = 1
    return base

def _costs(c):
    out = []
    for a in c.get("attacks") or []:
        out.append([x for x in (a.get("cost") or []) if x != "Free"])   # "Free" = ataque sin coste
    return out

def _colored(cost): return {t for t in cost if t not in ("Colorless", "Free")}

def _pick_energy_types(db, chain, target=None):
    need = Counter()
    for c in chain:
        for cost in _costs(c):
            for t in cost:
                if t != "Colorless": need[t] += 1
    if need:
        tipos = [t for t, _ in need.most_common(2)]
        # Si ningún ataque del Pokémon elegido se puede pagar con esos 2 tipos (p. ej. su único ataque pide 3 tipos),
        # el mazo lleva los tipos de su ataque más barato (máx. 3): si no, el Pokémon no podría atacar.
        costs_t = [c for c in (_costs(target) if target else []) if c]
        if costs_t and not any(_colored(c) <= set(tipos) for c in costs_t):
            mejor = min(costs_t, key=lambda c: (len(_colored(c)), len(c)))
            tipos = [t for t, _ in need.most_common() if t in _colored(mejor)][:3]
        return tipos, need, False
    w = Counter()                                                   # solo Incoloro: tipo con más apoyo observado
    for n, p in db.p_global.items():
        c = db.canon[n]
        if is_pokemon(c) and c.get("types") and c["types"][0] in TYPES: w[c["types"][0]] += p
    t = w.most_common(1)[0][0] if w else "Psychic"
    return [t], Counter({t: 1}), True

def _owner_of(name: str):
    m = re.match(r"^(.+?)'s\s", name.replace("’", "'"))
    return m.group(1).lower() if m else None

def se_autoperjudica(c, deck_cards) -> bool:
    """Cartas que anulan habilidades de 'ambos jugadores' (Watchtower, Pyroduct...): dañan al propio mazo
    si este tiene Pokémon de esa clase con habilidad."""
    t = card_text(c).replace("’", "'")
    m = re.search(r"(Colorless|Evolution|Basic|Tera|Ancient|Future) Pok[eé]mon in play \(both yours and your opponent's\) have no Abilit", t)
    if not m: return False
    clase = m.group(1)
    def en_clase(x):
        st = x.get("subtypes") or []
        return {"Colorless": "Colorless" in (x.get("types") or []), "Evolution": bool({"Stage 1", "Stage 2"} & set(st))}.get(clase, clase in st)
    return any(is_pokemon(x) and x.get("abilities") and en_clase(x) for x in deck_cards)

def requisitos_ok(c, deck_cards) -> bool:
    """Una carta de Entrenador solo es útil si el mazo cumple lo que su texto exige:
    'Team Rocket's Pokémon', 'N's Pokémon', 'Tera', 'Ancient', 'Future'..."""
    t = card_text(c).replace("’", "'")
    pk = [x for x in deck_cards if is_pokemon(x)]
    owners = {o for o in (_owner_of(x["name"]) for x in pk) if o}
    for m in re.findall(r"((?:[A-Z][\w]*\s)*[A-Z][\w]*)'s Pok", t):
        if not any(o in m.lower() for o in owners): return False
    for m in re.findall(r'"([^"]+)" in its name', t):
        if not any(o in m.lower() for o in owners): return False
    if re.search(r"\bTera\b", t) and not any("Tera" in (x.get("subtypes") or []) for x in pk): return False
    if re.search(r"\bAncient\b", t) and not any("Ancient" in (x.get("subtypes") or []) for x in pk): return False
    if re.search(r"\bFuture\b", t) and not any("Future" in (x.get("subtypes") or []) for x in pk): return False
    return True

def _cap_busqueda(c, rows) -> int:
    """Una carta que busca 'Mega Evolution Pokémon' o 'Tera Pokémon' rinde poco con pocas copias de esa clase."""
    t = card_text(c)
    if not re.search(r"search your deck", t, re.I): return 4
    for rx, sub in [(r"Mega Evolution Pok", "MEGA"), (r"\bTera Pok", "Tera"), (r"\bAncient Pok", "Ancient"), (r"\bFuture Pok", "Future")]:
        if re.search(rx, t):
            n = sum(r["copies"] for r in rows if is_pokemon(r["card"]) and sub in (r["card"].get("subtypes") or []))
            return max(1, n // 2)
    return 4

def recomendar(db: DataBundle, nombre: str, expansion: str | None = None, numero: str | None = None,
               energia: str | None = None, api_key=None, carta_id: str | None = None, evolucion: str | None = None) -> dict:
    warns: list = []
    if carta_id:                                   # versión exacta elegida por la persona
        target = next((c for c in db.cards if c["id"] == carta_id), None)
        if not target: raise ValueError(f"La carta {carta_id} no está entre las legales en Standard del snapshot.")
    else:
        target, w = resolver_carta(db, nombre, expansion, numero, api_key); warns += w
    if not is_pokemon(target): raise ValueError("Elige una carta de tipo Pokémon.")
    tn = norm(target["name"])
    chain = _line(db, target, warns, evolucion)
    # ----- energía (regla del juego)
    final = chain[-1]                                # el Pokémon que se quiere jugar al final de la línea
    etypes, need, elegido_libre = _pick_energy_types(db, chain, final)
    if energia and energia in TYPES: etypes, elegido_libre = [energia], False
    max_cost = max([len(c) for ch in chain for c in _costs(ch)] or [1])
    n_energy = {1: 8, 2: 10, 3: 12}.get(max_cost, 13)
    deck_types = set(etypes) | set(t for ch in chain for t in (ch.get("types") or []))
    # ----- evidencia
    idx_t = [i for i, d in enumerate(db.decks) if tn in d]
    main_t = (target.get("types") or [None])[0]
    idx_ty = [i for i, ty in enumerate(db.deck_type) if ty == main_t] if main_t and main_t != "Colorless" else []
    use_t = len(idx_t) >= MIN_DECKS_TARGET
    use_ty = (not use_t) and len(idx_ty) >= MIN_DECKS_TYPE
    def freq(idx):
        c = Counter(); cp = defaultdict(list)
        for i in idx:
            for n, k in db.decks[i].items(): c[n] += 1; cp[n].append(k)
        return {n: v / len(idx) for n, v in c.items()}, {n: sum(v) / len(v) for n, v in cp.items()}
    ev_t, cp_t = freq(idx_t) if use_t else ({}, {})
    ev_ty, cp_ty = freq(idx_ty) if use_ty else ({}, {})
    # ----- candidatos
    line_names = {norm(c["name"]) for c in chain}
    def score(c):
        n = norm(c["name"]); roles = roles_of(c)
        parts = {"observada": 0.6 * ev_t.get(n, 0), "tipo": 0.45 * ev_ty.get(n, 0),
                 "staple": 0.35 * db.p_global.get(n, 0), "inferida": 0.08 * len(roles)}
        return sum(parts.values()), parts, roles
    has_s2 = any("Stage 2" in (c.get("subtypes") or []) for c in chain)
    has_s1 = any("Stage 1" in (c.get("subtypes") or []) or "Stage 2" in (c.get("subtypes") or []) for c in chain)
    def ok_types(c):
        mt = mentioned_types(c)
        if mt and not (mt & deck_types): return False
        t = card_text(c)
        if re.search(r"Stage 2", t) and not has_s2: return False          # p. ej. Rare Candy sin Etapa 2
        if re.search(r"\bevolve\b", t, re.I) and not has_s1: return False
        return True
    def copies_for(c, cap=4):
        n = norm(c["name"])
        k = cp_t.get(n) or cp_ty.get(n) or db.avg_copies.get(n) or 2
        k = max(1, min(cap, round(k)))
        if "ACE SPEC" in (c.get("subtypes") or []) or "Radiant" in (c.get("subtypes") or []): k = 1
        return k
    def usable_pokemon(c):
        costs = [set(x) - {"Colorless"} for x in _costs(c)]
        return (not costs) or any(cs <= deck_types for cs in costs)
    legal = lambda c: c.get("legalities", {}).get("standard") == "Legal"
    pool = {n: c for n, c in db.canon.items() if legal(c) and n not in line_names}
    seen = {n for n in pool if db.p_global.get(n, 0) >= 0.01 or ev_t.get(n) or ev_ty.get(n)}
    FUNC = {"busca_pokemon", "roba", "retira", "gust", "acelera_energia", "recupera"}
    if len(seen) < 40:          # poca evidencia competitiva: ampliar con candidatas por función (inferida)
        for n, c in pool.items():
            if (is_trainer(c) or is_basic_pokemon(c)) and (roles_of(c) & FUNC) and not (is_pokemon(c) and not c.get("abilities")):
                seen.add(n)
    rows, used = [], set()
    def add(c, k, tag, why):
        n = norm(c["name"])
        if n in used: return
        used.add(n); rows.append({"card": c, "copies": k, "tag": tag, "why": why})
    # línea
    for c, k in zip(chain, _line_copies(chain)):
        role = "Pokémon elegido" if c is target or norm(c["name"]) == tn else "línea evolutiva"
        add(c, k, "regla", f"{role}: la evolución exige tener sus pre-evoluciones ({c.get('evolvesFrom') or 'Básico'})")
    if len(chain) == 3 and "rare candy" in db.canon and legal(db.canon["rare candy"]):
        add(db.canon["rare candy"], 3, "regla", "Permite saltar la etapa 1 de la línea de Etapa 2")
    # Pokémon de apoyo (solo Básicos compatibles)
    sup = []
    for n in seen:
        c = pool[n]
        if not is_basic_pokemon(c): continue
        c = _version_de(db, c["name"], ok=lambda x: is_basic_pokemon(x) and usable_pokemon(x), pref_tipos=deck_types) or c   # versión del tipo del mazo
        if not is_basic_pokemon(c): continue
        if not usable_pokemon(c): continue                                         # sin ataque utilizable
        s, parts, roles = score(c)
        has_ab = bool(c.get("abilities")) and bool(roles & {"roba", "busca_pokemon", "retira", "acelera_energia"})
        if (c.get("types") or [None])[0] in deck_types or has_ab or parts["observada"] or parts["tipo"]:
            sup.append((s + (0.05 if has_ab else 0), c, parts))
    def _todo_incoloro(c): return bool(c.get("attacks")) and all(set(cs) <= {"Colorless"} for cs in _costs(c))
    sup.sort(key=lambda x: -(x[0] + (0.10 if elegido_libre and _todo_incoloro(x[1]) else 0)))
    n_sup = 0; n_prize = 0; n_sup_pick = 0
    for i_sup, (s, c, parts) in enumerate(sup[:10]):
        if i_sup >= 3 and 60 - sum(r["copies"] for r in rows) - n_energy <= 33: break   # ya hay suficientes Pokémon
        prize = any("prize" in r.lower() for r in (c.get("rules") or []))
        evid = parts["observada"] or parts["tipo"]
        if prize and not evid:                       # sin evidencia: a lo sumo 3 Pokémon que den 2+ premios (mazo de hobby)
            if n_prize >= 3: continue
            n_prize += 1
        k = min(copies_for(c), 2 if prize else 3)
        if not evid and k < 2 and n_sup_pick >= 3: continue     # sin evidencia: tras los 3 primeros, no se agregan Pokémon sueltos de 1 copia
        if not evid and not prize: k = max(k, 2)
        n_sup_pick += 1
        # evoluciones del apoyo que los torneos sí juegan (Toxel → Toxtricity): sin ellas el Básico queda suelto
        cand_ev, pop_ev = [], []
        for en in evoluciones_de(db, c):
            popular = (ev_t.get(norm(en), 0) + ev_ty.get(norm(en), 0)) > 0 or db.p_global.get(norm(en), 0) >= 0.01
            if not popular: continue
            pop_ev.append(en)
            e = _version_de(db, en, c, exigir_de=c["name"], ok=usable_pokemon)
            if e and norm(en) not in used:
                cand_ev.append((ev_t.get(norm(en), 0) + ev_ty.get(norm(en), 0) + db.p_global.get(norm(en), 0), e))
        if pop_ev and not cand_ev and not (roles_of(c) & FUNC):
            continue                                   # su evolución no se puede jugar con esta energía y él solo no aporta: se omite
        if cand_ev: k = max(k, 2)                      # con evolución: al menos 2 del Básico (nunca menos copias del Básico que de su evolución)
        add(c, k, max(parts, key=parts.get), f"Pokémon de apoyo: {', '.join(sorted(roles_of(c))) or 'mismo tipo / evidencia'}")
        n_sup += k
        if cand_ev:
            cand_ev.sort(key=lambda x: -x[0]); e = cand_ev[0][1]
            e_prize = any("prize" in r.lower() for r in (e.get("rules") or []))
            if not (e_prize and n_prize >= 3 and not (ev_t.get(norm(e["name"])) or ev_ty.get(norm(e["name"])))):
                if e_prize: n_prize += 1
                ke = min(k, 2 if e_prize else 3)
                tag_e = "observada" if ev_t.get(norm(e["name"])) else ("tipo" if ev_ty.get(norm(e["name"])) else "staple")
                add(e, ke, tag_e, f"Evolución de {c['name']} (Pokémon de apoyo): sin ella, {c['name']} queda suelto")
                n_sup += ke
    # energías (regla)
    if elegido_libre:
        pk = [r["card"] for r in rows if is_pokemon(r["card"])]
        solo_inc = all(set(x) <= {"Colorless"} for c in pk for x in _costs(c))
        tc = Counter((c.get("types") or [None])[0] for c in pk if (c.get("types") or ["Colorless"])[0] in TYPES)
        if solo_inc and tc:
            etypes = [tc.most_common(1)[0][0]]; need = {etypes[0]: 1}
    tot_need = sum(need[t] for t in etypes) or 1
    left = n_energy
    for i, t in enumerate(etypes):
        if len(etypes) >= 3:                                   # 3 tipos: reparto parejo (con 1-2 copias de uno no se puede pagar el ataque)
            k = n_energy // len(etypes) + (1 if i < n_energy % len(etypes) else 0)
        else:
            k = left if i == len(etypes) - 1 else max(3, round(n_energy * need[t] / tot_need))
        left -= k
        ec = db.canon.get(norm(BASIC_ENERGY_OF[t]))
        if ec and k > 0:
            add(ec, k, "regla", ("Tus ataques son Incoloros y sirven con cualquier Energía; elegí " + t +
                                 " por ser el tipo más común entre tus Pokémon de apoyo (puedes cambiarlo)") if elegido_libre
                                 else f"Costes de ataque que exigen Energía {t}")
    # entrenadores por categoría
    used_energy = sum(r["copies"] for r in rows if is_energy(r["card"]))
    budget = 60 - sum(r["copies"] for r in rows)
    cand = {"supporter": [], "item": [], "tool": [], "stadium": []}
    for n in pool:
        c = pool[n]
        if not is_trainer(c) or n not in seen or not ok_types(c) or not requisitos_ok(c, [r['card'] for r in rows]): continue
        s, parts, roles = score(c)
        if se_autoperjudica(c, [r['card'] for r in rows]) and not parts['observada']: continue
        if s <= 0: continue
        k = trainer_kind(c)
        if k in cand: cand[k].append((s, c, parts, roles))
    for v in cand.values(): v.sort(key=lambda x: -x[0])
    quota = {"supporter": 0.30, "item": 0.50, "tool": 0.08, "stadium": 0.07}
    ace_taken = 0
    for kind, share in quota.items():
        room = max(1, round(budget * share)); got = 0
        for s, c, parts, roles in cand[kind]:
            if got >= room: break
            k = copies_for(c, cap=3 if kind in ("stadium", "tool") else 4)
            if kind == "stadium": k = min(k, 2)
            if "ACE SPEC" in (c.get("subtypes") or []):
                if ace_taken: continue
                ace_taken = 1
            k = min(k, room - got, _cap_busqueda(c, rows))
            tag = max(parts, key=parts.get)
            why = {"observada": f"Aparece en {len(idx_t)} listas que llevan {target['name']} ({ev_t.get(norm(c['name']),0):.0%})",
                   "tipo": f"Frecuente en mazos de tipo {main_t} ({ev_ty.get(norm(c['name']),0):.0%} de {len(idx_ty)} listas)",
                   "staple": f"Carta muy usada en el formato ({db.p_global.get(norm(c['name']),0):.0%} de las listas)",
                   "inferida": "Función detectada en el texto: " + (", ".join(sorted(roles)) or "complemento general")}[tag]
            add(c, k, tag, why); got += k
    # ajustar a 60 exactos
    def total(): return sum(r["copies"] for r in rows)
    guard = 0
    extra = [(score(c)[0], c) for n, c in pool.items() if n in seen and n not in used and score(c)[0] > 0
             and ((is_trainer(c) and ok_types(c) and requisitos_ok(c, [r['card'] for r in rows]) and not se_autoperjudica(c, [r['card'] for r in rows])) or (is_basic_pokemon(c) and usable_pokemon(c) and (c.get("types") or [None])[0] in deck_types | {"Colorless"}))]
    extra.sort(key=lambda x: -x[0])
    while total() < 60 and guard < 300:
        guard += 1
        grow = [r for r in rows if not is_energy(r["card"]) and r["tag"] != "regla" and r["copies"] < 4
                and "ACE SPEC" not in (r["card"].get("subtypes") or []) and (is_trainer(r["card"]) or is_basic_pokemon(r["card"]))
                and not (is_pokemon(r["card"]) and r["copies"] >= (2 if any("prize" in x.lower() for x in (r["card"].get("rules") or [])) else 3))]
        if grow:
            r = max(grow, key=lambda r: score(r["card"])[0] / (r["copies"] + 1)); r["copies"] += 1; continue
        if extra:
            sc, c = extra.pop(0)
            if "ACE SPEC" in (c.get("subtypes") or []) and ace_taken: continue
            parts = score(c)[1]; tag = max(parts, key=parts.get)
            add(c, 1, tag, "Complemento para completar 60 cartas (" + tag + ")"); continue
        e = next(r for r in rows if is_basic_energy(r["card"])); e["copies"] += 1
        if not any("Energía extra" in a for a in warns):
            warns.append("Energía extra: el catálogo disponible no tuvo más cartas útiles para completar 60.")
    while total() > 60 and guard < 400:
        guard += 1
        cut = [r for r in rows if r["tag"] != "regla" and r["copies"] > 0]
        if cut: r = min(cut, key=lambda r: score(r["card"])[0] * r["copies"]); r["copies"] -= 1
        else: e = max((r for r in rows if is_basic_energy(r["card"])), key=lambda r: r["copies"]); e["copies"] -= 1
    rows = [r for r in rows if r["copies"] > 0]
    _ci = [r["card"] for r in rows]
    for r in rows:
        if se_autoperjudica(r["card"], _ci):
            warns.append(f"{r['card']['name']} aparece en listas reales de torneo, pero anula las habilidades de algunos Pokémon de este mazo; "
                         "puedes quitarla si prefieres que tus habilidades funcionen siempre.")
    for a in final.get("attacks") or []:                    # ataques del Pokémon final de la línea que el mazo no puede pagar
        falta = _colored(a.get("cost") or []) - set(etypes)
        if falta:
            warns.append(f"El ataque {a['name']} de {final['name']} necesita Energía {', '.join(sorted(falta))}, que este mazo no lleva: "
                         "ese ataque no se podrá usar tal como está armado (jugar 3 tipos de energía es posible, pero baja la consistencia).")
    errs = validar_mazo(rows)
    order = {"Pokémon": 0, "Trainer": 1, "Energy": 2}
    rows.sort(key=lambda r: (order[r["card"]["supertype"]], -r["copies"], r["card"]["name"]))
    if not use_t: warns.append(f"Pocas o ninguna lista de torneo con {target['name']} ({len(idx_t)}): la recomendación se apoya en "
                               + ("mazos del mismo tipo y " if use_ty else "") + "compatibilidad funcional (no es un mazo de torneo).")
    return {"objetivo": target, "mazo": rows, "errores": errs, "avisos": warns,
            "meta": {"fecha_datos": db.fetched_at, "listas_totales": len(db.decks), "torneos": db.n_tournaments,
                     "listas_con_objetivo": len(idx_t), "formato": f"Standard según snapshot del {db.fetched_at[:10]}",
                     "tipos_energia": etypes}}

def exportar_ptcgl(res: dict) -> str:
    """Formato de importación de Pokémon TCG Live."""
    out, cur = [], None
    names = {"Pokémon": "Pokémon", "Trainer": "Trainer", "Energy": "Energy"}
    for sec in ["Pokémon", "Trainer", "Energy"]:
        rs = [r for r in res["mazo"] if r["card"]["supertype"] == sec]
        out.append(f"{names[sec]}: {sum(r['copies'] for r in rs)}")
        for r in rs:
            c = r["card"]; st = c.get("set", {})
            out.append(f"{r['copies']} {c['name']} {st.get('ptcgoCode') or st.get('id','').upper()} {c.get('number')}")
        out.append("")
    return "\n".join(out)
