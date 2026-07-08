import csv
import json
import os
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm


BASE_URL = "https://windows10spotlight.com"
PAGE_URL = BASE_URL + "/page/{}"

STATE_FILE = "state.json"
CSV_FILE = "metadata.csv"
IMAGE_DIR = Path("images")

IMAGE_DIR.mkdir(exist_ok=True)

session = requests.Session()
session.headers.update(
    {
        "User-Agent": "Mozilla/5.0"
    }
)


def load_state():
    if not os.path.exists(STATE_FILE):
        return {
            "MaxDownloadedId": 0,
            "LastPageNumber": 0,
            "CompletedRun": False,
            "LastDownloadedId": 0,
        }

    with open(STATE_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=4)


def sanitize_filename(name):
    name = re.sub(r'[<>:"/\\|?*\'\’\(\)\[\]\{\},]', "", name)
    name = re.sub(r"\s+", "_", name).strip()

    replacements = {
        "á": "a",
        "à": "a",
        "ä": "a",
        "â": "a",
        "é": "e",
        "è": "e",
        "ë": "e",
        "ê": "e",
        "í": "i",
        "ì": "i",
        "ï": "i",
        "î": "i",
        "ó": "o",
        "ò": "o",
        "ö": "o",
        "ô": "o",
        "ú": "u",
        "ù": "u",
        "ü": "u",
        "û": "u",
        "ñ": "n",
    }

    for src, dst in replacements.items():
        name = name.replace(src, dst)

    return name[:180]


def get_last_page_number():
    r = session.get(PAGE_URL.format(2), timeout=30)
    r.raise_for_status()

    soup = BeautifulSoup(r.text, "html.parser")

    nav = soup.select_one("div.nav-links")
    if not nav:
        return 1

    links = nav.select("a.page-numbers")

    max_page = 1

    for link in links:
        txt = link.get_text(strip=True).replace(",", "")

        if txt.isdigit():
            max_page = max(max_page, int(txt))

    return max_page


def load_existing_ids():
    ids = set()

    if not os.path.exists(CSV_FILE):
        return ids

    with open(CSV_FILE, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)

        for row in reader:
            try:
                ids.add(int(row["id"]))
            except Exception:
                pass

    return ids


def ensure_csv():
    if os.path.exists(CSV_FILE):
        return

    with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        writer.writerow(
            [
                "id",
                "tags",
                "description",
                "saved_image_name",
            ]
        )


def append_csv(image_id, tags, description, filename):
    with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        writer.writerow(
            [
                image_id,
                ";".join(tags),
                description,
                filename,
            ]
        )


def get_best_image_url(img_tag):
    srcset = img_tag.get("srcset")

    if not srcset:
        return img_tag["src"]

    largest_width = -1
    largest_url = None

    for entry in srcset.split(","):
        parts = entry.strip().split()

        if len(parts) < 2:
            continue

        url = parts[0]

        try:
            width = int(parts[1].replace("w", ""))
        except Exception:
            continue

        if width > largest_width:
            largest_width = width
            largest_url = url

    return largest_url or img_tag["src"]


def download_file(url, filepath):
    tmp_file = str(filepath) + ".part"

    r = session.get(url, stream=True, timeout=120)
    r.raise_for_status()

    with open(tmp_file, "wb") as f:
        for chunk in r.iter_content(1024 * 64):
            if chunk:
                f.write(chunk)

    os.replace(tmp_file, filepath)


def sort_csv():
    if not os.path.exists(CSV_FILE):
        return

    with open(CSV_FILE, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    unique = {}

    for row in rows:
        unique[int(row["id"])] = row

    rows = list(unique.values())
    rows.sort(key=lambda r: int(r["id"]))

    with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "id",
                "tags",
                "description",
                "saved_image_name",
            ],
        )

        writer.writeheader()
        writer.writerows(rows)


def process_page(page_number, existing_ids, state):
    url = PAGE_URL.format(page_number)

    r = session.get(url, timeout=30)
    r.raise_for_status()

    soup = BeautifulSoup(r.text, "html.parser")

    articles = soup.find_all("article")

    highest_id_on_page = 0
    new_images_found = 0

    for article in articles:
        classes = article.get("class", [])

        image_id = None

        for cls in classes:
            m = re.match(r"post-(\d+)", cls)

            if m:
                image_id = int(m.group(1))
                break

        if image_id is None:
            continue

        highest_id_on_page = max(
            highest_id_on_page,
            image_id,
        )

        if image_id in existing_ids:
            continue

        new_images_found += 1

        title_tag = article.select_one(".entry-title")
        description = (
            title_tag.get_text(strip=True)
            if title_tag
            else f"image_{image_id}"
        )

        tags = [cls[4:] for cls in classes if cls.startswith("tag-")]

        img_tag = article.find("img")

        if not img_tag:
            continue

        image_url = get_best_image_url(img_tag)

        ext = os.path.splitext(image_url.split("?")[0])[1]

        safe_desc = sanitize_filename(description)

        filename = f"{image_id}-{safe_desc}{ext}"

        filepath = IMAGE_DIR / filename

        download_file(image_url, filepath)

        append_csv(
            image_id,
            tags,
            description,
            filename,
        )

        state["LastDownloadedId"] = image_id

        existing_ids.add(image_id)

        state["MaxDownloadedId"] = max(state["MaxDownloadedId"], image_id)

        save_state(state)

        time.sleep(0.2)

    return {
        "highest_id": highest_id_on_page,
        "new_images": new_images_found,
    }


def main():
    ensure_csv()

    state = load_state()

    existing_ids = load_existing_ids()

    if not state.get("CompletedRun", True):
        existing_ids.discard(state["LastDownloadedId"])

    current_last_page = get_last_page_number()

    old_last_page = state["LastPageNumber"]

    max_downloaded_before_run = state["MaxDownloadedId"]

    state["CompletedRun"] = False
    state["LastPageNumber"] = current_last_page

    save_state(state)

    # ========================================
    # PHASE 1
    # Check only the newest pages until
    # we encounter already-known IDs.
    # ========================================
    page_number = 1

    while page_number <= current_last_page:
        try:
            result = process_page(page_number, existing_ids, state)

            if result["highest_id"] <= max_downloaded_before_run:
                break

            page_number += 1
        except Exception as e:
            print(f"Error on page {page_number}: {e}")
            page_number += 1

    # ========================================
    # PHASE 2
    # If new archive pages appeared,
    # only scan those pages.
    # ========================================
    if old_last_page > 0 and current_last_page > old_last_page:

        archive_pages = range(old_last_page, current_last_page + 1)

        for page_number in tqdm(archive_pages, desc="Archive pages", unit="page"):
            try:
                process_page(page_number, existing_ids, state)
            except Exception as e:
                print(f"Error on page {page_number}: {e}")

    sort_csv()

    state["CompletedRun"] = True
    save_state(state)

    print("Done")


if __name__ == "__main__":
    main()
