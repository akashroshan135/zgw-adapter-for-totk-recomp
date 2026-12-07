"""Build an isolated Photo Mode candidate using the installed recomp toolchain.
Never replaces the installed executable. Native recomp sources remain owned by their authors.
"""
from pathlib import Path
import subprocess, re, shutil, argparse
ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--game-root',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
KIT=args.game_root.resolve()/'build-kit'
CACHE=args.game_root.resolve()/'build-cache/work/build'
OUT=args.output.resolve()
OUT.mkdir(exist_ok=True)
def run(args):
 subprocess.run([str(a) for a in args],cwd=KIT,check=True)
ninja=(CACHE/'build.ninja').read_text()
flags=re.search(r'^rtflags = (.+)$',ninja,re.M).group(1)
flags=re.sub(r'-fprofile-use=\S+','',flags)
import shlex
base=shlex.split(flags,posix=False)
base+=['-I',str(ROOT/'src')]
cc=KIT/'llvm/bin/clang.exe'
for name in ['freecam','input','photo','hud','game_hud','wheel','audio','menu_native']:
 ext='.cpp' if name in ('hud','menu_native') else '.c'
 run([cc,*base,'-c',ROOT/'src'/ (name+ext),'-o',OUT/(name+'.o')])
lib=OUT/'libtotkrt-photo.a'
shutil.copy2(KIT/'runtime/libtotkrt.a',lib)
run([KIT/'llvm/bin/llvm-ar.exe','d',lib,'input.o','menu.o'])
line=next(l for l in ninja.splitlines() if l.startswith('build ') and ': link_lib ' in l)
objects=line.split(': link_lib ',1)[1].split(' | ',1)[0].split()
objects=[o for o in objects if not o.endswith('/freecam.o')]
objects += [str(OUT/(name+'.o')) for name in ['freecam','input','photo','hud','game_hud','wheel','audio','menu_native']]
rsp=OUT/'photo.rsp'
rsp.write_text('\n'.join('"'+o.replace(chr(92),'/')+'"' for o in objects))
libs=re.search(r'^libs = (.+)$',ninja,re.M).group(1)
run([cc,'-fuse-ld=lld','-Wl,--stack,16777216','@'+str(rsp),'-Wl,--wrap=rt_write_png','-Wl,--wrap=_Z35ImGui_ImplVulkan_CreateFontsTexturev','-Wl,--wrap=menu_cursor_poll','-Wl,--wrap=menu_overlay_frame','-Wl,--wrap=_ZN5ImGui6RenderEv','-Wl,--whole-archive',lib,'-Wl,--no-whole-archive',*shlex.split(libs,posix=False),'-o',OUT/'totk-photo.exe'])
print('Candidate:',OUT/'totk-photo.exe')
