import json
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


ITEMS_URL = "https://raw.githubusercontent.com/ao-data/ao-bin-dumps/master/formatted/items.json"
RENDER_BASE = "https://render.albiononline.com/v1/item"
OUT_DIR = Path("t8_4_masterpiece_gear")
MANIFEST_PATH = OUT_DIR / "manifest.json"
LINKS_PATH = OUT_DIR / "links.txt"


def load_unique_names() -> set[str]:
    with urllib.request.urlopen(ITEMS_URL) as response:
        items = json.load(response)
    names = set()
    for item in items:
        unique_name = item.get("UniqueName")
        if isinstance(unique_name, str):
            names.add(unique_name.split("@", 1)[0])
    return names


def is_gear_name(name: str) -> bool:
    if not name.startswith("T8_"):
        return False
    if name.startswith("T8_2H_"):
        return "TOOL" not in name
    if name.startswith("T8_MAIN_"):
        return True
    if name.startswith("T8_OFF_"):
        return True
    if name.startswith("T8_HEAD_"):
        return True
    if name.startswith("T8_ARMOR_"):
        return True
    if name.startswith("T8_SHOES_"):
        return True
    if name == "T8_BAG" or name == "T8_BAG_INSIGHT":
        return True
    if name == "T8_CAPE" or name == "T8_CAPE_ARENA_BANNER":
        return True
    if name.startswith("T8_CAPEITEM_") and not name.endswith("_BP"):
        return True
    return False


def build_url(base_name: str, size: int = 217) -> str:
    identifier = urllib.parse.quote(f"{base_name}@4", safe="@")
    return f"{RENDER_BASE}/{identifier}.png?quality=5&size={size}"


def download_one(base_name: str) -> dict:
    url = build_url(base_name)
    target_path = OUT_DIR / f"{base_name}@4_q5.png"
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            content = response.read()
        target_path.write_bytes(content)
        return {"item": base_name, "url": url, "file": str(target_path), "ok": True}
    except Exception as exc:
        return {"item": base_name, "url": url, "ok": False, "error": str(exc)}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    unique_names = sorted(load_unique_names())
    gear_names = [name for name in unique_names if is_gear_name(name)]
    links = [build_url(name) for name in gear_names]
    LINKS_PATH.write_text("\n".join(links), encoding="utf-8")

    results = []
    with ThreadPoolExecutor(max_workers=24) as executor:
        futures = [executor.submit(download_one, name) for name in gear_names]
        for future in as_completed(futures):
            results.append(future.result())

    results.sort(key=lambda x: x["item"])
    success = [r for r in results if r["ok"]]
    failed = [r for r in results if not r["ok"]]
    manifest = {
        "total_candidates": len(gear_names),
        "downloaded": len(success),
        "failed": len(failed),
        "output_dir": str(OUT_DIR.resolve()),
        "links_file": str(LINKS_PATH.resolve()),
        "files": success,
        "failures": failed,
    }
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Candidates: {len(gear_names)}")
    print(f"Downloaded: {len(success)}")
    print(f"Failed: {len(failed)}")
    print(f"Output: {OUT_DIR.resolve()}")
    print(f"Manifest: {MANIFEST_PATH.resolve()}")
    print(f"Links: {LINKS_PATH.resolve()}")


if __name__ == "__main__":
    main()
