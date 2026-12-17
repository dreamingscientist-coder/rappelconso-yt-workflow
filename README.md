# rappelconso-yt-workflow

## Cấu trúc
- `src/pipeline.py`: code chính
- `.github/workflows/`: 2 nút chạy trên GitHub
- `review/`: recall chờ bạn duyệt
- `data/posted_ids.json`: mã đã tạo video

## Cách dùng
1. Tab **Actions** > **1 - Tai recall** > **Run workflow**.
2. Mở file trong `review/`, bấm nút bút chì để sửa. Đổi `"status"` thành `"approved"` (hoặc `"rejected"`), rồi Commit.
3. Actions > **2 - Tao video** > **Run workflow**.
4. Mở lần chạy đó, tải **videos** ở mục Artifacts, giải nén.
5. Đăng `.mp4` lên YouTube Studio, copy tiêu đề và mô tả từ file `.txt`.

Lưu ý khi sửa JSON: giữ nguyên dấu `"` và dấu phẩy; xuống dòng viết là `\n`.
Muốn làm lại một video: đổi `"status"` từ `"done"` về `"approved"`.
