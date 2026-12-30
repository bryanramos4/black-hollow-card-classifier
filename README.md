# The Black Hollow

**Sistema inteligente de recomendación de mazos de Pokémon TCG con calificación de utilidad competitiva mediante aprendizaje automático para The Black Hollow**

Proyecto de titulación de la Maestría en Inteligencia Artificial Aplicada (UDLA). Autor: Bryan Alexander Ramos Panchi.

Aplicación en línea: https://black-hollow-card-classifier-pvzm3rbcpw28pinwfgkmwk.streamlit.app

## Qué hace

El usuario elige un Pokémon ("Quiero jugar con…") y el sistema arma un mazo legal de 60 cartas para el formato Standard, pensado para jugar por afición. A cada carta recomendada le asigna una utilidad competitiva (Bajo, Medio o Alto) y explica por qué.

Tiene tres capas:

1. **Reglas de legalidad (programadas):** 60 cartas, máximo 4 copias por nombre, una carta ACE SPEC, un Pokémon Radiante, al menos un Básico y solo cartas legales en Standard.
2. **Recomendador por coocurrencia:** elige las cartas según cuántas veces aparecen junto al Pokémon en listas de torneo. Si el Pokémon casi no aparece, usa el tipo y la función de las cartas y la aplicación lo avisa.
3. **Clasificador de utilidad (Random Forest):** califica cada carta en Bajo, Medio o Alto. Solo califica; no arma el mazo.

## Datos

Instantánea fija con fecha de corte 2026-12-22: 3.184 impresiones legales de Standard y 2.824 listas de 36 torneos (todas de 60 cartas). La aplicación no consulta fuentes en vivo.

- cards.json, SHA-256: `00ee4d0d57bf267b99fa971e90293be715a6b07b7d099f68d9d60af687b1f912`
- decks.json, SHA-256: `9a025d0c59a0e76f52e321f1ab83e39435784430fe89e87330abdbf2cb51e1a4`

Las listas de torneos provienen de Limitless TCG. El proyecto no está afiliado a Limitless TCG ni a The Pokémon Company, y la fuente no publica condiciones de reutilización (ver limitaciones en el informe).

## Resultados principales

Validación cruzada de 5 pliegues agrupada por línea evolutiva, 13.144 parejas (línea evolutiva, carta):

| Modelo | Macro-F1 |
|---|---|
| Random Forest (modelo final) | 0,748 |
| LightGBM | 0,693 |
| Regla de popularidad | 0,522 |
| Clase mayoritaria | 0,306 |

Las demás cifras (seis algoritmos, SHAP, robustez, validación con un juez de la tienda Dragon's Cave) están en el informe y en `sistema_final/resultados_colab/` y `sistema_final/docs/`.

## Cómo ejecutarlo

Aplicación local:

```
pip install -r sistema_final/requirements.txt
streamlit run sistema_final/app.py
```

La aplicación vuelve a entrenar el clasificador al iniciar.

## Alcance

Incluye el armado de mazos legales y la calificación de utilidad competitiva. Quedan fuera, por decisión de alcance, el potencial de colección y los precios. El sistema no predice resultados de torneos ni valor de mercado.
