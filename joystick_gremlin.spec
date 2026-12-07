# -*- mode: python ; coding: utf-8 -*-

import os

# Properly enumerate all files required for the action_plugins and
# container_plugins system.
action_plugins_files = []
for root, _, files in os.walk("action_plugins"):
    for fname in files:
        if fname.endswith(".pyc"):
            continue
        action_plugins_files.append((os.path.join(root, fname), root))

datas = [
    ("gfx", "gfx"),
    ("style/qml", "style/qml"),
    ("device_db.json", "."),
    ("version.json", "."),
    ("changelog.md", "."),
]
datas.extend(action_plugins_files)
binaries = [
    ("vjoy/vJoyInterface.dll", "."),
    ("dill/dill.dll", "."),
    ("dill/dill2.dll", "."),
]

# List all action plugin code files by their import name as pyinstaller
# doesn't pick them all up automatically.
hidden_imports = [
    "action_plugins",
    "action_plugins.axis_delta",
    "action_plugins.chain",
    "action_plugins.change_mode",
    "action_plugins.common",
    "action_plugins.condition",
    "action_plugins.condition.comparator",
    "action_plugins.condition.condition",
    "action_plugins.description",
    "action_plugins.double_tap",
    "action_plugins.dual_axis_deadzone",
    "action_plugins.hat_buttons",
    "action_plugins.load_profile",
    "action_plugins.macro",
    "action_plugins.map_to_keyboard",
    "action_plugins.map_to_logical_device",
    "action_plugins.map_to_mouse",
    "action_plugins.map_to_vjoy",
    "action_plugins.merge_axis",
    "action_plugins.pause_resume",
    "action_plugins.play_sound",
    "action_plugins.response_curve",
    "action_plugins.root",
    "action_plugins.run_command",
    "action_plugins.smart_toggle",
    "action_plugins.split_axis",
    "action_plugins.tempo",
    "action_plugins.text_to_speech",
    "action_plugins.virtual_button",
    "gremlin.ui",
    "gremlin.ui.action_model",
    "gremlin.ui.backend",
    "gremlin.ui.device",
    "gremlin.ui.icon_provider",
    "gremlin.ui.option",
    "gremlin.ui.profile",
    "gremlin.ui.script",
    "gremlin.ui.system_tray",
    "gremlin.ui.theme_manager",
    "gremlin.ui.tools",
    "gremlin.ui.type_aliases",
    "gremlin.ui.util",
    "gremlin.ui.window_geometry",
    "miniaudio",
    "_cffi_backend",
]

exclude_imports = [
    "pythonwin",
    "pywin",
    "pywin.debugger",
    "pywin.debugger.dbgcon",
    "pywin.dialogs",
]

def analyze(script):
    return Analysis(
        [script],
        pathex=[],
        binaries=binaries,
        datas=datas,
        hiddenimports=hidden_imports,
        excludes=exclude_imports,
        hookspath=[],
        hooksconfig={},
        runtime_hooks=[],
        noarchive=False,
        optimize=0,
    )


a = analyze("joystick_gremlin.py")
# Command line R13 profile converter, shipped next to the main executable.
a_convert = analyze("convert_r13_profile.py")

# Implementation of a library exclusion system to remove huge and unneeded
# Qt libraries.
to_exclude = [
    "opengl32sw.dll",
    "Qt6DataVisualization.dll",
    "Qt6DataVisualizationQml.dll",
    "Qt6Graphs.dll",
    "Qt6Location.dll",
    "Qt6Pdf.dll",
    "Qt6PdfQuick.dll",
    "Qt6Positioning.dll",
    "Qt6PositioningQuick.dll",
    "Qt6Quick3D.dll",
    "Qt6Quick3DAssetImport.dll",
    "Qt6Quick3DAssetUtils.dll",
    "Qt6Quick3DEffects.dll",
    "Qt6Quick3DHelpers.dll",
    "Qt6Quick3DHelpersImpl.dll",
    "Qt6Quick3DParticleEffects.dll",
    "Qt6Quick3DParticles.dll",
    "Qt6Quick3DRuntimeRender.dll",
    "Qt6Quick3DSpatialAudio.dll",
    "Qt6Quick3DUtils.dll",
    "Qt6Quick3DXr.dll",
    "Qt6QuickControls2FluentWinUI3StyleImpl.dll",
    "Qt6QuickControls2Fusion.dll",
    "Qt6QuickControls2FusionStyleImpl.dll",
    "Qt6QuickControls2Imagine.dll",
    "Qt6QuickControls2ImagineStyleImpl.dll",
    "Qt6QuickControls2Material.dll",
    "Qt6QuickControls2MaterialStyleImpl.dll",
    "Qt6QuickControls2WindowsStyleImpl.dll",
    "Qt6QuickTimeline.dll",
    "Qt6QuickTimelineBlendTrees.dll",
    "Qt6QuickVectorImage.dll",
    "Qt6QuickVectorImageGenerator.dll",
    "Qt6RemoteObjects.dll",
    "Qt6RemoteObjectsQml.dll",
    "Qt6Scxml.dll",
    "Qt6ScxmlQml.dll",
    "Qt6Sensors.dll",
    "Qt6SensorsQuick.dll",
    "Qt6ShaderTools.dll",
    "Qt6SpatialAudio.dll",
    "Qt6Sql.dll",
    "Qt6WebChannel.dll",
    "Qt6WebChannelQuick.dll",
    "Qt6WebEngineCore.dll",
    "Qt6WebEngineQuick.dll",
    "Qt6WebEngineQuickDelegatesQml.dll",
    "Qt6WebSockets.dll",
    "Qt6WebView.dll",
    "Qt6WebViewQuick.dll",
    "Qt63DAnimation.dll",
    "Qt63DCore.dll",
    "Qt63DExtras.dll",
    "Qt63DInput.dll",
    "Qt63DLogic.dll",
    "Qt63DQuick.dll",
    "Qt63DQuickAnimation.dll",
    "Qt63DQuickExtras.dll",
    "Qt63DQuickInput.dll",
    "Qt63DQuickLogic.dll",
    "Qt63DQuickRender.dll",
    "Qt63DQuickScene2D.dll",
    "Qt63DQuickScene3D.dll",
    "Qt63DRender.dll",
]
directory_excludes = [
    "Pythonwin",
    "PySide6\\translations",
    # QML modules whose backing Qt libraries are excluded above.
    "PySide6\\qml\\Qt3D",
    "PySide6\\qml\\QtDataVisualization",
    "PySide6\\qml\\QtGraphs",
    "PySide6\\qml\\QtLocation",
    "PySide6\\qml\\QtPositioning",
    "PySide6\\qml\\QtQuick3D",
    "PySide6\\qml\\QtQuick\\Controls\\FluentWinUI3",
    "PySide6\\qml\\QtQuick\\Controls\\Fusion",
    "PySide6\\qml\\QtQuick\\Controls\\Imagine",
    "PySide6\\qml\\QtQuick\\Controls\\Material",
    "PySide6\\qml\\QtQuick\\Controls\\Windows",
    "PySide6\\qml\\QtQuick\\LocalStorage",
    "PySide6\\qml\\QtQuick\\Pdf",
    "PySide6\\qml\\QtQuick\\Scene2D",
    "PySide6\\qml\\QtQuick\\Scene3D",
    "PySide6\\qml\\QtQuick\\Timeline",
    "PySide6\\qml\\QtQuick\\VectorImage",
    "PySide6\\qml\\QtRemoteObjects",
    "PySide6\\qml\\QtScxml",
    "PySide6\\qml\\QtSensors",
    "PySide6\\qml\\QtWebChannel",
    "PySide6\\qml\\QtWebEngine",
    "PySide6\\qml\\QtWebSockets",
    "PySide6\\qml\\QtWebView",
]

def filter_toc(analysis):
    """Only keep binaries and data we actually want, excluding a bunch of Qt
    libraries."""

    def skip(dest):
        # Skip directories we want to exclude entirely.
        return any(
            dest.lower().startswith(directory.lower())
            for directory in directory_excludes
        )

    analysis.binaries = [
        (dest, source, kind)
        for (dest, source, kind) in analysis.binaries
        # Only add files not on the exclude list.
        if not skip(dest) and os.path.split(dest)[1] not in to_exclude
    ]
    analysis.datas = [
        (dest, source, kind)
        for (dest, source, kind) in analysis.datas
        if not skip(dest)
    ]


filter_toc(a)
filter_toc(a_convert)

pyz = PYZ(a.pure)

single_folder = True

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="joystick_gremlin",
    debug=False,
    bootloader_ignore_signals=False,
    exclude_binaries=single_folder,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="gfx\\icon.ico",
)
if single_folder:
    exe_convert = EXE(
        PYZ(a_convert.pure),
        a_convert.scripts,
        [],
        exclude_binaries=True,
        name="convert_r13_profile",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        console=True,
        icon="gfx\\icon.ico",
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        exe_convert,
        a_convert.binaries,
        a_convert.datas,
        strip=False,
        upx=True,
        upx_exclude=[],
        name="joystick_gremlin",
    )
