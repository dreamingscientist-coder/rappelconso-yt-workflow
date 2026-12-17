"""RappelConso -> video Shorts.

Cách dùng:
    python src/pipeline.py fetch   # Bước 1: tải recall mới vào review/
    python src/pipeline.py build   # Bước 3: tạo video cho file "approved"
(Bước 2 là bạn tự xem và sửa các file trong review/.)
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import requests

# ---------- CẤU HÌNH (chỉnh ở đây) ----------
API_URL = ("https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/"
           "rappelconso-v2-gtin-espaces/records")
MAX_NEW = 5          # số recall mới tối đa mỗi lần tải
VIDEO_SECONDS = 12

ROOT = Path(__file__).resolve().parent.parent
REVIEW_DIR = ROOT / "review"                  # file chờ bạn duyệt
OUTPUT_DIR = ROOT / "output"                  # video tạo ra
POSTED_FILE = ROOT / "data" / "posted_ids.json"  # mã đã làm xong


# ---------- ĐỌC / GHI FILE ----------
def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_posted() -> set:
    # File chưa có hoặc trống = chưa đăng gì
    if not POSTED_FILE.exists() or not POSTED_FILE.read_text(encoding="utf-8").strip():
        return set()
    return set(read_json(POSTED_FILE))


# ---------- XỬ LÝ DỮ LIỆU ----------
def pick(item: dict, *keys: str, default: str = "") -> str:
    """Lấy trường đầu tiên có giá trị (phòng khi API đổi tên trường)."""
    for key in keys:
        if item.get(key):
            return str(item[key]).strip()
    return default


def record_id(item: dict) -> str:
    rec = pick(item, "numero_fiche", "reference_fiche", "id")
    if rec:
        return rec
    # Mã dự phòng cố định, không đổi giữa các lần chạy
    text = pick(item, "libelle") + pick(item, "date_publication")
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def first_image(item: dict) -> str:
    raw = item.get("liens_vers_les_images") or ""
    if isinstance(raw, list):
        raw = " ".join(str(x) for x in raw)
    found = re.search(r"https?://[^\s|]+", str(raw))
    return found.group(0) if found else ""


def make_review(item: dict, rec_id: str) -> dict:
    name = pick(item, "modeles_ou_references", "libelle", default="Produit rappelé")
    short = pick(item, "libelle", default=name)
    brand = pick(item, "marque_produit", default="Marque non précisée")
    reason = pick(item, "motif_rappel", "motif_du_rappel", default="Non précisé")
    risk = pick(item, "risques_encourus", default="Non précisé")
    link = pick(item, "lien_vers_la_fiche_rappel", default="https://rappel.conso.gouv.fr")
    return {
        "status": "pending",  # đổi thành "approved" hoặc "rejected"
        "id": rec_id,
        "date": pick(item, "date_publication"),
        "title": f"Rappel: {short} ({brand})"[:92] + " #Shorts",
        "description": (f"Produit: {name}\nMarque: {brand}\nMotif: {reason}\n"
                        f"Risque: {risk}\nSource officielle: {link}\n"
                        "#RappelConso #France #Shorts"),
        "image_url": first_image(item),
        "source_url": link,
    }


# ---------- BƯỚC 1: TẢI ----------
def fetch() -> None:
    resp = requests.get(API_URL, params={"limit": 50, "order_by": "date_publication desc"},
                        timeout=30)
    resp.raise_for_status()
    posted = load_posted()
    count = 0
    for item in resp.json().get("results", []):
        rec_id = record_id(item)
        # Tên file an toàn: mã có dấu "/" được đổi thành "-"
        path = REVIEW_DIR / (re.sub(r"[^A-Za-z0-9_-]", "-", rec_id) + ".json")
        # Đã làm xong, đã có file duyệt, hoặc không có ảnh -> bỏ qua
        if rec_id in posted or path.exists() or not first_image(item):
            continue
        write_json(path, make_review(item, rec_id))
        print("Mới:", path.name)
        count += 1
        if count == MAX_NEW:
            break
    print(f"Đã tải {count} recall mới vào review/")


# ---------- BƯỚC 3: TẠO VIDEO ----------
def build_video(image: Path, out: Path) -> None:
    """Ảnh đứng yên trong khung dọc 1080x1920, kèm âm thanh im lặng."""
    vf = ("scale=1080:1920:force_original_aspect_ratio=decrease,"
          "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=#111827,setsar=1")
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error",
        "-loop", "1", "-i", str(image),
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-t", str(VIDEO_SECONDS), "-vf", vf, "-r", "30",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out),
    ], check=True)


def build() -> None:
    OUTPUT_DIR.mkdir(exist_ok=True)
    posted = load_posted()
    done = failed = 0
    for path in sorted(REVIEW_DIR.glob("*.json")):
        try:
            data = read_json(path)
            if data.get("status") != "approved":
                continue
            resp = requests.get(data["image_url"], timeout=30)
            resp.raise_for_status()
            image = OUTPUT_DIR / f"{path.stem}.img"
            image.write_bytes(resp.content)
            build_video(image, OUTPUT_DIR / f"{path.stem}.mp4")
            image.unlink()
            # File .txt để copy tiêu đề + mô tả vào YouTube Studio
            (OUTPUT_DIR / f"{path.stem}.txt").write_text(
                f"{data['title']}\n\n{data['description']}\n", encoding="utf-8")
        except Exception as exc:  # lỗi 1 file không làm dừng các file khác
            print(f"LỖI ở {path.name}: {exc}")
            failed += 1
            continue
        # Chỉ đánh dấu xong khi video đã tạo thành công
        data["status"] = "done"
        write_json(path, data)
        posted.add(data["id"])
        done += 1
    write_json(POSTED_FILE, sorted(posted))
    print(f"Tạo {done} video, lỗi {failed}")
    if failed and not done:
        sys.exit(1)


if __name__ == "__main__":
    commands = {"fetch": fetch, "build": build}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit("Cách dùng: python src/pipeline.py fetch|build")
    commands[sys.argv[1]]()
