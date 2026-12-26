"""
R1 BIOS Tool - All-in-One Build Script
=======================================
Usage: python build.py

What this script does:
1. Compiles main.py with all required modules -> dist/R1_BIOS_TOOL/
2. Compiles standalone pyrunner.exe into dist/R1_BIOS_TOOL/
3. Copies external runtime directories (Firmware_Repository, external tools, etc.)

Files INCLUDED in the compiled app:
  - All Python modules imported by main.py (auto by PyInstaller)
  - assets/ folder (logo, icons)
  - translations/ folder (language files)
  - BIOSUtilities/ folder (biosutilities Python library)
  - brands/ and rg_engine/ packages
  - password_unlock_engine and all repair engines

Files NOT included (they are external, placed alongside exe):
  - Firmware_Repository/
  - external/ (UniExtract, 7z, and other extraction tools)
  - ME Analyzer/
  - MCExtractor/
  - BGScriptTool/
  - MCS-Parser/
  - WORKSPACE/
"""

import os
import sys
import stat
import shutil
import subprocess
import time

_app_root = os.path.dirname(os.path.abspath(__file__))

# ─── RESOLVE CORRECT PYTHON + PYINSTALLER EXECUTABLE ────────────────────────
# System Python (Python 3.13) has PyInstaller + PySide6 6.11.2 cleanly installed.
# We do NOT use .venv because it has an outdated/broken PySide6 6.11.0 from another machine.

_SYSTEM_PYTHON = r"C:\Users\R1 LAB\AppData\Local\Programs\Python\Python313\python.exe"

# Prefer the known absolute path; fallback to the running interpreter
if os.path.exists(_SYSTEM_PYTHON):
    _PYTHON_EXE = _SYSTEM_PYTHON
else:
    _PYTHON_EXE = sys.executable

_PYINSTALLER_CMD = [_PYTHON_EXE, "-m", "PyInstaller"]
print(f"[BUILD] Python    : {_PYTHON_EXE}")
print(f"[BUILD] PyInstaller: {_PYTHON_EXE} -m PyInstaller")


# ─── CONFIGURATION ────────────────────────────────────────────────────────────

APP_NAME        = "R1_BIOS_TOOL"
MAIN_SCRIPT     = "main.py"
ICON_PATH       = os.path.join(_app_root, "assets", "icon.ico")

# Folders to bundle inside the compiled app alongside the exe
BUNDLE_DATA_DIRS = [
    ("assets", "assets"),                               # Logo, SVG icons
    ("translations", "translations"),                   # Language JSON files
    ("BIOSUtilities", "BIOSUtilities"),                 # biosutilities root (for path resolution)
    (os.path.join("BIOSUtilities", "biosutilities"),
     "biosutilities"),                                  # biosutilities Python package (critical!)
    ("brands", "brands"),                               # Brand plugins folder
    ("rg_engine", "rg_engine"),                         # BIOS RG Fix engine modules
    ("unlock_engines", "unlock_engines"),               # Modular brand-specific unlock engines
    ("R1_CSME_Analyzer", "R1_CSME_Analyzer"),           # Native R1 CSME Analyzer engine
    ("R1_Universal_Extractor", "R1_Universal_Extractor"), # Native R1 Universal BIOS Extractor
]

# External folders NOT bundled into the exe but placed next to it in dist/
EXTERNAL_RUNTIME_DIRS = [
    "Firmware_Repository",
    "external",        # Contains UniExtract, 7z, and other extraction tools
    "MCExtractor",     # Added for Microcode Audit
    "BGScriptTool",    # Added for BIOS Guard Analysis
    "MCS-Parser",      # Added for additional parsing
    "WORKSPACE",       # User workspace (created at runtime if missing)
    "AutoPatch_Scripts", # AutoPatch scripts, manifest, and deployer
]

# ─── HELPERS ──────────────────────────────────────────────────────────────────

def stage_customer_config(project_root, dist_root):
    """Stage only the public configuration used by the desktop client."""
    source = os.path.join(project_root, "config")
    target = os.path.join(dist_root, "config")
    os.makedirs(target, exist_ok=True)
    for private_name in ("github_token.json", "key_generator_config.json"):
        stale = os.path.join(target, private_name)
        if os.path.isfile(stale):
            os.remove(stale)  # Staged copy only, never the developer configuration.
    # Stage only the public URL; never copy credentials or arbitrary extra keys.
    import json
    from activation_client import valid_endpoint
    endpoint_source = os.path.join(source, "activation_service.json")
    endpoint_target = os.path.join(target, "activation_service.json")
    if os.path.isfile(endpoint_source):
        with open(endpoint_source, encoding="utf-8-sig") as stream:
            public = json.load(stream)
        if set(public) != {"endpoint"}:
            raise ValueError("Activation configuration may contain only the public HTTPS endpoint.")
        with open(endpoint_target, "w", encoding="utf-8") as stream:
            json.dump({"endpoint": valid_endpoint(public["endpoint"])}, stream)
    else:
        if os.path.isfile(endpoint_target):
            os.remove(endpoint_target)
        print("  [WARNING] No publisher activation URL configured: new-device activation is not release-ready.")
    for name in ("report_settings.json", "requirements.json"):
        shutil.copy2(os.path.join(source, name), os.path.join(target, name))


def check_customer_license_defaults(project_root):
    """Do not build a distributable that reconstructs a publisher token on the client."""
    import ast
    with open(os.path.join(project_root, "license_manager.py"), encoding="utf-8-sig") as stream:
        tree = ast.parse(stream.read())
    for assignment in tree.body:
        if not isinstance(assignment, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == "DEFAULT_CLIENT_SYNC" for target in assignment.targets):
            continue
        if not isinstance(assignment.value, ast.Dict):
            raise RuntimeError("Review the customer license default configuration before packaging.")
        for key, value in zip(assignment.value.keys, assignment.value.values):
            if isinstance(key, ast.Constant) and key.value == "github_token":
                if not isinstance(value, ast.Constant) or value.value not in (None, ""):
                    raise RuntimeError("Customer license defaults contain a publisher credential; a token-free activation flow is required.")


def safe_win_path(p):
    abs_p = os.path.abspath(p)
    if sys.platform == "win32" and not abs_p.startswith("\\\\?\\"):
        return "\\\\?\\" + abs_p
    return abs_p

def _on_rm_error(func, path, exc_info):
    """Error handler for shutil.rmtree: strips read-only flag and retries."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception as e:
        print(f"  [!] Could not remove {path}: {e}")

def force_rmtree(path):
    """Remove a directory tree, clearing read-only flags on all files first.
    Uses both 'attrib -r /s /d' (Windows) and chmod to handle all edge cases."""
    safe_path = safe_win_path(path)
    if not os.path.exists(safe_path):
        return
    # Step 1: Use Windows attrib command to strip read-only from all files/dirs
    try:
        subprocess.run(
            ["attrib", "-r", "-h", "-s", f"{path}\\*", "/s", "/d"],
            capture_output=True, timeout=30
        )
    except Exception:
        pass
    # Step 2: Also use Python chmod to handle remaining cases
    for root, dirs, files in os.walk(safe_path):
        for f in files:
            try:
                os.chmod(os.path.join(root, f), stat.S_IWRITE | stat.S_IREAD)
            except Exception:
                pass
        for d in dirs:
            try:
                os.chmod(os.path.join(root, d), stat.S_IWRITE | stat.S_IREAD)
            except Exception:
                pass
    try:
        os.chmod(safe_path, stat.S_IWRITE | stat.S_IREAD)
    except Exception:
        pass
    # Step 3: rmtree with error handler that strips read-only and retries
    shutil.rmtree(safe_path, onerror=_on_rm_error)
    if os.path.exists(safe_path):
        time.sleep(1.0)
        shutil.rmtree(safe_path, onerror=_on_rm_error)
    if os.path.exists(safe_path):
        time.sleep(1.5)
        shutil.rmtree(safe_path, ignore_errors=True)


def run(cmd: list, cwd=None):
    print(f"\n> Running: {' '.join(str(x) for x in cmd)}\n")
    result = subprocess.run(cmd, cwd=cwd)
    if result.returncode != 0:
        print(f"\n[FAIL] Command failed with exit code {result.returncode}")
        print("  If PyInstaller is missing, run:  pip install pyinstaller")
        sys.exit(1)

def find_iscc():
    """Locate Inno Setup Command-Line Compiler (ISCC.exe)."""
    candidates = [
        r"C:\Program Files\Inno Setup 7\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Users\R1 LAB\AppData\Local\Programs\Inno Setup 7\ISCC.exe",
        r"C:\Users\R1 LAB\AppData\Local\Programs\Inno Setup 6\ISCC.exe",
        shutil.which("ISCC.exe"),
        shutil.which("ISCC"),
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None

def banner(text: str):
    print(f"\n{'='*55}")
    print(f"  {text}")
    print(f"{'='*55}")

# Fail before terminating processes or clearing an existing installer build.
subprocess.run(
    [_PYTHON_EXE, "-c", "from PIL import Image, ImageOps, _imaging, _webp"],
    check=True,
)

# ─── PRE-CLEAN: Wipe entire dist/ and build/ folders ─────────────────────────
# Ensures no old/stale files survive between builds.

DIST_DIR = "dist"
BUILD_DIR = "build"

banner("PRE-CLEAN  |  Terminating running instances & wiping old dist/ and build/")
try:
    subprocess.run(["taskkill", "/F", "/IM", f"{APP_NAME}.exe", "/T"], capture_output=True)
    subprocess.run(["taskkill", "/F", "/IM", "pyrunner.exe", "/T"], capture_output=True)
    subprocess.run(["taskkill", "/F", "/IM", "R1 Edtor installer.exe", "/T"], capture_output=True)
    subprocess.run(["taskkill", "/F", "/IM", "ISCC.exe", "/T"], capture_output=True)
    time.sleep(1.5)  # Wait for OS to fully release file locks
    # Strip read-only from the whole dist folder before wipe
    subprocess.run(["attrib", "-r", "-h", "-s", "dist\\*", "/s", "/d"],
                   capture_output=True, cwd=_app_root)
    time.sleep(0.5)
except Exception:
    pass

for clean_dir in [DIST_DIR, BUILD_DIR]:
    if os.path.exists(clean_dir):
        force_rmtree(clean_dir)
        print(f"  [DELETED]  {clean_dir}/")
os.makedirs(DIST_DIR, exist_ok=True)
os.makedirs(BUILD_DIR, exist_ok=True)
print("  [OK] Clean workspace ready. Starting fresh build...")

# ─── STEP 1: COMPILE MAIN APP ─────────────────────────────────────────────────

banner("Step 1/4  |  Compiling Main Application")

main_cmd = _PYINSTALLER_CMD + [
    "--noconfirm",
    "--onedir",
    "--noconsole",
    "--name", APP_NAME,
    # Add biosutilities source + project root to the analysis path
    "--paths", "BIOSUtilities",
    "--paths", _app_root,
]

# ── CRITICAL: Collect ALL of PySide6 and shiboken6 ──
# Without this, libshiboken cannot import PySide6.QtGui in the frozen exe!
main_cmd += [
    "--collect-all", "PySide6",
    "--collect-all", "shiboken6",
    # Include Pillow native modules and image plugins in new installations too.
    "--collect-all", "PIL",
]

# Bundle required data directories
for src, dest in BUNDLE_DATA_DIRS:
    if os.path.exists(src):
        main_cmd += ["--add-data", f"{src};{dest}"]
    else:
        print(f"  [!] Skipping '{src}' - folder not found.")

if os.path.exists(ICON_PATH):
    main_cmd += ["--icon", ICON_PATH]

# ── BIOSUTILITIES HIDDEN IMPORTS (critical for advanced_extractor.py) ──
BIOSUTILITIES_HIDDEN_IMPORTS = [
    "biosutilities",
    "biosutilities.common",
    "biosutilities.common.templates",
    "biosutilities.common.checksums",
    "biosutilities.common.compression",
    "biosutilities.common.paths",
    "biosutilities.common.patterns",
    "biosutilities.common.structs",
    "biosutilities.common.system",
    "biosutilities.common.texts",
    "biosutilities.ami_pfat_extract",
    "biosutilities.ami_ucp_extract",
    "biosutilities.apple_efi_id",
    "biosutilities.apple_efi_im4p",
    "biosutilities.apple_efi_pbzx",
    "biosutilities.apple_efi_pkg",
    "biosutilities.award_bios_extract",
    "biosutilities.dell_pfs_extract",
    "biosutilities.fujitsu_sfx_extract",
    "biosutilities.fujitsu_upc_extract",
    "biosutilities.insyde_ifd_extract",
    "biosutilities.panasonic_bios_extract",
    "biosutilities.phoenix_tdk_extract",
    "biosutilities.portwell_efi_extract",
    "biosutilities.toshiba_com_extract",
    "biosutilities.vaio_package_extract",
]

for bio_mod in BIOSUTILITIES_HIDDEN_IMPORTS:
    main_cmd += ["--hidden-import", bio_mod]

# ── RG ENGINE HIDDEN IMPORTS (BIOS RG Fix feature) ──
RG_ENGINE_HIDDEN_IMPORTS = [
    "rg_engine",
    "rg_engine.extractor",
    "rg_engine.replacer",
    "rg_engine.ui",
    "rg_engine.validator",
    # Hardware license guard & security system
    "programmer_guard",
    "license_manager",
    "security_gate",
]

for rg_mod in RG_ENGINE_HIDDEN_IMPORTS:
    main_cmd += ["--hidden-import", rg_mod]

for dmi_mod in ["hp_dmi_extractor", "dell_dmi_extractor", "lenovo_dmi_extractor", "acer_dmi_extractor", "dmi_extractor", "dmi_injector"]:
    main_cmd += ["--hidden-import", dmi_mod]

# ── PASSWORD UNLOCK ENGINE (new modules) ──
for unlock_mod in ["password_unlock_engine", "password_remover_dialog"]:
    main_cmd += ["--hidden-import", unlock_mod]

# ── R1 CSME ANALYZER ENGINE (native in-house engine) ──
for csme_mod in ["R1_CSME_Analyzer", "R1_CSME_Analyzer.r1_csme_parser"]:
    main_cmd += ["--hidden-import", csme_mod]

# ── DYNAMICALLY INCLUDE ALL NEW FEATURES ──
# Recursively find all Python files in the workspace (excluding specific folders and files)
def get_all_modules(root_dir='.'):
    modules = []
    exclude_dirs = {
        'dist', 'build', '__pycache__', 'venv', 'env', '.git', '.vscode',
        'assets', 'translations', 'BIOSUtilities', 'external',
        'Firmware_Repository', 'ME Analyzer', 'ME Analyzer_OLD',
        'ME_Analyzer_LATEST', 'WORKSPACE', 'REPAIRED_BIOS', 'DIAG_WORKSPACE',
        'TESTING_AREA', 'scratch', 'activation_service',
    }
    
    for dirpath, dirnames, filenames in os.walk(root_dir):
        # Exclude directories
        dirnames[:] = [d for d in dirnames if d not in exclude_dirs and not d.startswith('.')]
        
        for f in filenames:
            if f.endswith('.py') and f not in ('build.py', 'main.py'):
                if f.startswith(('test_', 'debug_', 'push_to_github')) or f.endswith(('_backup.py', '_test.py')):
                    continue
                if f in ('server_start.py', 'server_fastapi.py'):
                    continue
                
                # Create module notation (e.g., folder.subfolder.module)
                rel_path = os.path.relpath(os.path.join(dirpath, f), root_dir)
                mod_name = rel_path[:-3].replace(os.sep, '.')
                modules.append(mod_name)
    return modules

# Add all dynamically found modules as hidden imports
for mod_name in get_all_modules():
    main_cmd += ["--hidden-import", mod_name]

main_cmd.append(MAIN_SCRIPT)

run(main_cmd)

dist_app_dir = os.path.join("dist", APP_NAME)
if not os.path.exists(dist_app_dir):
    print("[FAIL] Main app was not compiled successfully. Aborting.")
    sys.exit(1)

# --- STEP 2: COMPILE STANDALONE PYTHON RUNNER ---
banner("Step 2/4  |  Compiling Standalone Python Runner (pyrunner.exe)")
pyrunner_cmd = _PYINSTALLER_CMD + [
    "--noconfirm",
    "--onefile",
    "--distpath", dist_app_dir,
    "pyrunner.py",
]
run(pyrunner_cmd)
print(f"  [OK] pyrunner.exe compiled into {dist_app_dir}")

# --- STEP 2b: COMPILE NATIVE STANDALONE UPDATER ---
banner("Step 2b   |  Compiling Native Standalone Updater (updater.exe)")
csc_path = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
updater_cs = os.path.join(_app_root, "updater.cs")
updater_dest_exe = os.path.join(dist_app_dir, "updater.exe")

if os.path.exists(csc_path) and os.path.exists(updater_cs):
    csc_cmd = [
        csc_path,
        "/target:winexe",
        "/optimize",
        "/reference:System.Windows.Forms.dll",
        f"/out:{updater_dest_exe}",
        updater_cs
    ]
    run(csc_cmd)
else:
    updater_cmd = _PYINSTALLER_CMD + [
        "--noconfirm",
        "--onefile",
        "--noconsole",
        "--distpath", dist_app_dir,
        "updater.py",
    ]
    run(updater_cmd)

# Ensure updater is available both at root and inside _internal
internal_dest = os.path.join(dist_app_dir, "_internal")
if os.path.exists(internal_dest):
    shutil.copy2(updater_dest_exe, os.path.join(internal_dest, "updater.exe"))
    if os.path.exists("updater.py"):
        shutil.copy2("updater.py", os.path.join(internal_dest, "updater.py"))
if os.path.exists("updater.py"):
    shutil.copy2("updater.py", os.path.join(dist_app_dir, "updater.py"))
print(f"  [OK] Native updater.exe deployed to {dist_app_dir} and _internal")

# --- STEP 3: COPY EXTERNAL RUNTIME DIRS ---

banner("Step 3/4  |  Copying External Runtime Directories")

for ext_dir in EXTERNAL_RUNTIME_DIRS:
    src_path = os.path.join(os.getcwd(), ext_dir)
    dest_path = os.path.join(dist_app_dir, ext_dir)
    if os.path.exists(src_path):
        if os.path.isdir(src_path):
            if os.path.exists(dest_path):
                force_rmtree(dest_path)
            # Ignore unnecessary files/folders during copy to reduce bundle size and avoid path length issues
            ignore_func = shutil.ignore_patterns(
                '__CHECK__', '__pycache__', '.git', '*.pyc', '.vscode',
                '*.log', '*.map', '*.tmp', '*backup*', '*test*'
            )
            shutil.copytree(safe_win_path(src_path), safe_win_path(dest_path), ignore=ignore_func)
            print(f"  [OK] Copied {ext_dir}/ to {dest_path}/ (Ignored junk files)")
        else:
            shutil.copy2(src_path, dest_path)
            print(f"  [OK] Copied file {ext_dir} to {dest_path}")
    else:
        print(f"  [!] Skipping {ext_dir} - not found locally.")

stage_customer_config(_app_root, dist_app_dir)

# Copy essential XML templates to TESTING_AREA in dist
dist_testing_area = os.path.join(dist_app_dir, "TESTING_AREA")
os.makedirs(dist_testing_area, exist_ok=True)
for tmpl in ["adp_template.xml", "tgp_template.xml"]:
    src_tmpl = os.path.join("TESTING_AREA", tmpl)
    if os.path.exists(src_tmpl):
        shutil.copy2(src_tmpl, os.path.join(dist_testing_area, tmpl))
        print(f"  [OK] Copied essential template {tmpl} -> {dist_testing_area}")

# ─── STEP 4: PACKAGE WITH INNO SETUP ──────────────────────────────────────────

banner("Step 4/4  |  Packaging Installer with Inno Setup")

ISS_SCRIPT      = os.path.join(_app_root, "R1 Edtor installer.iss")
INSTALLER_NAME  = "R1 Edtor installer"
INSTALLER_OUT   = os.path.join(_app_root, DIST_DIR, f"{INSTALLER_NAME}.exe")

try:
    check_customer_license_defaults(_app_root)
except RuntimeError as exc:
    print(f"  [FAIL] Installer not created: {exc}")
    sys.exit(2)

iscc_path = find_iscc()
installer_created = False

if not iscc_path:
    print("  [!] WARNING: Inno Setup (ISCC.exe) not found on this machine.")
    print("      Installer packaging skipped. Install Inno Setup 7 from https://jrsoftware.org/isdl.php")
elif not os.path.isfile(ISS_SCRIPT):
    print(f"  [!] WARNING: Installer script not found: {ISS_SCRIPT}")
    print("      Installer packaging skipped.")
else:
    print(f"  [ISCC] Found : {iscc_path}")
    print(f"  [ISCC] Script: {ISS_SCRIPT}")
    print(f"  [ISCC] Output: {INSTALLER_OUT}")
    print()

    iss_cmd = [
        iscc_path,
        f"--output-dir={os.path.join(_app_root, DIST_DIR)}",
        f"--output-filename={INSTALLER_NAME}",
        "--quiet-progress",
        ISS_SCRIPT,
    ]

    iss_result = subprocess.run(iss_cmd, cwd=_app_root)

    if iss_result.returncode != 0 or not os.path.isfile(INSTALLER_OUT):
        print(f"  [FAIL] Installer not created (Inno Setup exit code {iss_result.returncode}).")
        sys.exit(iss_result.returncode or 1)
    installer_created = True
    size_mb = os.path.getsize(INSTALLER_OUT) / (1024 * 1024)
    print(f"  [OK] Installer created: {INSTALLER_OUT} ({size_mb:.1f} MB)")

# ─── DONE ─────────────────────────────────────────────────────────────────────

banner("ALL DONE!")
print(f"""
  Step 1/4  [OK]  Main Application compiled
  Step 2/4  [OK]  pyrunner.exe compiled
  Step 3/4  [OK]  External runtime directories copied
  Step 4/4  {'[OK] Installer created' if installer_created else '[!] Installer packaging skipped'}

  > Compiled app  : dist/{APP_NAME}/
  > EXE installer : {INSTALLER_OUT if installer_created else '(not created)'}
  > Run the app   : dist/{APP_NAME}/{APP_NAME}.exe
""")
