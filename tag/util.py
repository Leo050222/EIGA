from pathlib import Path
import json


def list_all_filenames(path: str, absolute: bool = False, names_only: bool = False) -> list:
	"""
	List all filenames under the given path recursively.

	Args:
		path: The root directory to search.
		absolute: If True, return absolute paths; otherwise relative to `path`.
		names_only: If True, return only base filenames (no directory components).

	Returns:
		A list of filenames as strings.
	"""
	root = Path(path).expanduser()
	if not root.exists():
		raise FileNotFoundError(f"Path not found: {root}")
	if not root.is_dir():
		raise NotADirectoryError(f"Not a directory: {root}")

	files = []
	for p in root.rglob('*'):
		if p.is_file():
			if names_only:
				files.append(p.name)
			elif absolute:
				files.append(str(p.resolve()))
			else:
				files.append(str(p.relative_to(root)))
	return files


def list_child_dirs(path: str, absolute: bool = False, names_only: bool = True) -> list:
	"""
	List all immediate child directory names under the given path (non-recursive).

	Args:
		path: The root directory to inspect.
		absolute: If True, return absolute paths; otherwise relative to `path`.
		names_only: If True, return only base directory names (no directory components).

	Returns:
		A list of directory names or paths as strings.
	"""
	root = Path(path).expanduser()
	if not root.exists():
		raise FileNotFoundError(f"Path not found: {root}")
	if not root.is_dir():
		raise NotADirectoryError(f"Not a directory: {root}")

	dirs = []
	for p in root.iterdir():
		if p.is_dir():
			if names_only:
				dirs.append(p.name)
			elif absolute:
				dirs.append(str(p.resolve()))
			else:
				dirs.append(str(p.relative_to(root)))
	return dirs


ROOT_PATH = r'C:\Users\Leo\Desktop\work\tc\dataset\flaticon\images\data_512'
OUTPUT_JSON = Path(__file__).resolve().parent / "subpaths.json"


def main():
	# Simple run: hardcoded path, save immediate child directory names to JSON
	dirnames = list_child_dirs(str(ROOT_PATH), names_only=True)
	with OUTPUT_JSON.open("w", encoding="utf-8") as f:
		json.dump(dirnames, f, ensure_ascii=False, indent=2)
	print(f"Saved {len(dirnames)} subdirectory names to {OUTPUT_JSON}")


if __name__ == "__main__":
	main()

