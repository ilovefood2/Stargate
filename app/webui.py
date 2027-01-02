"""Serve bundled Mac assets and a user-owned local inspiration library."""
from functools import lru_cache
from pathlib import Path
from pipeline import RUNTIME

UI = Path(__file__).with_name("ui")
SCRIPTS = ("language.js", "media_views.js", "workbench.js", "model_settings.js", "model_scan.js", "image_studio.js", "duration.js", "longform.js", "takes.js", "materials.js", "swap.js", "refmods.js", "finishing.js", "scale.js", "advanced.js", "assistant.js", "storyboard_retarget.js", "storyboard.js", "workspace.js", "reference_face.js", "composer.js", "draft.js", "ssh_gpu.js", "tela.js", "cloud.js", "cloud_compare.js", "skills.js", "assistant_control.js", "assistant_media.js", "glimmer.js", "director_controls.js", "director_generation.js", "director_plan.js", "director_series.js", "director.js", "render_plan.js", "magi.js", "video_models.js", "precision.js", "inspiration.js", "task_manager.js", "work_manager.js", "workbench_ux.js", "preset.js", "start.js")
MODEL_LICENSE_FILES={"model-license-h3-image.txt":"MiniMax-H3-Image-Community.txt","model-license-wan.txt":"Wan2.1-Apache-2.0.txt","model-license-ltx.txt":"LTX-Video-2B-v0.9-RAIL-M.txt","model-license-ltx25.txt":"LTX-2.x-Community.txt","model-license-sulphur.txt":"MiniMax-H3-Community.txt","model-license-hunyuan.txt":"Tencent-HunyuanVideo-Community.txt"}
PUBLIC = {"index.html", "style.css", "materials.css", "model_scan.css", "swap.css", "reference_face.css", "storyboard.css", "director.css", "magi.css", "video_models.css", "finishing.css", "task_manager.css", "workbench_ux.css", "logo.svg", "prompt-library.json"}


@lru_cache(maxsize=1)
def script():
    # Only bundle-owned translations are executable. Never load them from the media library.
    catalog = (UI / "en.json").read_bytes()
    return b"const studioEnglish = " + catalog + b";\n" + b"\n;\n".join(
        (UI / name).read_bytes() for name in SCRIPTS
    )


def page(path):
    if path == "app.js":
        return script()
    if path in MODEL_LICENSE_FILES:
        return (UI.parent/"model_notices"/MODEL_LICENSE_FILES[path]).read_bytes()
    if path not in PUBLIC:
        raise FileNotFoundError(path)
    if path == "prompt-library.json":
        custom = RUNTIME / "ui" / path
        if custom.is_file() and not custom.is_symlink() and custom.stat().st_size < 8 * 1024**2:
            return custom.read_bytes()
    return (UI / path).read_bytes()
