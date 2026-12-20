# -*- coding: utf-8 -*-
r"""
VOSR2 透明底 PNG 一键放大  —— 内嵌 Python 主体

原理
----
VOSR2Tool 在代码层面就丢弃 alpha（推理前 img.convert("RGB")，保存时也明写
"不支持透明，先合成到白底"）。所以唯一出路是把 alpha 拆到工具外面自己管：

    RGBA --拆分--> [填色后的 RGB]  --模型-->  [放大后的 RGB]  --合成--> RGBA
                      [alpha]      --LANCZOS-->  [放大后的 alpha]

透明区不能留白（模型会把白背景当真实背景 -> 白边 + 彩带），
要用主体自己的边缘色平滑外推填上。
"""

from __future__ import annotations

import argparse
import json, hashlib, uuid
import math
import shutil
import sys
import time
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import numpy as np
import tempfile
from collections import Counter
from contextlib import contextmanager
from PIL import ImageOps
from PIL import Image, ImageFilter, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parent))

# 图形界面需要（embeddable Python 里都是标准库，无需额外安装）
import threading
import gc
import os

V_IMPORT_ERROR = None
try:
    import vosr2_standalone as V
except BaseException as _e:
    V = None
    V_IMPORT_ERROR = f"{type(_e).__name__}: {_e}"


# ===========================================================================
#  配置区  ——  双击运行时就用这里的默认值；也可以在命令行覆盖，例如
#              一键放大.bat -u 2
#              一键放大.bat --force
# ===========================================================================
# ===========================================================================
#  配置区  ——  双击运行时用这里的默认值；也可以用命令行覆盖，例如
#              一键放大.bat -u 2
#              一键放大.bat --force
# ===========================================================================
CFG = dict(
    # ---- 文件夹（相对本 .bat 所在目录）----
    #   input_dir  图片放这里。留空 = 直接用本 .bat 所在的文件夹。
    #              设了但该文件夹不存在时，会自动退回本 .bat 所在文件夹，
    #              所以把 bat 单独复制到别处用也不会出问题。
    #   output_dir 结果放这里。留空 = 放在图片文件夹里的 vosr2_output。
    input_dir        = "vosr2_input",
    output_dir       = "vosr2_output",

    upscale          = 4,          # 放大倍数
    tile_overlap     = 64,         # DiT 分块重叠
    vae_tile_overlap = 128,        # VAE 分块重叠
    dtype            = "auto",     # auto / bf16 / fp16 / fp32

    # ★★ 分块大小怎么定 —— low_vram 决定取值方式
    #    "auto"  = 自动检测显存容量，按下表选（推荐，默认）
    #    True    = 强制小分块（最省显存，适合 8GB 及以下）
    #    False   = 用下面手写的 tile_size / vae_tile
    #
    #    auto 的对照表（显存总量 -> DiT 分块 / VAE 分块）：
    #        ≤ 6 GB   ->  256 / 384
    #        ≤ 9 GB   ->  384 / 512     ← 8GB 卡走这一档
    #        其它     ->  512 / 1024    ← 12GB 及以上
    #
    #    要手动覆盖，就把它改成 False，再改下面的两个数字：
    #        tile_size = 256, vae_tile = 384    （最省，但更慢）
    low_vram         = "auto",
    tile_size        = 512,        # DiT 分块（low_vram=False 时才生效）
    vae_tile         = 1024,       # VAE 分块（low_vram=False 时才生效）

    # ★ 潜空间噪声尺度 —— 1.0 是官方契约，也是 VOSR2Tool 的真实行为
    #   官方 loader.py:  return z - u        z 为单位方差噪声
    #   探针实测工具引擎：同样生成单位方差 z（seed 42），逐位相同
    #   注：早期移植里 Attention 有个笔误 self.k_norm(q)（应为 k），
    #      导致 k 未归一化、DiT 输出错误；那时把这里设成 0 只是掩盖症状。
    #      笔误已修复，36 个 block 与工具逐位一致，故此处恢复为 1.0。
    noise_scale      = 1.0,

    align            = "wavelet",  # 色彩对齐：wavelet / adain / nofix

    # 输出格式：png / webp / jpeg / same（same = 与原图格式相同）
    #   png  —— 无损，支持透明（默认）
    #   webp —— 有损，支持透明，体积通常只有 PNG 的 1/5
    #   jpeg —— 有损，不支持透明；透明区域会铺成 jpeg_bg 的底色
    out_format       = "png",
    jpeg_quality     = 95,         # 1-100
    webp_quality     = 95,         # 1-100
    jpeg_bg          = "white",    # jpeg 底色：white / black
    seed             = 42,         # 随机种子

    fill             = "blur",     # 透明区填色：blur（推荐）/ flat / none
    fill_radius      = 48,         # blur 模式的扩散半径（像素）
    mask_mode        = "lanczos",  # 蒙版插值：lanczos（推荐）/ bicubic / nearest
    mask_blur        = 2.0,        # 蒙版放大后补的羽化半径
    mask_erode       = 0,          # 蒙版向内收缩像素数，用来切掉浅色描边

    skip_exist       = True,       # 输出已存在就跳过（可重复运行）
    keep_temp        = False,      # 保留中间文件（排查问题时打开）
    preview          = True,       # 生成预览图

    # 图形界面跑完一张任务后是否保留模型。
    #   False（默认）—— 跑完立刻释放约 4 GB 内存；下次点开始要重新载入（约 10 秒）
    #   True          —— 常驻，连续跑更快，但内存会一直占着直到关掉窗口
    keep_loaded      = False,

    # ★ 每次启动先清掉上次的派生文件：_预览\、_日志.txt、_工作文件\
    #   已经输出好的 _xN.png 成品一个都不动。
    #   如果 _日志.txt 被记事本等程序占着删不掉，会自动跳过（稍后覆盖）。
    clean_output     = True,

    # ★ 启动前清理其它程序占着的内存（同各类启动器的「内存清理」按钮）
    #   原理：对其它进程调用 EmptyWorkingSet，把它们暂时用不到的物理页挤到备用列表。
    #   代价：切回那些程序时会稍微卡一下；数据不会丢。系统进程会被跳过。
    trim_memory      = True,
)
# ===========================================================================

# ===========================================================================


OUT_DIR_NAME = "vosr2_output"
WORK_DIR_NAME = "_工作文件"
PREVIEW_DIR_NAME = "_预览"
LOG_NAME = "_日志.txt"

# 输入/输出格式：PNG / JPEG / WebP
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
OUT_EXTS = {"png": ".png", "webp": ".webp", "jpeg": ".jpg"}

# 扫描时要排除的自家产物后缀（含 webp/jpg），免得被当成输入再放大
EXCLUDE_SUFFIXES = tuple(
    [f"_x{n}{e}" for n in (1, 2, 3, 4) for e in (".png", ".webp", ".jpg")]
    + [".rgb.png", ".alpha.png", "_preview.png", "_预览.png"]
)


import re

EXTRAS = dict(oom_retry=True, crop_alpha=False, crop_margin=32, recursive=False,
              c_recursive=False, monitor=False, size_mode="scale", width=2048,
              height=2048, long_edge=4096, template="{name}_x{scale}", avoid=False,
              c_avoid=False)


def target_size(size, cfg):
    w, h = size
    mode = cfg.get("size_mode", "scale")
    if mode == "scale":
        return w * cfg["upscale"], h * cfg["upscale"]
    if mode == "exact":
        dims = cfg["width"], cfg["height"]
    else:
        factor = {"long": cfg["long_edge"] / max(w,h),
                  "width": cfg["width"] / w, "height": cfg["height"] / h}[mode]
        dims = max(1, round(w*factor)), max(1, round(h*factor))
    if max(dims) > 65535 or dims[0]*dims[1] > 200_000_000:
        raise ValueError("指定输出尺寸过大，请降低目标尺寸")
    return dims


def named_output(p, cfg):
    template = cfg.get("template") or EXTRAS["template"]
    mode = cfg.get("size_mode","scale")
    if mode != "scale" and template == EXTRAS["template"]:
        template = "{name}_{w}x{h}"
    fields = {"name":p.stem, "ext":p.suffix[1:].lower(), "scale":str(cfg["upscale"])}
    if "{w}" in template or "{h}" in template:
        try:
            with Image.open(p) as im:
                size = im.size[::-1] if im.getexif().get(274,1) in (5,6,7,8) else im.size
                w,h = target_size(size,cfg)
            fields.update(w=str(w),h=str(h))
        except (OSError, ValueError, SyntaxError):
            cfg.setdefault("_unknown_size",set()).add(p)
            return p.stem + "_invalid" + out_ext_for(cfg,p)
    stem = re.sub(r"\{(\w+)\}",lambda m:fields[m[1]],template)
    if not stem.strip(" .") or stem.endswith((" ",".")) or Path(stem).is_reserved():
        raise ValueError("命名规则生成了无效文件名")
    if cfg.get("backend")=="dat2": stem += "_DAT2"
    return stem + out_ext_for(cfg,p)


def options(data):
    x = {k:data.get(k,v) for k,v in EXTRAS.items()}
    for k,v in EXTRAS.items():
        if type(x[k]) is not type(v):
            raise ValueError("参数类型不正确：" + k)
    if x["size_mode"] not in ("scale","long","width","height","exact"):
        raise ValueError("请选择输出尺寸模式")
    if not all(1 <= x[k] <= 65535 for k in ("width","height","long_edge")):
        raise ValueError("尺寸范围为 1–65535 px")
    if not 0 <= x["crop_margin"] <= 512:
        raise ValueError("安全边距范围为 0–512 px")
    template = x["template"].strip() or EXTRAS["template"]
    literal = re.sub(r"\{(name|ext|scale|w|h)\}", "",template)
    if re.search(r'[<>:"/\\|?*{}\x00-\x1f]',literal) or len(template)>160:
        raise ValueError("命名仅允许文件名及 {name} {ext} {scale} {w} {h}，不能含路径")
    x["template"] = template
    return x


def scan_tree(folder, out, compress, recursive):
    folder, out = folder.resolve(), out.resolve()
    if recursive and folder == out:
        raise ValueError("递归处理需要独立的输出目录")
    blocked = {PREVIEW_DIR_NAME, WORK_DIR_NAME, UPLOAD_DIR_NAME, "_压缩", OUT_DIR_NAME}
    suffixes = COMPRESS_SUFFIXES if compress else IMAGE_SUFFIXES
    for current, dirs, files in os.walk(folder):
        here = Path(current)
        dirs[:] = sorted(n for n in dirs if recursive and n not in blocked
                         and not n.startswith(".ak-") and (here/n).resolve() != out
                         and (here/n).resolve() == here/n)
        for name in sorted(files):
            p = here/name
            if p.suffix.lower() not in suffixes or not p.is_file():
                continue
            if not compress and name.lower().endswith(EXCLUDE_SUFFIXES):
                continue
            yield p, out / here.relative_to(folder), False


def avoid_existing(mapping):
    reserved = {dst.resolve() for dst in mapping.values()}
    for p,dst in mapping.items():
        if not dst.exists():
            continue
        n = 1
        while True:
            new = dst.with_name(f"{dst.stem}_{n}{dst.suffix}")
            if not new.exists() and new.resolve() not in reserved:
                reserved.add(new.resolve())
                mapping[p] = new
                break
            n += 1


def infer_canvas(rgb, alpha, cfg, pipeline, models, hook, log, checkpoint):
    w,h = rgb.size
    target = target_size(rgb.size,cfg)
    scale = cfg["upscale"]
    box = (0,0,w,h)
    if alpha is not None and cfg.get("crop_alpha"):
        bounds = alpha.getbbox()
        if bounds is None:
            log("    全透明图，保留空画布")
            return Image.new("RGB",target)
        pad = cfg.get("crop_margin",32)
        x,y,r,b = bounds
        # 极小裁区会使模型的反射填充失败，至少保留 64px。
        def span(lo,hi,limit):
            length = min(limit,max(64,hi-lo+2*pad))
            start = max(0,min(limit-length,(lo+hi-length)//2))
            return start,start+length
        x,r = span(x,r,w)
        y,b = span(y,b,h)
        box = (x,y,r,b)
    cropped = box != (0,0,w,h)
    if cropped:
        log(f"    透明裁剪 {w}×{h} → {box[2]-box[0]}×{box[3]-box[1]}，完成后还原画布")
    patch = rgb.crop(box) if cropped else rgb
    try:
        result = infer_one_pil(patch,cfg,pipeline,models,hook,log,checkpoint)
    finally:
        if cropped:
            patch.close()
    checkpoint()
    if cropped:
        # 按整数倍率原位拼回；用边缘颜色扩展裁区，防止透明边缘出现黑线。
        x,y,r,b = box
        canvas = Image.new("RGB",(w*scale,h*scale))
        left,top = x*scale,y*scale
        right,bottom = r*scale,b*scale
        canvas.paste(result,(left,top))
        pw,ph = result.size
        for start,end,col in ((0,left,0),(right,canvas.width,pw-1)):
            if end>start:
                canvas.paste(result.crop((col,0,col+1,ph)).resize((end-start,ph)),(start,top))
        for start,end,row in ((0,top,top),(bottom,canvas.height,bottom-1)):
            if end>start:
                canvas.paste(canvas.crop((0,row,canvas.width,row+1)).resize((canvas.width,end-start)),(0,start))
        result.close()
        result = canvas
    if result.size != target:
        resized = result.resize(target,Image.LANCZOS)
        result.close()
        result = resized
    return result


def wait_if_paused(gui):
    while gui.paused and not gui.cancel_flag:
        gui.at_pause = True
        time.sleep(0.12)
    gui.at_pause = False
    if gui.cancel_flag:
        raise KeyboardInterrupt


# 单批次清单 + 每张图片的追加记录。重启时忽略中断产生的不完整末行。
class BatchRecord:
    def __init__(self, path):
        self.path = path
        self.items = {}
        self.meta = {}
        if path and path.is_file():
            with path.open("rb") as f:
                self.meta = json.loads(f.readline())
                self.items = self.meta.pop("items")
                for line in f:
                    if not line.endswith(b"\n"):
                        break
                    src,status = json.loads(line)
                    self.items[src][2] = status

    def counts(self):
        counts = Counter(v[2] for v in self.items.values())
        return dict(pending=counts["pending"],failed=counts["failed"])

    def start(self, pairs, outputs, data, unknown):
        self.items = {str(p):[str(outputs[p]),drop,"pending"] for p,_,drop in pairs}
        self.save(data,unknown)

    def save(self,data,unknown):
        if self.path:
            with tempfile.NamedTemporaryFile(dir=self.path.parent,delete=False) as f:
                tmp = Path(f.name)
                f.write(json.dumps(dict(data=data,items=self.items,unknown=list(map(str,unknown))),ensure_ascii=False).encode()+b"\n")
                f.flush()
                os.fsync(f.fileno())
            tmp.replace(self.path)

    def mark(self,p,status):
        if not self.path:
            return
        with self.path.open("ab") as f:
            f.write(json.dumps([str(p),status],ensure_ascii=False).encode()+b"\n")
            f.flush()
            os.fsync(f.fileno())

    def restore(self, action):
        pairs,outputs = [],{}
        for name,(dest,drop,status) in self.items.items():
            if status == ("failed" if action == "retry" else "pending"):
                p,dst = Path(name),Path(dest)
                pairs.append((p,dst.parent,drop))
                outputs[p] = dst
        return pairs,outputs


def batch_plan(cfg,pairs,compress=False):
    record = BatchRecord(cfg.get("_record") if cfg.get("_action") else None)
    record.path = cfg.get("_record")
    cfg["_unknown_size"] = set()
    if cfg.get("_action"):
        pairs,outputs = record.restore(cfg["_action"])
        unknown = set(map(Path,record.meta.get("unknown",[])))
        reserved = {Path(name).resolve() for name in record.items}
        reserved.update(Path(row[0]).resolve() for row in record.items.values())
        for p in unknown.intersection(outputs):
            dst = outputs[p].parent / named_output(p,cfg)
            if p in cfg["_unknown_size"]:
                continue
            unknown.discard(p)
            trial = dst
            n = 1
            while trial.resolve() in reserved or (cfg.get("avoid") and trial.exists()):
                trial = dst.with_name(f"{dst.stem}_{n}{dst.suffix}")
                n += 1
            outputs[p] = trial
            record.items[str(p)][0] = str(trial)
            reserved.add(trial.resolve())
        record.save(record.meta["data"],unknown)
    else:
        outputs = plan_outputs(pairs,fmt=cfg["fmt"]) if compress else plan_outputs(pairs,cfg)
        if cfg.get("c_avoid" if compress else "avoid"):
            avoid_existing(outputs)
        if pairs:
            record.start(pairs,outputs,cfg.get("_settings",{}),cfg["_unknown_size"])
    return record,pairs,outputs


def resource_text():
    info = []
    for name,(total,free) in (("显存",vram_info()),("内存",mem_info_gb())):
        if total and free is not None:
            info.append(f"{name} {total-free:.1f} / {total:.1f} GB · {100*(total-free)/total:.0f}%")
    return "    |    ".join(info) or "暂时无法读取资源占用"


def out_ext(cfg: dict) -> str:
    """当前配置对应的输出扩展名。"""
    return OUT_EXTS.get(str(cfg.get("out_format", "png")).lower(), ".png")


def out_ext_for(cfg: dict, src: Path = None) -> str:
    """按源文件决定输出扩展名（支持 out_format="same"）。"""
    fmt = str(cfg.get("out_format", "png")).lower()
    if fmt == "same" and src is not None:
        s = src.suffix.lower()
        if s in (".jpg", ".jpeg"):
            return ".jpg"
        if s == ".webp":
            return ".webp"
        return ".png"
    return OUT_EXTS.get(fmt, ".png")


def compression_suffix(src, fmt):
    fmt = str(fmt or "same").lower()
    if fmt == "same":
        fmt = src.suffix.lower().lstrip(".")
    return {"jpeg": ".jpg", "jpg": ".jpg", "webp": ".webp"}.get(fmt, ".png")


def plan_outputs(pairs, cfg=None, fmt=None):
    """预留整个批次的路径，同名时标注源格式，避免覆盖另一张输入或输出。"""
    wanted = {}
    for p, folder, _ in pairs:
        if cfg is None:
            dst = folder / (p.stem + compression_suffix(p, fmt))
        else:
            dst = folder / named_output(p, cfg)
        wanted[p] = dst
    counts = Counter(d.resolve() for d in wanted.values())
    sources = {p.resolve() for p in wanted}
    reserved = sources | set(counts)
    for p, dst in wanted.items():
        key = dst.resolve()
        if counts[key] == 1 and key not in sources:
            continue
        stem = f"{p.stem}_{p.suffix[1:].lower()}"
        tail = dst.name[len(p.stem):]
        if not dst.name.startswith(p.stem):
            stem, tail = dst.stem + "_" + p.suffix[1:].lower(), dst.suffix
        candidate = dst.with_name(stem + tail)
        n = 1
        while candidate.resolve() in reserved:
            candidate = dst.with_name(f"{stem}_{n}{tail}")
            n += 1
        reserved.add(candidate.resolve())
        wanted[p] = candidate
    return wanted


def check_image(path):
    with Image.open(path) as im:
        im.verify()
    # verify 对部分格式只检查文件头，必须实际解码。
    with Image.open(path) as im:
        im.load()


def can_skip(dst, max_mb=0):
    if not dst.is_file():
        return False
    try:
        if max_mb and dst.stat().st_size > float(max_mb) * 1024**2:
            return False
        check_image(dst)
        return True
    except Exception:
        return False


def should_skip_upscale(source, destination, cfg):
    return (cfg["skip_exist"] and not cfg.get("force")
            and source not in cfg.get("_unknown_size", ())
            and can_skip(destination, cfg.get("max_mb")))


@contextmanager
def atomic_image(dst):
    """同目录暂存，验证后才替换旧结果。保留后缀供编码器判断格式。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent, prefix=".ak-") as staging:
        tmp = Path(staging) / ("result" + dst.suffix)
        yield tmp
        check_image(tmp)
        tmp.replace(dst)


_upload_lock = threading.Lock()


def receive_drop(stream, folder, name, length):
    with tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as f:
        tmp = Path(f.name)
    try:
        with tmp.open("wb") as fh:
            while length:
                buf = stream.read(min(length, 1 << 20))
                if not buf:
                    raise EOFError("上传中断")
                fh.write(buf)
                length -= len(buf)
        with _upload_lock:
            dest = folder / name
            k = 1
            while dest.exists():
                dest = folder / f"{Path(name).stem}_{k}{Path(name).suffix}"
                k += 1
            tmp.rename(dest)
            return dest
    finally:
        tmp.unlink(missing_ok=True)



def iter_images(folder: Path):
    """列出文件夹里所有支持的图片（跳过本程序自己的产物）。"""
    for p in sorted(folder.iterdir()):
        if not p.is_file() or p.suffix.lower() not in IMAGE_SUFFIXES:
            continue
        if any(p.name.lower().endswith(s) for s in EXCLUDE_SUFFIXES):
            continue
        yield p


# ---------------------------------------------------------------------------
#  权重定位
# ---------------------------------------------------------------------------
# 权重根目录下应有这 5 个文件（与 VOSR2Tool 的 ckpts 布局一致，可直接拷贝）：
#     VOSR2/args.json
#     VOSR2/checkpoints/ema_model.safetensors
#     Qwen-Image-vae-2d/config.json
#     Qwen-Image-vae-2d/diffusion_pytorch_model.safetensors
#     torch_cache/checkpoints/dinov2_vitl14_pretrain.pth
REQUIRED_REL = (
    ("VOSR2", "args.json"),
    ("VOSR2", "checkpoints", "ema_model.safetensors"),
    ("Qwen-Image-vae-2d", "config.json"),
    ("Qwen-Image-vae-2d", "diffusion_pytorch_model.safetensors"),
    ("torch_cache", "checkpoints", "dinov2_vitl14_pretrain.pth"),
)


def required_files(root: Path) -> list:
    return [root.joinpath(*parts) for parts in REQUIRED_REL]


def find_models_root(bat_dir: Path):
    """按 5 级优先级找权重根目录。"""
    import os
    cands = []

    env = os.environ.get("VOSR2_MODELS")
    if env:
        cands.append(Path(env))

    txt = bat_dir / "vosr2_models.txt"
    if txt.is_file():
        try:
            line = txt.read_text(encoding="utf-8").strip().splitlines()[0].strip()
            if line:
                p = Path(line)
                cands.append(p if p.is_absolute() else (bat_dir / p))
        except Exception:
            pass

    cands.append(bat_dir / "models")
    cands.append(bat_dir / "ckpts")
    # 上一层：把「一键放大.bat」放在图片子文件夹里、而 python/ 和 models/ 在
    # 部署根目录时，这种布局才找得到（打整个文件夹拷到别的电脑就是这种情况）。
    cands.append(bat_dir.parent / "models")
    cands.append(bat_dir.parent / "ckpts")
    cands.append(Path(r"E:\VOSR2Tool\VOSR2Tool\models\preset\ckpts"))

    for c in cands:
        try:
            if (c / "VOSR2" / "args.json").is_file():
                return c
        except Exception:
            continue
    return None


# ---------------------------------------------------------------------------
#  图像处理
# ---------------------------------------------------------------------------
def load_rgba(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(ImageOps.exif_transpose(im).convert("RGBA"))


def alpha_info(arr: np.ndarray) -> tuple[bool, int, int]:
    a = arr[:, :, 3]
    n_zero = int((a == 0).sum())
    n_semi = int(((a > 0) & (a < 255)).sum())
    return (n_zero > 0 or n_semi > 0), n_zero, n_semi


def opaque_median(rgb: np.ndarray, a: np.ndarray) -> np.ndarray:
    op = rgb[a == 255]
    if len(op) == 0:
        op = rgb[a > 0]
    if len(op) == 0:
        return np.array([128.0, 128.0, 128.0], dtype=np.float32)
    return np.median(op, axis=0).astype(np.float32)


def blur_extend(rgb: np.ndarray, a: np.ndarray, radius: int,
                fallback: np.ndarray) -> np.ndarray:
    """归一化模糊外推：ext = blur(rgb*known) / blur(known)"""
    known = (a > 0).astype(np.float32)
    premul = rgb.astype(np.float32) * known[..., None]

    k = Image.fromarray((known * 255.0).round().astype(np.uint8), "L")
    kb = np.asarray(k.filter(ImageFilter.GaussianBlur(radius))).astype(np.float32) / 255.0

    p = Image.fromarray(np.clip(premul, 0, 255).round().astype(np.uint8), "RGB")
    pb = np.asarray(p.filter(ImageFilter.GaussianBlur(radius))).astype(np.float32)

    ext = pb / np.maximum(kb, 1e-6)[..., None]
    conf = np.clip(kb / 0.05, 0.0, 1.0)[..., None]
    return ext * conf + fallback.reshape(1, 1, 3) * (1.0 - conf)


def prepare_image(src: Path, cfg: dict):
    """在内存中准备推理输入，返回 (rgb_im, alpha_im_or_None, info)。

    纯不透明图（无任何透明/半透明像素）直接返回 alpha_im=None，
    跳过透明区外推、alpha 放大与 RGBA 合并，节省耗时并减小 PNG 体积。
    """
    with Image.open(src) as im:
        if im.getexif().get(274, 1) != 1:
            im = ImageOps.exif_transpose(im)
        keep_info = {
            k: v for k, v in im.info.items()
            if isinstance(v, (str, int, float))
        }
        if "dpi" in im.info and isinstance(im.info["dpi"], (list, tuple)):
            keep_info["dpi"] = tuple(float(x) for x in im.info["dpi"][:2])
        w, h = im.size
        if "transparency" not in im.info and im.mode in ("RGB", "L", "CMYK", "YCbCr", "1"):
            rgb_im = im.convert("RGB")
            return rgb_im, None, {
                "src": str(src), "width": w, "height": h,
                "has_alpha": False, "alpha_zero": 0, "alpha_semi": 0,
                "png_info": keep_info,
            }
        arr = np.asarray(im.convert("RGBA"))

    rgb = arr[:, :, :3]
    alpha = arr[:, :, 3]
    n_zero = int((alpha == 0).sum())
    n_semi = int(((alpha > 0) & (alpha < 255)).sum())
    if n_zero == 0 and n_semi == 0:
        return Image.fromarray(rgb, "RGB"), None, {
            "src": str(src), "width": w, "height": h,
            "has_alpha": False, "alpha_zero": 0, "alpha_semi": 0,
            "png_info": keep_info,
        }

    rgb = rgb.copy()
    alpha = alpha.copy()
    fallback = opaque_median(rgb, alpha)
    if cfg["fill"] != "none" and n_zero:
        if cfg["fill"] == "flat":
            fill = np.broadcast_to(fallback, (h, w, 3)).astype(np.float32)
        else:
            fill = blur_extend(rgb, alpha, cfg["fill_radius"], fallback)
        fill = np.clip(fill, 0, 255).round().astype(np.uint8)
        rgb[alpha == 0] = fill[alpha == 0]

    return Image.fromarray(rgb, "RGB"), Image.fromarray(alpha, "L"), {
        "src": str(src), "width": w, "height": h,
        "has_alpha": True, "alpha_zero": n_zero, "alpha_semi": n_semi,
        "fallback_color": [float(x) for x in fallback],
        "png_info": keep_info,
    }


def resize_alpha_im(alpha_im: Image.Image, target: tuple[int, int],
                    cfg: dict) -> Image.Image:
    mode = {"lanczos": Image.LANCZOS, "bicubic": Image.BICUBIC,
            "nearest": Image.NEAREST}.get(cfg["mask_mode"], Image.LANCZOS)
    out = alpha_im.resize(target, mode)
    if cfg["mask_blur"] and cfg["mask_blur"] > 0:
        out = out.filter(ImageFilter.GaussianBlur(cfg["mask_blur"]))
    if cfg["mask_erode"] and cfg["mask_erode"] > 0:
        out = out.filter(ImageFilter.MinFilter(cfg["mask_erode"] * 2 + 1))
    return out


def save_final_im(rgb_im: Image.Image, alpha_im, dst: Path, meta: dict,
                  cfg: dict = None) -> tuple:
    """在内存中合成（如有 alpha）并按目标格式写出，免去中间 PNG 落盘。"""
    cfg = cfg or {}
    rgb = rgb_im if rgb_im.mode == "RGB" else rgb_im.convert("RGB")
    has_alpha = alpha_im is not None
    if has_alpha:
        if alpha_im.size != rgb.size:
            alpha_im = alpha_im.resize(rgb.size, Image.LANCZOS)
        out = rgb.convert("RGBA")
        out.putalpha(alpha_im)
    else:
        out = rgb

    info = (meta or {}).get("png_info") or {}
    dpi = info.get("dpi")
    dpi_kw = {}
    if isinstance(dpi, (list, tuple)) and len(dpi) == 2:
        dpi_val = tuple(float(x) for x in dpi)
        out.info["dpi"] = dpi_val
        dpi_kw["dpi"] = dpi_val

    _sfx = dst.suffix.lower()
    fmt = ("jpeg" if _sfx in (".jpg", ".jpeg")
           else "webp" if _sfx == ".webp" else "png")
    dst.parent.mkdir(parents=True, exist_ok=True)

    if fmt == "jpeg":
        if has_alpha:
            bg = {"white": (255, 255, 255), "black": (0, 0, 0)}.get(
                str(cfg.get("jpeg_bg", "white")).lower(), (255, 255, 255))
            flat = Image.new("RGB", out.size, bg)
            flat.paste(out, mask=out.split()[3])
        else:
            flat = out
        q = max(1, min(100, int(cfg.get("jpeg_quality", 95))))
        flat.save(dst, format="JPEG", quality=q, subsampling=0, optimize=True, **dpi_kw)
        if has_alpha:
            del flat
    elif fmt == "webp":
        q = max(1, min(100, int(cfg.get("webp_quality", 95))))
        out.save(dst, format="WEBP", quality=q, method=6)
    else:
        pnginfo = PngImagePlugin.PngInfo()
        xmp = info.get("XML:com.adobe.xmp") or info.get("xmp")
        if xmp:
            pnginfo.add_text("XML:com.adobe.xmp", str(xmp))
        out.save(dst, format="PNG", pnginfo=pnginfo, **dpi_kw)

    if has_alpha:
        chk = np.asarray(alpha_im)
        return dst, int(chk.min()), int(chk.max()), int((chk == 0).sum())
    return dst, 255, 255, 0


def infer_one_pil(rgb_im: Image.Image, cfg: dict, pipeline, models_root: Path,
                  progress_cb, log_fn, checkpoint_cb=None) -> Image.Image:
    """在内存中对单张 RGB 图执行 VOSR2 推理，显存不足时自动降档重试。"""
    if cfg.get("backend")=="realesrgan":
        from realesrgan_backend import upscale
        return upscale(rgb_im,pipeline,progress_cb,checkpoint_cb)
    if cfg.get("backend")=="dat2":
        from dat_backend import upscale
        return upscale(rgb_im,pipeline,progress_cb,checkpoint_cb)
    ladder = [(cfg["tile_size"],cfg["vae_tile"])]
    if cfg.get("oom_retry",True):
        for ts,vt in ((384,512),(256,384),(192,256)):
            pair = min(ts,ladder[-1][0]), min(vt,ladder[-1][1])
            if pair != ladder[-1]:
                ladder.append(pair)

    for li, (ts, vt) in enumerate(ladder):
        if li:
            if checkpoint_cb is not None:
                checkpoint_cb()
            log_fn(f"    显存不足，降到 DiT={ts} VAE={vt} 重试 …")
            try:
                gc.collect()
                _t = sys.modules.get("torch")
                if _t is not None and _t.cuda.is_available():
                    _t.cuda.empty_cache()
            except BaseException:
                pass
        try:
            out_im = V.upscale_pil(
                rgb_im,
                upscale=cfg["upscale"],
                tile_size=ts,
                tile_overlap=min(cfg["tile_overlap"], max(16, ts // 8)),
                vae_tile_size=vt,
                vae_tile_overlap=min(cfg["vae_tile_overlap"], max(32, vt // 8)),
                seed=cfg["seed"],
                color_alignment=cfg["align"],
                dtype=cfg["dtype"],
                models_root=str(models_root),
                noise_scale=cfg["noise_scale"],
                pipeline=pipeline,
                progress=progress_cb,
            )
            if li:
                cfg["tile_size"], cfg["vae_tile"] = ts, vt
                log_fn(f"    降档成功，后面的图沿用 DiT={ts} VAE={vt}")
            return out_im
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}"
            if cfg.get("oom_retry",True) and ("out of memory" in msg.lower() or "outofmemory" in msg.lower()):
                continue
            raise
    raise RuntimeError(f"显存不足：DiT={ladder[-1][0]} VAE={ladder[-1][1]} 仍然失败")


# ---------------------------------------------------------------------------
#  图片压缩引擎（优化版：二分质量 + 分辨率回弹二分 + 智能透明检测 + 达标直拷）
# ---------------------------------------------------------------------------
COMPRESS_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")


def _parse_bg_rgb(s: str) -> tuple[int, int, int]:
    s = (s or "white").strip().lower()
    if s in ("black", "#000", "#000000"):
        return (0, 0, 0)
    if s.startswith("#") and len(s) == 7:
        try:
            return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))
        except ValueError:
            pass
    return (255, 255, 255)


def _image_has_real_alpha(im: Image.Image) -> bool:
    """快速判断图片是否真正包含透明/半透明像素（不整图转 numpy）。"""
    if "transparency" not in im.info and im.mode in ("RGB", "L", "1", "CMYK", "YCbCr"):
        return False
    if im.mode in ("RGBA", "LA"):
        ext = im.getchannel("A").getextrema()
        return bool(ext and ext[0] < 255)
    if "transparency" in im.info:
        ext = im.convert("RGBA").getchannel("A").getextrema()
        return bool(ext and ext[0] < 255)
    return False


def _prepare_compress_im(im: Image.Image, flatten: bool, has_alpha: bool,
                         bg_rgb: tuple[int, int, int]) -> Image.Image:
    if has_alpha and not flatten:
        return im if im.mode == "RGBA" else im.convert("RGBA")
    if has_alpha and flatten:
        rgba = im if im.mode == "RGBA" else im.convert("RGBA")
        flat = Image.new("RGB", rgba.size, bg_rgb)
        flat.paste(rgba, mask=rgba.split()[3])
        return flat
    return im if im.mode == "RGB" else im.convert("RGB")


def _encode_img_bytes(im: Image.Image, fmt: str, quality: int,
                      dpi=None) -> bytes:
    import io
    from PIL import ImageFile
    buf = io.BytesIO()
    dpi_kw = {"dpi": dpi} if (isinstance(dpi, (list, tuple)) and len(dpi) == 2) else {}
    if fmt == "jpeg":
        subsamp = 0 if quality >= 75 else 2
        need_blk = max(getattr(ImageFile, "MAXBLOCK", 65536), im.width * im.height * 4)
        if ImageFile.MAXBLOCK < need_blk:
            ImageFile.MAXBLOCK = need_blk
        try:
            im.save(buf, format="JPEG", quality=quality, subsampling=subsamp,
                    optimize=True, progressive=True, **dpi_kw)
        except OSError:
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=quality, subsampling=subsamp,
                    optimize=True, progressive=False, **dpi_kw)
    elif fmt == "webp":
        im.save(buf, format="WEBP", quality=quality, method=4)
    else:
        im.save(buf, format="PNG", compress_level=6, **dpi_kw)
    return buf.getvalue()


def shrink_image_smart(src: Path, dst: Path, max_bytes: int,
                       fmt: str = "same", keep_alpha: bool = True,
                       bg: str = "white", quality_min: int = 60,
                       quality_max: int = 95, on_try=None,
                       checkpoint=None, fixed_size=False) -> dict:
    """将图片压到 max_bytes 以内，优先保分辨率、再保画质。

    相比旧版逐档线性试探，本实现：
      1) 已达标且同格式时直接无损拷贝，零重编码；
      2) 纯不透明图保持 RGB（不强转 RGBA，PNG 体积立减 ~25%）；
      3) JPEG/WebP 先测上下界，达标区间内二分查找最高质量（精确到 ±1）；
      4) 缩尺寸时用面积开方跳跃 + 区间二分回弹，避免一步缩过头浪费分辨率。
    """
    def _chk():
        if checkpoint is not None:
            checkpoint()

    orig_bytes = src.stat().st_size
    sfx = src.suffix.lower()
    src_fmt = ("jpeg" if sfx in (".jpg", ".jpeg")
               else "webp" if sfx == ".webp"
               else "png" if sfx == ".png" else "")
    fmt = str(fmt or "same").lower()
    if fmt == "jpg":
        fmt = "jpeg"
    if fmt == "same":
        fmt = src_fmt if src_fmt in ("png", "webp", "jpeg") else "png"
    if fmt not in ("png", "webp", "jpeg"):
        fmt = "png"

    out_suffix = compression_suffix(src, fmt)
    if dst.suffix.lower() != out_suffix:
        dst = dst.with_suffix(out_suffix)

    bg_rgb = _parse_bg_rgb(bg)
    q_max = max(50, min(100, int(quality_max)))
    q_min = max(30, min(q_max, int(quality_min)))

    with Image.open(src) as raw:
        raw_im = ImageOps.exif_transpose(raw) if raw.getexif().get(274, 1) != 1 else raw
        raw_im.load()
        ow, oh = raw_im.size
        dpi = raw_im.info.get("dpi")
        if isinstance(dpi, (list, tuple)) and len(dpi) >= 2:
            dpi = (float(dpi[0]), float(dpi[1]))
        else:
            dpi = None
        has_alpha = _image_has_real_alpha(raw_im)
        flatten = (fmt == "jpeg") or (not keep_alpha)

        # 1) 原图已达标、同格式且无需去透明 -> 直接原样保留，零画质损失
        if raw.getexif().get(274, 1) == 1 and orig_bytes <= max_bytes and src_fmt == fmt and (not (has_alpha and flatten)):
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.resolve() != dst.resolve():
                with atomic_image(dst) as tmp:
                    shutil.copyfile(src, tmp)
            return {
                "src": src, "dst": dst, "bytes": orig_bytes, "size": (ow, oh),
                "quality": q_max, "scale": 1.0, "orig": (ow, oh, orig_bytes),
                "alpha": has_alpha, "ok": True, "copied": True,
            }

        base_im = _prepare_compress_im(raw_im, flatten, has_alpha, bg_rgb)

    def try_at_scale(scale: float):
        """在指定缩放比例下尝试编码，返回 (达标结果_or_None, 最小体积结果)。"""
        _chk()
        w = max(1, round(ow * scale))
        h = max(1, round(oh * scale))
        work = base_im if (w, h) == base_im.size else base_im.resize((w, h), Image.LANCZOS)

        if fmt == "png":
            data = _encode_img_bytes(work, "png", 95, dpi=dpi)
            if on_try:
                on_try(95, (w, h), len(data), scale)
            item = (len(data), data, (w, h), 95, scale)
            return (item if len(data) <= max_bytes else None), item

        # 先测最高画质
        d_hi = _encode_img_bytes(work, fmt, q_max, dpi=dpi)
        if on_try:
            on_try(q_max, (w, h), len(d_hi), scale)
        hi_item = (len(d_hi), d_hi, (w, h), q_max, scale)
        if len(d_hi) <= max_bytes:
            return hi_item, hi_item

        # 原尺寸且差得太远时，仍需测一次 q_min 拿到准下界以便跳跃估算
        _chk()
        d_lo = _encode_img_bytes(work, fmt, q_min, dpi=dpi)
        if on_try:
            on_try(q_min, (w, h), len(d_lo), scale)
        lo_item = (len(d_lo), d_lo, (w, h), q_min, scale)
        if len(d_lo) > max_bytes:
            return None, lo_item

        # q_min 达标、q_max 超标 -> 在 (q_min, q_max) 之间二分找最高质量
        best_ok = lo_item
        lo_q, hi_q = q_min + 1, q_max - 1
        for _ in range(5):
            if lo_q > hi_q:
                break
            _chk()
            mid = (lo_q + hi_q) // 2
            d_m = _encode_img_bytes(work, fmt, mid, dpi=dpi)
            if on_try:
                on_try(mid, (w, h), len(d_m), scale)
            if len(d_m) <= max_bytes:
                best_ok = (len(d_m), d_m, (w, h), mid, scale)
                lo_q = mid + 1
            else:
                hi_q = mid - 1
        return best_ok, best_ok

    best_any = None
    best_ok = None
    hi_fail_scale = None
    lo_ok_scale = None
    scale = 1.0

    # 阶段 A：先找第一个达标尺寸（面积开方估算跳跃，大幅减少尝试次数）
    for _ in range(10):
        ok_item, min_item = try_at_scale(scale)
        if best_any is None or min_item[0] < best_any[0]:
            best_any = min_item
        if ok_item is not None:
            best_ok = ok_item
            lo_ok_scale = scale
            break
        if fixed_size:
            break
        hi_fail_scale = scale
        ratio = max_bytes / max(1, min_item[0])
        margin = 0.97 if fmt == "png" else 1.02
        step = max(0.15, min(0.95, math.sqrt(ratio) * margin))
        new_scale = scale * step
        if int(round(ow * new_scale)) == int(round(ow * scale)):
            new_scale = scale * 0.85
        scale = new_scale
        if max(ow * scale, oh * scale) < 64:
            break

    # 阶段 B：若已缩尺寸才达标，且离上次超标尺寸有余量，二分回弹保住最大分辨率
    if best_ok is not None and hi_fail_scale is not None and lo_ok_scale < 0.999:
        lo_s, hi_s = lo_ok_scale, hi_fail_scale
        for _ in range(3):
            if hi_s - lo_s <= 0.035:
                break
            mid_s = (lo_s + hi_s) * 0.5
            ok_item, _ = try_at_scale(mid_s)
            if ok_item is not None:
                best_ok = ok_item
                lo_s = mid_s
            else:
                hi_s = mid_s

    chosen = best_ok if best_ok is not None else best_any
    nbytes, data, size, q, sc = chosen
    dst.parent.mkdir(parents=True, exist_ok=True)
    with atomic_image(dst) as tmp:
        tmp.write_bytes(data)
    return {
        "src": src, "dst": dst, "bytes": nbytes, "size": size,
        "quality": q, "scale": sc, "orig": (ow, oh, orig_bytes),
        "alpha": has_alpha, "ok": best_ok is not None, "copied": False,
    }


def checkerboard(w: int, h: int, cell: int = 16) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    m = ((yy // cell) + (xx // cell)) % 2
    v = np.where(m == 0, 214, 168).astype(np.uint8)
    return np.repeat(v[:, :, None], 3, axis=2)


def over(rgba: np.ndarray, bg: np.ndarray) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    return (rgba[:, :, :3].astype(np.float32) * a
            + bg.astype(np.float32) * (1 - a)).round().clip(0, 255).astype(np.uint8)


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def prepare_checked(path,cfg):
    stamp = path.stat()
    data = prepare_image(path,cfg)
    return data, stamp

def preview_parameters(cfg):
    keys = ("upscale", "dtype", "tile_size", "tile_overlap", "vae_tile",
            "vae_tile_overlap", "noise_scale", "seed", "align", "fill",
            "fill_radius", "mask_mode", "mask_blur", "mask_erode", "out_format",
            "jpeg_quality", "webp_quality", "jpeg_bg", "size_mode", "crop_alpha",
            "max_mb", "oom_retry")
    values = {k: cfg.get(k, EXTRAS.get(k, CFG.get(k))) for k in keys}
    dimensions = {"exact": ("width", "height"), "width": ("width",),
                  "height": ("height",), "long": ("long_edge",)}
    for k in dimensions.get(values["size_mode"], ()):
        values[k] = cfg.get(k, EXTRAS[k])
    if values["crop_alpha"]:
        values["crop_margin"] = cfg.get("crop_margin", EXTRAS["crop_margin"])
    values["fixed_compression_size"] = (values["size_mode"] != "scale" or
        any(token in cfg.get("template", "") for token in ("{w}", "{h}")))
    values["backend"]=cfg.get("backend","vosr2")
    values["models"] = cfg.get("_preview_models")
    return values


def preview_card(gui, cfg, source, final, stamp=None, skipped=False, compress=False):
    cache = Path(cfg["_cache"])
    folder = cache / PREVIEW_DIR_NAME / uuid.uuid4().hex
    hashes = pv = edge = None
    dims = mb = warning = ""
    try:
        if stamp and stamp.st_mtime_ns != source.stat().st_mtime_ns:
            raise ValueError("处理期间原图发生变化")
        pair = [digest(source),digest(final)]
        if not compress:
            key = hashlib.sha256(str(final.resolve()).casefold().encode()).hexdigest()
            proof = cache / "proof" / (key + ".json")
            meta = [2, str(source.resolve()), pair, preview_parameters(cfg)]
            if skipped:
                if not proof.exists() or json.loads(proof.read_text("utf8")) != meta:
                    raise ValueError("已有成品与当前原图或参数的对应关系无法确认")
            else:
                proof.parent.mkdir(exist_ok=True,parents=True)
                tmp = proof.with_suffix(".tmp")
                tmp.write_text(json.dumps(meta),"utf8")
                tmp.replace(proof)
        hashes = pair
        with Image.open(final) as im:
            dims = f"{im.width}x{im.height}"
        mb = f"{final.stat().st_size / 2**20:.2f}"
        pv = make_preview(final,folder)
        if not pv or not pv.is_file():
            raise IOError("未生成缩略图")
        edge = folder / f"{final.stem}_预览_边缘.png"
    except Exception as exc:
        gui.preview_errors += 1
        warning = "缩略图失败，可点击对比" if hashes else "仅打开成品"
        gui.log(f"[预览] {final.name} {warning}，{exc}")
    gui.add_preview(final.name,pv,edge,dims,mb,source if hashes else None,final,hashes,warning)

def make_preview(final: Path, dst_dir: Path, width: int = 620, crop: int = 700) -> Path | None:
    """低内存预览生成：在缩略图上定位边缘坐标，再局部 crop，避免全分辨率转 numpy。"""
    dst_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(final) as raw_im:
        W, H = raw_im.size
        scale = min(1, width/max(W,H))
        w,h = max(1,round(W*scale)), max(1,round(H*scale))
        small_im = raw_im.resize((w, h), Image.LANCZOS).convert("RGBA")
        small = np.asarray(small_im)
        small_im.close()

        sep = np.full((h, 3, 3), 128, np.uint8)
        canvas = np.concatenate([
            over(small, checkerboard(w, h)), sep,
            over(small, np.zeros((h, w, 3), np.uint8)), sep,
            over(small, np.full((h, w, 3), 255, np.uint8)),
        ], axis=1)

        a = small[:, :, 3].astype(np.int16)
        if a.min() < a.max() and h > 2 and w > 2:
            gy = np.abs(np.diff(a, axis=0))[:-1, :]
            gx = np.abs(np.diff(a, axis=1))[:, :-1]
            n = min(gy.shape[0], gx.shape[0]), min(gy.shape[1], gx.shape[1])
            g = gy[:n[0], :n[1]] + gx[:n[0], :n[1]]
            sy, sx = np.unravel_index(int(np.argmax(g)), g.shape)
            cy = int(round((sy + 0.5) * H / h))
            cx = int(round((sx + 0.5) * W / w))
            c = min(crop, H, W)
            y0 = int(np.clip(cy - c // 2, 0, max(0, H - c)))
            x0 = int(np.clip(cx - c // 2, 0, max(0, W - c)))
            crop_im = raw_im.crop((x0, y0, x0 + c, y0 + c)).convert("RGBA")
            cr = np.asarray(crop_im)
            crop_im.close()
            ch, cw = cr.shape[:2]
            canvas2 = np.concatenate([
                over(cr, checkerboard(cw, ch)), np.full((ch, 3, 3), 128, np.uint8),
                over(cr, np.zeros((ch, cw, 3), np.uint8)),
            ], axis=1)
            Image.fromarray(canvas2, "RGB").save(
                dst_dir / f"{final.stem}_预览_边缘.png", format="PNG")

    p = dst_dir / f"{final.stem}_预览.png"
    Image.fromarray(canvas, "RGB").save(p, format="PNG")
    return p


# ---------------------------------------------------------------------------
#  干跑模式
# ---------------------------------------------------------------------------
#  干跑模式
# ---------------------------------------------------------------------------
def print_list(pairs, cfg) -> int:
    """只报告会处理哪些图。不加载模型，不创建或修改任何文件。"""
    print("  【干跑模式 --list】不加载模型，不写任何文件")
    print("=" * 68)

    will, skip_exist, no_alpha, broken = [], [], [], []
    outputs = plan_outputs(pairs, cfg)
    if cfg.get("avoid"):
        avoid_existing(outputs)
    for p,dst in outputs.items():
        if should_skip_upscale(p,dst,cfg):
            skip_exist.append(p)
            continue
        try:
            arr = load_rgba(p)
            h,w = arr.shape[:2]
            target = target_size((w,h),cfg)
        except BaseException as exc:
            broken.append((p, f"{type(exc).__name__}: {exc}"))
            continue
        has, n_zero, n_semi = alpha_info(arr)
        if not has:
            no_alpha.append(p)
        will.append((p, w, h, n_zero, n_semi, has, target))

    print(f"\n■ 会处理：{len(will)} 张")
    total_px = 0
    for p, w, h, nz, ns, has, target in will:
        total_px += w * h
        print(f"    {p} -> {outputs[p]}")
        alpha_desc = (f"透明像素 {nz}   半透明 {ns}"
                      if has else "无透明通道（按不透明处理）")
        print(f"        {w}x{h}  ->  {target[0]}x{target[1]}"
              f"    {alpha_desc}")
    if will:
        est = max(0.2, total_px * cfg["upscale"] ** 2 / 5.66e6 * 14.4 / 60)
        out_mp = sum(t[0]*t[1] for *_,t in will) / 1e6
        print(f"\n    输出合计约 {out_mp:.1f} 百万像素，"
              f"预计耗时约 {est:.1f} 分钟（不含模型加载）")

    def block(title: str, items: list) -> None:
        if not items:
            return
        print(f"\n■ {title}：{len(items)} 张")
        for it in items:
            print(f"    {it.name}")

    block("跳过 · 已有输出（要重跑加 --force）", skip_exist)
    block("其中无透明通道（会按不透明处理）", no_alpha)
    if broken:
        print(f"\n■ 打不开 / 已损坏：{len(broken)} 张")
        for p, msg in broken:
            print(f"    {p.name}")
            print(f"        {msg}")

    print("\n" + "=" * 68)
    print(f"结论：正式运行会处理 {len(will)} 张图。去掉 --list 即为实跑。")
    return 0
def vram_info():
    """返回 (总量GB, 空闲GB)。检测不到返回 (None, None)。"""
    try:
        import torch
        if torch.cuda.is_available():
            free, total = torch.cuda.mem_get_info()
            return total / float(2 ** 30), free / float(2 ** 30)
    except BaseException:
        pass
    return None, None


def tiles_for_vram(gb_total, gb_free=None):
    """按显存选分块，返回 (tile_size, vae_tile)。

    主依据是**总量**（稳定、不受当前占用影响），因为实测 384/512 在
    10240x10240 输出上峰值 4.42 GB（其中 3.36 GB 是模型权重本身）。
    空闲显存特别少时再降一档，避免被别的程序挤爆。
    """
    if gb_total is None:
        ts, vt = 384, 512
    elif gb_total <= 6.5:
        ts, vt = 256, 384
    elif gb_total <= 9.5:
        ts, vt = 384, 512
    else:
        ts, vt = 512, 1024

    if gb_free is not None:
        if gb_free < 4.5:
            ts, vt = 256, 384
        elif gb_free < 5.5 and ts > 384:
            ts, vt = 384, 512
    return ts, vt


def resolve_tiles(cfg):
    """把 low_vram 配置解析成实际分块，并打印依据。"""
    mode = cfg.get("low_vram", "auto")
    ts0, vt0 = cfg["tile_size"], cfg["vae_tile"]

    if isinstance(mode, bool):
        flag = "true" if mode else "false"
    else:
        flag = str(mode).strip().lower()

    gb_total, gb_free = vram_info()

    if flag in ("false", "0", "off", "no", "manual"):
        print(f"  [分块] 手动设置 DiT={ts0}  VAE={vt0}")
        return ts0, vt0

    if flag in ("true", "1", "on", "yes", "low"):
        ts, vt = min(ts0, 384), min(vt0, 512)
        print(f"  [分块] 低显存模式 DiT={ts}  VAE={vt}")
        return ts, vt

    ts, vt = tiles_for_vram(gb_total, gb_free)
    if gb_total is None:
        print(f"  [显存] 检测不到显卡信息")
        print(f"  [分块] 保守使用 DiT={ts}  VAE={vt}")
    else:
        free_txt = f"，当前空闲 {gb_free:.1f} GB" if gb_free is not None else ""
        print(f"  [显存] 总容量 {gb_total:.1f} GB{free_txt}")
        print(f"  [分块] DiT={ts}  VAE={vt}")
        if gb_free is not None and gb_free < gb_total * 0.55:
            print("         （空闲偏少，已按空闲值降档；"
                  "关掉别的占显卡的程序会更快）")
    return ts, vt


def mem_info_gb():
    """返回 (物理内存总量GB, 当前可用GB)。失败返回 (None, None)。"""
    try:
        import ctypes as _c

        class _M(_c.Structure):
            _fields_ = [("dwLength", _c.c_ulong), ("dwMemoryLoad", _c.c_ulong),
                        ("ullTotalPhys", _c.c_ulonglong), ("ullAvailPhys", _c.c_ulonglong),
                        ("ullTotalPageFile", _c.c_ulonglong),
                        ("ullAvailPageFile", _c.c_ulonglong),
                        ("ullTotalVirtual", _c.c_ulonglong),
                        ("ullAvailVirtual", _c.c_ulonglong),
                        ("ullAvailExtendedVirtual", _c.c_ulonglong)]

        m = _M()
        m.dwLength = _c.sizeof(m)
        if _c.windll.kernel32.GlobalMemoryStatusEx(_c.byref(m)):
            return m.ullTotalPhys / float(2 ** 30), m.ullAvailPhys / float(2 ** 30)
    except BaseException:
        pass
    return None, None


UPLOAD_DIR_NAME = "_拖入"

class GuiJob:
    """GUI 与服务端共享的运行状态。"""

    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.paused = self.at_pause = False
        self.cancel_flag = False
        self.finished = False
        self.stage = ""
        self.done = 0
        self.total = 0
        self.cur = 0
        self.n = 0
        self.stat = ""
        self.started_at = 0.0
        self.elapsed = 0.0
        self.lines = []
        self.previews = []
        self.preview_errors = 0
        # 本次任务的统计结果：前端据此决定要不要自动清空列表
        self.result = {"ok": 0, "skip": 0, "failed": 0,
                       "cancelled": False, "error": ""}

    def add_preview(self, name: str, main_path: Path, edge_path: Path | None,
                    dims: str = "", size_mb: str = "",
                    orig_path: Path | None = None,
                    final_path: Path | None = None, hashes=None, warning="") -> None:
        ep = str(edge_path) if (edge_path and edge_path.is_file()) else ""
        op = str(orig_path) if (orig_path and orig_path.is_file()) else ""
        fp = str(final_path) if (final_path and final_path.is_file()) else ""
        with self.lock:
            self.previews.append({
                "name": name,
                "dims": dims,
                "size_mb": size_mb,
                "main_path": str(main_path or ""), "hashes": hashes, "warning": warning,
                "edge_path": ep,
                "orig_path": op,
                "final_path": fp,
            })

    def get_preview_path(self, idx: int, kind: str = "main") -> Path | None:
        with self.lock:
            if idx < 0 or idx >= len(self.previews):
                return None
            it = self.previews[idx]
            key = {
                "edge": "edge_path",
                "orig": "orig_path",
                "final": "final_path",
            }.get(kind, "main_path")
            raw = it.get(key) or ""
            return Path(raw) if raw else None

    def log(self, msg: str = "") -> None:
        with self.lock:
            self.lines.append(str(msg))
            if len(self.lines) > 1200:
                del self.lines[:400]

    def progress(self, stage: str, done: int, total: int) -> None:
        with self.lock:
            if stage == "image":
                self.n = int(total)
                self.cur = min(int(done) + 1, int(total)) if total else 0
                return
            self.stage = {
                "load": "载入模型", "vae_encode": "VAE 编码", "dino": "视觉特征",
                "dit": "DiT 推理", "vae_decode": "VAE 解码", "align": "颜色校正",
                "save": "写文件", "compress": "图片压缩", "done": "全部完成",
            }.get(stage, stage)
            self.done, self.total = int(done), int(total)

    def snapshot(self) -> dict:
        with self.lock:
            el = (round(time.time() - self.started_at, 1)
                  if self.running and self.started_at else self.elapsed)
            prevs = [{
                "name": p["name"],
                "dims": p["dims"],
                "size_mb": p["size_mb"],
                "has_edge": bool(p["edge_path"]),
                "has_compare": bool(p["orig_path"] and p["final_path"]),
            } for p in self.previews]
            return {"running": self.running, "finished": self.finished,
                    "paused": self.paused, "at_pause": self.at_pause,
                    "stage": self.stage, "done": self.done, "total": self.total,
                    "cur": self.cur, "n": self.n, "stat": self.stat,
                    "elapsed": el,
                    "previews": prevs,
                    "result": dict(self.result),
                    "log": list(self.lines[-300:])}


GUI = GuiJob()
_CACHED_PIPE = {"pipeline": None, "models_root": None, "dtype": None}

def gui_worker(cfg: dict, folder: Path, out_root: Path, models_root: Path,
               tasks=None) -> None:
    """GUI 的任务线程。流程与 main() 保持一致（刻意重复，避免改动已验证的控制台路径）。"""
    gui = GUI
    pipeline = None
    prefetch = None
    res = {"ok": 0, "skip": 0, "failed": 0, "cancelled": False, "error": ""}
    try:
        cache = Path(cfg["_cache"])
        if cfg.get("backend")=="dat2":
            from dat_backend import WEIGHTS
            models_root=models_root
        if cfg.get("preview") and cfg.get("backend")=="dat2":
            from dat_backend import SHA
            cfg["_preview_models"] = [str(models_root.resolve()), SHA]
        elif cfg.get("preview"):
            files = [models_root.joinpath(*parts) for parts in REQUIRED_REL]
            cfg["_preview_models"] = [str(models_root.resolve()), [
                [st.st_size, st.st_mtime_ns] if path.is_file() and (st := path.stat()) else None
                for path in files]]
        work = cache / WORK_DIR_NAME
        work_in, work_out = work / "in", work / "out"
        preview_dir = cache / PREVIEW_DIR_NAME
        out_root.mkdir(parents=True, exist_ok=True)
        if cfg.get("keep_temp"):
            for d in (work, work_in, work_out):
                d.mkdir(parents=True, exist_ok=True)

        gui.log(f"图片文件夹：{folder}")
        gui.log(f"输出文件夹：{out_root}")
        gui.log(f"放大 x{cfg['upscale']}   DiT={cfg['tile_size']}  "
                f"VAE={cfg['vae_tile']}   噪声尺度={cfg['noise_scale']}")

        # 收集待处理项：每项是 (源文件, 输出目录)
        pairs = []
        if cfg.get("_action"):
            pass
        elif tasks:
            for t in tasks:
                try:
                    p = Path(str(t.get("path") or ""))
                except Exception:
                    continue
                if not p.is_file() or p.suffix.lower() not in IMAGE_SUFFIXES:
                    continue
                # mode=drop -> 统一放到 vosr2_output；否则写到原图旁边
                drop = t.get("mode") == "drop"
                pairs.append((p, out_root if drop else p.parent, False))
            gui.log(f"来自列表：{len(pairs)} 张")
        else:
            pairs = list(scan_tree(folder,out_root,False,cfg.get("recursive",False)))
        record,pairs,outputs = batch_plan(cfg,pairs)
        if not pairs:
            gui.log("这个文件夹里没有支持的图片（PNG / JPEG / WebP）。")
            gui.stat="没有可放大的图片"
            gui.finished = True
            return

        if cfg.get("clean_output", True) and cache.is_dir():
            for nm in (PREVIEW_DIR_NAME, WORK_DIR_NAME):
                d = cache / nm
                if d.is_dir():
                    shutil.rmtree(d, ignore_errors=True)
            lf = cache / LOG_NAME
            if lf.is_file():
                try:
                    lf.unlink()
                except OSError:
                    pass
            gui.log("已清理上次的预览/日志/中间文件（成品图保留）")

        todo, skipped = [], []
        for p, dst_dir, is_drop in pairs:
            if gui.cancel_flag:
                return
            try:
                wait_if_paused(gui)
            except KeyboardInterrupt:
                return
            dst = outputs[p]
            if should_skip_upscale(p,dst,cfg):
                record.mark(p,"skipped")
                skipped.append((p, dst_dir, is_drop))
                continue
            try:
                # 仅懒读文件头校验可读性，不把整张图提前解码进内存
                with Image.open(p) as _im:
                    _ = _im.size
            except BaseException as exc:
                # 坏图/损坏文件不应该让整个任务挂掉。
                # 但它确实是「没成功」，必须计入 failed，否则会被误判成
                # 全部成功而把列表清空，用户就找不到那张坏图了。
                gui.log(f"[跳过·读不了] {p.name}（{type(exc).__name__}）")
                record.mark(p,"failed")
                res["failed"] += 1
                continue
            todo.append((p, dst_dir, is_drop))

        for p, dst_dir, _ in skipped:
            gui.log(f"[跳过·已存在] {p.name}")
            final = outputs[p]
            if cfg["preview"]:
                preview_card(gui,cfg,p,final,skipped=True)

        gui.n = len(todo)
        if not todo:
            gui.log("没有需要处理的图片。")
            res["skip"] = len(skipped)
            gui.stat = f"完成 0 张 | 跳过 {len(skipped)} 张 | 失败 {res['failed']} 张"
            gui.finished = True
            return

        gui.progress("load", 0, 1)
        if (_CACHED_PIPE["pipeline"] is not None
                and _CACHED_PIPE["models_root"] == str(models_root)
                and _CACHED_PIPE["dtype"] == cfg["dtype"]):
            pipeline = _CACHED_PIPE["pipeline"]
            gui.progress("load", 1, 1)
            gui.log("复用已常驻的模型（免重新加载）")
        else:
            if _CACHED_PIPE["pipeline"] is not None:
                _CACHED_PIPE["pipeline"] = None
            gui.log("载入模型…")
            if cfg.get("backend")=="realesrgan":
                from realesrgan_backend import load
                pipeline=load(models_root)
            elif cfg.get("backend")=="dat2":
                from dat_backend import load
                pipeline=load(models_root)
            else: pipeline = V.load_pipeline(models_root=str(models_root), dtype=cfg["dtype"])
            gui.progress("load", 1, 1)
            gui.log("模型就绪")

        def hook(st, d, tot):
            # 每个进度回调都是一次取消检查点 —— 涵盖 DiT 每块、VAE 每块等
            gui.progress(st, d, tot)
            wait_if_paused(gui)

        def checkpoint():
            wait_if_paused(gui)

        from concurrent.futures import ThreadPoolExecutor
        prefetch = ThreadPoolExecutor(max_workers=1,thread_name_prefix="prepare")
        prepared = {}
        ok = 0
        for idx, (p, dst_dir, is_drop) in enumerate(todo, 1):
            if gui.cancel_flag:
                gui.log("已取消。")
                break
            gui.cur = idx
            gui.log("")
            gui.log(f"[{idx}/{len(todo)}] {p.name}")
            rgb_in = alpha_in = rgb_out_im = alpha_big = None
            try:
                checkpoint()
                future = prepared.pop(p,None)
                (rgb_in, alpha_in, info), stamp = future.result() if future else prepare_checked(p,cfg)
                del future
                if idx<len(todo) and cfg.get("prefetch",True):
                    next_path=todo[idx][0]
                    _,available=mem_info_gb()
                    try:
                        with Image.open(next_path) as probe:
                            # 同时只准备一张小图。大图和内存紧张时退回顺序处理。
                            if available and available>6 and probe.width*probe.height<=4000000:
                                prepared[next_path]=prefetch.submit(prepare_checked,next_path,cfg.copy())
                    except Exception:
                        pass
                if not info["has_alpha"]:
                    gui.log(f"    准备 {info['width']}x{info['height']}（无透明通道，RGB 直出）")
                else:
                    gui.log(f"    拆分 {info['width']}x{info['height']}")
                if cfg.get("keep_temp"):
                    work_in.mkdir(parents=True, exist_ok=True)
                    rgb_in.save(work_in / f"{p.stem}.rgb.png", format="PNG")
                    if alpha_in is not None:
                        alpha_in.save(work / f"{p.stem}.alpha.png", format="PNG")
                checkpoint()

                rgb_out_im = infer_canvas(rgb_in,alpha_in,cfg,pipeline,models_root,
                                          hook,gui.log,checkpoint)
                rgb_in.close()
                rgb_in = None
                checkpoint()

                if cfg.get("keep_temp"):
                    work_out.mkdir(parents=True, exist_ok=True)
                    rgb_out_im.save(work_out / f"{p.stem}.rgb.png", format="PNG")

                target = rgb_out_im.size
                if alpha_in is not None:
                    alpha_big = resize_alpha_im(alpha_in, target, cfg)
                    alpha_in.close()
                    alpha_in = None
                    if cfg.get("keep_temp"):
                        alpha_big.save(work / f"{p.stem}_x{cfg['upscale']}.alpha.png", format="PNG")
                checkpoint()

                final = outputs[p]
                with atomic_image(final) as tmp:
                    save_final_im(rgb_out_im, alpha_big, tmp, info, cfg)
                    rgb_out_im.close()
                    rgb_out_im = None
                    if alpha_big is not None:
                        alpha_big.close()
                        alpha_big = None
                    # 可选：放大后自动压缩到指定 MB 以内
                    _max_mb = float(cfg.get("max_mb") or 0)
                    if _max_mb > 0 and tmp.is_file():
                        _lim = int(_max_mb * 1024 * 1024)
                        _cur_sz = tmp.stat().st_size
                        if _cur_sz > _lim:
                            gui.progress("compress", 0, 1)
                            cr = shrink_image_smart(
                                tmp, tmp, _lim, fmt="same",
                                keep_alpha=True, bg=cfg.get("jpeg_bg", "white"),
                                quality_min=60, quality_max=int(cfg.get("webp_quality", 95)),
                                checkpoint=checkpoint,
                                fixed_size=(cfg.get("size_mode","scale") != "scale" or
                                            any(t in cfg.get("template","") for t in ("{w}","{h}"))),
                            )
                            target = cr["size"]
                            gui.progress("compress", 1, 1)
                            gui.log(f"    压缩  {_cur_sz / 2**20:.1f} MB -> "
                                    f"{cr['bytes'] / 2**20:.2f} MB  "
                                    f"{target[0]}x{target[1]}  q={cr['quality']}")
                            if not cr["ok"] or tmp.stat().st_size > _lim:
                                raise ValueError(f"压缩后仍超过 {_max_mb:g} MB，未替换目标文件")
                    checkpoint()
                record.mark(p,"done")
                gui.log(f"    完成 {final.name}  {target[0]}x{target[1]}  "
                        f"{final.stat().st_size / 2**20:.1f} MB")
                if cfg["preview"]:
                    preview_card(gui,cfg,p,final,stamp)
                ok += 1
                if tasks or cfg.get("_action"): res.setdefault("completed", []).append(str(p))
            except KeyboardInterrupt:
                gui.log("已取消。")
                break
            except BaseException as exc:
                record.mark(p,"failed")
                gui.log(f"    [失败] {type(exc).__name__}: {exc}")
            finally:
                for _im in (rgb_in, alpha_in, rgb_out_im, alpha_big):
                    if _im is not None:
                        try:
                            _im.close()
                        except BaseException:
                            pass
                del rgb_in, alpha_in, rgb_out_im, alpha_big
                try:
                    # 低内存或显存压力较高时释放缓存，避免每张图都强制同步。
                    total,free = vram_info()
                    physical,avail = mem_info_gb()
                    if (free is not None and free < 1.2) or (avail is not None and avail < 2):
                        gc.collect()
                        if free is not None: V.torch.cuda.empty_cache()
                except BaseException:
                    pass

        res["ok"] = ok
        res["skip"] = len(skipped)
        # 取消时剩下没跑的不算失败（用户主动停的），只是没完成
        if not gui.cancel_flag:
            res["failed"] += max(0, len(todo) - ok)
        if not cfg.get("keep_temp") and not res["failed"] and not gui.cancel_flag and work.is_dir():
            shutil.rmtree(work, ignore_errors=True)
            gui.log("中间文件已清理")
        elif res["failed"] and work.is_dir():
            gui.log(f"有 {res['failed']} 张失败，中间文件保留在 {work} 以便排查")
        gui.stat = f"完成 {ok} 张 | 跳过 {len(skipped)} 张"
        if res["failed"]:
            gui.stat += f" | 失败 {res['failed']} 张"
        gui.log("")
        gui.log(gui.stat)
    except BaseException as exc:
        gui.log(f"[错误] {type(exc).__name__}: {exc}")
        res["error"] = f"{type(exc).__name__}: {exc}"
        gui.stat = f"出错：{type(exc).__name__}: {exc}"
    finally:
        if prefetch:
            prefetch.shutdown(wait=True,cancel_futures=True)
        # 根据用户设置保留模型。
        # 就一直占着，直到用户关掉命令行窗口 —— 也就是「跑完内存不下降」。
        if cfg.get("keep_loaded") and pipeline is not None:
            _CACHED_PIPE["pipeline"] = pipeline
            _CACHED_PIPE["models_root"] = str(models_root)
            _CACHED_PIPE["dtype"] = cfg["dtype"]
            gui.log("模型已保留常驻（下次点开始无需重新加载）")
        else:
            _CACHED_PIPE["pipeline"] = None
            _CACHED_PIPE["models_root"] = None
            _CACHED_PIPE["dtype"] = None
            try:
                if pipeline is not None:
                    # free_gpu() 是 VOSR2Model 的方法，Pipeline 本身没有
                    _mdl = getattr(pipeline, "model", None)
                    if _mdl is not None and hasattr(_mdl, "free_gpu"):
                        _mdl.free_gpu()          # 权重挪回 CPU、清 CUDA 缓存
                    elif hasattr(pipeline, "free_gpu"):
                        pipeline.free_gpu()
                    del pipeline
                    pipeline = None
                    gui.log("已释放模型（下次开始会重新载入，约 10 秒）")
            except BaseException:
                pass
            try:
                gc.collect()
                _t = sys.modules.get("torch")
                if _t is not None and _t.cuda.is_available():
                    _t.cuda.synchronize()
                    _t.cuda.empty_cache()
            except BaseException:
                pass
            # 注意：不要对持有活跃 CUDA/WDDM 上下文的当前进程调用
            # SetProcessWorkingSetSize(-1, -1) / EmptyWorkingSet —— 超大图
            # 刚跑完时强行踢出工作集页容易触发 nvlddmkm.sys 0x116 (TDR) 蓝屏。
        res["cancelled"] = bool(gui.cancel_flag)
        with gui.lock:
            gui.elapsed = (round(time.time() - gui.started_at, 1)
                           if gui.started_at else 0.0)
            gui.running = False
            gui.finished = True
            gui.stage = ""
            if gui.preview_errors:
                gui.stat += f" | 预览异常 {gui.preview_errors} 张，详见日志"
            gui.result = dict(res)
        try:
            gui.log(f"日志：{cache / LOG_NAME}")
            with open(cache / LOG_NAME, "w", encoding="utf-8") as fh:
                fh.write("\n".join(gui.lines))
        except BaseException:
            pass


def gui_compress_worker(ccfg: dict, in_dir: Path, out_root: Path,
                        tasks=None) -> None:
    """GUI 独立「图片压缩」标签页的任务线程。"""
    gui = GUI
    res = {"ok": 0, "skip": 0, "failed": 0, "cancelled": False, "error": ""}
    try:
        out_root.mkdir(parents=True, exist_ok=True)
        preview_dir = Path(ccfg["_cache"]) / PREVIEW_DIR_NAME
        max_mb = max(0.1, float(ccfg.get("max_mb") or 20))
        max_bytes = int(max_mb * 1024 * 1024)
        fmt = str(ccfg.get("fmt") or "png").lower()
        keep_alpha = bool(ccfg.get("keep_alpha", True))
        bg = str(ccfg.get("bg") or "white")
        q_min = max(30, min(95, int(ccfg.get("q_min") or 60)))

        gui.log(f"模式：图片压缩   目标 < {max_mb:g} MB   格式={fmt.upper()}   "
                f"保留透明={'是' if keep_alpha else '否'}   最低质量={q_min}")
        gui.log(f"输出目录：{out_root}")

        pairs = []
        if ccfg.get("_action"):
            pass
        elif tasks:
            for t in tasks:
                try:
                    p = Path(str(t.get("path") or ""))
                except Exception:
                    continue
                if not p.is_file() or p.suffix.lower() not in COMPRESS_SUFFIXES:
                    continue
                is_drop = t.get("mode") == "drop"
                pairs.append((p, out_root if is_drop else (p.parent / "_压缩"), False))
            gui.log(f"来自列表：{len(pairs)} 张")
        else:
            pairs = list(scan_tree(in_dir,out_root,True,ccfg.get("c_recursive",False)))
        record,pairs,outputs = batch_plan(ccfg,pairs,True)

        if not pairs:
            gui.log("没有找到支持的图片（PNG / JPEG / WebP / BMP / TIFF）。")
            gui.stat = "没有可压缩的图片"
            gui.finished = True
            return

        def checkpoint():
            wait_if_paused(gui)

        n = len(pairs)
        gui.n = n
        ok = 0
        total_in = total_out = 0
        for idx, (p, dst_dir, is_drop) in enumerate(pairs, 1):
            if gui.cancel_flag:
                gui.log("已取消。")
                break
            gui.cur = idx
            gui.progress("compress", idx - 1, n)
            gui.log("")
            gui.log(f"[{idx}/{n}] {p.name}")
            try:
                checkpoint()
                dst_dir.mkdir(parents=True, exist_ok=True)
                dst_base = outputs[p]
                stamp = p.stat()
                r = shrink_image_smart(
                    p, dst_base, max_bytes, fmt=fmt,
                    keep_alpha=keep_alpha, bg=bg, quality_min=q_min,
                    checkpoint=checkpoint,
                )
                record.mark(p,"done" if r["ok"] else "failed")
                ow, oh, ob = r["orig"]
                nw, nh = r["size"]
                total_in += ob
                total_out += r["bytes"]
                tag = "直拷(已达标)" if r.get("copied") else (
                    f"q={r['quality']}" + (f" 缩放{int(r['scale']*100)}%" if r["scale"] < 0.999 else "")
                )
                status = "OK" if r["ok"] else "仍超标"
                gui.log(f"    {ow}x{oh} ({ob/2**20:.2f} MB) -> {nw}x{nh} "
                        f"({r['bytes']/2**20:.2f} MB)  {tag}  [{status}]")

                preview_card(gui,ccfg,p,r["dst"],stamp,compress=True)
                if r["ok"]:
                    ok += 1
                    if tasks or ccfg.get("_action"): res.setdefault("completed", []).append(str(p))
                else:
                    res["failed"] += 1
                gui.progress("compress", idx, n)
            except KeyboardInterrupt:
                gui.log("已取消。")
                break
            except BaseException as exc:
                record.mark(p,"failed")
                gui.log(f"    [失败] {type(exc).__name__}: {exc}")
                res["failed"] += 1

        res["ok"] = ok
        pct_txt = f"（压缩到 {total_out/total_in*100:.0f}%）" if total_in else ""
        gui.stat = (f"压缩完成 {ok}/{n} 张 | {total_in/2**20:.1f} MB -> "
                    f"{total_out/2**20:.1f} MB {pct_txt}")
        if res["failed"]:
            gui.stat += f" | 超标/失败 {res['failed']} 张"
        gui.log("")
        gui.log(gui.stat)
    except BaseException as exc:
        gui.log(f"[错误] {type(exc).__name__}: {exc}")
        res["error"] = f"{type(exc).__name__}: {exc}"
        gui.stat = f"出错：{type(exc).__name__}: {exc}"
    finally:
        res["cancelled"] = bool(gui.cancel_flag)
        with gui.lock:
            gui.elapsed = (round(time.time() - gui.started_at, 1)
                           if gui.started_at else 0.0)
            gui.running = False
            gui.finished = True
            gui.stage = ""
            if gui.preview_errors:
                gui.stat += f" | 预览异常 {gui.preview_errors} 张，详见日志"
            gui.result = dict(res)



base=CFG
def resolve(data: dict) -> dict:
    c = dict(base)
    c["backend"]=data.get("backend","vosr2")
    try:
        c["upscale"] = max(1, min(4, int(data.get("upscale") or 4)))
    except Exception:
        c["upscale"] = 4
    if c["backend"]=="dat2": c["upscale"]=4
    lv = str(data.get("low_vram") or "auto")
    if lv == "off":
        # 手动：直接用用户选的 DiT / VAE 分块
        try:
            ts = max(128, min(2048, int(data.get("dit") or 512)))
            vt = max(256, min(4096, int(data.get("vae") or 1024)))
        except Exception:
            ts, vt = 512, 1024
        c["low_vram"] = False
        c["tile_size"], c["vae_tile"] = ts, vt
    else:
        c["low_vram"] = True if lv == "on" else "auto"
        c["tile_size"], c["vae_tile"] = base["tile_size"], base["vae_tile"]
        ts, vt = resolve_tiles(c)
        c["tile_size"], c["vae_tile"] = ts, vt
    fmt = str(data.get("fmt") or "png").lower()
    c["out_format"] = fmt if fmt in ("png", "webp", "jpeg", "same") else "png"
    c["preview"] = bool(data.get("preview", True))
    c["clean_output"] = bool(data.get("clean", True))
    c["force"] = bool(data.get("force", False))
    c["keep_loaded"] = bool(data.get("keep_loaded", False))
    align = str(data.get("align") or base["align"]).lower()
    c["align"] = align if align in ("wavelet", "adain", "nofix") else "wavelet"
    try:
        q = max(50, min(100, int(data.get("quality") or 95)))
    except Exception:
        q = 95
    c["jpeg_quality"] = q
    c["webp_quality"] = q
    try:
        c["mask_blur"] = max(0.0, min(10.0, float(data.get("mask_blur", base["mask_blur"]))))
    except Exception:
        c["mask_blur"] = float(base["mask_blur"])
    try:
        c["mask_erode"] = max(0, min(6, int(data.get("mask_erode", base["mask_erode"]))))
    except Exception:
        c["mask_erode"] = int(base["mask_erode"])
    try:
        c["max_mb"] = max(0.0, min(500.0, float(data.get("max_mb") or 0)))
    except Exception:
        c["max_mb"] = 0.0
    return c
