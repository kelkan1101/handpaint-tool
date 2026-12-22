# Cài HandPaint trên máy (hướng dẫn cho Claude Code)

File này viết cho Claude Code chạy trên máy của người dùng. Claude làm lần lượt từng bước và báo kết quả mỗi bước. Câu lệnh viết cho Windows (cmd). Linux và macOS xem cuối file.

HandPaint là công cụ vẽ texture handpaint có CLI (`hp`) và MCP server. Nó dùng Blender 4.2 dạng module Python (`bpy`) để bake map, nên không cần cài Blender riêng.

## Trước khi bắt đầu

- Cần **Windows 10/11 64-bit**, khoảng **1,5 GB** ổ trống và mạng để tải gói từ PyPI (khoảng 400 MB).
- Cần **Python 3.11**. `bpy==4.2.0` chỉ chạy trên Python 3.11, không chạy trên 3.12 hay 3.13.
- Những việc phải hỏi người dùng trước khi làm:
  - cài Python 3.11 nếu máy chưa có;
  - đổi thư mục cài.
- Mọi gói Python khác chỉ cài vào môi trường dùng chung của HandPaint (`%LOCALAPPDATA%\HandPaint\venv-py311-bpy42`), không đụng tới Python chung của máy.

## Bước 1. Giải nén

Giải nén `handpaint_tool.zip` vào một thư mục có đường dẫn ngắn, không có dấu tiếng Việt và không có khoảng trắng. Mặc định dùng `C:\Tools\HandPaint`.

```cmd
mkdir C:\Tools
tar -xf "%USERPROFILE%\Downloads\handpaint_tool.zip" -C C:\Tools
dir C:\Tools\HandPaint
```

Nếu file zip nằm chỗ khác, hỏi người dùng đường dẫn. Trong thư mục phải thấy `hp.cmd`, `setup.cmd`, `handpaint\`, `examples\`.

## Bước 2. Kiểm tra Python 3.11

```cmd
py -3.11 --version
```

- Nếu in ra `Python 3.11.x`, sang bước 3.
- Nếu báo không tìm thấy, hỏi người dùng có muốn cài không. Nếu đồng ý:

```cmd
winget install -e --id Python.Python.3.11
```

Sau đó mở lại terminal rồi chạy lại `py -3.11 --version`.

## Bước 3. Môi trường Python dùng chung

HandPaint dùng một môi trường Python chung cho mọi phiên bản, đặt ngoài thư mục HandPaint: `%LOCALAPPDATA%\HandPaint\venv-py311-bpy42` (hoặc thư mục trong biến `HP_VENV`). Cài bản HandPaint mới thì dùng lại môi trường này, không tải lại Blender.

Kiểm tra trước, chưa cài gì:

```cmd
cd /d C:\Tools\HandPaint
set PYTHONPATH=%CD%
py -3.11 -m handpaint.envcheck --venv-path
if exist "%LOCALAPPDATA%\HandPaint\venv-py311-bpy42\Scripts\python.exe" hp.cmd doctor
```

- Nếu `hp.cmd doctor` báo `Moi truong san sang`, bỏ qua phần còn lại của bước này.
- Nếu chưa có môi trường chung, tìm `.venv` của bản HandPaint cũ để dùng lại:

```cmd
py -3.11 -m handpaint.envcheck --find-old
```

Nếu lệnh in ra một đường dẫn, hỏi người dùng có muốn chuyển nó sang chỗ dùng chung không. Nếu đồng ý (thay `<đường dẫn>` bằng đường dẫn vừa in):

```cmd
mkdir "%LOCALAPPDATA%\HandPaint"
move "<đường dẫn>" "%LOCALAPPDATA%\HandPaint\venv-py311-bpy42"
```

Nếu không có bản cũ, tạo mới:

```cmd
py -3.11 -m venv "%LOCALAPPDATA%\HandPaint\venv-py311-bpy42"
```

Rồi cài phần còn thiếu, không cài lại phần đã có (đừng chạy `setup.cmd` từ Claude, vì file đó chờ bấm phím):

```cmd
set VPY=%LOCALAPPDATA%\HandPaint\venv-py311-bpy42\Scripts\python.exe
"%VPY%" -m handpaint.envcheck --missing
```

Nếu lệnh trên in ra tên gói, cài đúng các gói đó, ví dụ `"%VPY%" -m pip install "bpy==4.2.0" scipy`. Cuối cùng chạy `hp.cmd doctor`; nó phải in `Blender: 4.2.0` và `Moi truong san sang`. Bước cài `bpy` có thể mất vài phút.

## Bước 4. Chạy thử từ đầu đến cuối

```cmd
cd /d C:\Tools\HandPaint
hp.cmd --version
hp.cmd new examples\meshes\sample_block_low.obj --out "%TEMP%\hp_test\sample_block.hpp" --size 512 --ready
hp.cmd preview "%TEMP%\hp_test\sample_block.hpp" --light game --size 512 --out "%TEMP%\hp_test\preview.png"
```

- Mỗi lệnh in ra một khối JSON có `"ok": true`.
- `new ... --ready` mất khoảng 20 đến 60 giây: bake map, tạo nét mực, thêm lớp cơ bản, tính texture.
- Mở `%TEMP%\hp_test\preview.png` cho người dùng xem: một khối có màu đá, viền nâu đậm, bóng đổ.
- Nếu lỗi, xem mục Lỗi thường gặp ở dưới.

Sau đó chạy bộ test (khoảng 1 phút, không cần cài thêm gì):

```cmd
hp.cmd selftest --slow
```

Kết quả phải có `"ok": true` và `"failed": []`. Nếu có test lỗi, đưa nguyên khối JSON và phần chữ phía trên nó cho người dùng.

## Bước 5. Nối MCP vào Claude Code

Cho mọi project của người dùng:

```cmd
claude mcp add handpaint -s user -- cmd /c C:\Tools\HandPaint\hp.cmd mcp
claude mcp list
```

Trên Windows cần `cmd /c` vì `hp.cmd` là file batch. Sau khi thêm, người dùng mở lại phiên Claude Code để thấy 38 tool `handpaint`.

Nếu dùng file `.mcp.json` trong một project thay cho lệnh trên:

```json
{
  "mcpServers": {
    "handpaint": {
      "command": "cmd",
      "args": ["/c", "C:\\Tools\\HandPaint\\hp.cmd", "mcp"]
    }
  }
}
```

Claude Desktop dùng đúng khối `handpaint` này trong `claude_desktop_config.json`.

## Bước 6. Mở trình sửa

Người dùng bấm đúp `C:\Tools\HandPaint\Mo HandPaint.cmd`, hoặc chạy:

```cmd
C:\Tools\HandPaint\hp.cmd serve --open
```

Trình duyệt mở http://127.0.0.1:8765. Nút **Mở / Nhập mesh** nhận OBJ (chọn cùng file `.mtl`), FBX, glTF, có thể kèm highpoly. Project nhập vào lưu ở `%USERPROFILE%\HandPaint`. Server chỉ nghe trên máy này.

Trình sửa và agent cùng sửa một project: agent đổi gì qua MCP, trang tự hiện lên sau khoảng 2 giây.

## Cách agent làm một asset

Thứ tự thường dùng qua MCP:

1. `project_create` với `mesh_path` (lowpoly đã cắt UV), `high_mesh` nếu có, `ready: true`. Tool này mở luôn project cho các lệnh sau.
2. `render_preview` để xem; `material_apply` (stone, brick, wood, roof_tile, cloth, metal, foliage) hoặc `palette_extract` từ ảnh mẫu.
3. Chỉnh: `palette_set`, `pattern_set`, `style_set`, `layer_update`, `region_update`, `lineart_edit`, `paint_strokes` (có `brush`, `tip`, và `carve_layer` để khoét alpha một layer; `brush_list` để xem cọ). Có ảnh base color sẵn thì dùng `basecolor_import`. Ánh sáng màu: thêm layer `color_light`, chỉnh xong gọi `light_bake`. Có bộ PBR (AO, height, normal, roughness, metallic) thì dùng `pbr_import` để đổi thành các lớp vẽ tay. Thư viện có sẵn: `assets_list` (alpha dùng làm đầu cọ theo tên, texture lặp chiếu lên mesh bằng `pbr_import` với `texture`, `tile`, `material`, `slot`). Thêm bộ CC0 tải về bằng `assets_add`, luôn kèm giấy phép. Các tool sửa nhận `preview: true` để trả kèm ảnh 384 px.
4. `shader_set` cho viền và bóng trong game, rồi `export_web` hoặc `export_unity`.
   Xuất vào Unity: lần đầu `unity_link` với `unity` (thư mục project Unity) và `id` (mã asset), sau đó luôn gọi `export_unity` với `target` là mã đó. Xuất lại bao nhiêu lần cũng giữ tên file và GUID, không thêm file mới. Đổi cả bộ màu một material: `palette_tint`.
5. Khi xong, gọi `request_lock`. **Chỉ người dùng mới chốt material**, bằng nút Chốt trong trình sửa hoặc `hp.cmd lock` khi gõ đúng tên project. MCP không có tool chốt.

### Làm material từ ảnh mẫu (0.1.6)

Người dùng đưa ảnh chất liệu (ô texture, quả cầu material, ảnh cận cảnh) và nói material nào trên model:

1. `material_guide` (topic `reference`) đọc một lần.
2. `reference_analyze` với `image_path` (thêm `crop` nếu ảnh có nhiều chất liệu, `size_m` = số mét ảnh thể hiện).
3. `reference_draft` với `material` và `replace: true`: dựng chồng lớp, có lớp rust / moss / dirt theo màu điểm nhấn, tự khớp bảng màu.
4. `reference_compare` (`preview: true`): điểm, gợi ý chỉnh, ảnh so. Tự nhìn ảnh để chỉnh hình (nét mực, vân, khe) vì công cụ chỉ đo màu và độ phủ.
5. Chỉnh bằng `layer_update`, so lại; người dùng đồng ý thì `smart_save`.

Có sẵn 4 smart material stylized (`stylized_rusty_iron`, `stylized_stone_blocks`, `stylized_mossy_rock`, `stylized_wood_planks`) dùng bằng `smart_apply`, và quy trình stylized cho agent ở `material_guide` topic `workflow`.

Cùng việc đó bằng CLI: `hp.cmd --help` và `hp.cmd <lệnh> --help`. README.md có đủ lệnh.

## Lỗi thường gặp

- **`HandPaint is not set up yet`:** chưa có môi trường chung. Làm lại bước 3.
- **pip không tìm thấy `bpy==4.2.0`:** môi trường đang dùng Python khác 3.11. Xoá thư mục môi trường chung (`hp.cmd doctor` in đường dẫn), tạo lại bằng `py -3.11 -m venv` như bước 3.
- **`no_uv`:** lowpoly chưa có UV. Người dùng cần cắt UV (UV0, không chồng nhau) rồi nhập lại.
- **Lỗi mã hoá ký tự tiếng Việt:** `hp.cmd` đã đặt `PYTHONUTF8=1`. Nếu gọi Python trực tiếp, đặt biến này trước.
- **Cổng 8765 đang bận:** `hp.cmd serve --port 8777 --open`.
- **Bake chậm:** thử `--size 512` khi tạo project. Bake chạy trên CPU.

## Linux và macOS

```bash
cd ~/Tools/HandPaint            # nơi đã giải nén
bash setup.sh                   # cần python3.11; dùng chung ~/.local/share/handpaint/venv-py311-bpy42
bash hp new examples/meshes/sample_block_low.obj --out /tmp/hp_test/sample_block.hpp --size 512 --ready
claude mcp add handpaint -s user -- bash ~/Tools/HandPaint/hp mcp
bash open_editor.sh             # mở trình sửa
```
