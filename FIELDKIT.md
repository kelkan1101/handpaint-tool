# HandPaint · FieldKit 01

Giải nén vào thư mục riêng và chạy setup theo README. Giữ thư mục project cũ. Xem [bảng mẫu](library/FieldKit_01.jpg) và [danh mục file](library/fieldkit01.json).

- Tìm theo tiền tố `hp01_` trong danh sách texture và alpha. 28 ảnh BaseColor sRGB và 4 mask tuyến tính đều là PNG 512 × 512. Các mask gồm moss, rust, dust, chips. Màu trắng cho hiệu ứng phủ đầy.
- 28 preset trong library/materials chỉ thiết lập bảng màu. Nếu đang dùng HP_LIB riêng, chép các file hp01_*.json vào thư mục materials của thư viện đó. Ảnh nằm trong assets của tool.
- Chỉ gắn texture sau khi duyệt clay, màu trơn và mẫu vật liệu. Thử trên bản sao project đã bake. Thay P.hpp bằng đường dẫn project. Dùng một trong hai cách phủ sau.

```sh
hp assets list --kind texture
hp assets list --kind alpha
hp pbr import P.hpp --texture hp01_wood_walnut --projection uv
```

Với khối cần phủ lặp theo không gian, dùng lệnh này thay cho dòng import trên.

```sh
hp pbr import P.hpp --texture hp01_wood_walnut --projection triplanar --tile 1
```

Kiểm tra hướng vân, vùng nối và nhịp lặp ở góc game và từ trên xuống. Bộ ảnh chỉ chứa màu và mask. Lấy AO và curvature từ mesh.

Bộ thư viện này được đồng bộ từ nhánh `codex/handpaint-020-fieldkit` (0.2.0). Lệnh `hp ink bake` của 0.2.0 chưa có ở bản này; nó vẫn nằm trên nhánh đó.
