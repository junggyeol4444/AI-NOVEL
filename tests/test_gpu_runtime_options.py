"""GPU(CUDA) runtime options for the local llama.cpp bridge.

These tests check argument parsing and the native command line only. They do
not prove that a CUDA build runs on a real NVIDIA GPU.
"""
import importlib.util
import os
from pathlib import Path
import shlex
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'packaging' / 'windows' / 'local_model_bridge.py'
spec = importlib.util.spec_from_file_location('anf_test_gpu_bridge', SOURCE)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def _runtime(root: Path) -> Path:
    folder = root / 'cuda runtime'
    folder.mkdir()
    (folder / 'llama-completion.exe').touch()
    return folder


class BridgeArgumentTests(unittest.TestCase):
    def test_no_arguments_keeps_bundled_defaults(self):
        options = bridge.parse_bridge_arguments([])
        self.assertIsNone(options.gguf)
        self.assertIsNone(options.runtime)
        self.assertIsNone(options.gpu_layers)

    def test_full_gpu_option_set(self):
        with TemporaryDirectory() as tmp:
            runtime = _runtime(Path(tmp))
            options = bridge.parse_bridge_arguments([
                '--gguf', 'C:/m.gguf', '--runtime', str(runtime),
                '--gpu-layers', 'auto', '--ctx-size', '8192',
                '--predict', '1536'])
            self.assertEqual(options.gguf, 'C:/m.gguf')
            self.assertEqual(options.runtime, runtime.resolve())
            self.assertEqual(options.gpu_layers, 'auto')
            self.assertEqual(options.ctx_size, 8192)
            self.assertEqual(options.predict, 1536)

    def test_reasoning_option(self):
        options = bridge.parse_bridge_arguments(
            ['--gguf', 'x.gguf', '--reasoning', 'off'])
        self.assertEqual(options.reasoning, 'off')
        with self.assertRaises(ValueError):
            bridge.parse_bridge_arguments(['--gguf', 'x.gguf', '--reasoning', 'maybe'])

    def test_reasoning_trace_is_not_manuscript(self):
        prose = '진하운은 검을 뽑았다. ' * 10
        for leaked in ('<think>계획을 세운다</think>', '</think>'):
            with self.subTest(leaked=leaked):
                with self.assertRaises(ValueError):
                    bridge.validate_clean_manuscript(leaked + prose)
        self.assertTrue(bridge.validate_clean_manuscript(prose))

    def test_numeric_gpu_layers(self):
        options = bridge.parse_bridge_arguments(
            ['--gguf', 'x.gguf', '--gpu-layers', '35'])
        self.assertEqual(options.gpu_layers, '35')

    def test_rejects_bad_values(self):
        bad = [
            ['--runtime', '/x'],                       # gguf must come first
            ['--gguf'],                                # missing path
            ['--gguf', 'a.gguf', '--gpu-layers'],      # missing value
            ['--gguf', 'a.gguf', '--gpu-layers', 'max'],
            ['--gguf', 'a.gguf', '--gpu-layers', '1000'],
            ['--gguf', 'a.gguf', '--ctx-size', '512'],
            ['--gguf', 'a.gguf', '--ctx-size', '-1'],
            ['--gguf', 'a.gguf', '--predict', '99999'],
            ['--gguf', 'a.gguf', '--temp', '1'],       # unknown option
            ['--gguf', 'a.gguf', '--ctx-size', '4096', '--ctx-size', '8192'],
            ['--gguf', 'a.gguf', '--runtime', 'relative/dir'],
            ['--list-devices'],
        ]
        for args in bad:
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    bridge.parse_bridge_arguments(args)

    def test_runtime_folder_must_contain_completion(self):
        with TemporaryDirectory() as tmp:
            empty = Path(tmp) / 'empty'
            empty.mkdir()
            with self.assertRaises(ValueError):
                bridge.parse_bridge_arguments(
                    ['--gguf', 'a.gguf', '--runtime', str(empty)])

    def test_list_devices_mode(self):
        with TemporaryDirectory() as tmp:
            runtime = _runtime(Path(tmp))
            options = bridge.parse_bridge_arguments(
                ['--list-devices', '--runtime', str(runtime)])
            self.assertTrue(options.list_devices)
            self.assertEqual(options.runtime, runtime.resolve())


class NativeCommandTests(unittest.TestCase):
    def _command(self, **kwargs):
        with TemporaryDirectory() as tmp:
            runtime = _runtime(Path(tmp))
            return bridge.build_native_command(
                runtime / 'llama-cli.exe', Path(tmp) / 'my-14b.gguf',
                '한국어 소설 작가', '장면', '1536', **kwargs), runtime

    def test_gpu_layers_and_ctx_are_passed(self):
        command, runtime = self._command(gpu_layers='auto', ctx_size=8192)
        self.assertEqual(command[0], str(runtime / 'llama-completion.exe'))
        self.assertEqual(command[command.index('--n-gpu-layers') + 1], 'auto')
        self.assertEqual(command[command.index('--ctx-size') + 1], '8192')
        self.assertEqual(command[command.index('--predict') + 1], '1536')

    def test_reasoning_passed_to_llama(self):
        command, _ = self._command(reasoning='off')
        self.assertEqual(command[command.index('--reasoning') + 1], 'off')

    def test_defaults_unchanged_without_gpu_options(self):
        command, _ = self._command()
        self.assertNotIn('--n-gpu-layers', command)
        self.assertNotIn('--reasoning', command)
        self.assertEqual(command[command.index('--ctx-size') + 1], '4096')

    def test_crash_retry_keeps_gpu_options(self):
        command, _ = self._command(gpu_layers='20', ctx_size=16384,
                                   qwen_crash_recovery=True)
        self.assertIn('--no-mmap', command)
        self.assertEqual(command[command.index('--n-gpu-layers') + 1], '20')

    def test_invalid_direct_values_rejected(self):
        with self.assertRaises(ValueError):
            self._command(gpu_layers='lots')
        with self.assertRaises(ValueError):
            self._command(ctx_size=100)

    def test_linux_style_completion_name_is_found(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'llama-completion').touch()
            self.assertEqual(bridge.find_completion(folder),
                             folder / 'llama-completion')


@unittest.skipUnless(importlib.util.find_spec('PySide6'), 'PySide6 not installed')
class GpuRuntimeGuiTests(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        sys.path.insert(0, str(ROOT / 'src'))
        from PySide6.QtWidgets import QApplication
        from ai_novel_factory.desktop.authoring_workflow import AuthoringWorkflowWidget
        self.app = QApplication.instance() or QApplication([])
        self.ui = AuthoringWorkflowWidget()

    def tearDown(self):
        self.ui.close()
        self.app.processEvents()

    def test_requires_selected_gguf_first(self):
        from PySide6.QtWidgets import QFileDialog
        self.ui._set('arguments', '')
        with patch.object(QFileDialog, 'getExistingDirectory') as dialog:
            self.ui._choose_gpu_runtime()
            dialog.assert_not_called()
        self.assertIn('GGUF', self.ui.status.text())

    def test_adds_runtime_and_gpu_defaults_and_resets_approval(self):
        from PySide6.QtWidgets import QFileDialog
        with TemporaryDirectory() as tmp:
            runtime = _runtime(Path(tmp))
            model = str(Path(tmp) / '모델 with space.gguf')
            self.ui._set('arguments', '--gguf ' + shlex.quote(model))
            self.ui.approved.setChecked(True)
            with patch.object(QFileDialog, 'getExistingDirectory',
                              return_value=str(runtime)):
                self.ui._choose_gpu_runtime()
            args = shlex.split(self.ui._text('arguments'))
            self.assertEqual(args[:4], ['--gguf', model, '--runtime', str(runtime)])
            self.assertEqual(args[4:], list(self.ui.GPU_DEFAULT_OPTIONS))
            self.assertFalse(self.ui.approved.isChecked())
            # Picking a folder again replaces, never duplicates, options.
            with patch.object(QFileDialog, 'getExistingDirectory',
                              return_value=str(runtime)):
                self.ui._choose_gpu_runtime()
            self.assertEqual(shlex.split(self.ui._text('arguments')), args)
            # The bridge accepts exactly what the GUI wrote.
            options = bridge.parse_bridge_arguments(args)
            self.assertEqual(options.gpu_layers, 'auto')
            self.assertEqual(options.reasoning, 'off')

    def test_rejects_folder_without_completion(self):
        from PySide6.QtWidgets import QFileDialog
        with TemporaryDirectory() as tmp:
            self.ui._set('arguments', '--gguf C:/m.gguf')
            with patch.object(QFileDialog, 'getExistingDirectory',
                              return_value=tmp):
                self.ui._choose_gpu_runtime()
            self.assertEqual(self.ui._text('arguments'), '--gguf C:/m.gguf')
            self.assertIn('llama-completion', self.ui.status.text())


if __name__ == '__main__':
    unittest.main()
