"""Build the geometry-only decoder from local source. No installation."""
from pathlib import Path
import os, shutil, subprocess, sys
from tempfile import TemporaryDirectory
from standard import digest, build, require

HERE = Path(__file__).resolve().parent
LIB = 'reader'+('.dll' if sys.platform=='win32' else '.dylib' if sys.platform=='darwin' else '.so')


def compile_reader(output, compiler=None):
    target = output/LIB
    require(not target.exists(),'Decoder output already exists')
    cc = compiler or shutil.which('cc') or shutil.which('clang') or shutil.which('zig')
    require(cc, 'Supply --cc with the path to Zig, Clang or GCC')
    zig = Path(cc).stem.lower()=='zig'
    cmd = [str(cc)]+(['cc'] if zig else [])
    args = ['-std=c11','-O3','-ffp-contract=off','-fwrapv','-Wall',
            '-dynamiclib' if sys.platform=='darwin' else '-shared']
    if sys.platform!='win32':
        args += ['-fPIC']
    env = os.environ.copy()
    if zig:
        env['ZIG_LOCAL_CACHE_DIR'] = str(output/'cache')
        env.setdefault('ZIG_GLOBAL_CACHE_DIR',str(output/'global'))
    libs = [] if sys.platform=='win32' else ['-lm']
    subprocess.run(cmd+args+[str(HERE/'native/uv.c'),'-o',str(target)]+libs,check=True,cwd=output,env=env)
    version = subprocess.check_output(cmd+['--version'],env=env,text=True).splitlines()[0]
    return dict(compiler=version,flags=args,sha256=digest(target),bytes=target.stat().st_size)


def encode(source,output):
    node = shutil.which('node')
    require(node, 'Node 24 required for the native experiment encoder')
    with TemporaryDirectory(dir=output) as temp:
        subprocess.run([node,'--no-warnings',str(HERE/'native/encode.mjs'),str(source),temp],
                       check=True,cwd=output)
        result = build(source,output/'native.db',Path(temp))
    result['node'] = subprocess.check_output([node,'--version'],text=True).strip()
    return result
