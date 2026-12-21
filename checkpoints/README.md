# Checkpoints

**Model weights are never committed.** `.gitignore` blocks `*.pt`, `*.pth`, `*.ckpt`, `*.safetensors`, `*.bin`, `*.onnx` and everything in this folder except the README and `LICENSES.md`.

Where weights live:
- **Colab:** Google Drive (`/content/drive/MyDrive/lipsync/checkpoints/`), downloaded once and reused.
- **GPU server:** this folder, or a mounted volume.

`LICENSES.md` (created in Stage 4) will record, for every weight file: its source URL, version, licence text or link, SHA-256, and any use restrictions. Workers check the SHA-256 before loading.
