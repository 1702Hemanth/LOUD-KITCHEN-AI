from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INCLUDED = {
    ".py": ("backend/app", "backend/tests"),
    ".js": ("frontend/src", "frontend/scripts"),
    ".jsx": ("frontend/src",),
    ".css": ("frontend/src",),
}
EXCLUDED_PARTS = {"node_modules", "dist", ".venv", "__pycache__", ".git"}


def count_file(path: Path) -> int:
    count = 0
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith(("#", "//", "*", "/*", "<!--")):
            count += 1
    return count


def main() -> None:
    totals = {}
    files_counted = []
    for suffix, directories in INCLUDED.items():
        for directory in directories:
            base = ROOT / directory
            if not base.exists():
                continue
            for path in base.rglob(f"*{suffix}"):
                if any(part in EXCLUDED_PARTS for part in path.parts):
                    continue
                if path.name == "count_source_lines.py":
                    continue
                lines = count_file(path)
                totals[suffix] = totals.get(suffix, 0) + lines
                files_counted.append((path.relative_to(ROOT).as_posix(), lines))

    grand_total = sum(totals.values())
    print("Meaningful source LOC validation")
    print("Files counted:")
    for file_name, lines in sorted(files_counted):
        print(f"- {file_name}: {lines}")
    print("Language totals:")
    for suffix, lines in sorted(totals.items()):
        print(f"- {suffix}: {lines}")
    print(f"Total meaningful lines: {grand_total}")
    print("Requirement satisfied: {}".format("yes" if grand_total >= 300 else "no"))


if __name__ == "__main__":
    main()
