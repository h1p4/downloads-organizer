# downloads-organizer

Organizador de la carpeta de Descargas (o cualquier otra): clasifica los archivos
en subcarpetas según su **tipo** y, opcionalmente, según su **fecha** de modificación.
Todo con la librería estándar de Python, sin dependencias.

```
Descargas/                      Descargas/
├── foto.png                    ├── Images/foto.png
├── informe.pdf        ──►      ├── Documents/informe.pdf
├── cancion.mp3                 ├── Audio/cancion.mp3
└── instalador.exe              └── Installers/instalador.exe
```

## Características

- Categorías por extensión: Images, Documents, Spreadsheets, Presentations, Audio,
  Video, Archives, Installers, Code, Fonts y Others.
- `--by-date`: agrupa además por año/mes (`Images/2026/12/foto.png`).
- `--dry-run`: muestra qué haría sin mover nada.
- **Deshacer**: cada ejecución se guarda en `.organizer_log.json` y `--undo` la revierte.
- Nunca sobrescribe: si ya existe `foto.png`, el nuevo se llama `foto (1).png`.
- Ignora carpetas, archivos ocultos y descargas a medias (`.crdownload`, `.part`, `.tmp`...).
- Categorías personalizables con un archivo JSON.

## Instalación

Requiere Python 3.8 o superior.

```bash
git clone https://github.com/h1p4/downloads-organizer.git
cd downloads-organizer
python organizer.py --help
```

## Uso

```bash
# Ver qué haría, sin tocar nada
python organizer.py ~/Downloads --dry-run

# Organizar por tipo
python organizer.py ~/Downloads

# Organizar por tipo y por año/mes
python organizer.py ~/Downloads --by-date

# Mover a otra carpeta destino
python organizer.py ~/Downloads --target ~/Ordenado

# Deshacer la última ejecución
python organizer.py ~/Downloads --undo

# Usar tus propias categorías
python organizer.py ~/Downloads --config categories.example.json
```

En Windows: `python organizer.py "C:\Users\TU_USUARIO\Downloads" --dry-run`.

Ejemplo de salida:

```
foto.png -> Images/foto.png
informe.pdf -> Documents/informe.pdf
Documents: 1
Images: 1
Total: 2 archivo(s).
```

### Opciones

| Opción | Descripción |
|---|---|
| `-t, --target DIR` | Carpeta destino (por defecto, la misma). |
| `-d, --by-date` | Subcarpetas `AAAA/MM` según la fecha de modificación. |
| `-n, --dry-run` | Simula sin mover nada. |
| `-c, --config FILE` | JSON con categorías propias. |
| `--include-hidden` | Incluye archivos que empiezan por `.`. |
| `--undo` | Deshace la última ejecución (combinable con `--dry-run`). |
| `--no-log` | No guarda el registro (no se podrá deshacer). |
| `-q, --quiet` | Solo muestra el resumen. |

### Categorías personalizadas

Un JSON con nombre de categoría → lista de extensiones (con o sin punto).
Las extensiones no listadas van a `Others`. Ver [`categories.example.json`](categories.example.json).

```json
{ "Libros": [".epub", ".mobi"], "Imagenes": ["jpg", "png"] }
```

### Automatizarlo

- **Linux/macOS (cron):** `0 20 * * * python3 /ruta/organizer.py ~/Downloads -q`
- **Windows:** crea una tarea en el Programador de tareas que ejecute
  `python C:\ruta\organizer.py "C:\Users\TU_USUARIO\Downloads" -q`.

## Tests

Los tests usan directorios temporales; no tocan tus carpetas reales.

```bash
python -m unittest discover -s tests -t . -v
```

## Licencia

MIT — ver [LICENSE](LICENSE).
