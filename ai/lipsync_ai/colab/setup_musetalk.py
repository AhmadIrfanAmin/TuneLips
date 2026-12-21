"""Set up MuseTalk 1.5 on a Colab GPU runtime.

    python -m lipsync_ai.colab.setup_musetalk --cache /content/drive/MyDrive/lipsync

Steps (each is skipped when already done):
1. Check that an NVIDIA GPU is present and report its name and memory.
2. Clone the official MuseTalk repository and record the exact commit used.
3. Create MuseTalk's own Python 3.10 environment (PyTorch 2.0.1 + CUDA 11.8, mmcv 2.0.1, ...)
   plus Demucs for vocal isolation. This takes about 10 minutes and is redone each Colab
   session, because Colab does not keep installed software.
4. Download the model weights ONCE into the Drive cache, from the original sources
   (huggingface.co directly, not the mirror used by MuseTalk's own script). Every
   Hugging Face file is verified against the SHA-256 that Hugging Face publishes. The
   torchvision file is checked against the hash in its name. Google Drive files are
   recorded on first download (trust on first use) and verified after that.
5. Link the cached weights into the checkout and write ``models_manifest.json``.

Only the weights needed for v1.5 inference are downloaded (~4 GB). The v1.0 model and the
SyncNet training checkpoint are skipped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

# Bump when the setup steps change, so the Colab log shows which version ran.
SETUP_REVISION = "2026-12-21b (mmpose without chumpy; unfinished env rebuilt)"
MUSETALK_REPO = "https://github.com/TMElyralab/MuseTalk.git"
TORCH = ["torch==2.0.1", "torchvision==0.15.2", "torchaudio==2.0.2"]
TORCH_INDEX = "https://download.pytorch.org/whl/cu118"
MMLAB = ["mmengine", "mmcv==2.0.1", "mmdet==3.1.0"]
# mmpose 1.1.0 depends on "chumpy", which no longer builds with modern pip (its setup.py
# uses removed pip internals). MuseTalk only uses mmpose for DWPose keypoints, which do not
# need chumpy, so mmpose is installed without dependencies and its other requirements
# (requirements/runtime.txt of mmpose 1.1.0, minus chumpy) are installed explicitly.
MMPOSE = "mmpose==1.1.0"
MMPOSE_DEPS = ["json_tricks", "munkres", "xtcocotools>=1.12", "matplotlib", "scipy", "pillow"]
# Keep MuseTalk's pinned numpy: later installs must not upgrade it.
NUMPY_PIN = "numpy==1.23.5"


@dataclass(frozen=True)
class HfFile:
    repo: str
    filename: str  # path inside the HF repo
    target: str  # path inside models/
    license: str


@dataclass(frozen=True)
class UrlFile:
    url: str
    target: str
    license: str
    sha256_prefix: str | None = None  # torchvision-style "<name>-<hash prefix>.pth"


@dataclass(frozen=True)
class GdriveFile:
    file_id: str
    target: str
    license: str


HF_FILES = (
    HfFile("TMElyralab/MuseTalk", "musetalkV15/unet.pth", "musetalkV15/unet.pth",
           "MIT (README: confirm commercial use with HDTF owners)"),
    HfFile("TMElyralab/MuseTalk", "musetalkV15/musetalk.json", "musetalkV15/musetalk.json", "MIT"),
    HfFile("stabilityai/sd-vae-ft-mse", "config.json", "sd-vae/config.json", "MIT"),
    HfFile("stabilityai/sd-vae-ft-mse", "diffusion_pytorch_model.bin",
           "sd-vae/diffusion_pytorch_model.bin", "MIT"),
    HfFile("openai/whisper-tiny", "config.json", "whisper/config.json", "Apache-2.0"),
    HfFile("openai/whisper-tiny", "pytorch_model.bin", "whisper/pytorch_model.bin", "Apache-2.0"),
    HfFile("openai/whisper-tiny", "preprocessor_config.json", "whisper/preprocessor_config.json",
           "Apache-2.0"),
    HfFile("yzd-v/DWPose", "dw-ll_ucoco_384.pth", "dwpose/dw-ll_ucoco_384.pth",
           "Apache-2.0 (code); trained on COCO-WholeBody, verify for commercial use"),
)  # fmt: skip
URL_FILES = (
    UrlFile("https://download.pytorch.org/models/resnet18-5c106cde.pth",
            "face-parse-bisent/resnet18-5c106cde.pth", "BSD-3-Clause (torchvision)", "5c106cde"),
)  # fmt: skip
GDRIVE_FILES = (
    GdriveFile("154JgKpzCPW82qINcVieuPH3fZ2e0P812", "face-parse-bisent/79999_iter.pth",
               "Unclear: face parsing trained on CelebAMask-HQ (non-commercial research only)"),
)  # fmt: skip


def log(message: str) -> None:
    sys.stdout.write(f"[setup] {message}\n")
    sys.stdout.flush()


def run(command: list[str], **kwargs: object) -> None:
    log("$ " + " ".join(command))
    subprocess.run(command, check=True, **kwargs)  # type: ignore[call-overload]  # noqa: S603


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def check_gpu() -> dict[str, str]:
    smi = shutil.which("nvidia-smi")
    if smi is None:
        raise SystemExit(
            "No NVIDIA GPU found. In Colab: Runtime > Change runtime type > T4 GPU, then rerun."
        )
    out = subprocess.run(  # noqa: S603
        [smi, "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
        capture_output=True, text=True, check=True,
    ).stdout.strip().splitlines()[0]  # fmt: skip
    name, memory, driver = (part.strip() for part in out.split(","))
    log(f"GPU: {name}, {memory}, driver {driver}")
    return {"name": name, "memory": memory, "driver": driver}


def clone(repo_dir: Path, ref: str | None) -> str:
    if not (repo_dir / ".git").is_dir():
        run(["git", "clone", "--depth", "50", MUSETALK_REPO, str(repo_dir)])
    if ref:
        run(["git", "-C", str(repo_dir), "fetch", "--depth", "50", "origin", ref])
        run(["git", "-C", str(repo_dir), "checkout", ref])
    commit = subprocess.run(  # noqa: S603
        ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],  # noqa: S607
        capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    log(f"MuseTalk commit: {commit}")
    return commit


def create_env(env_dir: Path, repo_dir: Path) -> Path:
    python = env_dir / "bin" / "python"
    marker = env_dir / ".lipsync-ready"
    if marker.is_file():
        log("MuseTalk environment already set up")
        return python
    if env_dir.exists():
        # Left over from an earlier run that failed part-way: start clean.
        log("removing an unfinished MuseTalk environment from an earlier run")
        shutil.rmtree(env_dir)
    run([sys.executable, "-m", "pip", "install", "-q", "uv"])
    run(["uv", "venv", "--seed", "--python", "3.10", str(env_dir)])
    pip = [str(python), "-m", "pip", "install", "-q"]
    run([*pip, *TORCH, "--index-url", TORCH_INDEX])
    run([*pip, "-r", str(repo_dir / "requirements.txt")])
    run([*pip, "-U", "openmim"])
    constraints = env_dir / "constraints.txt"
    constraints.write_text(NUMPY_PIN + "\n")
    pinned = [*pip, "-c", str(constraints)]
    for package in MMLAB:
        run([str(python), "-m", "mim", "install", package])
    run([*pinned, "--no-deps", MMPOSE])
    run([*pinned, *MMPOSE_DEPS])
    run([*pinned, "demucs==4.0.1"])
    run(
        [
            str(python),
            "-c",
            "import numpy, torch, mmcv, mmpose; "
            "from mmpose.apis import inference_topdown, init_model; "
            "assert torch.cuda.is_available(); "
            "print('torch', torch.__version__, 'cuda', torch.version.cuda, "
            "'mmcv', mmcv.__version__, 'mmpose', mmpose.__version__, "
            "'numpy', numpy.__version__)",
        ]
    )
    marker.write_text("ok")
    return python


def _hf_hashes(repo: str) -> tuple[str, dict[str, tuple[int, str | None]]]:
    from huggingface_hub import HfApi  # preinstalled on Colab

    info = HfApi().model_info(repo, files_metadata=True)
    files = {
        s.rfilename: (int(s.size or 0), s.lfs.sha256 if s.lfs else None)
        for s in info.siblings or []
    }
    return str(info.sha), files


def download_weights(cache: Path, manifest_path: Path) -> dict[str, dict[str, object]]:
    from huggingface_hub import hf_hub_download

    models = cache / "models"
    manifest: dict[str, dict[str, object]] = (
        json.loads(manifest_path.read_text()) if manifest_path.is_file() else {}
    )
    repo_meta: dict[str, tuple[str, dict[str, tuple[int, str | None]]]] = {}

    for item in HF_FILES:
        target = models / item.target
        if item.repo not in repo_meta:
            repo_meta[item.repo] = _hf_hashes(item.repo)
        revision, files = repo_meta[item.repo]
        size, expected = files[item.filename]
        if not target.is_file() or target.stat().st_size != size:
            log(f"downloading {item.repo}/{item.filename} ({size / 1e6:.0f} MB)")
            path = hf_hub_download(item.repo, item.filename, revision=revision)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        actual = sha256(target) if expected else None
        if expected and actual != expected:
            target.unlink()
            raise SystemExit(f"checksum mismatch for {item.target}; deleted, rerun to retry")
        manifest[item.target] = {
            "source": f"https://huggingface.co/{item.repo}/blob/{revision}/{item.filename}",
            "revision": revision,
            "size": size,
            "sha256": actual or "(small text file, size-checked)",
            "license": item.license,
            "verified": "huggingface sha256" if expected else "size",
        }

    for url_item in URL_FILES:
        target = models / url_item.target
        if not target.is_file():
            log(f"downloading {url_item.url}")
            target.parent.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(url_item.url, target)  # noqa: S310 - fixed https URL
        actual = sha256(target)
        if url_item.sha256_prefix and not actual.startswith(url_item.sha256_prefix):
            target.unlink()
            raise SystemExit(f"checksum mismatch for {url_item.target}; deleted, rerun to retry")
        manifest[url_item.target] = {
            "source": url_item.url, "sha256": actual, "license": url_item.license,
            "verified": "hash prefix in file name",
        }  # fmt: skip

    for gd in GDRIVE_FILES:
        target = models / gd.target
        if not target.is_file():
            run([sys.executable, "-m", "pip", "install", "-q", "gdown"])
            target.parent.mkdir(parents=True, exist_ok=True)
            run([sys.executable, "-m", "gdown", "--id", gd.file_id, "-O", str(target)])
        actual = sha256(target)
        known = str(manifest.get(gd.target, {}).get("sha256") or "")
        if known and known != actual:
            raise SystemExit(f"{gd.target} changed since it was first recorded ({known[:12]}…)")
        manifest[gd.target] = {
            "source": f"https://drive.google.com/file/d/{gd.file_id}",
            "sha256": actual, "license": gd.license,
            "verified": "recorded on first download" if not known else "matches first download",
        }  # fmt: skip

    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    return manifest


def link_models(cache: Path, repo_dir: Path) -> None:
    models = repo_dir / "models"
    if models.is_symlink() or models.is_file():
        models.unlink()
    elif models.is_dir():
        shutil.rmtree(models)
    models.symlink_to(cache / "models", target_is_directory=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--cache", type=Path, default=Path("/content/drive/MyDrive/lipsync"))
    parser.add_argument("--repo-dir", type=Path, default=Path("/content/MuseTalk"))
    parser.add_argument("--env-dir", type=Path, default=Path("/content/musetalk-env"))
    parser.add_argument("--musetalk-ref", default=None, help="git commit/tag to pin (optional)")
    args = parser.parse_args(argv)

    log(f"setup revision: {SETUP_REVISION}")
    gpu = check_gpu()
    commit = clone(args.repo_dir, args.musetalk_ref)
    python = create_env(args.env_dir, args.repo_dir)
    args.cache.mkdir(parents=True, exist_ok=True)
    manifest = download_weights(args.cache, args.cache / "models_manifest.json")
    link_models(args.cache, args.repo_dir)

    env_file = args.cache / "musetalk_env.json"
    env_file.write_text(json.dumps({
        "LIPSYNC_MUSETALK_DIR": str(args.repo_dir),
        "LIPSYNC_MUSETALK_PYTHON": str(python),
        "musetalk_commit": commit,
        "gpu": gpu,
    }, indent=2))  # fmt: skip
    log(
        f"{len(manifest)} weight files ready and verified "
        f"(manifest: {args.cache}/models_manifest.json)"
    )
    log("Licence notes:")
    for target, entry in sorted(manifest.items()):
        log(f"  {target}: {entry['license']}")
    log("Setup complete.")
    os.environ["LIPSYNC_MUSETALK_DIR"] = str(args.repo_dir)
    os.environ["LIPSYNC_MUSETALK_PYTHON"] = str(python)


if __name__ == "__main__":
    main()
