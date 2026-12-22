# The Black Hollow — recomendador de mazos (Standard)

Eliges una carta (nombre, y opcionalmente expansión y número) y el sistema arma un mazo de **60 cartas legal en Standard**
alrededor de ella. Cada carta indica por qué está:

| Etiqueta | Significado |
|---|---|
| observada | aparece en listas de torneo (Limitless) junto a tu Pokémon |
| tipo | frecuente en mazos del mismo tipo (evidencia indirecta) |
| staple | muy usada en todo el formato |
| inferida | función detectada en el texto de la carta (buscar, robar, acelerar energía…) |
| regla | impuesta por el juego (línea evolutiva, energía que exigen sus ataques) |

Si tu Pokémon casi no aparece en torneos, el mazo se apoya en tipo y función, y la app lo avisa.

## Uso
Colab: sube `black-hollow-completo.zip` y abre `Black_Hollow_Colab.ipynb` (corre las celdas en orden). Local: `pip install -r requirements.txt && streamlit run app.py`.
El sistema usa un **snapshot fijo** en `data/snapshot/` (con fecha de corte y hashes). Se crea una vez con `build_snapshot()` (única acción con red) y se sube al repo; la app solo lo lee y no cambia aunque cambien las fuentes. Para actualizar: generar un snapshot nuevo, explícitamente.

## Reglas implementadas
60 cartas exactas · máx. 4 copias por nombre (Energía Básica sin límite) · 1 carta ACE SPEC · 1 Pokémon Radiante · ≥1 Básico · solo cartas con `legalities.standard = Legal`.

## Límites conocidos
Probado con el snapshot real del 22/12/2026 (1.187 Pokémon, ver `tests/`). No optimiza para ganar torneos ni modela sinergias finas; las Energías Especiales no se incluyen aún.


## Utilidad competitiva por carta (Bajo / Medio / Alto)
Cada carta recomendada sale con su calificación y su porqué. Detalle, evaluación y limitaciones: `docs/utilidad_competitiva.md`.

```python
from blackhollow import load_snapshot, entrenar_utilidad, cargar_utilidad, recomendar, calificar
db = load_snapshot()
entrenar_utilidad(db)                                   # solo si cambias de snapshot (unos minutos)
res = calificar(db, cargar_utilidad("data/modelo/utilidad.joblib"), recomendar(db, "Miltank", carta_id="me1-106"))
```
Pruebas: `python tests/test_core.py` y `python tests/test_utilidad.py` (esta requiere `data/snapshot`).


## Pruebas de robustez
Sensibilidad al muestreo, ruido, casos límite y pocos datos: `docs/robustez.md` (reproducir con `from blackhollow.robustez import correr; correr(db)`).
No se midió la deriva en el tiempo: el snapshot actual no guarda la fecha de cada torneo.
