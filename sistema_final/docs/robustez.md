# Pruebas de robustez del calificador de utilidad (Bajo / Medio / Alto)

Snapshot del 22/12/2026: 2.824 listas de 36 torneos, 53 Pokémon evaluados, 13.144 pares (Pokémon, carta).
Reproducir: `from blackhollow.robustez import correr; correr(db)` (≈ 90 s). Resultados en `results/robustez/robustez.json`.

Todas las pruebas usan el mismo modelo (Random Forest), la misma validación cruzada de 5 pliegues agrupada por Pokémon
(el Pokémon evaluado nunca se vio al entrenar) y la misma métrica (Macro-F1). En cada prueba cambia una sola cosa.

## Resultados

| Prueba | Qué cambia | Macro-F1 | Exactitud | Pokémon evaluados |
|---|---|---|---|---|
| Base | Nada (100 % de las listas) | 0,748 | 0,914 | 53 |
| Muestreo | Solo 80 % de las listas (3 repeticiones) | 0,762 ± 0,008 | 0,917 | 49 |
| Muestreo | Solo 50 % de las listas (3 repeticiones) | 0,756 ± 0,002 | 0,912 | 39 |
| Ruido | Se borra el 2 % de las cartas de cada lista | 0,748 ± 0,001 | 0,914 | 53 |
| Ruido | Se borra el 10 % de las cartas de cada lista | 0,755 ± 0,007 | 0,915 | 52 |

Criterio de la clase: si con 1–2 % de ruido la métrica principal cae más de 5 puntos, el blindaje va antes de la entrega.
Aquí la caída con 2 % de ruido es de 0,0 puntos: no se activa.

## Casos límite

| Grupo | Pares | Exactitud | Macro-F1 |
|---|---|---|---|
| Frecuencia real a ≤ 5 puntos de un corte (10 % o 50 %) | 828 (6,3 %) | 0,587 | 0,528 |
| Resto | 12.316 | 0,936 | 0,767 |

- Los 828 pares límite son el 6,3 % de los datos y concentran el 30 % de todos los errores.
- Errores de dos niveles (Bajo ↔ Alto): 143 de 13.144 pares (1,1 %). La mayoría de los errores son de un solo nivel.

## Pocos datos

| Listas del Pokémon | Pokémon | Exactitud | Macro-F1 |
|---|---|---|---|
| 15 a 30 | 15 | 0,912 | 0,746 |
| 31 a 100 | 15 | 0,921 | 0,767 |
| Más de 100 | 23 | 0,910 | 0,738 |

## Cómo leer estas cifras (límites)

1. Las pruebas de muestreo y ruido se hacen de punta a punta: al perturbar las listas también cambian las etiquetas, que salen de esas mismas listas.
   Miden la estabilidad del procedimiento, no la caída del modelo frente a una etiqueta fija. Que no haya caída (incluso una leve subida) no demuestra
   inmunidad: borrar cartas al azar es una perturbación suave que cambia poco la frecuencia relativa de cada carta.
2. Con 50 % de las listas quedan 39 Pokémon con al menos 15 listas, así que el conjunto evaluado es distinto y las comparaciones son aproximadas.
3. Lo más débil son los casos límite: cerca de los cortes la exactitud baja a 0,587. Un corte fijo (10 % y 50 %) convierte una diferencia pequeña
   de frecuencia en un cambio de clase.
4. Deriva en el tiempo: no se midió. El snapshot actual no guarda la fecha de cada torneo. Acción: regenerar el snapshot guardando fechas
   (el código ya soporta `decks_meta.json`) y comparar el modelo entrenado con torneos antiguos contra torneos recientes.
