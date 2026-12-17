# Bắt đầu

Cài đặt harness và kiểm tra nó chạy được.

## Yêu cầu

- [uv](https://docs.astral.sh/uv/). Nếu máy chưa có Python 3.12, uv sẽ tự cài.
- Git.

## Cài đặt

```bash
uv sync --extra dev-all
uv run harness --version
```

## Kiểm tra cài đặt

```bash
uv run harness doctor
uv run harness bindings list
```

`doctor` kiểm tra môi trường. `bindings list` liệt kê mọi binding, trạng thái mục tiêu, đã được hiện thực chưa, và các package của nó đã cài chưa.

## Trạng thái

Chưa có demo. Phần này được viết khi giải [`legacy-estate`](../problems/legacy-estate.md).
