"""Assemble the field monitor and the checksum-pinned Windows embedded runtime."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from package_syncdaq_monitor import ROOT,inputs


PYTHON_SHA256="9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
START=r"""@echo off
setlocal
cd /d "%~dp0"
set OPENBLAS_NUM_THREADS=1
set OMP_NUM_THREADS=1
set MKL_NUM_THREADS=1
"%~dp0runtime\python.exe" -B -X utf8 -m experiments.realtime_response.dashboard --port 8876 %*
"""


def package(runtime,wheels,out):
    if sha256(runtime.read_bytes()).hexdigest()!=PYTHON_SHA256:
        raise ValueError("Windows x64 Python 3.13.17 embedded runtime hash mismatch")
    if out.exists():
        raise FileExistsError(out)
    with TemporaryDirectory(prefix="syncdaq_runtime_") as tmp:
        root=Path(tmp)
        dest=root/"runtime"
        dest.mkdir()
        with ZipFile(runtime) as z:
            z.extractall(dest)
        # Point the isolated interpreter only at the bundled libraries and application.
        (dest/"python313._pth").write_text("python313.zip\n.\nLib/site-packages\n..\n",encoding="ascii")
        subprocess.run([sys.executable,"-m","pip","install","--no-index","--only-binary=:all:",
                        "--find-links",str(wheels),"--no-compile","--target",str(dest/"Lib/site-packages"),
                        "-r",str(ROOT/"experiments/realtime_response/field_requirements.txt")],check=True)
        manifest={}
        for name,data in inputs():
            p=root/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(data)
            manifest[name]=sha256(data).hexdigest()
        (root/"APP_SHA256.json").write_text(json.dumps(manifest,indent=2,sort_keys=True)+"\n",encoding="ascii")
        (root/"start_monitor.cmd").write_text(START,encoding="ascii")
        runtime_note=(
            f"# SyncDAQ 监测台：Windows x64 免安装包\n\n版本：`{out.stem}`\n\n"
            "在实验机解压后运行 `start_monitor.cmd`，从 SSH 启动则用 `.\\start_monitor.cmd --no-open`。"
            "访问 http://127.0.0.1:8876，不需要事先装 Python 或联网。"
            "实时跟随模式可留空，由监测台只读跟随 `D:\\data` 中正在增长的一条 TDMS，不接管采集卡。\n\n"
            "在本机查看历史文件时，选「已保存 TDMS 回放」，再选择本机的 TDMS。"
            "仅在已确认背景来源时才启用标定。默认端口占用时可用 `.\\start_monitor.cmd --port 8879`。\n\n"
            "先运行 `.\\experiments\\realtime_response\\syncdaq_probe.ps1 -Path D:\\data` 观察文件是否持续增长。"
            "经操作者确认后，用另开的短测试记录验证共享只读和采集中出判决，再与结束后的普通回放比对。"
            "不要拿正在进行的正式采集做第一次并发试验。FIELD_SETUP.md 包含现场计时和回放对照的命令，安装 Python 的步骤只适用于源码包。\n\n"
            "本包包含 Python.org 3.13.17 嵌入式 x64 运行时和 PyPI 依赖及其许可证；不含实验波形。"
            "`APP_SHA256.json` 记录应用文件和模型的校验值。\n"
        )
        (root/"START_HERE.md").write_text(runtime_note,encoding="utf-8")
        env=dict(os.environ)
        for key in ("PYTHONHOME","PYTHONPATH"):
            env.pop(key,None)
        subprocess.run([str(dest/"python.exe"),"-B","-X","utf8","-c",
                        "import numpy, scipy, nptdms, matplotlib; "
                        "from experiments.realtime_response.comb_backend import load_comb; "
                        "assert nptdms.__version__=='1.10.0'; load_comb(); "
                        "print('Bundled Python and TC2 comb backend loaded')"],cwd=root,env=env,check=True)
        subprocess.run([str(dest/"python.exe"),"-B","-m","experiments.realtime_response.dashboard","--help"],
                       cwd=root,env=env,check=True)
        subprocess.run([str(dest/"python.exe"),"-B","-m","experiments.realtime_response.verify_syncdaq","--help"],
                       cwd=root,env=env,check=True)
        with ZipFile(out,"x",compression=ZIP_DEFLATED,compresslevel=5) as z:
            for file in sorted(root.rglob("*")):
                if file.is_file():
                    z.write(file,file.relative_to(root).as_posix())
    print(out,flush=True)
    with out.open("rb") as f:
        import hashlib
        print(out.stat().st_size,"bytes; SHA256",hashlib.file_digest(f,"sha256").hexdigest(),flush=True)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--runtime",type=Path,required=True)
    p.add_argument("--wheels",type=Path,required=True)
    p.add_argument("--output",type=Path,default=ROOT/"deliverables/syncdaq_monitor_win64_20261203.zip")
    a=p.parse_args()
    package(a.runtime.resolve(),a.wheels.resolve(),a.output.resolve())
