#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Generic Excel Workbook Reporter for ASTRA Framework
=====================================================

Provides Robot Framework keywords for creating and populating openpyxl workbooks.
Device-agnostic — any test suite can use these keywords to produce formatted
Excel reports without embedding openpyxl logic in resource files.

Features:
- Formatted header rows (bold, grey fill, auto-width columns)
- Data rows with optional green/red PASS/FAIL cell on last column
- Threshold rows (yellow fill, italic)
- Section title rows (bold, merged across columns)
- Key-value block for configuration sheets
- SUITE-scoped — workbook instance persists across all TCs in a run

Robot Framework Usage:
    Library    astra.utils.excel_reporter    AS    REPORTER

    ${cfg}=    Create Dictionary    Board=BoardA    Port=COM3
    REPORTER.CREATE EXCEL REPORT    /path/to/run_dir    My Suite Report
    REPORTER.ADD EXCEL SHEET    Config
    REPORTER.WRITE EXCEL KEY VALUE BLOCK    Config    ${cfg}
    REPORTER.ADD EXCEL SHEET    TC02_Latency
    REPORTER.WRITE EXCEL HEADER ROW    TC02_Latency    Channel    Latency_ms    Score    Result
    ${row}=    Create List    1    7.67    OK
    REPORTER.WRITE EXCEL DATA ROW    TC02_Latency    ${row}    pass_fail=PASS
    REPORTER.WRITE EXCEL THRESHOLD ROW    TC02_Latency    ${{ ['Threshold', '< 50 ms', '', ''] }}
    REPORTER.SAVE EXCEL REPORT

Author: Prudhvi raj Veeramachaneni <VeeruPrudhvi>
Created: 2026-06-08
Version: 1.0.0
"""

import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from robot.api.deco import keyword, library
from robot.api import logger

try:
    import openpyxl
    from openpyxl.styles import (
        Font, PatternFill, Alignment, Border, Side
    )
    from openpyxl.utils import get_column_letter
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False


# =============================================================================
# Colour constants
# =============================================================================
_HEADER_FILL_HEX  = 'C0C0C0'   # grey
_THRESH_FILL_HEX  = 'FFFF99'   # yellow
_PASS_FILL_HEX    = '92D050'   # green
_FAIL_FILL_HEX    = 'FF6666'   # red
_TITLE_FILL_HEX   = 'D9E1F2'   # light blue
_KEY_FILL_HEX     = 'F2F2F2'   # light grey for key column
_DUT_FILL_HEX     = 'FFE4B5'   # light amber — device-level measured values
_MAX_COL_WIDTH    = 40


def _make_fill(hex_color: str) -> 'PatternFill':
    return PatternFill(start_color=hex_color, end_color=hex_color, fill_type='solid')


def _make_thin_border() -> 'Border':
    side = Side(style='thin')
    return Border(left=side, right=side, top=side, bottom=side)


@library(scope='SUITE', version='1.0.0', auto_keywords=False)
class AstraExcelReporter:
    """
    Generic Excel workbook reporter for ASTRA Robot Framework test suites.

    SUITE scope: one instance per suite run — workbook persists across all TCs
    until SAVE EXCEL REPORT is called in Suite Teardown.
    """

    ROBOT_LIBRARY_SCOPE = 'SUITE'
    ROBOT_LIBRARY_VERSION = '1.0.0'

    def __init__(self):
        self._wb = None
        self._path: Optional[str] = None
        self._sheets: Dict[str, Any] = {}
        self._col_widths: Dict[str, List[int]] = {}  # sheet_name -> [max widths]
        self._check_openpyxl()

    # -------------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------------

    def _check_openpyxl(self):
        if not OPENPYXL_AVAILABLE:
            logger.warn(
                '[AstraExcelReporter] openpyxl not installed. '
                'Install with: pip install openpyxl'
            )

    def _require_wb(self):
        if self._wb is None:
            raise RuntimeError(
                'No workbook open. Call CREATE EXCEL REPORT first.'
            )

    def _get_sheet(self, sheet_name: str):
        self._require_wb()
        if sheet_name not in self._sheets:
            raise RuntimeError(
                f"Sheet '{sheet_name}' not found. Call ADD EXCEL SHEET first."
            )
        return self._sheets[sheet_name]

    def _update_col_widths(self, sheet_name: str, values: list):
        widths = self._col_widths.setdefault(sheet_name, [])
        for i, val in enumerate(values):
            cell_len = min(len(str(val)) + 2, _MAX_COL_WIDTH)
            if i < len(widths):
                widths[i] = max(widths[i], cell_len)
            else:
                widths.append(cell_len)

    def _apply_col_widths(self, sheet_name: str):
        ws = self._get_sheet(sheet_name)
        widths = self._col_widths.get(sheet_name, [])
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = max(w, 8)

    def _write_row(self, sheet_name: str, values: list,
                   fill=None, font_kwargs: dict = None,
                   pass_fail: Optional[str] = None,
                   alignment: str = 'left',
                   highlight_cols: Optional[List[int]] = None):
        ws = self._get_sheet(sheet_name)
        font_kwargs = font_kwargs or {}
        row_values = list(values)
        # Use ws.append() for reliable row placement — avoids blank row 1
        # that appears when using ws.max_row+1 on a freshly created sheet.
        ws.append(row_values)
        row_idx = ws.max_row  # row of the just-appended data
        _dut_set = set(int(c) for c in highlight_cols) if highlight_cols else set()
        for col_idx in range(1, len(row_values) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = Font(**font_kwargs)
            cell.alignment = Alignment(horizontal=alignment, wrap_text=False)
            cell.border = _make_thin_border()
            if fill:
                cell.fill = fill
            # DUT highlight on specified 0-based column indices
            if (col_idx - 1) in _dut_set:
                cell.fill = _make_fill(_DUT_FILL_HEX)
        # PASS/FAIL colouring on last cell takes priority over DUT highlight
        if pass_fail is not None and row_values:
            last_col = len(row_values)
            last_cell = ws.cell(row=row_idx, column=last_col)
            if str(pass_fail).upper() == 'PASS':
                last_cell.fill = _make_fill(_PASS_FILL_HEX)
                last_cell.font = Font(bold=True, color='006100')
            elif str(pass_fail).upper() == 'FAIL':
                last_cell.fill = _make_fill(_FAIL_FILL_HEX)
                last_cell.font = Font(bold=True, color='9C0006')
        self._update_col_widths(sheet_name, row_values)
        self._apply_col_widths(sheet_name)

    # -------------------------------------------------------------------------
    # Public Robot Keywords
    # -------------------------------------------------------------------------

    @keyword('CREATE EXCEL REPORT')
    def create_excel_report(self, output_dir: str, report_title: str = 'ASTRA Test Report',
                            file_name: str = 'audio_report.xlsx'):
        """
        Create a new Excel workbook in ``output_dir``.

        The file is named ``audio_report.xlsx`` unless ``file_name`` says otherwise.
        Deletes the default blank sheet created by openpyxl.

        Example:
            REPORTER.CREATE EXCEL REPORT    ${run_dir}    Audio Quality Report
            REPORTER.CREATE EXCEL REPORT    ${run_dir}    Audio Quality Report    file_name=my_report.xlsx
        """
        if not OPENPYXL_AVAILABLE:
            logger.warn('[REPORTER] openpyxl missing — Excel report skipped.')
            return
        os.makedirs(output_dir, exist_ok=True)
        self._wb = openpyxl.Workbook()
        # Remove default sheet
        if 'Sheet' in self._wb.sheetnames:
            del self._wb['Sheet']
        self._path = os.path.join(output_dir, file_name)
        self._sheets = {}
        self._col_widths = {}
        logger.console(f'[REPORTER] Excel report created: {self._path}')

    @keyword('ADD EXCEL SHEET')
    def add_excel_sheet(self, sheet_name: str):
        """
        Add a new named sheet to the workbook.

        Example:
            REPORTER.ADD EXCEL SHEET    TC02_Latency
        """
        self._require_wb()
        if not OPENPYXL_AVAILABLE:
            return
        ws = self._wb.create_sheet(title=sheet_name)
        self._sheets[sheet_name] = ws
        logger.console(f'[REPORTER] Sheet added: {sheet_name}')

    @keyword('WRITE EXCEL HEADER ROW')
    def write_excel_header_row(self, sheet_name: str, *columns):
        """
        Write a bold, grey-filled header row to ``sheet_name``.

        Example:
            REPORTER.WRITE EXCEL HEADER ROW    TC02_Latency
            ...    Channel    Total_Latency_ms    OC_Baseline_ms    EE_Latency_ms    Score    Result
        """
        if not OPENPYXL_AVAILABLE:
            return
        self._write_row(
            sheet_name, list(columns),
            fill=_make_fill(_HEADER_FILL_HEX),
            font_kwargs={'bold': True},
        )

    @keyword('WRITE EXCEL DATA ROW')
    def write_excel_data_row(self, sheet_name: str, values: list,
                              pass_fail: Optional[str] = None,
                              highlight_cols: Optional[List[int]] = None):
        """
        Write a data row to ``sheet_name``.

        If ``pass_fail`` is 'PASS', the last cell is coloured green.
        If ``pass_fail`` is 'FAIL', the last cell is coloured red.

        ``highlight_cols`` is an optional list of 0-based column indices to
        highlight with the DUT amber colour (_DUT_FILL_HEX = FFE4B5).
        Use this to make device-level measured values stand out from
        OC baseline and total-path values in the same row.
        PASS/FAIL colouring on the last column takes priority.

        ``values`` should be a Robot Framework list variable.

        Example:
            ${row}=    Create List    1    32.69    25.02    7.67    OK
            REPORTER.WRITE EXCEL DATA ROW    TC02_Latency    ${row}    pass_fail=PASS    highlight_cols=${[3]}
        """
        if not OPENPYXL_AVAILABLE:
            return
        self._write_row(sheet_name, list(values), pass_fail=pass_fail,
                        highlight_cols=highlight_cols)

    @keyword('WRITE EXCEL THRESHOLD ROW')
    def write_excel_threshold_row(self, sheet_name: str, values: list):
        """
        Write a yellow, italic threshold/reference row to ``sheet_name``.

        Example:
            REPORTER.WRITE EXCEL THRESHOLD ROW    TC02_Latency
            ...    ${{ ['Threshold', '-', '-', '< 50.0 ms', '-', '-'] }}
        """
        if not OPENPYXL_AVAILABLE:
            return
        self._write_row(
            sheet_name, list(values),
            fill=_make_fill(_THRESH_FILL_HEX),
            font_kwargs={'italic': True},
        )

    @keyword('WRITE EXCEL SECTION TITLE')
    def write_excel_section_title(self, sheet_name: str, title: str,
                                   span: int = 1):
        """
        Write a bold, light-blue section-title row, merged across ``span`` columns.

        Use this for subsection headers within a sheet (e.g. inside TC09).

        Example:
            REPORTER.WRITE EXCEL SECTION TITLE    TC09_Comprehensive    CHANNEL RESULTS    span=10
        """
        if not OPENPYXL_AVAILABLE:
            return
        ws = self._get_sheet(sheet_name)
        # Append an empty row then fill cell (1,1) to avoid blank-row-1 issue
        ws.append([title] + [''] * (max(1, int(span)) - 1))
        row_idx = ws.max_row
        cell = ws.cell(row=row_idx, column=1)
        cell.font = Font(bold=True)
        cell.fill = _make_fill(_TITLE_FILL_HEX)
        cell.alignment = Alignment(horizontal='left')
        cell.border = _make_thin_border()
        span = max(1, int(span))
        if span > 1:
            ws.merge_cells(
                start_row=row_idx, start_column=1,
                end_row=row_idx, end_column=span
            )
        self._update_col_widths(sheet_name, [title] + [''] * (span - 1))
        self._apply_col_widths(sheet_name)

    @keyword('WRITE EXCEL KEY VALUE BLOCK')
    def write_excel_key_value_block(self, sheet_name: str, data: dict):
        """
        Write a two-column key/value table to ``sheet_name``.

        Keys are bold with a light-grey background. Values are plain.
        Used for the Config sheet (flash paths, ports, thresholds, etc.).

        ``data`` must be a Robot Framework dictionary variable.

        Example:
            ${cfg}=    Create Dictionary    Board=BoardA    Boot_Port=COM3
            REPORTER.WRITE EXCEL KEY VALUE BLOCK    Config    ${cfg}
        """
        if not OPENPYXL_AVAILABLE:
            return
        ws = self._get_sheet(sheet_name)
        key_fill = _make_fill(_KEY_FILL_HEX)
        for key, val in data.items():
            # Use ws.append() to avoid blank row 1 on fresh sheet
            ws.append([str(key), str(val)])
            row_idx = ws.max_row
            # Key cell formatting
            kc = ws.cell(row=row_idx, column=1)
            kc.font = Font(bold=True)
            kc.fill = key_fill
            kc.border = _make_thin_border()
            kc.alignment = Alignment(horizontal='left')
            # Value cell formatting
            vc = ws.cell(row=row_idx, column=2)
            vc.border = _make_thin_border()
            vc.alignment = Alignment(horizontal='left')
            self._update_col_widths(sheet_name, [str(key), str(val)])
        self._apply_col_widths(sheet_name)

    @keyword('WRITE EXCEL BLANK ROW')
    def write_excel_blank_row(self, sheet_name: str):
        """
        Append an empty row to ``sheet_name`` for visual spacing.

        Example:
            REPORTER.WRITE EXCEL BLANK ROW    TC09_Comprehensive
        """
        if not OPENPYXL_AVAILABLE:
            return
        ws = self._get_sheet(sheet_name)
        ws.append([])

    @keyword('SAVE EXCEL REPORT')
    def save_excel_report(self):
        """
        Save the workbook to disk at the path set by CREATE EXCEL REPORT.

        Call this in Suite Teardown.

        Example:
            REPORTER.SAVE EXCEL REPORT
        """
        if not OPENPYXL_AVAILABLE or self._wb is None:
            logger.warn('[REPORTER] Nothing to save.')
            return
        self._wb.save(self._path)
        logger.console(f'[REPORTER] Excel report saved: {self._path}')

    @keyword('GET EXCEL REPORT PATH')
    def get_excel_report_path(self) -> str:
        """
        Return the file path of the current workbook.

        Example:
            ${path}=    REPORTER.GET EXCEL REPORT PATH
            Log    Report saved to: ${path}
        """
        return self._path or ''

    @keyword('GENERATE HTML TABLE')
    def generate_html_table(self, title: str, headers: list, rows: list,
                             threshold: str = '', pass_col: int = -1) -> str:
        """
        Generate a styled HTML table string for embedding in Robot Framework log.

        Use with ``Log    ${html}    html=True`` to render a formatted table
        directly in log.html.

        Args:
            title:      Section heading displayed above the table.
            headers:    List of column header strings.
            rows:       List of row value lists.
            threshold:  Optional threshold / note text shown below the table.
            pass_col:   Column index (0-based) used for PASS/FAIL colouring.
                        Defaults to -1 (last column). Set to -99 to disable.

        Returns:
            Self-contained HTML string (inline styles, no external CSS).

        Example:
            ${rows}=    Create List
            ...    ${{ [1, 32.69, 25.02, 7.67, 'OK', 'PASS'] }}
            ...    ${{ [3, 32.63, 24.96, 7.67, 'OK', 'PASS'] }}
            ${html}=    REPORTER.GENERATE HTML TABLE
            ...    TC02 — EE Latency    ${headers}    ${rows}
            ...    threshold=EE Latency < 50.0 ms    pass_col=5
            Log    ${html}    html=True
        """
        _S = (
            "font-family:'Segoe UI',Arial,sans-serif;font-size:12px;"
            "margin:10px 0 18px 0;"
        )
        _TH = (
            "background:#1a1a2e;color:#fff;padding:6px 10px;"
            "text-align:left;font-weight:600;white-space:nowrap;"
            "border:1px solid #2c2c4a;"
        )
        _TD = (
            "padding:5px 10px;border:1px solid #dde1ea;"
            "white-space:nowrap;background:#fff;"
        )
        _TD_PASS = (
            "padding:5px 10px;border:1px solid #dde1ea;"
            "white-space:nowrap;background:#e6f4ea;"
            "color:#1e7e34;font-weight:700;"
        )
        _TD_FAIL = (
            "padding:5px 10px;border:1px solid #dde1ea;"
            "white-space:nowrap;background:#fdecea;"
            "color:#c0392b;font-weight:700;"
        )
        _TD_GOOD = (
            "padding:5px 10px;border:1px solid #dde1ea;"
            "white-space:nowrap;color:#0066cc;font-weight:600;"
        )
        _TD_EXCEL = (
            "padding:5px 10px;border:1px solid #dde1ea;"
            "white-space:nowrap;color:#1e7e34;font-weight:600;"
        )
        _TD_OK = (
            "padding:5px 10px;border:1px solid #dde1ea;"
            "white-space:nowrap;color:#e67e00;font-weight:600;"
        )
        _TR_ALT = "background:#f8f9fc;"

        def _score_style(val):
            s = str(val).upper()
            if s in ('PASS', 'EXCELLENT'):
                return _TD_EXCEL if s == 'EXCELLENT' else _TD_PASS
            if s == 'GOOD':
                return _TD_GOOD
            if s == 'OK':
                return _TD_OK
            if s in ('FAIL', 'POOR', 'BAD'):
                return _TD_FAIL
            return _TD

        headers = list(headers)
        ncols = len(headers)
        # normalise pass_col to 0-based positive index
        _pc = int(pass_col)
        if _pc == -99:
            pc = None
        elif _pc < 0:
            pc = ncols + _pc
        else:
            pc = _pc

        # Build header row
        th_cells = ''.join(f'<th style="{_TH}">{h}</th>' for h in headers)
        hdr_row = f'<tr>{th_cells}</tr>'

        # Build data rows
        data_rows = ''
        for i, row in enumerate(rows):
            row = list(row)
            bg = _TR_ALT if i % 2 else ''
            cells = ''
            for j, val in enumerate(row):
                if pc is not None and j == pc:
                    style = _score_style(val)
                else:
                    # also colour score/result cells by value even if not pass_col
                    style = _score_style(val) if str(val).upper() in (
                        'PASS','FAIL','EXCELLENT','GOOD','OK','POOR','BAD') else (
                        f"{_TD}{'background:#f8f9fc;' if bg else ''}")
                cells += f'<td style="{style}">{val}</td>'
            data_rows += f'<tr>{cells}</tr>\n'

        # Threshold row
        thr_html = ''
        if threshold:
            thr_html = (
                f'<tr><td colspan="{ncols}" style="padding:5px 10px;'
                f'background:#fffde7;color:#6d4c00;font-style:italic;'
                f'font-size:11px;border:1px solid #ffe082;">'
                f'&#9873; Threshold: {threshold}</td></tr>'
            )

        table = (
            f'<table style="border-collapse:collapse;width:100%;'
            f'font-size:12px;font-family:\'Segoe UI\',Arial,sans-serif;">'
            f'<thead>{hdr_row}</thead>'
            f'<tbody>{data_rows}{thr_html}</tbody>'
            f'</table>'
        )

        title_html = (
            f'<div style="{_S}">'
            f'<div style="font-size:13px;font-weight:700;color:#1a1a2e;'
            f'border-left:4px solid #c8102e;padding-left:8px;margin-bottom:8px;">'
            f'{title}</div>'
            f'{table}</div>'
        )
        return title_html


if __name__ == "__main__":
    import tempfile
    reporter = AstraExcelReporter()
    out = tempfile.mkdtemp()
    reporter.create_excel_report(out, "Self check")
    reporter.add_excel_sheet("Config")
    reporter.write_excel_key_value_block("Config", {"Board": "BoardA", "Port": "COM3"})
    reporter.add_excel_sheet("TC")
    reporter.write_excel_header_row("TC", "Channel", "Latency_ms", "Result")
    reporter.write_excel_data_row("TC", [1, 7.67, "OK"], pass_fail="PASS")
    reporter.write_excel_data_row("TC", [2, 61.2, "BAD"], pass_fail="FAIL")
    reporter.write_excel_threshold_row("TC", ["Threshold", "< 50 ms", ""])
    reporter.save_excel_report()
    ws = openpyxl.load_workbook(reporter.get_excel_report_path())["TC"]
    assert ws["C2"].fill.fgColor.rgb.endswith("92D050"), "PASS cell is green"
    assert ws["C3"].fill.fgColor.rgb.endswith("FF6666"), "FAIL cell is red"
    assert [c.value for c in ws[1]] == ["Channel", "Latency_ms", "Result"]
    reporter.create_excel_report(out, "Second", file_name="custom.xlsx")
    assert reporter.get_excel_report_path().endswith("custom.xlsx")
    assert "<table" in reporter.generate_html_table("T", ["a", "b"], [[1, "PASS"]])
    print("SELF-CHECK PASSED: workbook, PASS/FAIL colours, file_name, HTML table")
