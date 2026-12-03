# -*- mode: python ; coding: utf-8 -*-
# Bindify: Qt-App (PySide6). Bauen: pyinstaller Bindify.spec --noconfirm  ->  dist/Bindify.app (macOS) bzw. dist/Bindify
# (Windows). Rauchtest des fertigen Pakets: <App> --selftest (Exit 0 = alles drin).
import re
import sys

from PyInstaller.utils.hooks import collect_submodules

VERSION = re.search(r'__version__ = "([^"]+)"', open('bindify_qt/__init__.py', encoding='utf-8').read()).group(1)

# Qt-Module, die Bindify nicht braucht (nur QtCore, QtGui, QtWidgets, QtSvg bleiben).
QT_AUS = ['QtNetwork', 'QtQml', 'QtQuick', 'QtQuickWidgets', 'QtQuick3D', 'QtQuickControls2', 'QtWebEngineCore',
          'QtWebEngineWidgets', 'QtWebEngineQuick', 'QtWebChannel', 'QtWebSockets', 'QtWebView', 'QtMultimedia',
          'QtMultimediaWidgets', 'QtSql', 'QtTest', 'QtPrintSupport', 'QtOpenGL', 'QtOpenGLWidgets', 'QtPdf',
          'QtPdfWidgets', 'QtDBus', 'QtDesigner', 'QtHelp', 'QtXml', 'QtConcurrent', 'QtCharts',
          'QtDataVisualization', 'Qt3DCore', 'Qt3DRender', 'Qt3DInput', 'Qt3DLogic', 'Qt3DAnimation',
          'Qt3DExtras', 'QtBluetooth', 'QtNfc', 'QtPositioning', 'QtLocation', 'QtSensors', 'QtSerialPort',
          'QtSerialBus', 'QtStateMachine', 'QtScxml', 'QtRemoteObjects', 'QtSpatialAudio', 'QtTextToSpeech',
          'QtUiTools', 'QtVirtualKeyboard', 'QtGraphs', 'QtGraphsWidgets', 'QtHttpServer', 'QtNetworkAuth',
          'QtSvgWidgets', 'QtShaderTools', 'QtDataVisualizationQml', 'QtQuickTest', 'QtAxContainer']

# Qt-Dateien, die im Paket nichts nützen. Ordner: ganze Pfadsegmente. Plugins: Dateiname ohne „lib“ und Endung, nur im
# genannten Plugin-Ordner. Übersetzungen: nur qtbase_de.qm bleibt (deutsche Qt-Dialoge, siehe bindify_qt.app.qt_deutsch).
ORDNER_AUS = ['generic', 'networkinformation', 'tls', 'platformthemes', 'qmltooling', 'position', 'sensors',
              'sqldrivers', 'multimedia', 'printsupport', 'geoservices', 'designer', 'virtualkeyboard', 'renderers',
              'renderplugins', 'scxmldatasources', 'texttospeech', 'webview', 'egldeviceintegrations',
              'xcbglintegrations', 'qtwebengine', 'QtWebEngine']
PLUGINS_AUS = {
    'imageformats': {'qtiff', 'qwebp', 'qgif', 'qicns', 'qwbmp', 'qtga', 'qpdf', 'qmacjp2', 'qmacheif'},   # Bilder liest PIL
    'platforms': {'qminimal', 'qlinuxfb', 'qeglfs', 'qvnc', 'qwebgl', 'qdirect2d'},                         # offscreen bleibt
    'platforminputcontexts': {'qtvirtualkeyboardplugin'},   # braucht QtQuick; andere Eingabemethoden bleiben
}
UEBERSETZUNGEN_BEHALTEN = {'qtbase_de.qm'}
# Qt-Bibliotheken, die QtWidgets/QtGui nicht zum Laufen braucht (QtDBus bleibt: QtGui auf macOS linkt es) und die Modelle
# der optionalen pymupdf-Layout-Analyse (braucht onnxruntime, in Bindify ungenutzt). Teilzeichenfolgen des Zielpfads.
PFADE_AUS = ['QtQml', 'QtQuick', 'QtPdf', 'QtNetwork', 'QtOpenGL', 'QtVirtualKeyboard', 'pymupdf/layout/resources/onnx']


def weglassen(ziel):
    pfad = ziel.replace('\\', '/')
    teile = pfad.split('/')
    name = teile[-1]
    if any(o in teile[:-1] for o in ORDNER_AUS):
        return True
    if 'translations' in teile[:-1] and name not in UEBERSETZUNGEN_BEHALTEN:
        return True
    if len(teile) > 1 and teile[-2] in PLUGINS_AUS:
        stamm = name.split('.')[0]
        if stamm.startswith('lib'):
            stamm = stamm[3:]
        if stamm in PLUGINS_AUS[teile[-2]]:
            return True
    return any(s in pfad for s in PFADE_AUS)


a = Analysis(
    ['bindify_qt/__main__.py'],
    pathex=['.'],
    binaries=[],
    # Blender lädt die Szene als eigene Datei samt ihren Modulen (buchgeometrie, plattform): sie liegen als Dateien im
    # Paket. textebene und alle bindify-Module kommen über die Importe mit.
    datas=[('blender_szene.py', '.'), ('buchgeometrie.py', '.'), ('plattform.py', '.'),
           ('assets/hand.blend', 'assets'), ('assets/icon/bindify_256.png', 'assets/icon'),
           ('bindify_qt/ressourcen', 'bindify_qt/ressourcen'), ('bindify/rezepte_daten', 'bindify/rezepte_daten'),
           ('THIRD_PARTY_LICENSES.txt', '.'), ('LICENSE', '.')],
    # spät importiert (Render-Dienst, Anordnung, CLI-Kern); fontTools: PyMuPDF importiert fontTools.subset erst beim
    # PDF-Export und fontTools lädt seine Tabellen-Module dynamisch, ohne sie wären Export-PDFs unverkleinert.
    hiddenimports=['bindify.cli', 'anordnung', 'bindify.konstanten', 'bindify.buch', 'bindify.boegen',
                   'bindify.kodierung', 'bindify.renderer', 'PySide6.QtSvg']
                  + collect_submodules('fontTools.subset') + collect_submodules('fontTools.ttLib.tables'),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Nicht benötigte Schwergewichte aus der Python-Installation.
    excludes=['torch', 'torchvision', 'torchaudio', 'pyarrow', 'cv2', 'onnxruntime', 'grpc',
              'transformers', 'scipy', 'cryptography', 'botocore', 'boto3', 'lxml', 'pandas',
              'sklearn', 'matplotlib', 'IPython', 'jedi', 'pytest', 'sympy', 'numba', 'llvmlite',
              'tensorflow', 'h5py', 'skimage', 'openpyxl', 'sqlalchemy', 'psutil', 'zmq',
              'notebook', 'jupyter', 'nltk', 'spacy', 'tokenizers', 'huggingface_hub',
              'safetensors', 'google', 'pydantic', 'yaml', 'requests', 'urllib3', 'aiohttp',
              'tkinter', '_tkinter', 'PySide6.QtAsyncio'] + ['PySide6.' + m for m in QT_AUS],
    noarchive=False,
    optimize=0,
)
a.binaries = [b for b in a.binaries if not weglassen(b[0])]
a.datas = [d for d in a.datas if not weglassen(d[0])]
pyz = PYZ(a.pure)

# onedir: Die App enthält ihre Dateien fertig entpackt. Onefile würde bei jedem Start alles in einen temporären Ordner
# auspacken (langsam, bei Absturz bleibt Müll liegen); außerdem bleiben die Qt-Bibliotheken so austauschbar (LGPL).
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Bindify',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icon/bindify.ico',   # Windows-Programmsymbol (auf macOS ignoriert, dort .icns im Bundle)
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='Bindify')
if sys.platform == 'darwin':   # App-Bundle nur auf macOS; Windows liefert den Ordner dist/Bindify (EXE + COLLECT)
    app = BUNDLE(
        coll,
        name='Bindify.app',
        icon='assets/icon/bindify.icns',
        bundle_identifier='de.bindify.app',
        version=VERSION,
        info_plist={
            'CFBundleName': 'Bindify',
            'CFBundleDisplayName': 'Bindify',
            'CFBundleShortVersionString': VERSION,
            'CFBundleVersion': VERSION,
            'NSHighResolutionCapable': True,
            # Kein App Nap: im Hintergrund würde macOS Bindify und den von ihm gestarteten Blender auf die
            # Effizienzkerne drosseln (Render dauert dann viel länger)
            'LSAppNapIsDisabled': True,
            'LSMinimumSystemVersion': '14.0',
            # Doppelklick auf Projekte, PDFs/Bilder aufs Dock-Symbol ziehen, „Öffnen mit“ (kommt als QEvent.FileOpen)
            'CFBundleDocumentTypes': [
                {'CFBundleTypeName': 'Bindify-Projekt', 'CFBundleTypeRole': 'Editor', 'LSHandlerRank': 'Owner',
                 'CFBundleTypeExtensions': ['bindify'], 'CFBundleTypeIconFile': 'bindify.icns'},
                {'CFBundleTypeName': 'PDF-Dokument', 'CFBundleTypeRole': 'Viewer', 'LSHandlerRank': 'Alternate',
                 'LSItemContentTypes': ['com.adobe.pdf']},
                {'CFBundleTypeName': 'Bild', 'CFBundleTypeRole': 'Viewer', 'LSHandlerRank': 'Alternate',
                 'LSItemContentTypes': ['public.png', 'public.jpeg', 'public.tiff']},
            ],
        },
    )
