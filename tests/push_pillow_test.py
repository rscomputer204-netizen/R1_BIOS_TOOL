"""Offline regression tests for R1's Windows Boot Logo update packaging."""
import base64
import hashlib
from importlib import metadata
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

import push_to_github as publisher
import push_to_github_pillow as packaging


ROOT = Path(__file__).resolve().parents[1]


def pe_image(machine=0x8664):
    # Synthetic PE header for machine/ABI checks only. Never executed.
    header = bytearray(64)
    header[:2] = b'MZ'
    struct.pack_into('<I', header, 60, 64)
    return bytes(header) + b'PE\0\0' + struct.pack('<H', machine)


class PillowPackagingTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(dir=ROOT, prefix='.r1-unit-')
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.dist = self.folder / 'dist' / 'R1_BIOS_TOOL'
        self.internal = self.dist / '_internal'
        self.internal.mkdir(parents=True)
        (self.dist / 'R1_BIOS_TOOL.exe').write_bytes(pe_image())
        (self.internal / 'python313.dll').write_bytes(pe_image())
        self.wheel_dir = self.folder / 'site-packages'
        self.payload = self.folder / 'payload'
        self.native = 'PIL/_imaging.cp313-win_amd64.pyd'
        self.webp = 'PIL/_webp.cp313-win_amd64.pyd'

    def wheel(self, *extensions):
        wheel = Mock(version='12.3.0', files=[])
        wheel.locate_file.side_effect = lambda relative: self.wheel_dir / relative
        for name in (*packaging._REQUIRED, *extensions):
            record = metadata.PackagePath(name)
            path = self.wheel_dir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            contents = pe_image() if name.endswith('.pyd') else b'# example'
            path.write_bytes(contents)
            digest = base64.urlsafe_b64encode(hashlib.sha256(contents).digest())
            record.hash = metadata.FileHash('sha256=' + digest.rstrip(b'=').decode('ascii'))
            wheel.files.append(record)
        return wheel

    def test_allowlist_keeps_codecs_and_licenses_not_caches_or_local_paths(self):
        for name in (self.native, self.webp, 'PIL/ImageOps.py', 'pillow.libs/example.dll',
                     'pillow-12.3.0.dist-info/licenses/LICENSE'):
            self.assertEqual(packaging._runtime_file(metadata.PackagePath(name)), name)
        for name in ('PIL/__pycache__/Image.pyc', 'PIL/../other.py', 'PIL/foo.exe',
                     'pillow-12.3.0.dist-info/direct_url.json', 'Other/Image.py', '/PIL/Image.py'):
            self.assertIsNone(packaging._runtime_file(metadata.PackagePath(name)))

    def test_matches_frozen_runtime_not_publisher_python(self):
        self.assertEqual(packaging.target_runtime(self.dist), ('cp313', 'win_amd64'))
        (self.internal / 'python313.dll').write_bytes(pe_image(0x014C))
        with self.assertRaisesRegex(packaging.PackagingError, 'different architectures'):
            packaging.target_runtime(self.dist)

    def test_rejects_missing_or_ambiguous_runtime(self):
        dll = self.internal / 'python313.dll'
        dll.unlink()
        with self.assertRaises(packaging.PackagingError):
            packaging.target_runtime(self.dist)
        dll.write_bytes(pe_image())
        (self.internal / 'python312.dll').write_bytes(pe_image())
        with self.assertRaises(packaging.PackagingError):
            packaging.target_runtime(self.dist)

    def test_rejects_absent_pillow(self):
        with patch.object(metadata, 'distribution', side_effect=metadata.PackageNotFoundError('Pillow')):
            with self.assertRaisesRegex(packaging.PackagingError, 'Pillow missing'):
                packaging.stage_pillow(self.payload, self.dist)

    def test_copies_matching_wheel_once_under_internal(self):
        wheel = self.wheel(self.native, self.webp)
        with patch.object(metadata, 'distribution', return_value=wheel):
            info = packaging.stage_pillow(self.payload, self.dist)
        self.assertEqual(info['version'], wheel.version)
        self.assertFalse((self.payload / 'PIL').exists())
        expected = {*packaging._REQUIRED, self.native, self.webp}
        self.assertEqual(set(info['hashes']), expected)
        for name in expected:
            raw = (self.payload / '_internal' / name).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), info['hashes'][name])

    def test_rejects_missing_webp(self):
        with patch.object(metadata, 'distribution', return_value=self.wheel(self.native)):
            with self.assertRaisesRegex(packaging.PackagingError, '_webp'):
                packaging.stage_pillow(self.payload, self.dist)

    def test_rejects_wrong_python_abi(self):
        wheel = self.wheel(self.native.replace('313', '312'), self.webp)
        with patch.object(metadata, 'distribution', return_value=wheel):
            with self.assertRaisesRegex(packaging.PackagingError, 'cp313'):
                packaging.stage_pillow(self.payload, self.dist)

    def test_rejects_modified_installed_wheel_file(self):
        wheel = self.wheel(self.native, self.webp)
        (self.wheel_dir / self.native).write_bytes(b'damaged')
        with patch.object(metadata, 'distribution', return_value=wheel):
            with self.assertRaisesRegex(packaging.PackagingError, 'differs'):
                packaging.stage_pillow(self.payload, self.dist)

    def test_archive_check_rejects_missing_or_changed_native_and_missing_manifest_entry(self):
        native = '_internal/' + self.native
        expected = {'hashes': {self.native: hashlib.sha256(pe_image()).hexdigest()}}
        for scenario in ('ok', 'missing', 'corrupt', 'unlisted'):
            with self.subTest(scenario=scenario):
                payload = dict.fromkeys(packaging._LOGO_FILES, b'# test')
                payload.update({'version.txt': b'test', 'R1_BIOS_TOOL.exe': pe_image()})
                if scenario != 'missing':
                    payload[native] = b'wrong' if scenario == 'corrupt' else pe_image()
                files = sorted(payload)
                if scenario == 'unlisted':
                    files.remove(native)
                manifest = {'version': 'test', 'pillow': expected, 'files': files}
                output = io.BytesIO()
                with zipfile.ZipFile(output, 'w') as bundle:
                    bundle.writestr('version.txt', b'test')
                    bundle.writestr('manifest.json', json.dumps(manifest))
                    for name, data in payload.items():
                        bundle.writestr('payload/' + name, data)
                with zipfile.ZipFile(output) as bundle:
                    if scenario == 'ok':
                        packaging._verify_archive(bundle, self.dist, expected)
                    else:
                        with self.assertRaises(packaging.PackagingError):
                            packaging._verify_archive(bundle, self.dist, expected)

    def test_frozen_probe_stages_spi_identity_and_rejects_its_omission(self):
        # SPI identity is imported by the DMI reader used by the Boot Logo galleries.
        # Require the actual source from the ZIP, even if the base EXE has an older copy.
        module = 'spi_identity.py'
        self.assertIn(module, packaging._LOGO_FILES)
        expected = {'version': 'test', 'hashes': {}}
        archive = self.folder / 'candidate.zip'
        payload = {name: b'# test' for name in packaging._LOGO_FILES}
        payload.update({'R1_BIOS_TOOL.exe': pe_image(), 'version.txt': b'test'})
        payload[module] = (ROOT / module).read_bytes()

        def write_archive():
            manifest = {'version': 'test', 'pillow': expected, 'files': sorted(payload)}
            with zipfile.ZipFile(archive, 'w') as bundle:
                bundle.writestr('version.txt', 'test')
                bundle.writestr('manifest.json', json.dumps(manifest))
                for name, data in payload.items():
                    bundle.writestr('payload/' + name, data)

        def check_probe(home, version):
            self.assertEqual((home / module).read_bytes(), payload[module])
            self.assertEqual(version, 'test')

        with patch.object(packaging, '_copy_runtime'), \
             patch.object(packaging, '_run_probe', side_effect=check_probe) as probe:
            write_archive()
            packaging.verify_update(archive, self.dist, expected)
            del payload[module]
            write_archive()
            with self.assertRaisesRegex(packaging.PackagingError, r'Missing client module: spi_identity\.py'):
                packaging.verify_update(archive, self.dist, expected)
            probe.assert_called_once()
        self.assertFalse(list(self.folder.glob('r1-check-*')))

    def test_failed_frozen_check_preserves_release_and_cleans_scratch(self):
        destination = self.folder / 'update.zip'
        destination.write_bytes(b'previous ZIP')
        version = self.folder / 'version.txt'
        version.write_text('previous', encoding='utf-8')
        with patch.object(publisher, 'BASE_DIR', str(self.folder)), \
             patch.object(metadata, 'distribution', return_value=self.wheel(self.native, self.webp)), \
             patch.object(publisher, 'verify_update', side_effect=packaging.PackagingError('check failed')):
            with self.assertRaisesRegex(packaging.PackagingError, 'check failed'):
                publisher.package_update('candidate', destination, log=Mock())
        self.assertEqual(destination.read_bytes(), b'previous ZIP')
        self.assertEqual(version.read_text(encoding='utf-8'), 'previous')
        self.assertEqual(list(self.folder.glob('.r1-package-*')), [])

    def test_gui_does_not_start_git_after_packaging_error(self):
        gui = Mock(is_busy=False)
        gui.var_next_ver.get.return_value = 'candidate'
        gui.txt_changelog.get.return_value = 'local test'
        gui.root.after.side_effect = lambda delay, callback, *args: callback(*args)
        worker = Mock()

        def same_thread(target, daemon):
            worker.start.side_effect = target
            return worker

        with patch.object(publisher, 'BASE_DIR', str(self.folder)), \
             patch.object(publisher.threading, 'Thread', side_effect=same_thread), \
             patch.object(publisher, 'package_update', side_effect=packaging.PackagingError('no Pillow')), \
             patch.object(publisher, 'run_cmd') as git_command:
            publisher.GitPushGUI.on_push_click(gui)
        gui.render_push_error.assert_called_once_with('no Pillow')
        git_command.assert_not_called()
        self.assertFalse((self.folder / 'version.txt').exists())
        self.assertFalse((self.folder / 'version.json').exists())


if __name__ == '__main__':
    unittest.main()
