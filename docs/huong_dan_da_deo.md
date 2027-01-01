# Hướng dẫn HandPaint 0.1.15: đá đẽo vẽ tay

Bản 0.1.14 thêm material `chisel_rock` ("Đá đẽo vẽ tay"): mỗi mặt đá một tông màu, nét cọ chạy dọc mặt, khe có nét mực, bóng và mép sáng. Bản 0.1.15 thêm mảng sáng lớn ở góc đá. Áp một lần là có đủ 23 lớp, rồi chỉnh từng lớp.

![Khối trụ tô bằng chisel_rock: mặt trước, nhìn chéo, mặt sau](images/da_deo_khoi_tru.jpg)

*Khối trụ thật, chỉ dùng material mặc định. Từ trái sang: mặt trước, nhìn chéo, mặt sau.*

## Lấy bản mới

1. Trên trang GitHub của HandPaint, bấm **Code**, chọn **Download ZIP** rồi giải nén ra thư mục mới. Nếu đã cài bằng git thì chạy `git pull`.
2. Chạy `setup.cmd`. Blender đã tải từ bản trước được dùng lại.
3. Chạy `hp.cmd --version`, phải thấy `0.1.15`.

Dự án cũ mở lên vẫn ra màu như trước. Áp lại `chisel_rock` thì có thêm mảng sáng.

## Khối đá cần có gì

- Low poly đã có UV, không chồng nhau.
- Mặt cắt lớn và khe thật nằm trong mesh, vì material đọc mặt phẳng của low poly. Khối tròn nhẵn sẽ không ra đá đẽo.
- High poly không bắt buộc, nhưng giúp khe rõ hơn.

## Áp vào khối đá

Trong trình chỉnh:

1. Mở `Mo HandPaint.cmd`, bấm **Mở / Nhập mesh**, chọn low poly (và high poly nếu có), bấm **Nhập và bake**.
2. Mở tab **Thư viện**, kéo xuống **Smart material**, tìm **Đá đẽo vẽ tay** và bấm **Áp cả chồng**.

Việc này thay các lớp đang có. Nếu lỡ tay, hoàn tác một lần là về như cũ.

Bằng lệnh (trên Windows thay `bash hp` bằng `hp.cmd`):

```
bash hp new da_low.obj --high da_high.obj --out da.hpp --size 2048
bash hp bake da.hpp
bash hp smart apply chisel_rock da.hpp
bash hp render da.hpp --camera iso_game,front,top --out xem.png
```

Khối có nhiều material thì thêm `--to TênMaterial` vào lệnh `smart apply` để chỉ thay phần đá.

## Muốn đổi gì thì chỉnh lớp nào

Trong tab **Lớp**, mở lớp ra, kéo thanh trượt rồi bấm **Lưu thông số**.

| Muốn đổi | Lớp | Thanh trượt |
| --- | --- | --- |
| Hướng sáng | 02a đến 02d, 04, 07, 09a đến 09c | Kiểu đèn, Hướng đèn. Đổi giống nhau ở mọi lớp |
| Mặt bị chia ít hay nhiều mảng | 04 và 07, đổi giống nhau | Số mảng nhiều nhất mỗi mặt: 1 là để nguyên, 2 là mặc định |
| Vết nứt ít hay nhiều | 07 | Vết nứt thẳng từ mép, Vết nứt từ alpha, Tỉ lệ cạnh thành nứt |
| Nét cọ rõ hay êm | 05 | Lệch màu, Độ dày nét, Cỡ nét cọ, Mép nét rõ |
| Khe mảnh hay dày | 09a, 09b, 09c | Độ rộng nét mực (09c), Độ rộng bóng (09a), Độ rộng mép sáng (09b) |
| Mảng sáng lớn ở góc đá (từ 0.1.15) | 10a, bật sẵn | Độ đậm, Độ sắc của mép, Bề rộng ở góc, Chạy dọc cạnh. Không thích thì tắt lớp |
| Viền sáng | 10b | Thanh Độ đậm của lớp, kéo xuống để viền dịu hơn |
| Màu đá | tab **Màu** | nền là mặt hướng sáng, sáng là mặt trên, tối là mặt nghiêng, khe là mặt khuất, mòn là ánh tím, mực là nét khe, cạnh là viền |

## Các lớp đang tắt

Bấm dấu ○ ở đầu lớp để bật, bấm ● để tắt.

| Lớp | Cho ra gì | Lưu ý |
| --- | --- | --- |
| 07b | Một vết nứt lớn | Khá nổi, hợp với khối đứng riêng |
| 10a2 và 10a3 (từ 0.1.15) | Mảng sáng ngả cam, nổi hơn, và nền đá dịu lại quanh mảng | Bật cả hai rồi tắt 10a. Chỉnh bằng Sáng hơn đá và Ngả cam ở 10a2 |
| 07c | Mảng nứt phóng lớn trên ba mặt lớn nhất | Để nhẹ. Nhẹ quá thì trông như vệt nước |
| 10 | Cạnh sáng rộng hẹp, mẻ góc | Khi bật thì tắt 10b |
| 10c | Dải cạnh mẻ | Có bốn mức: nhẹ, vừa, nhiều, tương phản mạnh |

Bật bằng lệnh:

```
bash hp layer update da.hpp "10c dải cạnh mẻ (tuỳ chọn)" --enabled true
bash hp evaluate da.hpp
```

## Thêm alpha của bạn

Ảnh nền đen, hình màu trắng hoặc xám. Nét cọ để dọc.

```
bash hp assets add net_1.png --kind alpha --license CC0-1.0 --name gouache_cua_toi_1
bash hp smart regen da.hpp --layer "05 nét cọ dọc mặt"
```

- Đầu tên quyết định chỗ dùng: `gouache` là nét cọ, `crack_main` là vết nứt, `chip_corner` là mẻ góc.
- Phải có từ ba ảnh cùng loại trở lên thì bộ của bạn mới được dùng, và nó thay hẳn bộ có sẵn.
- Ghi đúng giấy phép của ảnh ở `--license`.

## Vân đá của bạn (từ 0.1.18)

Bảy tấm vân đá, mỗi tấm tách ba ảnh: khe tối, nét sáng và cả tấm nền xám.

- **Cả tấm:** bật lớp 07c, chọn tấm ở mục Ảnh. Khe và nét sáng khớp nhau, màu theo màu đá. Chỉnh Độ đậm và Cỡ.
- **Tấm có viền vát** (mặt vát cạnh, lớp 1 bậc, lớp nhiều bậc): dùng lớp 07b để tấm nằm giữa mặt, Cỡ bằng mặt đá, Độ đậm khoảng 0,5, Độ nghiêng 0.
- **Vẽ tay:** chọn cọ "Vân đá: …, khe tối", màu đá đậm, bấm một lần cho mỗi chỗ. Nét sáng dùng cọ "nét sáng", độ đậm thấp.
- **Mảng lớn** là tấm chính, **nứt chéo lớn** mỗi mặt lớn một lần.
- **Mảng nứt** và **nứt dày** chỉ dùng nhẹ, mảng nứt thì phóng lớn lên.
- **Lớp 1 bậc** và **lớp nhiều bậc** dùng ít, chỉ ở vài mặt lớn.
- **Mặt vát cạnh** chỉnh cỡ bằng cả mặt đá, vì nét sáng của nó nằm sát viền.

Hai ảnh chỉ nằm trong thư viện, chưa lớp nào dùng: `crack_frame_light_use` (chỉ nên dùng nhẹ) và `stamp_diagonal_01` (vết nứt chéo lớn).

## Kiểm tra trước khi xuất

- **Mặt sau:** xoay khối lại xem. Màu phải cùng tông với mặt trước, không có mảng tối lạc.
- **Mặt trên:** phải liền một mảng, không có đường chia nhạt.
- **Đầu khe:** nét mực phải thuôn dần, không có chấm hay móc đen.
- **Mặt phẳng lớn:** chỉ nên có một đến hai mảng.

Xong thì xuất sang Unity:

```
bash hp export unity da.hpp --out xuat_unity
```

## Bản 0.1.13 đi kèm

- Nhập và bake không còn bị đứng với high poly nhiều thanh ngang.
- Vân gỗ không còn bị xoay ngang ở mảnh ngắn, mắt gỗ không còn lặp đối xứng trên khúc tròn.
- Vết nứt giữ nguyên chỗ khi đổi cỡ texture giữa 512, 1K, 2K và 4K.
- Shader Unity có thêm công tắc cho vertex color và normal map, đang tắt sẵn.

## Chưa thử

- Chưa chạy 0.1.13, 0.1.14 và 0.1.15 trong Unity.
- Chưa bấm thử các thanh trượt mới trên trình duyệt thật. Các lệnh trong bài này đều đã chạy.

Chi tiết kỹ thuật nằm ở mục "Chiselled rock" trong README, danh sách thay đổi nằm trong CHANGELOG.
