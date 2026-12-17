import json
import os
import subprocess
from pathlib import Path

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

DATASET_ID = "rappelconso-v2-gtin-espaces"
API_URL = f"https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/{DATASET_ID}/records"

ROOT_DIR = Path(__file__).resolve().parent.parent
WORK_DIR = ROOT_DIR / "work"
POSTED_FILE = ROOT_DIR / "data" / "posted_ids.json"


def load_posted_ids() -> set[str]:
    if not POSTED_FILE.exists():
        return set()
    with POSTED_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return set(data) if isinstance(data, list) else set()


def save_posted_ids(ids: set[str]) -> None:
    POSTED_FILE.parent.mkdir(parents=True, exist_ok=True)
    with POSTED_FILE.open("w", encoding="utf-8") as f:
        json.dump(sorted(ids), f, ensure_ascii=False, indent=2)


def fetch_latest_recalls(limit: int = 25) -> list[dict]:
    resp = requests.get(API_URL, params={"limit": limit}, timeout=30)
    resp.raise_for_status()
    return resp.json().get("results", [])


def get_record_id(item: dict, idx: int) -> str:
    for key in ("reference_fiche", "id", "numero_de_fiche"):
        val = item.get(key)
        if val:
            return str(val).strip()
    title = str(item.get("noms_des_modeles_ou_references") or item.get("libelle") or "")
    return f"fallback-{idx}-{abs(hash(title))}"


def get_first_image_url(item: dict) -> str:
    for key in ("liens_vers_les_images", "lien_vers_image", "image"):
        val = item.get(key)
        if not val:
            continue
        if isinstance(val, str):
            first = val.split("|")[0].strip()
            if first.startswith("http"):
                return first
        elif isinstance(val, list) and len(val) > 0:
            first = val[0]
            if isinstance(first, str) and first.startswith("http"):
                return first
            if isinstance(first, dict) and first.get("url"):
                return str(first["url"])
    return ""


def download_image(url: str, dest: Path) -> bool:
    if not url:
        return False
    try:
        r = requests.get(url, timeout=25)
        r.raise_for_status()
        dest.write_bytes(r.content)
        return dest.exists() and dest.stat().st_size > 500
    except Exception as exc:
        print(f"Không tải được ảnh ({url}): {exc}")
        return False


def build_short_video(image_path: Path | None, output_mp4: Path, duration: int = 12) -> None:
    """Ghép ảnh vào khung dọc 9:16 (1080x1920) chuẩn H.264/AAC bằng ffmpeg."""
    if image_path and image_path.exists():
        vf = (
            "scale=1080:1920:force_original_aspect_ratio=decrease,"
            "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=#111827"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-loop",
            "1",
            "-i",
            str(image_path),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            "-t",
            str(duration),
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "aac",
            "-shortest",
            str(output_mp4),
        ]
    else:
        cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=#7f1d1d:s=1080x1920:d={duration}",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo",
            "-t",
            str(duration),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-c:a",
            "aac",
            "-shortest",
            str(output_mp4),
        ]
    subprocess.run(cmd, check=True)


def upload_to_youtube(video_path: Path, title: str, description: str, privacy_status: str = "private") -> str | None:
    client_id = os.environ.get("YT_CLIENT_ID")
    client_secret = os.environ.get("YT_CLIENT_SECRET")
    refresh_token = os.environ.get("YT_REFRESH_TOKEN")

    if not all([client_id, client_secret, refresh_token]):
        print("Chưa cấu hình đầy đủ YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN. Bỏ qua bước upload YouTube.")
        return None

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    creds.refresh(Request())

    youtube = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": ["RappelConso", "RappelProduit", "France", "Shorts"],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response.get("id")
    print(f"Đã upload video lên YouTube ({privacy_status}): https://youtu.be/{video_id}")
    return video_id


def main() -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    posted_ids = load_posted_ids()
    records = fetch_latest_recalls(limit=25)

    selected = None
    selected_id = ""
    selected_img_url = ""

    for idx, item in enumerate(records):
        rec_id = get_record_id(item, idx)
        if rec_id in posted_ids:
            continue
        img_url = get_first_image_url(item)
        if img_url:
            selected = item
            selected_id = rec_id
            selected_img_url = img_url
            break

    if not selected:
        print("Không có bản ghi recall mới kèm ảnh để xử lý.")
        return

    product_name = (
        selected.get("noms_des_modeles_ou_references")
        or selected.get("libelle")
        or selected.get("marque_produit")
        or "Produit rappelé"
    )
    brand = selected.get("marque_produit") or "Marque non précisée"
    risk = selected.get("risques_encourus") or selected.get("motif_du_rappel") or "Rappel de sécurité produit"

    img_file = WORK_DIR / "product.jpg"
    video_file = WORK_DIR / "recall_short.mp4"

    has_img = download_image(selected_img_url, img_file)
    build_short_video(img_file if has_img else None, video_file, duration=12)

    title = f"Alerte Rappel: {product_name} ({brand}) #Shorts"
    description = (
        f"Produit: {product_name}\n"
        f"Marque: {brand}\n"
        f"Risque: {risk}\n"
        f"Source officielle: https://rappel.conso.gouv.fr\n"
        f"#RappelConso #France #Shorts"
    )

    print("Chuẩn bị nội dung video:")
    print(title)
    print(description)

    privacy = os.environ.get("YT_PRIVACY_STATUS", "private")
    upload_to_youtube(video_file, title, description, privacy_status=privacy)

    posted_ids.add(selected_id)
    save_posted_ids(posted_ids)
    print(f"Đã ghi nhận mã recall: {selected_id}")


if __name__ == "__main__":
    main()
