# Extractor de licitaciones PLACSP

Herramienta en Python que localiza licitaciones públicas TIC (desarrollo web, software e inteligencia artificial) publicadas en la Plataforma de Contratación del Sector Público (PLACSP), descarga sus pliegos y genera un informe auditado.

**Resultado de ejemplo:** [informe_24nov2026.md](informe_24nov2026.md) (licitaciones publicadas el 24/11/2026 con importe inferior a 70.000 € sin IVA).

## Principios

- Solo se usan los **feeds oficiales ATOM/XML** de la PLACSP; no se hace scraping del buscador HTML.
- Peticiones secuenciales, con `requests.Session()` y pausas de 1 a 2 segundos.
- Si una URL falla (403, 429, timeout o HTML en lugar de PDF), no se reintenta: se anota en `manual.txt` y se sigue.
- Los expedientes se sanean antes de usarlos como nombre de archivo, y los PDFs se validan por su cabecera `%PDF`.
- Stack mínimo: Python estándar, `requests` y `pymupdf`. Todo se guarda en archivos planos.

## Flujo en 3 fases

1. **Filtrado** (`1_filtrar.py`)
   - Pagina los feeds `licitacionesPerfilesContratanteCompleto3.atom` y `PlataformasAgregadasSinMenores.atom`, y guarda una caché en `data/feeds/`.
   - Se queda con las licitaciones abiertas (estados PUB y EV), publicadas en la fecha objetivo y por debajo del importe máximo.
   - Exige además CPV 72/48 o palabras clave TIC en el título, y elimina duplicados.
   - Escribe el resultado en `candidatas.json`.
2. **Descarga y parseo** (`2_descargar.py`)
   - Descarga el PCAP, el PPT y los anexos de las licitaciones seleccionadas en `pliegos/<expediente>/`.
   - Extrae el texto con pymupdf y marca `[POSIBLE ESCANEADO]` los PDFs con menos de 100 caracteres por página.
3. **Informe** (`informe_24nov2026.md`)
   - Una ficha por licitación: qué piden, cuánto pagan, baremo con fórmula del precio y criterio de baja temeraria, y cierre del plazo.
   - Auditoría final de los cálculos de IVA, las sumas de puntos y los enlaces.
   - Los datos que no aparecen en los pliegos se marcan como `[No especificado en los pliegos]`.

## Uso

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python 1_filtrar.py     # genera candidatas.json
python 2_descargar.py   # descarga los pliegos en ./pliegos/
```

- La fecha objetivo y el importe máximo se configuran con `TARGET_DATE` y `MAX_AMOUNT` en `1_filtrar.py`.
- Las licitaciones que se descargan, tras revisar los falsos positivos, se configuran en la lista `SELECTED` de `2_descargar.py`.
- Los datos descargados (`data/`, `pliegos/`, `*.json`) no se versionan.
