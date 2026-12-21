# Per-model GPU environments

Each model adapter gets its own isolated environment. For MuseTalk, `lipsync_ai.colab.setup_musetalk` builds it: Python 3.10, `torch==2.0.1`/`torchvision==0.15.2`/`torchaudio==2.0.2` (cu118), MuseTalk's own `requirements.txt` at the recorded commit, `mmengine`, `mmcv==2.0.1`, `mmdet==3.1.0`, `mmpose==1.1.0`, and `demucs==4.0.1`. These files are installed **only** on GPU machines (Colab or a GPU server), never in the backend's environment.

Why separate files: model dependencies often conflict with each other. MuseTalk pins PyTorch 2.0.1 with cu118 plus mmcv and mmpose, while other models need different PyTorch and CUDA versions.
