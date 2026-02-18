import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


OUT_DIR = Path("destiny_spells_dump")
SPELLS_DIR = OUT_DIR / "spells"
DESTINY_DIR = OUT_DIR / "destiny"
MANIFEST_PATH = OUT_DIR / "manifest.json"

OPENALBION_BASE = "https://api.openalbion.com/api/v3"

DESTINY_TITLES = [
    "Alchemist",
    "Adept Wood Planer",
    "Adept Stone Cutter",
    "Adept Ore Smelter",
    "Adept Hide Tanner",
    "Adept Fiber Weaver",
    "Cloth Armor Fighter",
    "Cloth Armor",
    "Expert Wood Planer",
    "Expert Stone Cutter",
    "Expert Ore Smelter",
    "Expert Hide Tanner",
    "Expert Fiber Weaver",
    "Elder Wood Planer",
    "Elder Stone Cutter",
    "Elder Ore Smelter",
    "Elder Hide Tanner",
    "Elder Fiber Weaver",
    "Fishing Specialist",
    "Grandmaster Wood Planer",
    "Grandmaster Stone Cutter",
    "Grandmaster Ore Smelter",
    "Grandmaster Hide Tanner",
    "Grandmaster Fiber Weaver",
    "Journeyman Warrior's Forge Crafter",
    "Journeyman Toolmaker",
    "Journeyman Refiner",
    "Journeyman Plate Armor Fighter",
    "Journeyman Mage's Tower Crafter",
    "Journeyman Leather Armor Fighter",
    "Journeyman Hunter's Lodge Crafter",
    "Leather Armor",
    "Master Wood Planer",
    "Master Stone Cutter",
    "Master Ore Smelter",
    "Master Hide Tanner",
    "Master Fiber Weaver",
    "Plate Armor",
    "Shield Fighter",
    "Trainee Gatherer",
    "Trainee Craftsman",
    "Torch Fighter",
    "Tome Fighter",
]


def fetch_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_json_retry(url: str, attempts: int = 3) -> dict | None:
    for _ in range(attempts):
        try:
            return fetch_json(url)
        except Exception:
            pass
    return None


def safe_filename(value: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", value).replace(" ", "_")


def normalize_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    path = "/".join(urllib.parse.quote(urllib.parse.unquote(part), safe="") for part in parsed.path.split("/"))
    query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    query = urllib.parse.urlencode(query_pairs)
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, query, parsed.fragment))


def extract_spell_icon_urls(spell_data: dict) -> list[str]:
    urls = []
    for group in spell_data.get("data", []):
        for spell in group.get("spells", []):
            icon = spell.get("icon")
            if isinstance(icon, str) and "/v1/spell/" in icon:
                urls.append(icon)
    return urls


def collect_spell_tasks() -> list[dict]:
    weapon_items = fetch_json(f"{OPENALBION_BASE}/weapons").get("data", [])
    armor_items = fetch_json(f"{OPENALBION_BASE}/armors").get("data", [])
    accessory_items = fetch_json(f"{OPENALBION_BASE}/accessories").get("data", [])

    ids = {
        "weapon": sorted({item["id"] for item in weapon_items if isinstance(item.get("id"), int)}),
        "armor": sorted({item["id"] for item in armor_items if isinstance(item.get("id"), int)}),
        "accessory": sorted({item["id"] for item in accessory_items if isinstance(item.get("id"), int)}),
    }

    requests = []
    for item_type, item_ids in ids.items():
        for item_id in item_ids:
            requests.append((item_type, item_id, f"{OPENALBION_BASE}/spells/{item_type}/{item_id}"))

    icon_urls = set()

    def fetch_spell_group(url: str) -> list[str]:
        data = fetch_json_retry(url)
        if not isinstance(data, dict):
            return []
        return extract_spell_icon_urls(data)

    total = len(requests)
    completed = 0
    with ThreadPoolExecutor(max_workers=20) as executor:
        future_map = {executor.submit(fetch_spell_group, req[2]): req for req in requests}
        for future in as_completed(future_map):
            for url in future.result():
                icon_urls.add(url)
            completed += 1
            if completed % 100 == 0 or completed == total:
                print(f"spell endpoints: {completed}/{total}", flush=True)

    tasks = []
    for url in sorted(icon_urls):
        parsed = urllib.parse.urlparse(url)
        name = urllib.parse.unquote(parsed.path.rsplit("/", 1)[-1]).removesuffix(".png")
        tasks.append(
            {
                "category": "spells",
                "name": name,
                "url": url,
                "path": SPELLS_DIR / f"{safe_filename(name)}.png",
            }
        )
    return tasks


def collect_destiny_tasks() -> list[dict]:
    tasks = []
    for title in DESTINY_TITLES:
        identifier = urllib.parse.quote(title, safe="")
        url = f"https://render.albiononline.com/v1/destiny/{identifier}.png?size=217&locale=en"
        tasks.append(
            {
                "category": "destiny",
                "name": title,
                "url": url,
                "path": DESTINY_DIR / f"{safe_filename(title)}.png",
            }
        )
    return tasks


def download_task(task: dict) -> dict:
    if task["path"].exists():
        return {
            "category": task["category"],
            "name": task["name"],
            "url": task["url"],
            "file": str(task["path"]),
            "ok": True,
        }
    request = urllib.request.Request(normalize_url(task["url"]), headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            content = response.read()
        task["path"].parent.mkdir(parents=True, exist_ok=True)
        task["path"].write_bytes(content)
        return {
            "category": task["category"],
            "name": task["name"],
            "url": task["url"],
            "file": str(task["path"]),
            "ok": True,
        }
    except Exception as exc:
        return {
            "category": task["category"],
            "name": task["name"],
            "url": task["url"],
            "ok": False,
            "error": str(exc),
        }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    spell_tasks = collect_spell_tasks()
    destiny_tasks = collect_destiny_tasks()
    tasks = spell_tasks + destiny_tasks

    results = []
    with ThreadPoolExecutor(max_workers=24) as executor:
        futures = [executor.submit(download_task, task) for task in tasks]
        for future in as_completed(futures):
            results.append(future.result())

    results.sort(key=lambda x: (x["category"], x["name"]))
    success = [r for r in results if r["ok"]]
    failed = [r for r in results if not r["ok"]]

    categories = {}
    for category in ["spells", "destiny"]:
        category_results = [r for r in results if r["category"] == category]
        categories[category] = {
            "total": len(category_results),
            "downloaded": sum(1 for r in category_results if r["ok"]),
            "failed": sum(1 for r in category_results if not r["ok"]),
        }

    manifest = {
        "total_candidates": len(tasks),
        "downloaded": len(success),
        "failed": len(failed),
        "output_dir": str(OUT_DIR.resolve()),
        "categories": categories,
        "files": success,
        "failures": failed,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Candidates: {len(tasks)}")
    print(f"Downloaded: {len(success)}")
    print(f"Failed: {len(failed)}")
    print(f"spells: {categories['spells']['downloaded']}/{categories['spells']['total']} (failed {categories['spells']['failed']})")
    print(f"destiny: {categories['destiny']['downloaded']}/{categories['destiny']['total']} (failed {categories['destiny']['failed']})")
    print(f"Output: {OUT_DIR.resolve()}")
    print(f"Manifest: {MANIFEST_PATH.resolve()}")


if __name__ == "__main__":
    main()
