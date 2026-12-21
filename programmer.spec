# -*- mode: python -*-

from pathlib import Path

a = Analysis(['program.py'],
             pathex=[],
             binaries=[],
             datas=[],
             hiddenimports=[],
             hookspath=[],
             runtime_hooks=[],
             excludes=['tqdm', 'scipy', 'pandas', 'sklearn', 'matplotlib', 'numpy', 'tensorflow'],
             noarchive=False)

# The BLE updater is provisioned on demand. Only bundle the LPC tools.
for tool in ('lpc21isp', 'lpc21isp.exe'):
    a.datas.append(('exes/' + tool, str(Path(SPECPATH) / 'exes' / tool), 'DATA'))
a.datas += Tree('./firmwares', prefix='firmwares/')
a.datas += Tree('./icons', prefix='icons/')
a.datas += Tree('./images', prefix='images/')

pyz = PYZ(a.pure)
exe = EXE(pyz,
          a.scripts,
          a.binaries,
          a.datas,
          [],
          name='Programmer',
          debug=False,
          bootloader_ignore_signals=False,
          strip=False,
          upx=False,
          runtime_tmpdir=None,
          console=False,
          icon='./programmer.ico')
