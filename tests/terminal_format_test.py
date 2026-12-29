"""Offscreen regression checks for repeated R1 terminal reports; no firmware needed."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCharFormat, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from main import BiosServiceTool, WatermarkTerminal


class TerminalFormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.browser = WatermarkTerminal()
        self.addCleanup(self.browser.deleteLater)
        self.addCleanup(self.browser.close)
        self.browser.resize(730, 300)
        self.browser.show()
        self.app.processEvents()
        self.host = Mock()
        self.host.terminal = self.browser
        self.host.mea_history = ''
        self.host._last_suppressed_notice = False
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.host.log_file = str(Path(folder) / 'terminal.log')
        self.host.log_to_terminal = lambda message: BiosServiceTool.log_to_terminal(self.host, message)

    def click_offset(self, token):
        cursor = self.browser.document().find(token)
        self.assertFalse(cursor.isNull())
        left = QTextCursor(cursor)
        left.setPosition(cursor.selectionStart())
        right = QTextCursor(cursor)
        right.setPosition(cursor.selectionEnd())
        point = self.browser.cursorRect(left).center()
        point.setX((point.x() + self.browser.cursorRect(right).center().x()) // 2)
        self.assertEqual(self.browser.anchorAt(point), 'hexjump:///' + token)
        QTest.mouseClick(self.browser.viewport(), Qt.LeftButton, Qt.NoModifier, point)

    def check_format(self, expected_links):
        links = []
        block = self.browser.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                fmt = fragment.charFormat()
                self.assertFalse(fmt.fontUnderline(), fragment.text())
                self.assertEqual(fmt.underlineStyle(), QTextCharFormat.UnderlineStyle.NoUnderline)
                if fmt.isAnchor() or fmt.anchorHref():
                    self.assertTrue(fmt.isAnchor())
                    self.assertEqual(fmt.anchorHref(), 'hexjump:///' + fragment.text())
                    links.append(fragment.text())
                it += 1
            block = block.next()
        self.assertEqual(links, expected_links)

    def test_repeated_scans_and_clicked_offsets(self):
        clicks = []
        self.browser.anchorClicked.connect(lambda u: clicks.append(u.toString()))
        for index in range(100):
            self.browser.clear()
            self.host.log_to_terminal(f'[INFO] Analysis {index}')
            self.host.log_to_terminal('[INFO] Firmware size: 0x27A000')
            self.click_offset('0x27A000')
            self.host.log_to_terminal('[ACTION] Extracting DMI Information...')
            self.host.log_to_terminal('[INFO] Parsing SMBIOS tables and UEFI NVRAM structures...')
            self.host.log_to_terminal('[SUCCESS] Operation finished.')
            self.check_format(['0x27A000'])
            self.assertEqual(self.browser.document().blockCount(), 5)
            self.assertFalse(self.browser.document().find('Extracting DMI').charFormat().font().bold())
        self.assertEqual(clicks, ['hexjump:///0x27A000'] * 100)

    def test_click_does_not_extend_link_focus_onto_later_output(self):
        self.host.log_to_terminal('[INFO] Firmware size: 0x27A000')
        self.click_offset('0x27A000')
        self.host.log_to_terminal('[INFO] Analyzing brand...')
        self.assertFalse(self.browser.textCursor().hasSelection())
        self.check_format(['0x27A000'])

    def test_clear_with_a_link_under_the_caret(self):
        self.browser.append("<a href='hexjump:///0x1000' style='text-decoration:underline;'>0x1000</a>")
        self.click_offset('0x1000')
        self.browser.clear()
        self.assertFalse(self.browser.currentCharFormat().isAnchor())
        self.assertFalse(self.browser.currentCharFormat().fontUnderline())
        self.host.log_to_terminal('[INFO] Initializing analysis for: backup')
        self.check_format([])

    def test_report_and_hex_links_keep_their_own_styles(self):
        offset = "<a href='hexjump:///0x73000' style='color:#00f3ff;text-decoration:underline;'><b>0x73000</b></a>"
        self.browser.append('Offset: ' + offset + ' (Primary)')
        self.click_offset('0x73000')
        BiosServiceTool._handle_mea_output_internal(
            self.host, ['[INFO] Firmware report', '  Value  <  limit', '<b>Done</b>'], ['Raw report'],
        )
        self.host.log_to_terminal('[INFO] Start: 0x1000 End: 0x1234')
        self.host.log_to_terminal('[ERROR] Sample error')
        self.check_format(['0x73000', '0x1000', '0x1234'])
        self.assertIn('  Value  <  limit', self.browser.toPlainText())
        self.assertIn('Raw report', self.host.mea_history)
        self.assertTrue(self.browser.document().find('Done').charFormat().font().bold())
        self.assertEqual(self.browser.document().find('[ERROR]').charFormat().foreground().color().name(), '#ff3131')
        self.assertEqual(self.browser.document().find('0x73000').charFormat().foreground().color().name(), '#00f3ff')
        log = Path(self.host.log_file).read_text(encoding='utf-8')
        self.assertIn('Start: 0x1000 End: 0x1234', log)
        self.assertNotIn('hexjump', log)

    def test_selecting_text_does_not_change_later_lines(self):
        self.host.log_to_terminal('Offset 0x123400 and other text')
        self.browser.setTextCursor(self.browser.document().find('0x123400'))
        self.browser.append('[INFO] Checking regions')
        self.assertEqual(self.browser.textCursor().selectedText(), '0x123400')
        self.assertIn('Offset 0x123400 and other text\n[INFO] Checking regions', self.browser.toPlainText())
        self.check_format(['0x123400'])

    def test_repeated_messages_without_clearing(self):
        self.host.log_to_terminal('Offset 0x4000')
        self.click_offset('0x4000')
        for index in range(100):
            self.browser.append(f'  [INFO] Item {index}')
            self.browser.append("<font color='#80ddce'>[INFO] <b>Complete</b></font>")
        self.assertEqual(self.browser.document().blockCount(), 201)
        self.check_format(['0x4000'])


if __name__ == '__main__':
    unittest.main()
