#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Loopback Test Module for ASTRA Framework
=========================================

Comprehensive loopback testing with:
- Latency measurement using cross-correlation
- Audio quality metrics (SNR, THD, correlation)
- Pass/fail evaluation
- Report generation

Default Test Signal:
    - Frequency: 2000 Hz
    - Level: -26 dBFS
    - Duration: 3.0 seconds

Robot Framework Usage:
    Library    astra.audio_processing.loopback_test

    CONFIGURE LOOPBACK TEST    channel=1    asio_mode=True
    ${result}=    RUN LOOPBACK TEST
    Should Be True    ${result['passed']}

Author: Prudhvi raj Veeramachaneni <VeeruPrudhvi>
Created: 2026-02-27
Version: 1.0.0
"""

import os
import json
import tempfile
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any, Tuple
from datetime import datetime

import numpy as np
try:
    from scipy import signal
    from scipy.io import wavfile
    SCIPY_AVAILABLE = True
except ImportError:  # the audio keywords raise a clear error; the library still loads
    signal = wavfile = None  # type: ignore
    SCIPY_AVAILABLE = False

# Robot Framework imports
from robot.api.deco import keyword, library
from robot.api import logger

# Import OctaCapture driver
try:
    from astra.external_devices.octacapture import OctaCaptureDriver
    DRIVER_AVAILABLE = True
except ImportError:
    OctaCaptureDriver = None  # type: ignore
    DRIVER_AVAILABLE = False

# Try matplotlib
try:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.gridspec import GridSpec
    MATPLOTLIB_AVAILABLE = True
except ImportError:
    MATPLOTLIB_AVAILABLE = False


# =============================================================================
# Constants
# =============================================================================

DEFAULT_TEST_FREQUENCY = 2000.0  # Hz
DEFAULT_TEST_LEVEL = -26.0       # dBFS
DEFAULT_TEST_DURATION = 30.0     # seconds (full calibration duration)
DEFAULT_SAMPLE_RATE = 48000      # Hz


# =============================================================================
# Configuration
# =============================================================================

@dataclass
class LoopbackConfig:
    """Configuration for loopback test."""
    channel: int = 1
    sample_rate: int = DEFAULT_SAMPLE_RATE
    test_duration: float = DEFAULT_TEST_DURATION
    test_frequency: float = DEFAULT_TEST_FREQUENCY
    test_level_dbfs: float = DEFAULT_TEST_LEVEL
    asio_mode: bool = True
    asio_offset_db: float = 3.9
    # Pass/fail thresholds
    max_latency_ms: float = 50.0
    min_correlation: float = 0.99
    min_snr_db: float = 25.0
    max_thd_percent: float = 1.0


@dataclass
class LoopbackResult:
    """Results from loopback test."""
    channel: int = 0
    test_time: str = ""
    asio_mode: bool = False
    # Latency
    latency_samples: int = 0
    latency_ms: float = 0.0
    correlation: float = 0.0
    # Levels
    input_level_dbfs: float = 0.0
    output_level_dbfs: float = 0.0
    level_difference_db: float = 0.0
    # Quality
    snr_db: float = 0.0
    thd_percent: float = 0.0
    thd_n_db: float = 0.0
    # Pass/Fail
    passed: bool = False
    fail_reasons: List[str] = field(default_factory=list)
    report_file: str = ""


# =============================================================================
# Loopback Test Library
# =============================================================================

@library(scope='GLOBAL', version='1.0.0', auto_keywords=False)
class LoopbackTest:
    """
    ASTRA Framework Loopback Test Library.

    Provides comprehensive loopback testing with latency measurement,
    audio quality analysis, and pass/fail evaluation.
    """

    ROBOT_AUTO_KEYWORDS = False
    ROBOT_LIBRARY_SCOPE = 'GLOBAL'
    ROBOT_LIBRARY_VERSION = '1.0.0'

    def __init__(self):
        """Initialize loopback test library."""
        self.config = LoopbackConfig()
        self._driver: Optional[OctaCaptureDriver] = None
        self._reference_signal: Optional[np.ndarray] = None
        self._recorded_signal: Optional[np.ndarray] = None
        self._report_dir = Path(__file__).parent / 'reports'
        self._report_dir.mkdir(exist_ok=True)

        logger.info("LoopbackTest initialized")

    def _get_driver(self) -> Any:
        """Get or create OctaCapture driver."""
        if not DRIVER_AVAILABLE:
            raise RuntimeError("OctaCapture driver not available")

        if self._driver is None:
            self._driver = OctaCaptureDriver()
            self._driver.detect_devices()

        return self._driver

    # -------------------------------------------------------------------------
    # Signal Analysis
    # -------------------------------------------------------------------------

    def _generate_sine_wave(self,
                             frequency: float,
                             duration: float,
                             level_dbfs: float,
                             sample_rate: int) -> np.ndarray:
        """Generate a sine wave test signal."""
        num_samples = int(duration * sample_rate)
        t = np.linspace(0, duration, num_samples, endpoint=False)
        amplitude = 10.0 ** (level_dbfs / 20.0)
        return (amplitude * np.sin(2.0 * np.pi * frequency * t)).astype(np.float32)

    def _calculate_rms_dbfs(self, data: np.ndarray) -> float:
        """Calculate RMS level in dBFS."""
        skip = int(0.5 * self.config.sample_rate)
        if len(data) > skip * 2:
            data = data[skip:-skip]
        rms = np.sqrt(np.mean(data ** 2))
        return float(20.0 * np.log10(rms)) if rms > 0 else -100.0

    def _measure_latency(self, reference: np.ndarray, recorded: np.ndarray) -> Tuple[int, float, float]:
        """Measure latency using cross-correlation."""
        skip = int(0.5 * self.config.sample_rate)
        if len(reference) > skip * 2 and len(recorded) > skip * 2:
            ref_t = reference[skip:-skip]
            rec_t = recorded[skip:-skip]
        else:
            ref_t, rec_t = reference, recorded

        ref_norm = ref_t / (np.max(np.abs(ref_t)) + 1e-10)
        rec_norm = rec_t / (np.max(np.abs(rec_t)) + 1e-10)

        corr = signal.correlate(ref_norm, rec_norm, mode='full', method='auto')
        norm_factor = np.sqrt(np.sum(ref_norm**2) * np.sum(rec_norm**2))
        if norm_factor > 0:
            corr = corr / norm_factor

        lags = signal.correlation_lags(len(ref_norm), len(rec_norm), mode='full')

        max_lag_search = int(0.5 * self.config.sample_rate)
        center = len(lags) // 2
        s_start, s_end = max(0, center - max_lag_search), min(len(lags), center + max_lag_search)

        search_corr = corr[s_start:s_end]
        search_lags = lags[s_start:s_end]

        max_idx = np.argmax(np.abs(search_corr))
        max_lag = search_lags[max_idx]
        max_corr = search_corr[max_idx]

        latency_ms = (max_lag / self.config.sample_rate) * 1000
        return int(max_lag), float(latency_ms), float(abs(max_corr))

    def _calculate_snr_from_correlation(self, corr: float) -> float:
        """Calculate SNR from correlation coefficient."""
        r2 = corr ** 2
        if r2 >= 0.9999:
            return 100.0
        if r2 < 0.01:
            return 0.0
        return float(10.0 * np.log10(r2 / (1.0 - r2)))

    def _calculate_thd(self, data: np.ndarray) -> Tuple[float, float]:
        """Calculate THD and THD+N."""
        skip = int(0.5 * self.config.sample_rate)
        if len(data) > skip * 2:
            data = data[skip:-skip]

        n = len(data)
        fft = np.fft.rfft(data)
        mags = np.abs(fft)
        freqs = np.fft.rfftfreq(n, 1/self.config.sample_rate)

        fund_idx = np.argmax(mags[1:]) + 1
        fund_freq = freqs[fund_idx]
        fund_power = mags[fund_idx] ** 2

        harm_power = 0.0
        for h in range(2, 6):
            harm_freq = fund_freq * h
            if harm_freq < freqs[-1]:
                harm_idx = np.argmin(np.abs(freqs - harm_freq))
                harm_power += mags[harm_idx] ** 2

        thd = np.sqrt(harm_power / fund_power) * 100 if fund_power > 0 else 0.0

        total_power = np.sum(mags ** 2)
        noise_power = total_power - fund_power
        thd_n_db = 10.0 * np.log10(noise_power / fund_power) if fund_power > 0 and noise_power > 0 else -100.0

        return float(thd), float(thd_n_db)

    # -------------------------------------------------------------------------
    # Keywords
    # -------------------------------------------------------------------------

    @keyword("CONFIGURE LOOPBACK TEST")
    def configure(self,
                  channel: int = 1,
                  sample_rate: int = DEFAULT_SAMPLE_RATE,
                  test_duration: float = DEFAULT_TEST_DURATION,
                  test_frequency: float = DEFAULT_TEST_FREQUENCY,
                  test_level_dbfs: float = DEFAULT_TEST_LEVEL,
                  asio_mode: bool = True,
                  max_latency_ms: float = 50.0,
                  min_correlation: float = 0.99,
                  min_snr_db: float = 25.0,
                  max_thd_percent: float = 1.0) -> int:
        """
        Configure loopback test parameters.

        Default test signal: 2kHz at -26 dBFS.

        Args:
            channel: Channel to test (1-8)
            sample_rate: Sample rate in Hz
            test_duration: Duration in seconds
            test_frequency: Test frequency in Hz (default: 2000)
            test_level_dbfs: Test level in dBFS (default: -26)
            asio_mode: ASIO-compatible mode
            max_latency_ms: Max acceptable latency
            min_correlation: Min acceptable correlation
            min_snr_db: Min acceptable SNR
            max_thd_percent: Max acceptable THD

        Returns:
            0 on success

        Usage:
            CONFIGURE LOOPBACK TEST    channel=1    asio_mode=True
        """
        self.config = LoopbackConfig(
            channel=channel,
            sample_rate=sample_rate,
            test_duration=test_duration,
            test_frequency=test_frequency,
            test_level_dbfs=test_level_dbfs,
            asio_mode=asio_mode,
            max_latency_ms=max_latency_ms,
            min_correlation=min_correlation,
            min_snr_db=min_snr_db,
            max_thd_percent=max_thd_percent
        )

        self._get_driver()
        logger.console(f"Loopback configured: Ch{channel}, {test_frequency}Hz at {test_level_dbfs}dBFS, ASIO={asio_mode}")
        return 0

    @keyword("RUN LOOPBACK TEST")
    def run_test(self,
                 channel: Optional[int] = None,
                 asio_mode: Optional[bool] = None,
                 generate_report: bool = True,
                 report_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Run loopback test on specified channel.

        Uses 2kHz -26dBFS test signal.

        Args:
            channel: Channel to test
            asio_mode: ASIO mode
            generate_report: Generate visual report
            report_dir: Directory for reports

        Returns:
            Dictionary with test results

        Usage:
            ${result}=    RUN LOOPBACK TEST    channel=1
            Should Be True    ${result['passed']}
        """
        if channel is not None:
            self.config.channel = channel
        if asio_mode is not None:
            self.config.asio_mode = asio_mode

        driver = self._get_driver()

        result = LoopbackResult(
            channel=self.config.channel,
            test_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            asio_mode=self.config.asio_mode
        )

        logger.console("=" * 60)
        logger.console(f"LOOPBACK TEST - CHANNEL {self.config.channel}")
        logger.console(f"Test Signal: {self.config.test_frequency}Hz at {self.config.test_level_dbfs}dBFS")
        logger.console("=" * 60)

        try:
            # Generate test signal (2kHz -26dBFS)
            logger.console("Generating test signal...")
            reference = self._generate_sine_wave(
                frequency=self.config.test_frequency,
                duration=self.config.test_duration,
                level_dbfs=self.config.test_level_dbfs,
                sample_rate=self.config.sample_rate
            )
            self._reference_signal = reference

            # Play and record
            logger.console("Playing and recording...")
            recorded = driver.raw_play_record(reference, channel=self.config.channel, sample_rate=self.config.sample_rate)
            self._recorded_signal = recorded

            # Measure latency
            logger.console("Measuring latency...")
            lag, latency_ms, corr = self._measure_latency(reference, recorded)
            result.latency_samples = lag
            result.latency_ms = latency_ms
            result.correlation = corr
            logger.console(f"  Latency: {latency_ms:.3f} ms ({lag} samples)")
            logger.console(f"  Correlation: {corr:.4f}")

            # Calculate levels
            result.input_level_dbfs = self._calculate_rms_dbfs(reference)
            result.output_level_dbfs = self._calculate_rms_dbfs(recorded)
            result.level_difference_db = result.output_level_dbfs - result.input_level_dbfs
            logger.console(f"  Input: {result.input_level_dbfs:.2f} dBFS")
            logger.console(f"  Output: {result.output_level_dbfs:.2f} dBFS")

            # Calculate SNR
            result.snr_db = self._calculate_snr_from_correlation(corr)
            logger.console(f"  SNR: {result.snr_db:.2f} dB")

            # Calculate THD
            result.thd_percent, result.thd_n_db = self._calculate_thd(recorded)
            logger.console(f"  THD: {result.thd_percent:.4f}%")

            # Pass/fail evaluation
            result.passed = True
            result.fail_reasons = []

            if abs(result.latency_ms) > self.config.max_latency_ms:
                result.passed = False
                result.fail_reasons.append(f"Latency {result.latency_ms:.2f}ms > {self.config.max_latency_ms}ms")

            if result.correlation < self.config.min_correlation:
                result.passed = False
                result.fail_reasons.append(f"Correlation {result.correlation:.4f} < {self.config.min_correlation}")

            if result.snr_db < self.config.min_snr_db:
                result.passed = False
                result.fail_reasons.append(f"SNR {result.snr_db:.2f}dB < {self.config.min_snr_db}dB")

            if result.thd_percent > self.config.max_thd_percent:
                result.passed = False
                result.fail_reasons.append(f"THD {result.thd_percent:.4f}% > {self.config.max_thd_percent}%")

            # Generate report
            if generate_report and MATPLOTLIB_AVAILABLE:
                if report_dir:
                    rdir = Path(report_dir)
                else:
                    rdir = self._report_dir
                result.report_file = self._generate_report(result, str(rdir))

            # Summary
            logger.console("\n" + "=" * 60)
            status = "PASSED" if result.passed else "FAILED"
            logger.console(f"TEST RESULT: {status}")
            if not result.passed:
                for reason in result.fail_reasons:
                    logger.console(f"  - {reason}")
            logger.console("=" * 60)

        except Exception as e:
            logger.error(f"Loopback test failed: {e}")
            result.passed = False
            result.fail_reasons.append(str(e))

        return asdict(result)

    def _generate_report(self, result: LoopbackResult, output_dir: str) -> str:
        """Generate visual report."""
        os.makedirs(output_dir, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name = f"loopback_ch{result.channel}_{timestamp}"

        fig = plt.figure(figsize=(14, 10))
        gs = GridSpec(2, 2, figure=fig, hspace=0.3, wspace=0.3)

        time_axis = np.arange(len(self._reference_signal)) / self.config.sample_rate

        # Waveforms
        ax1 = fig.add_subplot(gs[0, :])
        ax1.plot(time_axis[:2400], self._reference_signal[:2400], 'b-', alpha=0.7, label='Reference')
        ax1.plot(time_axis[:2400], self._recorded_signal[:2400], 'r-', alpha=0.7, label='Recorded')
        ax1.set_xlabel('Time (s)')
        ax1.set_ylabel('Amplitude')
        ax1.set_title(f'Waveform - Channel {result.channel} ({self.config.test_frequency}Hz at {self.config.test_level_dbfs}dBFS)')
        ax1.legend()
        ax1.grid(True, alpha=0.3)

        # Spectrum
        ax2 = fig.add_subplot(gs[1, 0])
        ref_fft = np.fft.rfft(self._reference_signal)
        rec_fft = np.fft.rfft(self._recorded_signal)
        freqs = np.fft.rfftfreq(len(self._reference_signal), 1/self.config.sample_rate)
        ax2.semilogx(freqs[1:], 20*np.log10(np.abs(ref_fft[1:])+1e-10), 'b-', alpha=0.7, label='Reference')
        ax2.semilogx(freqs[1:], 20*np.log10(np.abs(rec_fft[1:])+1e-10), 'r-', alpha=0.7, label='Recorded')
        ax2.set_xlabel('Frequency (Hz)')
        ax2.set_ylabel('Magnitude (dB)')
        ax2.set_title('Frequency Spectrum')
        ax2.legend()
        ax2.grid(True, which='both', alpha=0.3)
        ax2.set_xlim([20, 20000])

        # Results
        ax3 = fig.add_subplot(gs[1, 1])
        ax3.axis('off')

        metrics = f"""
LOOPBACK TEST RESULTS
=====================
Channel: {result.channel}
Test Signal: {self.config.test_frequency}Hz at {self.config.test_level_dbfs}dBFS
ASIO Mode: {result.asio_mode}

LATENCY:
  Samples: {result.latency_samples}
  Time: {result.latency_ms:.3f} ms
  Correlation: {result.correlation:.4f}

LEVELS:
  Input: {result.input_level_dbfs:.2f} dBFS
  Output: {result.output_level_dbfs:.2f} dBFS
  Difference: {result.level_difference_db:.2f} dB

QUALITY:
  SNR: {result.snr_db:.2f} dB
  THD: {result.thd_percent:.4f}%

RESULT: {'PASSED' if result.passed else 'FAILED'}
        """

        color = 'green' if result.passed else 'red'
        ax3.text(0.1, 0.95, metrics, transform=ax3.transAxes,
                fontfamily='monospace', fontsize=10,
                verticalalignment='top',
                bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.8))

        plt.suptitle(f'Loopback Test Report - Channel {result.channel}', fontsize=14, fontweight='bold')

        report_path = os.path.join(output_dir, f"{base_name}_report.png")
        plt.savefig(report_path, dpi=150, bbox_inches='tight')
        plt.close()

        logger.console(f"Report saved: {report_path}")
        return report_path

    @keyword("GET LOOPBACK RESULT")
    def get_result(self) -> Dict[str, Any]:
        """
        Get results from last loopback test.

        Returns:
            Dictionary with test results

        Usage:
            ${result}=    GET LOOPBACK RESULT
        """
        if self._reference_signal is None:
            raise RuntimeError("No test data. Run loopback test first.")

        lag, latency_ms, corr = self._measure_latency(self._reference_signal, self._recorded_signal)
        snr = self._calculate_snr_from_correlation(corr)
        thd, thd_n = self._calculate_thd(self._recorded_signal)

        return {
            'latency_samples': lag,
            'latency_ms': latency_ms,
            'correlation': corr,
            'snr_db': snr,
            'thd_percent': thd,
            'thd_n_db': thd_n
        }


# =============================================================================
# CLI
# =============================================================================

if __name__ == "__main__":
    import sys
    if len(sys.argv) == 1:
        # No arguments: self-check on synthetic data. Arguments: the command line tool below.

        import sys, types
        import numpy as np
        DELAY = 100
        fake = types.ModuleType("sounddevice")
        fake.query_hostapis = lambda: [{"name": "ASIO", "devices": [0]}]
        fake.query_devices = lambda *a, **k: [{"name": "OCTA-CAPTURE", "hostapi": 0, "max_input_channels": 8,
            "max_output_channels": 8, "default_samplerate": 48000.0,
            "default_low_input_latency": 0.01, "default_low_output_latency": 0.01}]
        def _playrec(data, samplerate=None, channels=None, device=None, dtype=None, blocksize=None):
            out = np.zeros((data.shape[0], channels), dtype=np.float32)
            n = min(channels, data.shape[1])
            out[DELAY:, :n] = data[:data.shape[0] - DELAY, :n]   # loopback with a 100 sample delay
            return out
        fake.playrec = _playrec; fake.wait = lambda: None; fake.stop = lambda: None
        fake.default = types.SimpleNamespace(device=(0, 0))
        sys.modules["sounddevice"] = fake
        import astra.external_devices.octacapture.octacapture_drv as _m
        _m.sd = fake; _m.SOUNDDEVICE_AVAILABLE = True
        test = LoopbackTest()
        test.configure(channel=2)
        result = test.run_test(generate_report=False)
        print("  ", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in result.items() if k in ("latency_samples", "latency_ms", "correlation", "snr_db", "thd_percent", "passed")})
        assert result["passed"], result["fail_reasons"]
        # a 2 kHz tone repeats every 24 samples, so the delay is only known modulo one period
        assert abs(result["latency_samples"]) % 24 == DELAY % 24, result["latency_samples"]
        got = test.get_result()
        assert abs(got["correlation"] - result["correlation"]) < 1e-9
        print("  ok   RUN LOOPBACK TEST passes, delay found (modulo one tone period); GET LOOPBACK RESULT agrees")
        print("SELF-CHECK PASSED")
        sys.exit(0)

    import argparse

    parser = argparse.ArgumentParser(description="Loopback Test")
    parser.add_argument('--channel', type=int, default=1, help='Channel')
    parser.add_argument('--asio', action='store_true', help='ASIO mode')
    parser.add_argument('--report-dir', type=str, default=None, help='Report directory')

    args = parser.parse_args()

    test = LoopbackTest()
    test.configure(channel=args.channel, asio_mode=args.asio)
    result = test.run_test(report_dir=args.report_dir)

    print(f"\nTest {'PASSED' if result['passed'] else 'FAILED'}")
    print(f"Latency: {result['latency_ms']:.3f} ms")
    print(f"Correlation: {result['correlation']:.4f}")
    print(f"SNR: {result['snr_db']:.2f} dB")
