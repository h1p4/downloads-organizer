#!/usr/bin/env python3
"""Downloads organizer: sorts the files of a folder into category subfolders.

Files are classified by extension (images, documents, audio, ...) and can
optionally be grouped by modification date (YYYY/MM). Every move is written to
a JSON log so the operation can be undone later.
"""

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

__version__ = "1.0.0"

DEFAULT_CATEGORIES: Dict[str, List[str]] = {
    "Images": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".heic", ".tiff", ".ico"],
    "Documents": [".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".tex", ".epub"],
    "Spreadsheets": [".xls", ".xlsx", ".ods", ".csv", ".tsv"],
    "Presentations": [".ppt", ".pptx", ".odp", ".key"],
    "Audio": [".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"],
    "Video": [".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv"],
    "Archives": [".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz"],
    "Installers": [".exe", ".msi", ".dmg", ".pkg", ".deb", ".rpm", ".appimage", ".apk"],
    "Code": [".py", ".js", ".ts", ".html", ".css", ".json", ".xml", ".yml", ".yaml",
             ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".sh", ".ps1", ".sql"],
    "Fonts": [".ttf", ".otf", ".woff", ".woff2"],
}
OTHER_CATEGORY = "Others"
LOG_FILENAME = ".organizer_log.json"
# Partial downloads should never be moved while the browser is still writing them.
SKIP_EXTENSIONS = {".crdownload", ".part", ".partial", ".tmp", ".download"}


class OrganizerError(Exception):
    """Raised for user-facing errors (bad paths, bad config, ...)."""


def load_categories(config_path: Optional[Path]) -> Dict[str, List[str]]:
    """Return the category map, optionally loaded from a JSON file."""
    if config_path is None:
        return DEFAULT_CATEGORIES
    try:
        data = json.loads(Path(config_path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise OrganizerError(f"Config file not found: {config_path}")
    except json.JSONDecodeError as exc:
        raise OrganizerError(f"Invalid JSON in {config_path}: {exc}")
    if not isinstance(data, dict) or not all(
        isinstance(k, str) and isinstance(v, list) and all(isinstance(e, str) for e in v)
        for k, v in data.items()
    ):
        raise OrganizerError('Config must be an object like {"Category": [".ext", ...]}')
    return {name: [normalize_ext(e) for e in exts] for name, exts in data.items()}


def normalize_ext(ext: str) -> str:
    ext = ext.strip().lower()
    return ext if ext.startswith(".") else "." + ext


def build_ext_index(categories: Dict[str, List[str]]) -> Dict[str, str]:
    index: Dict[str, str] = {}
    for category, exts in categories.items():
        for ext in exts:
            index.setdefault(normalize_ext(ext), category)
    return index


def categorize(path: Path, ext_index: Dict[str, str]) -> str:
    return ext_index.get(path.suffix.lower(), OTHER_CATEGORY)


def unique_destination(dest: Path, reserved: Optional[set] = None) -> Path:
    """Return a path that does not exist yet, adding ' (1)', ' (2)'... if needed."""
    reserved = reserved if reserved is not None else set()
    if not dest.exists() and dest not in reserved:
        return dest
    counter = 1
    while True:
        candidate = dest.with_name(f"{dest.stem} ({counter}){dest.suffix}")
        if not candidate.exists() and candidate not in reserved:
            return candidate
        counter += 1


def iter_files(source: Path, include_hidden: bool) -> Iterable[Path]:
    for entry in sorted(source.iterdir()):
        if not entry.is_file() or entry.is_symlink():
            continue
        if entry.name == LOG_FILENAME:
            continue
        if not include_hidden and entry.name.startswith("."):
            continue
        if entry.suffix.lower() in SKIP_EXTENSIONS:
            continue
        yield entry


def plan_moves(
    source: Path,
    categories: Dict[str, List[str]],
    by_date: bool = False,
    include_hidden: bool = False,
    target: Optional[Path] = None,
) -> List[Tuple[Path, Path]]:
    """Compute (src, dst) pairs without touching the filesystem."""
    target = target or source
    ext_index = build_ext_index(categories)
    reserved: set = set()
    moves: List[Tuple[Path, Path]] = []
    for file in iter_files(source, include_hidden):
        folder = target / categorize(file, ext_index)
        if by_date:
            mtime = datetime.fromtimestamp(file.stat().st_mtime)
            folder = folder / f"{mtime:%Y}" / f"{mtime:%m}"
        dest = unique_destination(folder / file.name, reserved)
        reserved.add(dest)
        moves.append((file, dest))
    return moves


def apply_moves(moves: List[Tuple[Path, Path]], log_path: Optional[Path]) -> List[Tuple[Path, Path]]:
    """Move the files and append them to the undo log. Returns the moves done."""
    done: List[Tuple[Path, Path]] = []
    try:
        for src, dst in moves:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            done.append((src, dst))
    finally:
        if log_path is not None and done:
            write_log(log_path, done)
    return done


def write_log(log_path: Path, done: List[Tuple[Path, Path]]) -> None:
    history = read_log(log_path)
    history.append({
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "moves": [{"from": str(s), "to": str(d)} for s, d in done],
    })
    log_path.write_text(json.dumps(history, indent=2, ensure_ascii=False), encoding="utf-8")


def read_log(log_path: Path) -> list:
    if not log_path.exists():
        return []
    try:
        data = json.loads(log_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise OrganizerError(f"Corrupted log file {log_path}: {exc}")
    if not isinstance(data, list):
        raise OrganizerError(f"Corrupted log file {log_path}: expected a list")
    return data


def undo_last(log_path: Path, dry_run: bool = False) -> List[Tuple[Path, Path]]:
    """Revert the most recent run recorded in the log."""
    history = read_log(log_path)
    if not history:
        raise OrganizerError("Nothing to undo: the log is empty or missing.")
    last = history[-1]
    reverted: List[Tuple[Path, Path]] = []
    for move in reversed(last.get("moves", [])):
        current, original = Path(move["to"]), Path(move["from"])
        if not current.exists():
            print(f"  [skip] no longer exists: {current}", file=sys.stderr)
            continue
        original_dest = unique_destination(original)
        if not dry_run:
            original_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(current), str(original_dest))
            remove_empty_parents(current.parent, stop_at=original.parent)
        reverted.append((current, original_dest))
    if not dry_run:
        history.pop()
        if history:
            log_path.write_text(json.dumps(history, indent=2, ensure_ascii=False), encoding="utf-8")
        else:
            log_path.unlink()
    return reverted


def remove_empty_parents(folder: Path, stop_at: Path) -> None:
    """Delete empty folders created by the organizer, up to (not including) stop_at."""
    try:
        stop_at = stop_at.resolve()
        folder = folder.resolve()
        while folder != stop_at and stop_at in folder.parents and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent
    except OSError:
        pass


def summarize(moves: List[Tuple[Path, Path]], base: Path) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for _, dst in moves:
        try:
            category = dst.relative_to(base).parts[0]
        except ValueError:
            category = dst.parent.name
        counts[category] = counts.get(category, 0) + 1
    return counts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="organizer",
        description="Organiza los archivos de una carpeta en subcarpetas por tipo (y opcionalmente por fecha).",
        epilog="Ejemplo: python organizer.py ~/Downloads --by-date --dry-run",
    )
    parser.add_argument("folder", help="carpeta a organizar (p. ej. tu carpeta de Descargas)")
    parser.add_argument("-t", "--target", help="carpeta destino (por defecto, la misma carpeta)")
    parser.add_argument("-d", "--by-date", action="store_true",
                        help="agrupa además por fecha de modificación: Categoria/AAAA/MM")
    parser.add_argument("-n", "--dry-run", action="store_true",
                        help="muestra lo que haría sin mover nada")
    parser.add_argument("-c", "--config", help="JSON con categorías propias: {\"Cat\": [\".ext\", ...]}")
    parser.add_argument("--include-hidden", action="store_true", help="incluye archivos ocultos (.algo)")
    parser.add_argument("--undo", action="store_true", help="deshace la última ejecución registrada")
    parser.add_argument("--no-log", action="store_true", help="no guarda el registro para --undo")
    parser.add_argument("-q", "--quiet", action="store_true", help="solo muestra el resumen")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    source = Path(args.folder).expanduser()
    try:
        if not source.is_dir():
            raise OrganizerError(f"Not a directory: {source}")
        target = Path(args.target).expanduser() if args.target else source
        log_path = target / LOG_FILENAME

        if args.undo:
            reverted = undo_last(log_path, dry_run=args.dry_run)
            prefix = "[dry-run] " if args.dry_run else ""
            for cur, orig in reverted:
                if not args.quiet:
                    print(f"{prefix}{cur} -> {orig}")
            print(f"{prefix}{len(reverted)} archivo(s) restaurado(s).")
            return 0

        categories = load_categories(Path(args.config) if args.config else None)
        moves = plan_moves(source, categories, args.by_date, args.include_hidden, target)
        if not moves:
            print("No hay archivos para organizar.")
            return 0

        if args.dry_run:
            done = moves
        else:
            done = apply_moves(moves, None if args.no_log else log_path)

        prefix = "[dry-run] " if args.dry_run else ""
        if not args.quiet:
            for src, dst in done:
                print(f"{prefix}{src.name} -> {dst.relative_to(target)}")
        for category, count in sorted(summarize(done, target).items()):
            print(f"{prefix}{category}: {count}")
        print(f"{prefix}Total: {len(done)} archivo(s).")
        return 0
    except OrganizerError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Error del sistema de archivos: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
