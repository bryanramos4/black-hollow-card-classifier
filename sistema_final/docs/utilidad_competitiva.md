# Utilidad competitiva por carta (Bajo / Medio / Alto)

Componente de aprendizaje automático supervisado del proyecto. Cada carta que "Quiero jugar con…" recomienda
recibe una calificación de **utilidad competitiva** para el Pokémon elegido, con su explicación.

## 1. Qué se clasifica
La **pareja (Pokémon elegido, carta recomendada)**. No se califica la carta en abstracto: una carta puede ser Alta
para un Pokémon y Baja para otro.

## 2. Etiqueta (definida antes de entrenar, con cortes fijos)
Para cada Pokémon con al menos **15 mazos** de torneo en el snapshot:

| f = proporción de sus mazos que llevan la carta | Clase |
|---|---|
| menos de 10 % | Bajo |
| de 10 % a menos de 50 % | Medio |
| 50 % o más | Alto |

Un mazo cuenta como "de ese Pokémon" si lo lleva con ≥ 2 copias (ex o Mega) o ≥ 3 copias (resto). Se excluyen los
Pokémon de apoyo universal (presentes en > 40 % de todos los mazos, como Meowth ex o Fezandipiti ex). Los Pokémon de
una misma línea evolutiva se agrupan en una **familia**.

## 3. Predictores (nunca incluyen los mazos del propio Pokémon)
- Atributos de la carta: tipo de carta, función detectada en el texto (roba, busca, acelera, recupera, cambia, arrastra),
  costos de ataque, PS, ex/Mega/Tera, ACE SPEC, longitud del texto.
- Relación Pokémon-carta: mismo tipo, requisitos del texto cumplidos (dueño, Tera…), tipos mencionados, evoluciones necesarias.
- **Popularidad de la carta en los mazos de otros Pokémon** (`g_otros`): se calcula sin los mazos del Pokémon evaluado.

Se probaron además los atributos del Pokémon y el uso de la carta en Pokémon parecidos ("vecinos"); **empeoraron** el
resultado y se descartaron (ver ablación).

## 4. Evaluación
Validación cruzada de 5 pliegues **agrupada por familia**: el Pokémon de prueba nunca se ve al entrenar. Es el mismo caso
que un Pokémon sin torneos (Miltank). Intervalos de confianza por remuestreo de líneas evolutivas (1000 repeticiones).

Conjunto: 53 líneas evolutivas (con 15 listas o más) · 248 cartas candidatas (las usadas en ≥ 1 % de los mazos) · 13.144 parejas
(Bajo 11.167 · Medio 996 · Alto 981).

Corrida final en Google Colab (Python 3.13.18, numpy 2.4.6, scikit-learn 1.6.1, xgboost 3.4.1, lightgbm 4.6.0, shap 0.54.1; semilla 42).
Exactitud y Macro-F1 son la media de los cinco pliegues (± desviación estándar).

| Modelo | Exactitud | Macro-F1 | IC 95 % del Macro-F1 |
|---|---|---|---|
| Mayoría (siempre "Bajo") | 0,849 ± 0,012 | 0,306 ± 0,002 | 0,304 – 0,308 |
| Regla de popularidad (cortes 10 % / 50 % sobre `g_otros`) | 0,784 ± 0,010 | 0,522 ± 0,014 | 0,503 – 0,542 |
| Regresión Logística | 0,653 ± 0,030 | 0,470 ± 0,012 | 0,456 – 0,484 |
| Gradient Boosting | 0,813 ± 0,007 | 0,615 ± 0,005 | 0,601 – 0,630 |
| XGBoost | 0,818 ± 0,010 | 0,629 ± 0,011 | 0,612 – 0,646 |
| HistGradientBoosting | 0,862 ± 0,019 | 0,669 ± 0,019 | 0,647 – 0,689 |
| LightGBM | 0,880 ± 0,016 | 0,693 ± 0,026 | 0,670 – 0,714 |
| **Random Forest (modelo final)** | **0,914 ± 0,014** | **0,748 ± 0,027** | **0,726 – 0,769** |

Los resultados completos de esta corrida están en `resultados_colab/utilidad/` (`comparacion_ampliada.json`, `metricas_utilidad.json`).
Regla de decisión: se mantiene el Random Forest salvo que otro modelo lo supere por más de 0,02 de Macro-F1 (el mejor competidor, LightGBM, queda 0,055 por debajo).

Random Forest por clase (precisión / exhaustividad / F1): Bajo 0,977 / 0,956 / 0,966 · Medio 0,500 / 0,613 / 0,551 · Alto 0,722 / 0,732 / 0,727.
Regla de popularidad por clase: Bajo 0,913 / 0,860 / 0,886 · Medio 0,170 / 0,366 / 0,232 · Alto 0,688 / 0,332 / 0,448.
Matriz de confusión (filas = real, columnas = predicho; Bajo/Medio/Alto):
`[[10677, 404, 86], [194, 611, 191], [57, 206, 718]]`.

La exactitud sola engaña: con 85 % de cartas "Bajo", responder siempre "Bajo" ya da 0,85. Por eso la métrica principal es
Macro-F1, que pesa igual las tres clases.

### Ablación (HistGradientBoosting, 3 semillas de validación; hecha en el entorno de desarrollo previo a la corrida final)
| Atributos | Macro-F1 |
|---|---|
| Todos (incl. vecinos y atributos del Pokémon) | 0,622 |
| Sin vecinos | 0,651 |
| Sin Pokémon | 0,635 |
| **Sin vecinos ni atributos del Pokémon (configuración final)** | **0,689** |

### Atributos más importantes (importancia por permutación)
`g_otros` (popularidad en otros mazos) 0,32 · longitud del texto 0,12 · función "busca Pokémon" 0,03 · ACE SPEC 0,02 ·
requisitos del texto cumplidos 0,02 · conflicto de tipo 0,02.

## 5. Limitaciones (para la defensa)
- Solo 53 líneas evolutivas de ejemplo (el 8,2 % de las 646 líneas del snapshot); el Macro-F1 puede cambiar con otro snapshot.
- **La mayor parte de la señal es la popularidad general de la carta.** Para un Pokémon sin torneos (Miltank) las cartas
  "Altas" son las que casi todos los mazos llevan (Boss's Orders, Ultra Ball…), no cartas probadas con ese Pokémon.
  La web lo indica: "Este Pokémon no tiene mazos de torneo: la calificación es una estimación".
- La clase "Medio" es la más difícil (F1 0,55): está entre dos cortes arbitrarios.
- La selección de atributos y de hiperparámetros se hizo con la misma validación cruzada; las cifras pueden ser algo
  optimistas. No se hizo validación anidada.
- Las etiquetas reflejan frecuencia de uso en torneos del periodo del snapshot, no el valor "universal" de una carta;
  cambian con el metajuego (hay que reentrenar con un snapshot nuevo).
- La importancia por permutación y los valores SHAP provienen de la corrida final en Colab (`resultados_colab/utilidad/shap_alto.png`).

## 6. Reproducir
```python
from blackhollow import load_snapshot, entrenar_utilidad
db = load_snapshot()
entrenar_utilidad(db)     # valida, guarda data/modelo/utilidad.joblib y results/utilidad/metricas_utilidad.json
```
