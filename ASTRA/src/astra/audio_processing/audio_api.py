#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Audio Processing API for ASTRA Framework
=========================================

Calibration, play/record and audio analysis for an ASIO audio interface
(Windows). Importing this module works without the audio packages; a keyword
that needs one says what to install.

Calibrate first
---------------
Run once per device, in this order. The channel gains and latencies are
stored in your user folder (%LOCALAPPDATA%\\ASTRA on Windows, ~/.astra elsewhere).

    CALIBRATE OC PLAY GAIN      channel=1      step 1: play-side gain
    CALIBRATE OC RECORD GAIN    channel=1      step 2: record-side gain
    CALIBRATE OC LATENCY        channel=1      step 3: latency
    # or, for all 8 channels in one go:
    CALIBRATE AUDIO DEVICE
    # baseline of the interface itself, for measuring external equipment:
    CALIBRATE OCTACAPTURE BASELINE

Without a calibration, keywords warn and use 0 dB gain (or calibrate for you).
resources/calibration/octacapture_calibration.json is a placeholder with all
values 0; CALIBRATE OCTACAPTURE BASELINE replaces them with your measurements.

Test signals
------------
No audio files are shipped. Generate them, or pass your own WAV file:

    ${tone}=     GET SINE TONE FILE            channels=stereo
    ${burst}=    GENERATE TONE BURST FILE
    ${tone}=     GENERATE SINE TONE FILE       frequency=1000    duration_sec=10

Robot Framework:
    Library    astra.audio_processing.audio_api.AudioApi
    ${result}=    PLAY RECORD    ${tone}    output.wav    play_channel=1    record_channel=1

Author: Prudhvi raj Veeramachaneni <VeeruPrudhvi>
Created: 2026-02-27
"""

import os
import sys
import json
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Any, Tuple, Union
from datetime import datetime

# IMPORTANT: Set ASIO mode BEFORE importing sounddevice (via OctaCaptureDriver)
os.environ['SD_ENABLE_ASIO'] = '1'

import numpy as np
try:
    from scipy import signal
    from scipy.io import wavfile
except ImportError:  # keywords that need scipy fail when called; the library still loads
    signal = wavfile = None  # type: ignore

# Robot Framework imports
from robot.api.deco import keyword, library
from robot.api import logger

# Import OctaCapture driver (requires SD_ENABLE_ASIO=1 set above)
try:
    from astra.external_devices.octacapture import OctaCaptureDriver
    DRIVER_AVAILABLE = True
except ImportError:
    OctaCaptureDriver = None  # type: ignore
    DRIVER_AVAILABLE = False


# =============================================================================
# Constants - Hardcoded Defaults
# =============================================================================

# Offset between the ASIO and the standard signal path, in dB
ASIO_OFFSET_DB = 3.9

# Calibration defaults
NUM_CHANNELS = 8
DEFAULT_SAMPLE_RATE = 48000
DEFAULT_BLOCKSIZE = 512

# Test signal parameters
TEST_FREQUENCY = 2000.0  # Hz
TEST_LEVEL_DBFS = -26.0  # dBFS (peak amplitude)

# Sine wave crest factor and RMS level
SINE_CREST_FACTOR_DB = 3.01
PEAK_LEVEL_DBFS = -26.0   # Peak amplitude for sine
RMS_LEVEL_DBFS = -29.01   # RMS level = Peak - 3.01 dB crest factor

# Burst tone latency detection
BURST_DETECTION_THRESHOLD_DB = -40.0  # dBFS threshold for edge detection

# Default test signal filename
DEFAULT_SINE_TONE = "sine_2kHz_-26dBFS_30sec_mono.wav"

# Calibration JSON filename
CALIBRATION_FILE = "audio_calibration.json"

# =============================================================================
# Validation Thresholds
# =============================================================================

VALIDATION_THRESHOLDS = {
    'latency_std_max_ms': 1.0,          # Max acceptable latency jitter
    'correlation_min': 0.95,             # Min acceptable correlation
    'thd_max_percent': 0.1,              # Max acceptable THD
    'snr_min_db': 50.0,                  # Min acceptable SNR
    'level_tolerance_db': 3.0,           # Level measurement tolerance
    'outlier_std_threshold': 2.5,        # Std deviations for outlier detection
    'buffer_edge_skip_ms': 50.0,         # Skip this much at start/end for artifact detection
    'silence_min_duration_ms': 5.0,      # Min gap duration to count as silence (avoids brief contact transients)
    'click_std_threshold': 6.5,          # Std deviations above mean diff to flag as a click
    'click_min_diff_db': -35.0,          # Min absolute diff amplitude in dBFS to qualify as a click
}

# =============================================================================
# Quality Scoring (Professional Audio Standards)
# =============================================================================

QUALITY_SCORES = {
    'thd_percent': [
        (0.01, 'Excellent'),   # < 0.01%
        (0.05, 'Good'),        # < 0.05%
        (0.1,  'OK'),          # < 0.1%
        (float('inf'), 'Bad'), # >= 0.1%
    ],
    'snr_db': [
        (90.0, 'Excellent'),   # > 90 dB
        (70.0, 'Good'),        # > 70 dB
        (50.0, 'OK'),          # > 50 dB
        (0.0,  'Bad'),         # <= 50 dB
    ],
    'xcf': [
        (0.999, 'Excellent'),  # > 0.999
        (0.99,  'Good'),       # > 0.99
        (0.95,  'OK'),         # > 0.95
        (0.0,   'Bad'),        # <= 0.95
    ],
    'latency_ms': [
        (10.0, 'Excellent'),   # < 10 ms
        (25.0, 'Good'),        # < 25 ms
        (50.0, 'OK'),          # < 50 ms
        (float('inf'), 'Bad'), # >= 50 ms
    ],
    'glitch_count': [
        (0, 'Excellent'),      # 0 glitches
        (1, 'OK'),             # 1 glitch
        (float('inf'), 'Bad'), # > 1 glitches
    ],
    'silence_count': [
        (0, 'Excellent'),      # 0 gaps
        (1, 'OK'),             # 1 gap
        (float('inf'), 'Bad'), # > 1 gaps
    ],
    'click_count': [
        (0, 'Excellent'),      # 0 clicks
        (1, 'OK'),             # 1 click
        (float('inf'), 'Bad'), # > 1 clicks
    ],
    'ee_latency_delta_ms': [
        (2.0, 'Excellent'),    # < 2 ms delta
        (5.0, 'Good'),         # < 5 ms delta
        (15.0, 'OK'),          # < 15 ms delta
        (float('inf'), 'Bad'), # >= 15 ms delta
    ],
    'thdn_percent': [
        (0.05, 'Excellent'),   # < 0.05%
        (0.1,  'Good'),        # < 0.1%
        (0.5,  'OK'),          # < 0.5%
        (float('inf'), 'Bad'), # >= 0.5%
    ],
    'freq_response_deviation_db': [
        (1.0, 'Excellent'),    # < 1 dB deviation
        (3.0, 'Good'),         # < 3 dB deviation
        (6.0, 'OK'),           # < 6 dB deviation
        (float('inf'), 'Bad'), # >= 6 dB deviation
    ],
    'crosstalk_db': [
        (-80.0, 'Excellent'),  # < -80 dB (very low leakage)
        (-60.0, 'Good'),       # < -60 dB
        (-40.0, 'OK'),         # < -40 dB
        (float('inf'), 'Bad'), # >= -40 dB (high leakage)
    ],
    'sdr_db': [
        (30.0, 'Excellent'),   # > 30 dB (transparent)
        (20.0, 'Good'),        # > 20 dB
        (10.0, 'OK'),          # > 10 dB
        (0.0,  'Bad'),         # <= 10 dB
    ],
    'spectral_diff_db': [
        (1.0, 'Excellent'),    # < 1 dB mean deviation
        (3.0, 'Good'),         # < 3 dB
        (6.0, 'OK'),           # < 6 dB
        (float('inf'), 'Bad'), # >= 6 dB
    ],
}


# =============================================================================
# Path Detection
# =============================================================================

def get_astra_install_path() -> Path:
    """Get ASTRA installation path."""
    # Try to find astra in site-packages
    for path in sys.path:
        astra_path = Path(path) / 'astra'
        if astra_path.exists() and (astra_path / 'audio_processing').exists():
            return astra_path

    # Fallback to module location
    return Path(__file__).parent.parent


def get_resources_path() -> Path:
    """Get path to ASTRA audio_processing resources."""
    # First try relative to this module
    module_resources = Path(__file__).parent / 'resources'
    if module_resources.exists():
        return module_resources

    # Try ASTRA install path
    astra_path = get_astra_install_path()
    install_resources = astra_path / 'audio_processing' / 'resources'
    if install_resources.exists():
        return install_resources

    raise FileNotFoundError("ASTRA audio_processing resources not found")


def _write_default_sine_tone(path: Path, channels: int) -> None:
    """Create the default test tone (2 kHz, -26 dBFS, 30 s, 48 kHz, 16 bit).
    No audio files are shipped with ASTRA; this is how the default tone appears."""
    sample_rate = 48000
    tone = (10 ** (TEST_LEVEL_DBFS / 20)) * np.sin(
        2 * np.pi * TEST_FREQUENCY * np.arange(sample_rate * 30) / sample_rate)
    if channels > 1:
        tone = np.tile(tone.reshape(-1, 1), (1, channels))
    path.parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(str(path), sample_rate, np.int16(np.clip(tone, -1.0, 1.0) * 32767))


def get_default_sine_tone_path() -> Path:
    """Get path to default sine tone file."""
    resources = get_resources_path()
    sine_path = resources / 'test_signals' / DEFAULT_SINE_TONE
    if not sine_path.exists():
        _write_default_sine_tone(sine_path, channels=1)
    return sine_path


def get_calibration_file_path() -> Path:
    """Get path to calibration JSON file."""
    # Store in user's appdata on Windows
    if sys.platform == 'win32':
        appdata = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData' / 'Local'))
        cal_dir = appdata / 'ASTRA' / 'audio_calibration'
    else:
        cal_dir = Path.home() / '.astra' / 'audio_calibration'

    cal_dir.mkdir(parents=True, exist_ok=True)
    return cal_dir / CALIBRATION_FILE


# =============================================================================
# Audio Processing API
# =============================================================================

@library(scope='GLOBAL', version='3.0.0', auto_keywords=False)
class AudioApi:
    """
    ASTRA Framework Audio Processing API.

    Calibration, play/record with gain compensation, and file analysis.
    Always uses ASIO mode. Calibrate before measuring (see the module notes).

    Example:
        api = AudioApi()
        api.calibrate()
        result = api.play_record('input.wav', 'output.wav', play_channel=1, record_channel=1)
    """

    ROBOT_AUTO_KEYWORDS = False
    ROBOT_LIBRARY_SCOPE = 'GLOBAL'
    ROBOT_LIBRARY_VERSION = '3.0.0'

    def __init__(self, sample_rate: int = DEFAULT_SAMPLE_RATE, blocksize: int = DEFAULT_BLOCKSIZE):
        """Initialize Audio API.

        Args:
            sample_rate: Sample rate in Hz (default: 48000). Must match hardware setting.
            blocksize: ASIO buffer size in samples (default: 512).
        """
        self._driver: Optional[Any] = None
        self._calibrated_gains: Dict[int, float] = {}
        self._calibrated_latencies: Dict[int, float] = {}
        self._calibrated_play_gains: Dict[int, float] = {}
        self._calibrated_record_gains: Dict[int, float] = {}
        self._calibrated_latency_samples: Dict[int, int] = {}
        self._calibrated_xcf: Dict[int, float] = {}
        self._calibrated_quality: Dict[int, Dict[str, Any]] = {}
        self._is_calibrated = False
        self._device_detected = False
        self._sample_rate = sample_rate
        self._blocksize = blocksize

        # Try to load existing calibration
        self._load_existing_calibration()

        logger.info(f"AudioApi initialized (ASIO mode, {sample_rate}Hz, blocksize={blocksize})")

    # -------------------------------------------------------------------------
    # Driver Management
    # -------------------------------------------------------------------------

    def _get_driver(self) -> Any:
        """Get or create OctaCapture driver instance."""
        if not DRIVER_AVAILABLE:
            raise RuntimeError(
                "OctaCapture driver not available. "
                "Check astra.external_devices.octacapture import."
            )

        if self._driver is None:
            self._driver = OctaCaptureDriver()

        if not self._device_detected:
            result = self._driver.detect_devices()
            if not result['is_available']:
                # Check if OC might be locked by another process
                if not self._check_oc_available():
                    logger.error(
                        "\n" + "=" * 70 + "\n"
                        "OctaCapture ASIO device appears to be LOCKED by another process!\n"
                        "=" * 70 + "\n"
                        "This commonly happens when:\n"
                        "  - A previous test was interrupted (Ctrl+C, crash, or TE stop)\n"
                        "  - A Python process is still holding the ASIO stream open\n"
                        "  - Another application (DAW, etc.) has exclusive ASIO access\n"
                        "\n"
                        "To fix this:\n"
                        "  1. Close any audio applications using the OctaCapture\n"
                        "  2. Kill stale Python processes: taskkill /F /IM python.exe\n"
                        "  3. Or run: Get-Process python | Stop-Process -Force (PowerShell)\n"
                        "  4. Then retry the test\n"
                        "=" * 70
                    )
                raise RuntimeError(
                    "OctaCapture device not detected. "
                    "Please connect the device and try again. "
                    "If the device is connected, it may be locked by another process - see log above."
                )
            self._device_detected = True
            logger.console(f"OctaCapture detected: {result['max_input_channels']} inputs, {result['max_output_channels']} outputs")

            # Configure driver with sample rate and blocksize
            self._driver.configure(sample_rate=self._sample_rate, blocksize=self._blocksize)

        return self._driver

    def _check_oc_available(self) -> bool:
        """Check if OctaCapture ASIO device is available (not locked by another process).

        Returns:
            True if available, False if locked.
        """
        try:
            import sounddevice as sd
            # Try to query the device - if locked, this will fail
            devices = sd.query_devices()
            for d in devices:
                if 'OCTA-CAPTURE' in d['name']:
                    return True
            return False
        except Exception as e:
            logger.error(f"OctaCapture availability check failed: {e}")
            return False

    def _ensure_oc_released(self) -> None:
        """Ensure OctaCapture ASIO stream is properly closed.

        Should be called after play/record operations to release exclusive access.
        """
        try:
            import sounddevice as sd
            sd.stop()  # Stop any ongoing streams
            # Small delay to ensure ASIO releases
            import time
            time.sleep(0.1)
        except Exception as e:
            logger.error(f"OctaCapture release failed: {e}")

    def _parse_channels(self, channels: Union[int, str, List[int]]) -> List[int]:
        """
        Parse channel input in multiple formats to a list of integers.

        Supported formats:
            - int: 1 -> [1]
            - str digits: "1234" -> [1, 2, 3, 4]
            - str comma-separated: "1,2,3,4" -> [1, 2, 3, 4]
            - str list: "[1,2,3,4]" -> [1, 2, 3, 4]
            - list: [1, 2, 3, 4] -> [1, 2, 3, 4]

        Args:
            channels: Channel specification in any supported format.

        Returns:
            List of channel numbers as integers.
        """
        # Already a list
        if isinstance(channels, list):
            return [int(ch) for ch in channels]

        # Integer input
        if isinstance(channels, int):
            # Single channel (1-8)
            if 1 <= channels <= 8:
                return [channels]
            # Multi-digit: 1357 -> [1, 3, 5, 7], 12345678 -> [1, 2, 3, 4, 5, 6, 7, 8]
            return [int(ch) for ch in str(channels)]

        # String input
        if isinstance(channels, str):
            channels = channels.strip()

            # Remove brackets if present: "[1,2,3,4]" -> "1,2,3,4"
            if channels.startswith('[') and channels.endswith(']'):
                channels = channels[1:-1].strip()

            # Check if comma-separated: "1,2,3,4"
            if ',' in channels:
                return [int(ch.strip()) for ch in channels.split(',') if ch.strip()]

            # Digits only: "1234" -> [1, 2, 3, 4]
            if channels.isdigit():
                return [int(ch) for ch in channels]

            # Single number as string: "1"
            return [int(channels)]

        # Fallback for other iterables
        return [int(ch) for ch in channels]

    # -------------------------------------------------------------------------
    # Calibration File Management
    # -------------------------------------------------------------------------

    def _load_existing_calibration(self):
        """Load existing calibration from file if available."""
        cal_file = get_calibration_file_path()
        if cal_file.exists():
            try:
                with open(cal_file, 'r') as f:
                    data = json.load(f)

                self._calibrated_gains = {}
                self._calibrated_play_gains = {}
                self._calibrated_record_gains = {}
                self._calibrated_latencies = {}
                self._calibrated_latency_samples = {}
                self._calibrated_xcf = {}
                self._calibrated_quality = {}

                for ch_key, ch_data in data.get('channels', {}).items():
                    ch_num = int(ch_key.replace('channel_', ''))

                    # Load new format fields
                    self._calibrated_play_gains[ch_num] = ch_data.get('play_gain_db', 0.0)
                    self._calibrated_record_gains[ch_num] = ch_data.get('record_gain_db', 0.0)
                    self._calibrated_latency_samples[ch_num] = ch_data.get('latency_samples', 0)
                    self._calibrated_xcf[ch_num] = ch_data.get('xcf', 0.0)

                    # Load quality metrics
                    self._calibrated_quality[ch_num] = {
                        'thd_percent': ch_data.get('thd_percent', 0.0),
                        'snr_db': ch_data.get('snr_db', 0.0),
                        'glitch_count': ch_data.get('glitch_count', 0),
                        'silence_count': ch_data.get('silence_count', 0)
                    }

                    # Backward compatibility: use total_gain_db or gain_db
                    total_gain = ch_data.get('total_gain_db', ch_data.get('gain_db', 0.0))
                    self._calibrated_gains[ch_num] = total_gain
                    self._calibrated_latencies[ch_num] = ch_data.get('latency_ms', 0.0)

                if self._calibrated_gains:
                    self._is_calibrated = True
                    logger.info(f"Loaded calibration for {len(self._calibrated_gains)} channels")
            except Exception as e:
                logger.warn(f"Could not load calibration: {e}")

    def _save_calibration(self, calibration_data: Dict[str, Any]):
        """Save calibration to JSON file (legacy method for backward compatibility)."""
        cal_file = get_calibration_file_path()

        save_data = {
            'device': 'OCTA-CAPTURE',
            'calibration_timestamp': calibration_data.get('timestamp', datetime.now().isoformat()),
            'asio_mode': True,
            'sample_rate': self._sample_rate,
            'blocksize': self._blocksize,
            'num_channels': NUM_CHANNELS,
            'reference_signal': {
                'peak_dbfs': PEAK_LEVEL_DBFS,
                'rms_dbfs': RMS_LEVEL_DBFS,
                'frequency_hz': TEST_FREQUENCY,
                'crest_factor_db': SINE_CREST_FACTOR_DB
            },
            'channels': {}
        }

        for ch_data in calibration_data.get('channels', []):
            ch = ch_data.get('channel', 0)
            total_gain = ch_data.get('gain_db', 0.0)

            save_data['channels'][f'channel_{ch}'] = {
                # New format fields
                'play_gain_db': ch_data.get('play_gain_db', total_gain / 2),  # Split for legacy
                'record_gain_db': ch_data.get('record_gain_db', total_gain / 2),
                'total_gain_db': total_gain,
                # Legacy fields (for backward compatibility)
                'gain_db': total_gain,
                'latency_ms': ch_data.get('latency_ms', 0.0),
                'latency_samples': ch_data.get('latency_samples', 0),
                'correlation': ch_data.get('correlation', 0.0),
                'xcf': ch_data.get('correlation', 0.0),
                'path_loss_db': ch_data.get('path_loss_db', 0.0),
                'thd_percent': ch_data.get('thd_percent', 0.0),
                'snr_db': ch_data.get('snr_db', 0.0),
                'glitch_count': ch_data.get('glitch_count', 0),
                'silence_count': ch_data.get('silence_count', 0)
            }

        with open(cal_file, 'w') as f:
            json.dump(save_data, f, indent=2)

        logger.console(f"Calibration saved: {cal_file}")

    # -------------------------------------------------------------------------
    # Signal Analysis
    # -------------------------------------------------------------------------

    def _reject_outliers(self, values: List[float], threshold_std: float = 2.5) -> Tuple[List[float], List[int]]:
        """
        Reject outliers using standard deviation threshold.

        Args:
            values: List of measurement values.
            threshold_std: Number of standard deviations for outlier detection.

        Returns:
            Tuple of (filtered_values, rejected_indices).
        """
        if len(values) < 3:
            return values, []

        arr = np.array(values)
        mean = np.mean(arr)
        std = np.std(arr)

        if std < 1e-10:  # All values identical
            return values, []

        rejected_indices = []
        filtered_values = []

        for i, val in enumerate(values):
            if abs(val - mean) > threshold_std * std:
                rejected_indices.append(i)
            else:
                filtered_values.append(val)

        return filtered_values, rejected_indices

    def _calculate_rms_dbfs(self, data: np.ndarray, skip_edges: bool = True) -> float:
        """Calculate RMS level in dBFS."""
        if skip_edges and len(data) > DEFAULT_SAMPLE_RATE:
            skip = int(0.5 * DEFAULT_SAMPLE_RATE)
            data = data[skip:-skip]
        rms = np.sqrt(np.mean(data ** 2))
        return float(20.0 * np.log10(rms)) if rms > 0 else -100.0

    def _measure_latency(self, reference: np.ndarray, recorded: np.ndarray) -> Tuple[int, float, float]:
        """Measure latency using cross-correlation (legacy, uses peak normalization)."""
        skip = int(0.5 * DEFAULT_SAMPLE_RATE)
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

        max_lag_search = int(0.5 * DEFAULT_SAMPLE_RATE)
        center = len(lags) // 2
        s_start, s_end = max(0, center - max_lag_search), min(len(lags), center + max_lag_search)

        search_corr = corr[s_start:s_end]
        search_lags = lags[s_start:s_end]

        max_idx = np.argmax(np.abs(search_corr))
        max_lag = search_lags[max_idx]
        max_corr = search_corr[max_idx]

        latency_ms = (max_lag / DEFAULT_SAMPLE_RATE) * 1000
        return int(max_lag), float(latency_ms), float(abs(max_corr))

    def _measure_latency_raw(self, reference: np.ndarray, recorded: np.ndarray,
                             sample_rate: int = DEFAULT_SAMPLE_RATE) -> Dict[str, Any]:
        """
        Measure latency WITHOUT peak normalization - preserves amplitude info.

        Uses RMS normalization instead of peak normalization, which preserves
        relative amplitude differences between signals.

        Args:
            reference: Reference signal array.
            recorded: Recorded signal array.
            sample_rate: Sample rate in Hz.

        Returns:
            Dictionary with lag_samples, latency_ms, correlation, phase_inverted.
        """
        # Use RMS normalization instead of peak - preserves relative amplitude
        ref_rms = np.sqrt(np.mean(reference ** 2)) + 1e-10
        rec_rms = np.sqrt(np.mean(recorded ** 2)) + 1e-10

        ref_norm = reference / ref_rms
        rec_norm = recorded / rec_rms

        # Cross-correlate
        corr = signal.correlate(ref_norm, rec_norm, mode='full', method='auto')
        norm_factor = np.sqrt(np.sum(ref_norm**2) * np.sum(rec_norm**2))
        if norm_factor > 0:
            corr = corr / norm_factor

        lags = signal.correlation_lags(len(ref_norm), len(rec_norm), mode='full')

        # Search within ±0.5 second window
        max_lag_search = int(0.5 * sample_rate)
        center = len(lags) // 2
        s_start = max(0, center - max_lag_search)
        s_end = min(len(lags), center + max_lag_search)

        search_corr = corr[s_start:s_end]
        search_lags = lags[s_start:s_end]

        # Find max correlation (check both positive and negative for phase)
        max_idx_pos = np.argmax(search_corr)
        max_idx_neg = np.argmin(search_corr)

        if abs(search_corr[max_idx_pos]) >= abs(search_corr[max_idx_neg]):
            max_idx = max_idx_pos
            phase_inverted = False
        else:
            max_idx = max_idx_neg
            phase_inverted = True

        max_lag = search_lags[max_idx]
        max_corr = search_corr[max_idx]

        # In play-record, recorded signal is always delayed relative to reference
        # Cross-correlation returns negative lag when second signal is delayed
        # Negate to report latency as positive value
        latency_samples = -max_lag
        latency_ms = (latency_samples / sample_rate) * 1000

        return {
            'lag_samples': int(latency_samples),
            'latency_ms': float(latency_ms),
            'correlation': float(abs(max_corr)),
            'correlation_raw': float(max_corr),
            'phase_inverted': phase_inverted,
            'phase_degrees': 180.0 if phase_inverted else 0.0
        }

    def _detect_glitches(self, signal_data: np.ndarray, sample_rate: int = DEFAULT_SAMPLE_RATE,
                         threshold_db: float = -40.0, min_duration_samples: int = 10) -> Dict[str, Any]:
        """
        Detect sudden amplitude spikes (pops/clicks) in signal.

        Args:
            signal_data: Audio signal array.
            sample_rate: Sample rate in Hz.
            threshold_db: Threshold in dBFS for spike detection.
            min_duration_samples: Minimum spike duration to count as glitch.

        Returns:
            Dictionary with glitch_count, positions, and details.
        """
        # Calculate envelope using Hilbert transform
        analytic = signal.hilbert(signal_data)
        envelope = np.abs(analytic)

        # Calculate derivative of envelope to find sudden changes
        envelope_diff = np.abs(np.diff(envelope))

        # Convert threshold from dB to linear
        threshold_linear = 10.0 ** (threshold_db / 20.0)

        # Find spikes above threshold
        spikes = envelope_diff > threshold_linear

        # Group consecutive spikes
        glitch_positions = []
        glitch_amplitudes = []

        in_glitch = False
        glitch_start = 0
        glitch_max = 0

        for i, is_spike in enumerate(spikes):
            if is_spike and not in_glitch:
                in_glitch = True
                glitch_start = i
                glitch_max = envelope_diff[i]
            elif is_spike and in_glitch:
                glitch_max = max(glitch_max, envelope_diff[i])
            elif not is_spike and in_glitch:
                glitch_duration = i - glitch_start
                if glitch_duration >= min_duration_samples:
                    glitch_positions.append({
                        'sample': glitch_start,
                        'time_ms': (glitch_start / sample_rate) * 1000,
                        'duration_samples': glitch_duration,
                        'amplitude': float(glitch_max)
                    })
                    glitch_amplitudes.append(glitch_max)
                in_glitch = False

        return {
            'glitch_count': len(glitch_positions),
            'positions': glitch_positions,
            'max_amplitude': float(max(glitch_amplitudes)) if glitch_amplitudes else 0.0,
            'threshold_db': threshold_db
        }

    def _detect_clicks(self, signal_data: np.ndarray, sample_rate: int = DEFAULT_SAMPLE_RATE,
                       std_threshold: float = None, cluster_gap_samples: int = 100,
                       skip_edges_ms: float = None,
                       min_diff_db: float = None) -> Dict[str, Any]:
        """
        Detect clicks/pops using sample-to-sample amplitude diff analysis.

        This complements _detect_glitches by catching single-sample transients
        that occur at dropout boundaries (ASIO buffer underruns). These are
        sharp discontinuities where the signal abruptly drops to zero or resumes
        from zero mid-cycle, creating broadband pops/clicks visible on a spectrogram.

        Method: Calculates abs(diff(signal)) and flags samples exceeding
        BOTH the statistical threshold (mean + std_threshold * std) AND the
        absolute minimum threshold (min_diff_db). This dual-threshold approach
        prevents false positives on noise floor where no real signal is present.

        Args:
            signal_data: Audio signal array.
            sample_rate: Sample rate in Hz.
            std_threshold: Number of standard deviations above mean diff to
                flag as a click (default: 5.0).
            cluster_gap_samples: Maximum gap between spikes to group into
                one click event (default: 100 samples / ~2ms at 48kHz).
            skip_edges_ms: Skip this many ms at start/end to avoid buffer
                edge false positives. Uses default from VALIDATION_THRESHOLDS
                if not specified.
            min_diff_db: Minimum absolute diff amplitude in dBFS to qualify
                as a click (default: -40.0 dBFS). Diffs below this level are
                ignored even if they exceed the statistical threshold. This
                prevents noise floor from triggering false clicks.

        Returns:
            Dictionary with:
            - click_count: Number of click events detected
            - positions: List of dicts with sample, time_ms, max_diff, duration
            - threshold_used: The absolute diff threshold used
        """
        if skip_edges_ms is None:
            skip_edges_ms = VALIDATION_THRESHOLDS['buffer_edge_skip_ms']
        if std_threshold is None:
            std_threshold = VALIDATION_THRESHOLDS['click_std_threshold']
        if min_diff_db is None:
            min_diff_db = VALIDATION_THRESHOLDS['click_min_diff_db']

        edge_skip_samples = int(skip_edges_ms * sample_rate / 1000)

        # Calculate sample-to-sample diff
        diff = np.abs(np.diff(signal_data))
        diff_mean = float(np.mean(diff))
        diff_std = float(np.std(diff))

        if diff_std < 1e-10:
            return {
                'click_count': 0, 'positions': [],
                'threshold_used': 0.0, 'diff_mean': diff_mean, 'diff_std': diff_std
            }

        stat_threshold = diff_mean + std_threshold * diff_std
        abs_threshold = 10.0 ** (min_diff_db / 20.0)
        threshold = max(stat_threshold, abs_threshold)

        # Find spikes above threshold, excluding edges
        spike_indices = np.where(diff > threshold)[0]
        spike_indices = spike_indices[
            (spike_indices >= edge_skip_samples) &
            (spike_indices < len(diff) - edge_skip_samples)
        ]

        if len(spike_indices) == 0:
            return {
                'click_count': 0, 'positions': [],
                'threshold_used': float(threshold),
                'diff_mean': diff_mean, 'diff_std': diff_std
            }

        # Cluster nearby spikes into click events
        clicks = []
        cluster_start = int(spike_indices[0])
        cluster_end = int(spike_indices[0])

        for s in spike_indices[1:]:
            if s - cluster_end <= cluster_gap_samples:
                cluster_end = int(s)
            else:
                # Save previous cluster
                max_diff = float(np.max(diff[cluster_start:cluster_end + 1]))
                clicks.append({
                    'sample': cluster_start,
                    'sample_end': cluster_end,
                    'time_ms': float((cluster_start / sample_rate) * 1000),
                    'time_end_ms': float((cluster_end / sample_rate) * 1000),
                    'duration_samples': cluster_end - cluster_start + 1,
                    'max_diff': max_diff,
                    'max_diff_db': float(20.0 * np.log10(max_diff + 1e-10))
                })
                cluster_start = int(s)
                cluster_end = int(s)

        # Save last cluster
        max_diff = float(np.max(diff[cluster_start:cluster_end + 1]))
        clicks.append({
            'sample': cluster_start,
            'sample_end': cluster_end,
            'time_ms': float((cluster_start / sample_rate) * 1000),
            'time_end_ms': float((cluster_end / sample_rate) * 1000),
            'duration_samples': cluster_end - cluster_start + 1,
            'max_diff': max_diff,
            'max_diff_db': float(20.0 * np.log10(max_diff + 1e-10))
        })

        return {
            'click_count': len(clicks),
            'positions': clicks,
            'threshold_used': float(threshold),
            'diff_mean': diff_mean,
            'diff_std': diff_std
        }

    def _detect_silence(self, signal_data: np.ndarray, sample_rate: int = DEFAULT_SAMPLE_RATE,
                        threshold_db: float = -60.0, min_duration_ms: float = None,
                        skip_edges_ms: float = None) -> Dict[str, Any]:
        """
        Detect signal dropouts (silence regions) in signal.

        Args:
            signal_data: Audio signal array.
            sample_rate: Sample rate in Hz.
            threshold_db: Threshold in dBFS below which is considered silence.
            min_duration_ms: Minimum silence duration in ms to count.
            skip_edges_ms: Skip this many ms at start/end to avoid buffer edge false positives.

        Returns:
            Dictionary with silence_count, gap_durations, and positions.
        """
        # Use defaults from VALIDATION_THRESHOLDS if not specified
        if skip_edges_ms is None:
            skip_edges_ms = VALIDATION_THRESHOLDS['buffer_edge_skip_ms']
        if min_duration_ms is None:
            min_duration_ms = VALIDATION_THRESHOLDS['silence_min_duration_ms']

        # Convert threshold from dB to linear
        threshold_linear = 10.0 ** (threshold_db / 20.0)

        # Calculate edge skip in samples
        edge_skip_samples = int(skip_edges_ms * sample_rate / 1000)

        # Calculate short-time RMS (window of ~1ms)
        window_size = max(int(sample_rate * 0.001), 1)
        num_windows = len(signal_data) // window_size

        silence_regions = []
        in_silence = False
        silence_start = 0

        min_duration_samples = int(min_duration_ms * sample_rate / 1000)

        for i in range(num_windows):
            start = i * window_size
            end = start + window_size

            # Skip edge regions to avoid false positives from buffer boundaries
            if start < edge_skip_samples or start > (len(signal_data) - edge_skip_samples):
                continue

            window_rms = np.sqrt(np.mean(signal_data[start:end] ** 2))

            is_silent = window_rms < threshold_linear

            if is_silent and not in_silence:
                in_silence = True
                silence_start = start
            elif not is_silent and in_silence:
                silence_duration = (i * window_size) - silence_start
                if silence_duration >= min_duration_samples:
                    silence_regions.append({
                        'sample_start': silence_start,
                        'sample_end': i * window_size,
                        'time_ms': (silence_start / sample_rate) * 1000,
                        'duration_ms': (silence_duration / sample_rate) * 1000
                    })
                in_silence = False

        # Handle trailing silence (but not at very end due to edge skip)
        if in_silence and silence_start < (len(signal_data) - edge_skip_samples):
            silence_duration = (len(signal_data) - edge_skip_samples) - silence_start
            if silence_duration >= min_duration_samples:
                silence_regions.append({
                    'sample_start': silence_start,
                    'sample_end': len(signal_data) - edge_skip_samples,
                    'time_ms': (silence_start / sample_rate) * 1000,
                    'duration_ms': (silence_duration / sample_rate) * 1000
                })

        gap_durations = [r['duration_ms'] for r in silence_regions]

        return {
            'silence_count': len(silence_regions),
            'positions': silence_regions,
            'gap_durations_ms': gap_durations,
            'total_silence_ms': sum(gap_durations),
            'threshold_db': threshold_db,
            'min_duration_ms': min_duration_ms,
            'edge_skip_ms': skip_edges_ms
        }

    def _calculate_thd(self, signal_data: np.ndarray, fundamental_freq: float,
                       sample_rate: int = DEFAULT_SAMPLE_RATE,
                       num_harmonics: int = 5) -> Dict[str, Any]:
        """
        Calculate Total Harmonic Distortion using FFT.

        Args:
            signal_data: Audio signal array.
            fundamental_freq: Expected fundamental frequency in Hz.
            sample_rate: Sample rate in Hz.
            num_harmonics: Number of harmonics to analyze (default 5).

        Returns:
            Dictionary with thd_percent, harmonics, and fundamental power.
        """
        # Skip edges for cleaner FFT
        if len(signal_data) > sample_rate:
            skip = int(0.5 * sample_rate)
            signal_data = signal_data[skip:-skip]

        # Apply window
        window = np.hanning(len(signal_data))
        windowed = signal_data * window

        # FFT
        fft_result = np.fft.rfft(windowed)
        fft_magnitude = np.abs(fft_result)
        fft_freq = np.fft.rfftfreq(len(signal_data), 1.0 / sample_rate)

        # Find fundamental
        freq_resolution = sample_rate / len(signal_data)
        fundamental_bin = int(round(fundamental_freq / freq_resolution))

        # Search window around expected fundamental (±5%)
        search_range = max(int(fundamental_bin * 0.05), 3)
        search_start = max(0, fundamental_bin - search_range)
        search_end = min(len(fft_magnitude), fundamental_bin + search_range + 1)

        actual_fundamental_bin = search_start + np.argmax(fft_magnitude[search_start:search_end])
        actual_fundamental_freq = fft_freq[actual_fundamental_bin]
        fundamental_power = fft_magnitude[actual_fundamental_bin] ** 2

        # Measure harmonics
        harmonics = []
        harmonic_power_sum = 0.0

        for h in range(2, num_harmonics + 2):
            harmonic_freq = actual_fundamental_freq * h
            harmonic_bin = int(round(harmonic_freq / freq_resolution))

            if harmonic_bin < len(fft_magnitude):
                # Search window around expected harmonic
                h_search_range = max(int(harmonic_bin * 0.02), 2)
                h_start = max(0, harmonic_bin - h_search_range)
                h_end = min(len(fft_magnitude), harmonic_bin + h_search_range + 1)

                actual_h_bin = h_start + np.argmax(fft_magnitude[h_start:h_end])
                h_power = fft_magnitude[actual_h_bin] ** 2
                harmonic_power_sum += h_power

                harmonics.append({
                    'harmonic': h,
                    'frequency_hz': float(fft_freq[actual_h_bin]),
                    'power_db': float(10 * np.log10(h_power / fundamental_power)) if h_power > 0 else -100.0
                })

        # Calculate THD
        if fundamental_power > 0:
            thd = np.sqrt(harmonic_power_sum / fundamental_power) * 100
        else:
            thd = 0.0

        return {
            'thd_percent': float(thd),
            'fundamental_freq_hz': float(actual_fundamental_freq),
            'fundamental_power_db': 0.0,  # Reference
            'harmonics': harmonics,
            'num_harmonics': num_harmonics
        }

    def _calculate_snr(self, signal_data: np.ndarray, fundamental_freq: float,
                       sample_rate: int = DEFAULT_SAMPLE_RATE) -> float:
        """
        Calculate Signal-to-Noise Ratio.

        Args:
            signal_data: Audio signal array.
            fundamental_freq: Fundamental frequency in Hz.
            sample_rate: Sample rate in Hz.

        Returns:
            SNR in dB.
        """
        # Skip edges
        if len(signal_data) > sample_rate:
            skip = int(0.5 * sample_rate)
            signal_data = signal_data[skip:-skip]

        # Apply window
        window = np.hanning(len(signal_data))
        windowed = signal_data * window

        # FFT
        fft_result = np.fft.rfft(windowed)
        fft_magnitude = np.abs(fft_result)
        fft_freq = np.fft.rfftfreq(len(signal_data), 1.0 / sample_rate)

        # Find signal power around fundamental (±1%)
        freq_resolution = sample_rate / len(signal_data)
        fundamental_bin = int(round(fundamental_freq / freq_resolution))
        signal_range = max(int(fundamental_bin * 0.01), 5)

        signal_bins = fft_magnitude[max(0, fundamental_bin - signal_range):
                                   min(len(fft_magnitude), fundamental_bin + signal_range + 1)]
        signal_power = np.sum(signal_bins ** 2)

        # Calculate noise power (everything else, excluding DC and harmonics)
        noise_mask = np.ones(len(fft_magnitude), dtype=bool)
        noise_mask[0:10] = False  # Exclude DC

        # Exclude fundamental and harmonics
        for h in range(1, 6):
            h_bin = int(round(fundamental_freq * h / freq_resolution))
            h_range = max(int(h_bin * 0.01), 5)
            noise_mask[max(0, h_bin - h_range):min(len(noise_mask), h_bin + h_range + 1)] = False

        noise_power = np.sum(fft_magnitude[noise_mask] ** 2)

        if noise_power > 0:
            snr_db = 10 * np.log10(signal_power / noise_power)
        else:
            snr_db = 100.0  # Very high SNR

        return float(snr_db)

    def _calculate_thdn(self, signal_data: np.ndarray, fundamental_freq: float,
                        sample_rate: int = DEFAULT_SAMPLE_RATE) -> Dict[str, Any]:
        """
        Calculate THD+N (Total Harmonic Distortion plus Noise).

        THD+N is the ratio of (everything except the fundamental) to the total
        signal, expressed as a percentage. This is the industry-standard
        single-figure audio quality metric.

        Args:
            signal_data: Audio signal array.
            fundamental_freq: Fundamental frequency in Hz.
            sample_rate: Sample rate in Hz.

        Returns:
            Dictionary with thdn_percent, thdn_db, and breakdown components.
        """
        # Skip edges
        if len(signal_data) > sample_rate:
            skip = int(0.5 * sample_rate)
            signal_data = signal_data[skip:-skip]

        # Apply window
        window = np.hanning(len(signal_data))
        windowed = signal_data * window

        # FFT
        fft_result = np.fft.rfft(windowed)
        fft_magnitude = np.abs(fft_result)

        # Find fundamental bins (±1% of fundamental_freq)
        freq_resolution = sample_rate / len(signal_data)
        fundamental_bin = int(round(fundamental_freq / freq_resolution))
        fund_width = max(int(fundamental_bin * 0.01), 5)

        # Calculate total power (entire spectrum excluding DC)
        total_power = np.sum(fft_magnitude[10:] ** 2)  # Exclude DC (first 10 bins)

        # Calculate fundamental power
        fund_start = max(10, fundamental_bin - fund_width)
        fund_end = min(len(fft_magnitude), fundamental_bin + fund_width + 1)
        fundamental_power = np.sum(fft_magnitude[fund_start:fund_end] ** 2)

        # THD+N = everything except fundamental / total signal
        noise_and_harmonics_power = total_power - fundamental_power

        if total_power > 0 and noise_and_harmonics_power > 0:
            thdn_ratio = np.sqrt(noise_and_harmonics_power / total_power)
        else:
            thdn_ratio = 0.0

        thdn_percent = float(thdn_ratio * 100.0)
        thdn_db = float(20.0 * np.log10(thdn_ratio)) if thdn_ratio > 0 else -120.0

        # Also get component breakdown
        thd_result = self._calculate_thd(signal_data, fundamental_freq, sample_rate)
        snr_db = self._calculate_snr(signal_data, fundamental_freq, sample_rate)

        return {
            'thdn_percent': thdn_percent,
            'thdn_db': thdn_db,
            'thd_percent': thd_result['thd_percent'],
            'snr_db': snr_db,
            'fundamental_freq_hz': thd_result['fundamental_freq_hz'],
        }

    def _calculate_sdr(self, reference: np.ndarray, recorded: np.ndarray,
                       sample_rate: int = DEFAULT_SAMPLE_RATE,
                       latency_samples: int = 0,
                       gain_compensation_db: float = 0.0) -> Dict[str, Any]:
        """
        Calculate Signal-to-Distortion Ratio for arbitrary audio.

        Aligns the reference signal to the recorded signal using the given
        latency offset, optionally compensates for gain difference, then
        computes the ratio of signal power to distortion (residual) power.

        Works with ANY audio content — no fundamental frequency needed.

        Args:
            reference: Reference (input) signal array.
            recorded: Recorded (output) signal array.
            sample_rate: Sample rate in Hz.
            latency_samples: Latency offset in samples for alignment.
            gain_compensation_db: Gain to apply to reference before comparison
                                 (compensates for EE gain so level diff doesn't
                                 inflate distortion).

        Returns:
            Dictionary with sdr_db, distortion_rms_dbfs, signal_rms_dbfs.
        """
        # Align signals
        if latency_samples > 0:
            rec_aligned = recorded[latency_samples:]
            ref_aligned = reference[:len(rec_aligned)]
        elif latency_samples < 0:
            ref_aligned = reference[-latency_samples:]
            rec_aligned = recorded[:len(ref_aligned)]
        else:
            rec_aligned = recorded
            ref_aligned = reference

        min_len = min(len(ref_aligned), len(rec_aligned))
        ref_aligned = ref_aligned[:min_len]
        rec_aligned = rec_aligned[:min_len]

        # Skip edges (0.5s each side)
        skip = int(0.5 * sample_rate)
        if min_len > 2 * skip:
            ref_aligned = ref_aligned[skip:-skip]
            rec_aligned = rec_aligned[skip:-skip]

        # Apply gain compensation to reference
        if gain_compensation_db != 0.0:
            gain_linear = 10.0 ** (gain_compensation_db / 20.0)
            ref_aligned = ref_aligned * gain_linear

        # Compute distortion (residual)
        distortion = rec_aligned - ref_aligned

        # Power calculations
        signal_power = float(np.sum(ref_aligned ** 2))
        distortion_power = float(np.sum(distortion ** 2))

        if distortion_power < 1e-20:
            sdr_db = 120.0  # Essentially perfect
        elif signal_power < 1e-20:
            sdr_db = 0.0  # No signal
        else:
            sdr_db = float(10.0 * np.log10(signal_power / distortion_power))

        # RMS levels
        signal_rms = np.sqrt(np.mean(ref_aligned ** 2))
        distortion_rms = np.sqrt(np.mean(distortion ** 2))
        signal_rms_dbfs = float(20.0 * np.log10(signal_rms)) if signal_rms > 0 else -100.0
        distortion_rms_dbfs = float(20.0 * np.log10(distortion_rms)) if distortion_rms > 0 else -100.0

        return {
            'sdr_db': sdr_db,
            'distortion_rms_dbfs': distortion_rms_dbfs,
            'signal_rms_dbfs': signal_rms_dbfs,
            'alignment_samples': latency_samples,
            'gain_compensation_db': gain_compensation_db,
        }

    def _calculate_spectral_difference(self, reference: np.ndarray, recorded: np.ndarray,
                                        sample_rate: int = DEFAULT_SAMPLE_RATE,
                                        latency_samples: int = 0,
                                        gain_compensation_db: float = 0.0) -> Dict[str, Any]:
        """
        Compare magnitude spectra of reference vs recorded signals.

        Computes mean and max spectral deviation in dB and Pearson
        correlation between magnitude spectra. Works with ANY audio content.

        Args:
            reference: Reference (input) signal array.
            recorded: Recorded (output) signal array.
            sample_rate: Sample rate in Hz.
            latency_samples: Latency offset for alignment.
            gain_compensation_db: Gain compensation for reference.

        Returns:
            Dictionary with mean_diff_db, max_diff_db, spectral_correlation.
        """
        # Align signals
        if latency_samples > 0:
            rec_aligned = recorded[latency_samples:]
            ref_aligned = reference[:len(rec_aligned)]
        elif latency_samples < 0:
            ref_aligned = reference[-latency_samples:]
            rec_aligned = recorded[:len(ref_aligned)]
        else:
            rec_aligned = recorded
            ref_aligned = reference

        min_len = min(len(ref_aligned), len(rec_aligned))
        ref_aligned = ref_aligned[:min_len]
        rec_aligned = rec_aligned[:min_len]

        # Skip edges
        skip = int(0.5 * sample_rate)
        if min_len > 2 * skip:
            ref_aligned = ref_aligned[skip:-skip]
            rec_aligned = rec_aligned[skip:-skip]

        # Apply gain compensation
        if gain_compensation_db != 0.0:
            gain_linear = 10.0 ** (gain_compensation_db / 20.0)
            ref_aligned = ref_aligned * gain_linear

        # Window and FFT both signals
        window = np.hanning(len(ref_aligned))
        ref_fft = np.abs(np.fft.rfft(ref_aligned * window))
        rec_fft = np.abs(np.fft.rfft(rec_aligned * window))

        fft_freqs = np.fft.rfftfreq(len(ref_aligned), 1.0 / sample_rate)

        # Limit to 20 Hz – Nyquist/2 range
        low_bin = max(1, int(20.0 / (sample_rate / len(ref_aligned))))
        high_bin = len(fft_freqs) // 2
        if high_bin <= low_bin:
            high_bin = len(fft_freqs) - 1

        ref_mag = ref_fft[low_bin:high_bin]
        rec_mag = rec_fft[low_bin:high_bin]
        freqs = fft_freqs[low_bin:high_bin]

        # Convert to dB (with floor to avoid log(0))
        ref_db = 20.0 * np.log10(ref_mag + 1e-10)
        rec_db = 20.0 * np.log10(rec_mag + 1e-10)

        # Spectral difference
        diff_db = np.abs(ref_db - rec_db)
        mean_diff_db = float(np.mean(diff_db))
        max_diff_idx = int(np.argmax(diff_db))
        max_diff_db = float(diff_db[max_diff_idx])
        max_diff_freq_hz = float(freqs[max_diff_idx])

        # Pearson correlation of magnitude spectra
        if np.std(ref_db) > 0 and np.std(rec_db) > 0:
            spectral_correlation = float(np.corrcoef(ref_db, rec_db)[0, 1])
        else:
            spectral_correlation = 0.0

        return {
            'mean_diff_db': mean_diff_db,
            'max_diff_db': max_diff_db,
            'max_diff_freq_hz': max_diff_freq_hz,
            'spectral_correlation': spectral_correlation,
            'freq_range_hz': [float(freqs[0]), float(freqs[-1])],
            'alignment_samples': latency_samples,
            'gain_compensation_db': gain_compensation_db,
        }

    def _detect_sine_tone(self, signal_data: np.ndarray,
                          sample_rate: int = DEFAULT_SAMPLE_RATE,
                          peak_to_median_threshold_db: float = 40.0) -> Dict[str, Any]:
        """
        Detect whether an audio signal is a sine tone.

        Uses FFT peak-to-median ratio: a pure sine concentrates energy
        in one bin (>40 dB above median), while music/speech/noise
        spread energy across many bins.

        Args:
            signal_data: Audio signal array.
            sample_rate: Sample rate in Hz.
            peak_to_median_threshold_db: Threshold for sine classification.

        Returns:
            Dictionary with is_sine, confidence, detected_frequency_hz.
        """
        # Skip edges, window, FFT
        if len(signal_data) > sample_rate:
            skip = int(0.5 * sample_rate)
            signal_data = signal_data[skip:-skip]

        window = np.hanning(len(signal_data))
        fft_result = np.abs(np.fft.rfft(signal_data * window))
        fft_freqs = np.fft.rfftfreq(len(signal_data), 1.0 / sample_rate)

        # Exclude DC (first 10 bins)
        fft_mag = fft_result[10:]
        freqs = fft_freqs[10:]

        if len(fft_mag) == 0:
            return {'is_sine': False, 'confidence': 0.0,
                    'detected_frequency_hz': 0.0, 'peak_to_median_db': 0.0}

        # Convert to dB
        mag_db = 20.0 * np.log10(fft_mag + 1e-10)

        peak_idx = int(np.argmax(mag_db))
        peak_db = float(mag_db[peak_idx])
        median_db = float(np.median(mag_db))
        peak_to_median_db = peak_db - median_db

        detected_freq = float(freqs[peak_idx])

        is_sine = peak_to_median_db > peak_to_median_threshold_db

        # Confidence: how far above threshold (clamped 0-1)
        if peak_to_median_db > 0:
            confidence = min(1.0, peak_to_median_db / (peak_to_median_threshold_db * 1.5))
        else:
            confidence = 0.0

        return {
            'is_sine': is_sine,
            'confidence': round(confidence, 3),
            'detected_frequency_hz': round(detected_freq, 1),
            'peak_to_median_db': round(peak_to_median_db, 1),
        }

    def _generate_tone_burst(self, sample_rate: int = DEFAULT_SAMPLE_RATE,
                             frequency: float = 1000.0,
                             burst_duration_ms: float = 50.0,
                             silence_duration_ms: float = 200.0,
                             num_bursts: int = 10,
                             level_dbfs: float = -26.0) -> np.ndarray:
        """
        Generate tone burst signal for precise latency measurement.

        Creates short tone bursts separated by silence. The edges of each burst
        provide clear timing references for latency measurement.

        Args:
            sample_rate: Sample rate in Hz.
            frequency: Tone frequency in Hz.
            burst_duration_ms: Duration of each tone burst in ms.
            silence_duration_ms: Duration of silence between bursts in ms.
            num_bursts: Number of tone bursts to generate.
            level_dbfs: Level of tone in dBFS.

        Returns:
            Numpy array with tone burst signal.
        """
        burst_samples = int(burst_duration_ms * sample_rate / 1000)
        silence_samples = int(silence_duration_ms * sample_rate / 1000)

        # Calculate amplitude from dBFS
        amplitude = 10.0 ** (level_dbfs / 20.0)

        # Generate single burst with fade in/out to avoid clicks
        t = np.arange(burst_samples) / sample_rate
        burst = amplitude * np.sin(2 * np.pi * frequency * t)

        # Apply short fade (5ms or 10% of burst, whichever is smaller)
        fade_samples = min(int(0.005 * sample_rate), burst_samples // 10)
        if fade_samples > 0:
            fade_in = np.linspace(0, 1, fade_samples)
            fade_out = np.linspace(1, 0, fade_samples)
            burst[:fade_samples] *= fade_in
            burst[-fade_samples:] *= fade_out

        # Generate silence
        silence = np.zeros(silence_samples)

        # Build full signal: silence + (burst + silence) * num_bursts
        segments = [silence]  # Start with silence
        for _ in range(num_bursts):
            segments.append(burst)
            segments.append(silence)

        return np.concatenate(segments).astype(np.float32)

    def _detect_burst_edge(self, signal: np.ndarray,
                           threshold_db: float = BURST_DETECTION_THRESHOLD_DB,
                           expected_start_sample: int = 0) -> Dict[str, Any]:
        """
        Detect the first burst edge in a signal using threshold crossing.

        More accurate than XCF correlation for latency measurement because it
        detects the actual onset of the signal rather than finding correlation peaks.

        Args:
            signal: Audio signal (numpy array).
            threshold_db: Detection threshold in dBFS (default: -40 dBFS).
            expected_start_sample: Expected position of first burst in reference.

        Returns:
            Dictionary with:
            - detected_sample: Sample index of first burst edge
            - latency_samples: Difference from expected position
            - latency_ms: Latency in milliseconds
            - confidence: Detection confidence (0-1)
            - success: Whether burst was detected
        """
        # Convert threshold to linear
        threshold_linear = 10.0 ** (threshold_db / 20.0)

        # Find samples above threshold
        above_threshold = np.abs(signal) > threshold_linear

        # Find rising edges (transitions from below to above threshold)
        edges = np.diff(above_threshold.astype(int))
        rising_edges = np.where(edges == 1)[0]

        if len(rising_edges) == 0:
            return {
                'detected_sample': -1,
                'latency_samples': 0,
                'latency_ms': 0.0,
                'confidence': 0.0,
                'success': False,
                'error': 'No burst detected above threshold'
            }

        # First rising edge is the burst start
        detected_sample = int(rising_edges[0])

        # Calculate latency relative to expected position
        latency_samples = detected_sample - expected_start_sample
        latency_ms = (latency_samples / self._sample_rate) * 1000.0

        # Calculate confidence: ratio of edge amplitude to threshold
        # Values >> 1.0 indicate clear detection; clamp to 1.0
        window_end = min(detected_sample + 100, len(signal))
        edge_amplitude = float(np.abs(signal[detected_sample:window_end]).max())
        confidence = min(1.0, edge_amplitude / threshold_linear) if threshold_linear > 0 else 0.0

        return {
            'detected_sample': detected_sample,
            'latency_samples': latency_samples,
            'latency_ms': float(latency_ms),
            'confidence': float(confidence),
            'success': True,
            'threshold_db': threshold_db
        }

    # -------------------------------------------------------------------------
    # Calibration
    # -------------------------------------------------------------------------

    @keyword("CALIBRATE AUDIO DEVICE")
    def calibrate(self, sine_tone_file: Optional[str] = None) -> Dict[str, Any]:
        """
        Calibrate all 8 channels using 2kHz -26dBFS sine tone.

        Uses ASIO mode. Calibration is stored for later play/record operations.
        If no sine tone file is given, a default 2 kHz tone is generated.
        For mono files, each channel is calibrated individually.

        Args:
            sine_tone_file: Optional path to custom sine tone file.
                           If not provided, a default tone is generated.

        Returns:
            Dictionary with calibration results for all 8 channels.

        Usage:
            CALIBRATE AUDIO DEVICE
            # or with custom file:
            CALIBRATE AUDIO DEVICE    sine_tone_file=/path/to/custom_tone.wav
        """
        driver = self._get_driver()

        # Get sine tone file
        if sine_tone_file:
            tone_path = Path(sine_tone_file)
            if not tone_path.exists():
                raise FileNotFoundError(f"Sine tone file not found: {sine_tone_file}")
        else:
            try:
                tone_path = get_default_sine_tone_path()
            except FileNotFoundError as e:
                logger.error(str(e))
                raise RuntimeError(
                    "No sine tone file available for calibration. "
                    "Please provide a 2kHz sine tone file using: "
                    "CALIBRATE AUDIO DEVICE    sine_tone_file=/path/to/tone.wav"
                )

        logger.console("=" * 60)
        logger.console("AUDIO DEVICE CALIBRATION")
        logger.console("=" * 60)
        logger.console(f"Sine tone: {tone_path}")
        logger.console(f"Mode: ASIO (always)")
        logger.console(f"Channels: {NUM_CHANNELS}")

        # Read sine tone
        tone_sr, tone_data = wavfile.read(str(tone_path))

        # Convert to float
        if tone_data.dtype == np.int16:
            tone_float = tone_data.astype(np.float32) / 32768.0
        elif tone_data.dtype == np.int32:
            tone_float = tone_data.astype(np.float32) / 2147483648.0
        else:
            tone_float = tone_data.astype(np.float32)

        # Determine if mono or multi-channel
        if len(tone_float.shape) > 1:
            file_channels = tone_float.shape[1]
            is_mono = False
        else:
            file_channels = 1
            is_mono = True

        logger.console(f"Sine tone channels: {file_channels} ({'mono' if is_mono else 'multi-channel'})")
        logger.console(f"Duration: {len(tone_float) / tone_sr:.1f} seconds")

        calibration_results = {
            'timestamp': datetime.now().isoformat(),
            'sine_tone_file': str(tone_path),
            'asio_mode': True,
            'sample_rate': tone_sr,
            'num_channels': NUM_CHANNELS,
            'channels': []
        }

        self._calibrated_gains = {}
        self._calibrated_latencies = {}

        for ch in range(1, NUM_CHANNELS + 1):
            logger.console(f"\nCalibrating Channel {ch}...")

            try:
                # Get reference signal (mono from file)
                if is_mono:
                    reference = tone_float
                else:
                    # Use corresponding channel from file, or wrap around
                    ch_idx = (ch - 1) % file_channels
                    reference = tone_float[:, ch_idx]

                # Play and record
                recorded = driver.raw_play_record(reference, channel=ch, sample_rate=tone_sr)

                # Measure latency and correlation
                lag_samples, latency_ms, correlation = self._measure_latency(reference, recorded)

                # Calculate levels
                input_level = self._calculate_rms_dbfs(reference)
                output_level = self._calculate_rms_dbfs(recorded)

                # Calculate gain (path loss + ASIO offset)
                expected_rms = TEST_LEVEL_DBFS - SINE_CREST_FACTOR_DB
                path_loss = expected_rms - output_level
                gain_db = path_loss + ASIO_OFFSET_DB

                channel_result = {
                    'channel': ch,
                    'gain_db': round(gain_db, 2),
                    'latency_samples': lag_samples,
                    'latency_ms': round(latency_ms, 3),
                    'correlation': round(correlation, 4),
                    'input_level_dbfs': round(input_level, 2),
                    'output_level_dbfs': round(output_level, 2),
                    'path_loss_db': round(path_loss, 2),
                    'status': 'success'
                }

                self._calibrated_gains[ch] = gain_db
                self._calibrated_latencies[ch] = latency_ms

                logger.console(f"  Gain: {gain_db:.2f} dB")
                logger.console(f"  Latency: {latency_ms:.3f} ms ({lag_samples} samples)")
                logger.console(f"  Correlation: {correlation:.4f}")

            except Exception as e:
                logger.error(f"Failed to calibrate channel {ch}: {e}")
                channel_result = {
                    'channel': ch,
                    'gain_db': 0.0,
                    'latency_samples': 0,
                    'latency_ms': 0.0,
                    'correlation': 0.0,
                    'status': 'failed',
                    'error': str(e)
                }
                self._calibrated_gains[ch] = 0.0
                self._calibrated_latencies[ch] = 0.0

            calibration_results['channels'].append(channel_result)

        # Save calibration
        self._save_calibration(calibration_results)
        self._is_calibrated = True

        logger.console("\n" + "=" * 60)
        logger.console("CALIBRATION COMPLETE")
        logger.console(f"Calibration saved for {NUM_CHANNELS} channels")
        logger.console("=" * 60)

        return calibration_results

    # -------------------------------------------------------------------------
    # Step-by-Step Calibration Keywords
    # -------------------------------------------------------------------------

    @staticmethod
    def _score_metric(metric_name: str, value: float) -> str:
        """Score a metric against professional audio quality standards.

        Args:
            metric_name: Key from QUALITY_SCORES (e.g., 'thd_percent', 'snr_db').
            value: Measured value.

        Returns:
            Rating string: 'Excellent', 'Good', 'OK', or 'Bad'.
        """
        thresholds = QUALITY_SCORES.get(metric_name, [])
        if not thresholds:
            return 'N/A'

        # For "higher is better" metrics (snr_db, xcf, sdr_db): compare >=
        higher_is_better = metric_name in ('snr_db', 'xcf', 'sdr_db')

        if higher_is_better:
            # Thresholds are in descending order of quality
            for threshold, rating in thresholds:
                if value >= threshold:
                    return rating
            return thresholds[-1][1]  # Worst rating
        else:
            # "Lower is better" metrics (thd, latency, glitches, silence)
            for threshold, rating in thresholds:
                if value <= threshold:
                    return rating
            return thresholds[-1][1]  # Worst rating

    def _parse_bool(self, value) -> bool:
        """Parse a boolean value from various input types (Robot Framework compatible)."""
        if isinstance(value, bool):
            return value
        return str(value).lower() not in ('false', '0', 'no', 'none', '')

    def _save_recording(self, data: np.ndarray, sample_rate: int,
                        step_name: str, channel: int, iteration: int,
                        output_dir: Optional[str] = None) -> str:
        """Save a raw recording to WAV file.

        Args:
            data: Recorded audio data (float32).
            sample_rate: Sample rate in Hz.
            step_name: Calibration step name (e.g., 'play_gain', 'latency').
            channel: Channel number.
            iteration: Iteration number (1-based).
            output_dir: Output directory. Uses Robot outputdir or fallback.

        Returns:
            Path to saved WAV file.
        """
        if output_dir is None:
            try:
                from robot.libraries.BuiltIn import BuiltIn
                output_dir = BuiltIn().get_variable_value('${OUTPUT DIR}', None)
            except Exception:
                pass
            if output_dir is None:
                output_dir = str(get_calibration_file_path().parent / 'recordings')

        rec_dir = Path(output_dir) / 'calibration_recordings'
        rec_dir.mkdir(parents=True, exist_ok=True)

        filename = f"oc_{step_name}_ch{channel}_iter{iteration}.wav"
        filepath = rec_dir / filename

        rec_16bit = np.int16(np.clip(data, -1.0, 1.0) * 32767)
        wavfile.write(str(filepath), sample_rate, rec_16bit)

        return str(filepath)

    def _read_tone_file(self, tone_file: Optional[str] = None) -> Tuple[int, np.ndarray]:
        """Read and convert a tone WAV file to float32.

        Args:
            tone_file: Optional path to WAV file. Uses default sine tone if not provided.

        Returns:
            Tuple of (sample_rate, float32_data).
        """
        if tone_file:
            tone_path = Path(tone_file)
        else:
            tone_path = get_default_sine_tone_path()

        if not tone_path.exists():
            raise FileNotFoundError(f"Tone file not found: {tone_path}")

        tone_sr, tone_data = wavfile.read(str(tone_path))
        if tone_data.dtype == np.int16:
            tone_float = tone_data.astype(np.float32) / 32768.0
        elif tone_data.dtype == np.int32:
            tone_float = tone_data.astype(np.float32) / 2147483648.0
        else:
            tone_float = tone_data.astype(np.float32)

        return tone_sr, tone_float

    def _get_mono_channel(self, data: np.ndarray, channel: int) -> np.ndarray:
        """Extract mono channel from multi-channel data.

        Args:
            data: Audio data (mono or multi-channel).
            channel: Channel number (1-based).

        Returns:
            Mono audio data for the specified channel.
        """
        if len(data.shape) > 1:
            ch_idx = (channel - 1) % data.shape[1]
            return data[:, ch_idx]
        return data

    @keyword("CALIBRATE OC PLAY GAIN")
    def calibrate_play_gain(self, channel: int = 1,
                            sine_tone_file: Optional[str] = None,
                            iterations: int = 1,
                            save_recordings: bool = True,
                            output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Step 1: Calibrate play-side gain for a channel.

        Plays sine tone RAW (no gain applied) and measures the recorded level.
        Calculates the play gain needed to achieve expected RMS level.
        Multiple iterations with outlier rejection for stable results.

        Args:
            channel: Channel to calibrate (1-8).
            sine_tone_file: Optional path to sine tone file. Uses default if not provided.
            iterations: Number of play-record iterations (default: 1).
            save_recordings: Save raw recordings to output dir (default: True).
            output_dir: Output directory for recordings. Uses Robot outputdir if not set.

        Returns:
            Dictionary with play_gain_db, measured_rms_dbfs, saved_files, etc.

        Usage:
            ${result}=    CALIBRATE OC PLAY GAIN    channel=1    iterations=5
            Log    Play Gain: ${result}[play_gain_db] dB
        """
        driver = self._get_driver()
        try:
            iterations = int(iterations)
            save_recordings = self._parse_bool(save_recordings)

            tone_sr, tone_float = self._read_tone_file(sine_tone_file)
            reference = self._get_mono_channel(tone_float, channel)

            logger.console(f"\n[CALIBRATE PLAY GAIN] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
            logger.console(f"  Playing RAW (no gain)...")

            rms_values = []
            saved_files = []
            for i in range(iterations):
                recorded = driver.raw_play_record(reference, channel=channel, sample_rate=tone_sr)
                rms = self._calculate_rms_dbfs(recorded)
                rms_values.append(rms)
                if save_recordings:
                    fpath = self._save_recording(recorded, tone_sr, 'play_gain', channel, i + 1, output_dir)
                    saved_files.append(fpath)
                if iterations > 1:
                    logger.console(f"  [{i+1}] RMS: {rms:.2f} dBFS")

            # Outlier rejection
            rms_clean, rejected_idx = self._reject_outliers(rms_values)
            measured_rms = float(np.mean(rms_clean))
            rms_std = float(np.std(rms_clean)) if len(rms_clean) > 1 else 0.0

            if rejected_idx:
                logger.console(f"  Outliers rejected: iterations {[i+1 for i in rejected_idx]}")

            play_gain_db = RMS_LEVEL_DBFS - measured_rms
            self._calibrated_play_gains[channel] = play_gain_db

            result = {
                'channel': channel,
                'measured_rms_dbfs': round(measured_rms, 2),
                'expected_rms_dbfs': RMS_LEVEL_DBFS,
                'play_gain_db': round(play_gain_db, 2),
                'rms_std': round(rms_std, 4),
                'iterations': iterations,
                'outliers_rejected': len(rejected_idx),
                'saved_files': saved_files,
                'status': 'success'
            }

            logger.console(f"  Measured RMS: {measured_rms:.2f} dBFS (std: {rms_std:.4f})")
            logger.console(f"  Expected RMS: {RMS_LEVEL_DBFS:.2f} dBFS")
            logger.console(f"  Play Gain: {play_gain_db:.2f} dB")
            if saved_files:
                logger.console(f"  Recordings saved: {len(saved_files)} files")

            return result
        finally:
            self._ensure_oc_released()

    @keyword("CALIBRATE OC RECORD GAIN")
    def calibrate_record_gain(self, channel: int = 1,
                              sine_tone_file: Optional[str] = None,
                              iterations: int = 1,
                              save_recordings: bool = True,
                              output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Step 2: Calibrate record-side gain for a channel.

        Plays sine tone WITH play gain applied and measures the recorded level.
        Multiple iterations with outlier rejection for stable results.

        Requires: CALIBRATE OC PLAY GAIN for this channel first.

        Args:
            channel: Channel to calibrate (1-8).
            sine_tone_file: Optional path to sine tone file.
            iterations: Number of play-record iterations (default: 1).
            save_recordings: Save raw recordings to output dir (default: True).
            output_dir: Output directory for recordings. Uses Robot outputdir if not set.

        Returns:
            Dictionary with record_gain_db, total_gain_db, saved_files, etc.

        Usage:
            ${result}=    CALIBRATE OC RECORD GAIN    channel=1    iterations=5
        """
        driver = self._get_driver()
        try:
            iterations = int(iterations)
            save_recordings = self._parse_bool(save_recordings)

            play_gain = self._calibrated_play_gains.get(channel, 0.0)
            if channel not in self._calibrated_play_gains:
                logger.warn(f"Play gain not calibrated for channel {channel}, using 0 dB")

            tone_sr, tone_float = self._read_tone_file(sine_tone_file)
            reference = self._get_mono_channel(tone_float, channel)

            # Apply play gain
            play_gain_linear = 10.0 ** (play_gain / 20.0)
            reference_with_gain = np.clip(reference * play_gain_linear, -1.0, 1.0)

            logger.console(f"\n[CALIBRATE RECORD GAIN] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
            logger.console(f"  Applying play gain: {play_gain:.2f} dB")

            rms_values = []
            saved_files = []
            for i in range(iterations):
                recorded = driver.raw_play_record(reference_with_gain, channel=channel, sample_rate=tone_sr)
                rms = self._calculate_rms_dbfs(recorded)
                rms_values.append(rms)
                if save_recordings:
                    fpath = self._save_recording(recorded, tone_sr, 'record_gain', channel, i + 1, output_dir)
                    saved_files.append(fpath)
                if iterations > 1:
                    logger.console(f"  [{i+1}] RMS: {rms:.2f} dBFS")

            rms_clean, rejected_idx = self._reject_outliers(rms_values)
            measured_rms = float(np.mean(rms_clean))
            rms_std = float(np.std(rms_clean)) if len(rms_clean) > 1 else 0.0

            if rejected_idx:
                logger.console(f"  Outliers rejected: iterations {[i+1 for i in rejected_idx]}")

            record_gain_db = RMS_LEVEL_DBFS - measured_rms
            self._calibrated_record_gains[channel] = record_gain_db
            total_gain = play_gain + record_gain_db
            self._calibrated_gains[channel] = total_gain

            result = {
                'channel': channel,
                'measured_rms_dbfs': round(measured_rms, 2),
                'expected_rms_dbfs': RMS_LEVEL_DBFS,
                'record_gain_db': round(record_gain_db, 2),
                'play_gain_applied_db': round(play_gain, 2),
                'total_gain_db': round(total_gain, 2),
                'rms_std': round(rms_std, 4),
                'iterations': iterations,
                'outliers_rejected': len(rejected_idx),
                'saved_files': saved_files,
                'status': 'success'
            }

            logger.console(f"  Measured RMS: {measured_rms:.2f} dBFS (std: {rms_std:.4f})")
            logger.console(f"  Record Gain: {record_gain_db:.2f} dB, Total: {total_gain:.2f} dB")
            if saved_files:
                logger.console(f"  Recordings saved: {len(saved_files)} files")

            return result
        finally:
            self._ensure_oc_released()

    @keyword("CALIBRATE OC LATENCY")
    def calibrate_latency(self, channel: int = 1,
                          burst_file: Optional[str] = None,
                          iterations: int = 1,
                          apply_calibration: bool = False,
                          save_recordings: bool = True,
                          output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Step 3: Calibrate latency using burst tone edge detection.

        Measures total round-trip latency. When apply_calibration=False (default),
        this is the pure total latency. When True, the baseline calibrated latency
        is subtracted to show only the EE-added latency.

        Both total and baseline latencies are always displayed in logs.

        Args:
            channel: Channel to calibrate (1-8).
            burst_file: Optional path to burst tone file. Generates one if not provided.
            iterations: Number of play-record iterations (default: 1).
            apply_calibration: Subtract baseline latency (default: False).
                False = pure total latency (for baseline calibration).
                True = subtract baseline to get EE delta latency.
            save_recordings: Save raw recordings to output dir (default: True).
            output_dir: Output directory for recordings. Uses Robot outputdir if not set.

        Returns:
            Dictionary with latency_samples, latency_ms, baseline_latency_ms, saved_files, etc.

        Usage:
            ${result}=    CALIBRATE OC LATENCY    channel=1    iterations=5
            ${result}=    CALIBRATE OC LATENCY    channel=1    apply_calibration=${TRUE}
        """
        driver = self._get_driver()
        try:
            iterations = int(iterations)
            apply_calibration = self._parse_bool(apply_calibration)
            save_recordings = self._parse_bool(save_recordings)

            # Get or generate burst tone
            if burst_file:
                burst_path = Path(burst_file)
                if not burst_path.exists():
                    raise FileNotFoundError(f"Burst file not found: {burst_file}")
            else:
                burst_path = Path(self.generate_tone_burst_file(
                    frequency=1000.0, burst_duration_ms=50.0,
                    silence_duration_ms=200.0, num_bursts=40
                ))

            burst_sr, burst_float = self._read_tone_file(str(burst_path))
            if len(burst_float.shape) > 1:
                burst_float = burst_float[:, 0]

            logger.console(f"\n[CALIBRATE LATENCY] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
            logger.console(f"  apply_calibration: {apply_calibration}")
            logger.console(f"  Burst tone: {burst_path.name}")

            # Always apply play gain for consistent signal level
            play_gain = self._calibrated_play_gains.get(channel, 0.0)
            if play_gain != 0.0:
                play_gain_linear = 10.0 ** (play_gain / 20.0)
                burst_with_gain = np.clip(burst_float * play_gain_linear, -1.0, 1.0)
                logger.console(f"  Play gain applied: {play_gain:.2f} dB")
            else:
                burst_with_gain = burst_float

            # Detect reference edge (same for all iterations)
            ref_edge_result = self._detect_burst_edge(burst_with_gain)
            expected_sample = ref_edge_result['detected_sample'] if ref_edge_result['success'] else 0

            latency_samples_list = []
            latency_ms_list = []
            confidences = []
            saved_files = []

            for i in range(iterations):
                recorded = driver.raw_play_record(burst_with_gain, channel=channel, sample_rate=burst_sr)
                if save_recordings:
                    fpath = self._save_recording(recorded, burst_sr, 'latency', channel, i + 1, output_dir)
                    saved_files.append(fpath)
                rec_edge_result = self._detect_burst_edge(recorded, expected_start_sample=expected_sample)

                if rec_edge_result['success']:
                    latency_samples_list.append(rec_edge_result['latency_samples'])
                    latency_ms_list.append(rec_edge_result['latency_ms'])
                    confidences.append(rec_edge_result['confidence'])
                    if iterations > 1:
                        logger.console(f"  [{i+1}] Latency: {rec_edge_result['latency_ms']:.3f} ms ({rec_edge_result['latency_samples']} samples)")
                else:
                    logger.console(f"  [{i+1}] FAILED: burst not detected")

            if not latency_ms_list:
                logger.error("All iterations failed to detect burst")
                return {
                    'channel': channel, 'latency_samples': 0, 'latency_ms': 0.0,
                    'burst_detection_confidence': 0.0, 'status': 'failed',
                    'apply_calibration': apply_calibration,
                    'error': 'No burst detected in any iteration'
                }

            # Outlier rejection
            lat_clean, rejected_idx = self._reject_outliers(latency_ms_list)
            if rejected_idx:
                logger.console(f"  Outliers rejected: iterations {[i+1 for i in rejected_idx]}")

            total_latency_ms = float(np.mean(lat_clean))
            latency_std = float(np.std(lat_clean)) if len(lat_clean) > 1 else 0.0
            total_latency_samples = int(round(total_latency_ms * self._sample_rate / 1000.0))
            confidence = float(np.mean(confidences))

            # Baseline latency from previous calibration
            baseline_latency_ms = self._calibrated_latencies.get(channel, 0.0)
            baseline_latency_samples = self._calibrated_latency_samples.get(channel, 0)

            # Calculate delta (EE-added latency) if apply_calibration=True
            if apply_calibration and baseline_latency_ms > 0:
                delta_latency_ms = total_latency_ms - baseline_latency_ms
                delta_latency_samples = total_latency_samples - baseline_latency_samples
            else:
                delta_latency_ms = 0.0
                delta_latency_samples = 0

            # Store calibrated latency (always store total, not delta)
            self._calibrated_latency_samples[channel] = total_latency_samples
            self._calibrated_latencies[channel] = total_latency_ms

            # Score the latency
            score_value = delta_latency_ms if apply_calibration else total_latency_ms
            score_metric = 'ee_latency_delta_ms' if apply_calibration else 'latency_ms'
            latency_score = self._score_metric(score_metric, abs(score_value))

            result = {
                'channel': channel,
                'total_latency_samples': total_latency_samples,
                'total_latency_ms': round(total_latency_ms, 3),
                'baseline_latency_samples': baseline_latency_samples,
                'baseline_latency_ms': round(baseline_latency_ms, 3),
                'delta_latency_samples': delta_latency_samples,
                'delta_latency_ms': round(delta_latency_ms, 3),
                'latency_std': round(latency_std, 3),
                'latency_score': latency_score,
                'burst_detection_confidence': round(confidence, 4),
                'apply_calibration': apply_calibration,
                'iterations': iterations,
                'outliers_rejected': len(rejected_idx),
                # Backward compatible keys
                'latency_samples': total_latency_samples,
                'latency_ms': round(total_latency_ms, 3),
                'saved_files': saved_files,
                'status': 'success'
            }

            logger.console(f"  Total Latency: {total_latency_ms:.3f} ms ± {latency_std:.3f} ms ({total_latency_samples} samples) [{latency_score}]")
            logger.console(f"  Baseline Latency: {baseline_latency_ms:.3f} ms ({baseline_latency_samples} samples)")
            if apply_calibration:
                logger.console(f"  EE Delta Latency: {delta_latency_ms:.3f} ms ({delta_latency_samples} samples)")
            logger.console(f"  Confidence: {confidence:.4f}")
            if saved_files:
                logger.console(f"  Recordings saved: {len(saved_files)} files")

            return result
        finally:
            self._ensure_oc_released()

    def _compute_xcf_at_offset(self, reference: np.ndarray, recorded: np.ndarray,
                               offset: int, skip_samples: int) -> float:
        """Compute normalized XCF at a specific sample offset."""
        if offset > 0:
            rec_aligned = recorded[offset:]
            ref_aligned = reference[:len(rec_aligned)]
        elif offset < 0:
            ref_aligned = reference[-offset:]
            rec_aligned = recorded[:len(ref_aligned)]
        else:
            rec_aligned = recorded
            ref_aligned = reference[:len(rec_aligned)]

        min_len = min(len(ref_aligned), len(rec_aligned))
        ref_aligned = ref_aligned[:min_len]
        rec_aligned = rec_aligned[:min_len]

        if len(ref_aligned) > skip_samples * 2:
            ref_seg = ref_aligned[skip_samples:-skip_samples]
            rec_seg = rec_aligned[skip_samples:-skip_samples]
        else:
            ref_seg = ref_aligned
            rec_seg = rec_aligned

        ref_energy = np.sqrt(np.sum(ref_seg ** 2)) + 1e-10
        rec_energy = np.sqrt(np.sum(rec_seg ** 2)) + 1e-10
        return float(np.sum(ref_seg * rec_seg) / (ref_energy * rec_energy))

    @keyword("MEASURE OC XCF")
    def measure_oc_xcf(self, channel: int = 1,
                       sine_tone_file: Optional[str] = None,
                            iterations: int = 1,
                            apply_calibration: bool = True,
                            save_recordings: bool = True,
                            output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Step 4: Measure cross-correlation with pre-aligned signals.

        Uses calibrated latency to align signals before measuring XCF.
        Performs a small refinement search (±50 samples) around the burst latency
        for sample-exact alignment. Multiple iterations with outlier rejection.

        When apply_calibration=True (default):
        - Play/record gains applied for accurate level matching
        When apply_calibration=False:
        - Raw signal comparison (no gains)

        Understanding the output line:
            XCF: 0.9989 (offset: 1174, baseline: 1202, delta: -28 samples)

            - baseline: The latency in samples measured in Step 3 (CALIBRATE OC LATENCY)
              using burst tone edge detection. This is the authoritative round-trip
              latency through the OC loopback, measured by detecting the actual onset
              of a tone burst in the recording. This value is the "ground truth" timing.

            - offset: The sample position where the XCF refinement search found the
              best correlation between reference and recorded sine signals. The algorithm
              searches ±50 samples around the baseline and picks the offset that yields
              the highest normalized cross-correlation value.

            - delta: Simply offset - baseline (e.g., 1174 - 1202 = -28). It shows how
              far the XCF best-fit alignment drifted from the burst-measured latency.

            Why does the delta exist?
              A 2kHz sine wave at 48kHz sample rate repeats every 24 samples
              (48000 / 2000 = 24). XCF on a continuous sine can find high correlation
              at multiple offsets spaced ~24 samples apart because it matches peaks
              of the waveform rather than absolute timing. A delta of -28 samples is
              roughly one sine cycle (24) plus a few samples of jitter.

              This is exactly why burst tone latency (Step 3) is the authoritative
              baseline: burst edge detection finds the actual signal onset, while XCF
              on a sine can lock onto any cycle. The XCF step measures signal quality
              (correlation strength 0.0-1.0), not timing. The delta is informational
              and does NOT overwrite the stored calibration latency.

        Args:
            channel: Channel to measure (1-8).
            sine_tone_file: Optional path to sine tone file.
            iterations: Number of play-record iterations (default: 1).
            apply_calibration: Apply gains for measurement (default: True).
            save_recordings: Save raw recordings to output dir (default: True).
            output_dir: Output directory for recordings. Uses Robot outputdir if not set.

        Returns:
            Dictionary with:
            - xcf: Mean XCF value (0.0 to 1.0, higher is better)
            - xcf_std: Standard deviation across iterations
            - xcf_score: Quality rating (Excellent/Good/OK/Bad)
            - alignment_samples: Median best-fit offset across iterations
            - baseline_latency_samples: Burst-measured latency from Step 3
            - alignment_delta_samples: offset - baseline (informational only)
            - alignment_delta_ms: delta converted to milliseconds
            - saved_files: List of saved raw recording file paths

        Usage:
            ${result}=    MEASURE XCF ALIGNED    channel=1    iterations=5
            ${result}=    MEASURE XCF ALIGNED    channel=1    apply_calibration=${FALSE}
        """
        driver = self._get_driver()
        try:
            iterations = int(iterations)
            apply_calibration = self._parse_bool(apply_calibration)
            save_recordings = self._parse_bool(save_recordings)

            latency_samples = self._calibrated_latency_samples.get(channel, 0)
            if channel not in self._calibrated_latency_samples:
                logger.warn(f"Latency not calibrated for channel {channel}, alignment may be inaccurate")

            tone_sr, tone_float = self._read_tone_file(sine_tone_file)
            reference = self._get_mono_channel(tone_float, channel)

            # Apply play gain if calibration enabled
            play_gain = self._calibrated_play_gains.get(channel, 0.0) if apply_calibration else 0.0
            if play_gain != 0.0:
                play_gain_linear = 10.0 ** (play_gain / 20.0)
                reference_with_gain = np.clip(reference * play_gain_linear, -1.0, 1.0)
            else:
                reference_with_gain = reference

            logger.console(f"\n[MEASURE XCF ALIGNED] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
            logger.console(f"  apply_calibration: {apply_calibration}")
            logger.console(f"  Baseline latency: {latency_samples} samples ({latency_samples / self._sample_rate * 1000:.3f} ms)")

            search_range = 50
            skip_samples = int(0.5 * tone_sr)

            xcf_values = []
            alignment_offsets = []
            saved_files = []

            for i in range(iterations):
                recorded = driver.raw_play_record(reference_with_gain, channel=channel, sample_rate=tone_sr)
                if save_recordings:
                    fpath = self._save_recording(recorded, tone_sr, 'xcf', channel, i + 1, output_dir)
                    saved_files.append(fpath)

                # Apply record gain if calibration enabled
                record_gain = self._calibrated_record_gains.get(channel, 0.0) if apply_calibration else 0.0
                if record_gain != 0.0:
                    recorded = recorded * (10.0 ** (record_gain / 20.0))

                # Refine alignment: search ±50 samples around burst latency
                best_xcf = 0.0
                best_offset = latency_samples

                for offset in range(max(0, latency_samples - search_range),
                                   latency_samples + search_range + 1):
                    xcf_val = self._compute_xcf_at_offset(
                        reference_with_gain, recorded, offset, skip_samples)
                    if abs(xcf_val) > abs(best_xcf):
                        best_xcf = xcf_val
                        best_offset = offset

                xcf_values.append(abs(best_xcf))
                alignment_offsets.append(best_offset)
                iter_delta = best_offset - latency_samples

                if iterations > 1:
                    logger.console(f"  [{i+1}] XCF: {abs(best_xcf):.4f} (offset: {best_offset}, baseline: {latency_samples}, delta: {iter_delta:+d} samples)")
                else:
                    logger.console(f"  XCF: {abs(best_xcf):.4f} (offset: {best_offset}, baseline: {latency_samples}, delta: {iter_delta:+d} samples)")

            # Outlier rejection
            xcf_clean, rejected_idx = self._reject_outliers(xcf_values)
            if rejected_idx:
                logger.console(f"  Outliers rejected: iterations {[i+1 for i in rejected_idx]}")

            xcf = float(np.mean(xcf_clean))
            xcf_std = float(np.std(xcf_clean)) if len(xcf_clean) > 1 else 0.0
            best_alignment = int(np.median(alignment_offsets))
            phase_match = True  # abs values are always positive

            self._calibrated_xcf[channel] = xcf
            # NOTE: Do NOT overwrite _calibrated_latency_samples / _calibrated_latencies here.
            # The burst-measured latency from Step 3 is the baseline for EE latency calculation.

            baseline_latency = self._calibrated_latency_samples.get(channel, 0)
            alignment_delta = best_alignment - baseline_latency
            alignment_delta_ms = round((alignment_delta / self._sample_rate) * 1000, 3)
            xcf_score = self._score_metric('xcf', xcf)

            result = {
                'channel': channel,
                'xcf': round(xcf, 4),
                'xcf_std': round(xcf_std, 4),
                'xcf_score': xcf_score,
                'phase_match': phase_match,
                'alignment_samples': best_alignment,
                'baseline_latency_samples': baseline_latency,
                'alignment_delta_samples': alignment_delta,
                'alignment_delta_ms': alignment_delta_ms,
                'apply_calibration': apply_calibration,
                'iterations': iterations,
                'outliers_rejected': len(rejected_idx),
                'saved_files': saved_files,
                'status': 'success'
            }

            logger.console(f"  Result XCF: {xcf:.4f} ± {xcf_std:.4f} [{xcf_score}]")
            logger.console(f"  Alignment: {best_alignment} samples | Baseline: {baseline_latency} samples | Delta: {alignment_delta:+d} samples ({alignment_delta_ms:+.3f} ms)")
            if saved_files:
                logger.console(f"  Recordings saved: {len(saved_files)} files")

            return result
        finally:
            self._ensure_oc_released()

    # -------------------------------------------------------------------------
    # File-Based Audio Quality Analysis Keywords (no OC play/record needed)
    # -------------------------------------------------------------------------

    def _read_audio_file(self, audio_file: str, channel: int = 1) -> Tuple[int, np.ndarray]:
        """Read a WAV file and return mono float32 data for a specific channel."""
        sr, data = wavfile.read(audio_file)
        if data.dtype == np.int16:
            data_float = data.astype(np.float32) / 32768.0
        elif data.dtype == np.int32:
            data_float = data.astype(np.float32) / 2147483648.0
        else:
            data_float = data.astype(np.float32)

        if len(data_float.shape) > 1:
            ch_idx = (int(channel) - 1) % data_float.shape[1]
            data_float = data_float[:, ch_idx]

        return sr, data_float

    @keyword("ANALYZE FILE THD")
    def analyze_file_thd(self, audio_file: str, channel: int = 1,
                         fundamental_freq: float = TEST_FREQUENCY,
                         apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Analyze THD (Total Harmonic Distortion) of a recorded WAV file.

        File-based analysis — no OC play/record. Works on any recorded file.

        Args:
            audio_file: Path to recorded WAV file.
            channel: Channel to analyze if multi-channel (default: 1).
            fundamental_freq: Expected fundamental frequency in Hz (default: 2000).
            apply_calibration: Apply record gain to signal before analysis (default: True).

        Returns:
            Dictionary with thd_percent, thd_score, harmonics.

        Usage:
            ${result}=    ANALYZE FILE THD    recorded.wav
            ${result}=    ANALYZE FILE THD    recorded.wav    channel=2    apply_calibration=${FALSE}
        """
        apply_calibration = self._parse_bool(apply_calibration)
        sr, data = self._read_audio_file(audio_file, channel)

        if apply_calibration:
            record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
            if record_gain != 0.0:
                data = data * (10.0 ** (record_gain / 20.0))

        thd_result = self._calculate_thd(data, fundamental_freq, sr)
        thd_score = self._score_metric('thd_percent', thd_result['thd_percent'])

        logger.console(f"[ANALYZE FILE THD] {audio_file} (ch={channel}, apply_calibration={apply_calibration})")
        logger.console(f"  THD: {thd_result['thd_percent']:.4f}% [{thd_score}]")

        return {
            'audio_file': audio_file,
            'channel': int(channel),
            'thd_percent': round(thd_result['thd_percent'], 4),
            'thd_score': thd_score,
            'fundamental_freq_hz': thd_result['fundamental_freq_hz'],
            'harmonics': thd_result['harmonics'],
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

    @keyword("ANALYZE FILE SNR")
    def analyze_file_snr(self, audio_file: str, channel: int = 1,
                         fundamental_freq: float = TEST_FREQUENCY,
                         apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Analyze SNR (Signal-to-Noise Ratio) of a recorded WAV file.

        File-based analysis — no OC play/record.

        Args:
            audio_file: Path to recorded WAV file.
            channel: Channel to analyze if multi-channel (default: 1).
            fundamental_freq: Expected fundamental frequency in Hz (default: 2000).
            apply_calibration: Apply record gain to signal before analysis (default: True).

        Returns:
            Dictionary with snr_db, snr_score.

        Usage:
            ${result}=    ANALYZE FILE SNR    recorded.wav
        """
        apply_calibration = self._parse_bool(apply_calibration)
        sr, data = self._read_audio_file(audio_file, channel)

        if apply_calibration:
            record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
            if record_gain != 0.0:
                data = data * (10.0 ** (record_gain / 20.0))

        snr_db = self._calculate_snr(data, fundamental_freq, sr)
        snr_score = self._score_metric('snr_db', snr_db)

        logger.console(f"[ANALYZE FILE SNR] {audio_file} (ch={channel}, apply_calibration={apply_calibration})")
        logger.console(f"  SNR: {snr_db:.1f} dB [{snr_score}]")

        return {
            'audio_file': audio_file,
            'channel': int(channel),
            'snr_db': round(snr_db, 1),
            'snr_score': snr_score,
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

    @keyword("ANALYZE FILE GLITCHES")
    def analyze_file_glitches(self, audio_file: str, channel: int = 1,
                              apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Detect glitches (pops/clicks) in a recorded WAV file.

        File-based analysis — no OC play/record.

        Args:
            audio_file: Path to recorded WAV file.
            channel: Channel to analyze if multi-channel (default: 1).
            apply_calibration: Apply record gain to signal before analysis (default: True).

        Returns:
            Dictionary with glitch_count, glitch_score, positions.

        Usage:
            ${result}=    ANALYZE FILE GLITCHES    recorded.wav
        """
        apply_calibration = self._parse_bool(apply_calibration)
        sr, data = self._read_audio_file(audio_file, channel)

        if apply_calibration:
            record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
            if record_gain != 0.0:
                data = data * (10.0 ** (record_gain / 20.0))

        glitch_result = self._detect_glitches(data, sr)
        glitch_score = self._score_metric('glitch_count', glitch_result['glitch_count'])

        logger.console(f"[ANALYZE FILE GLITCHES] {audio_file} (ch={channel}, apply_calibration={apply_calibration})")
        logger.console(f"  Glitches: {glitch_result['glitch_count']} [{glitch_score}]")

        return {
            'audio_file': audio_file,
            'channel': int(channel),
            'glitch_count': glitch_result['glitch_count'],
            'glitch_score': glitch_score,
            'positions': glitch_result['positions'],
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

    @keyword("ANALYZE FILE SILENCE")
    def analyze_file_silence(self, audio_file: str, channel: int = 1,
                             apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Detect silence gaps (dropouts) in a recorded WAV file.

        File-based analysis — no OC play/record.
        When apply_calibration=True, silence detection skips the baseline
        calibrated latency + 3ms at the start of the recording.

        Args:
            audio_file: Path to recorded WAV file.
            channel: Channel to analyze if multi-channel (default: 1).
            apply_calibration: Apply calibration (default: True).
                When True: silence skip = calibrated latency + 3ms.
                When False: default 50ms edge skip.

        Returns:
            Dictionary with silence_count, silence_score, positions.

        Usage:
            ${result}=    ANALYZE FILE SILENCE    recorded.wav
        """
        apply_calibration = self._parse_bool(apply_calibration)
        sr, data = self._read_audio_file(audio_file, channel)

        if apply_calibration:
            record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
            if record_gain != 0.0:
                data = data * (10.0 ** (record_gain / 20.0))
            cal_latency_ms = self._calibrated_latencies.get(int(channel), 0.0)
            silence_skip_ms = cal_latency_ms + 3.0
        else:
            silence_skip_ms = VALIDATION_THRESHOLDS['buffer_edge_skip_ms']

        silence_result = self._detect_silence(data, sr, skip_edges_ms=silence_skip_ms)
        silence_score = self._score_metric('silence_count', silence_result['silence_count'])

        logger.console(f"[ANALYZE FILE SILENCE] {audio_file} (ch={channel}, apply_calibration={apply_calibration})")
        logger.console(f"  Silence gaps: {silence_result['silence_count']} [{silence_score}]")
        logger.console(f"  Silence skip: {silence_skip_ms:.1f} ms")

        return {
            'audio_file': audio_file,
            'channel': int(channel),
            'silence_count': silence_result['silence_count'],
            'silence_score': silence_score,
            'total_silence_ms': silence_result['total_silence_ms'],
            'positions': silence_result['positions'],
            'silence_skip_ms': round(silence_skip_ms, 1),
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

    @keyword("ANALYZE FILE CLICKS")
    def analyze_file_clicks(self, audio_file: str, channel: int = 1,
                            apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Detect clicks/pops in a recorded WAV file using sample-diff analysis.

        Catches single-sample transients that occur at ASIO dropout boundaries
        where the signal abruptly drops to zero or resumes from zero mid-cycle.
        These create broadband pops/clicks visible on a spectrogram.

        This complements ANALYZE FILE GLITCHES which detects sustained envelope
        spikes. Clicks are typically caused by buffer underruns and appear as
        sharp discontinuities at the entry/exit of silence gaps.

        File-based analysis — no OC play/record needed.

        Args:
            audio_file: Path to recorded WAV file.
            channel: Channel to analyze if multi-channel (default: 1).
            apply_calibration: Apply calibration (default: True).
                When True: edge skip = calibrated latency + 3ms.
                When False: default 50ms edge skip.

        Returns:
            Dictionary with:
            - click_count: Number of click events detected
            - click_score: Quality rating (Excellent/OK/Bad)
            - positions: List of click positions with time_ms, max_diff_db
            - threshold_used: Detection threshold

        Usage:
            ${result}=    ANALYZE FILE CLICKS    recorded.wav
            ${result}=    ANALYZE FILE CLICKS    recorded.wav    channel=2
        """
        apply_calibration = self._parse_bool(apply_calibration)
        sr, data = self._read_audio_file(audio_file, channel)

        if apply_calibration:
            record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
            if record_gain != 0.0:
                data = data * (10.0 ** (record_gain / 20.0))
            cal_latency_ms = self._calibrated_latencies.get(int(channel), 0.0)
            skip_ms = cal_latency_ms + 3.0
        else:
            skip_ms = VALIDATION_THRESHOLDS['buffer_edge_skip_ms']

        click_result = self._detect_clicks(data, sr, skip_edges_ms=skip_ms)
        click_score = self._score_metric('click_count', click_result['click_count'])

        # Also check for silence to correlate clicks with dropouts
        silence_result = self._detect_silence(data, sr, skip_edges_ms=skip_ms)

        logger.console(f"[ANALYZE FILE CLICKS] {audio_file} (ch={channel}, apply_calibration={apply_calibration})")
        logger.console(f"  Clicks: {click_result['click_count']} [{click_score}]")
        if click_result['click_count'] > 0:
            for c in click_result['positions']:
                logger.console(f"    Click at {c['time_ms']:.1f} ms (diff: {c['max_diff_db']:.1f} dB)")
            if silence_result['silence_count'] > 0:
                logger.console(f"    NOTE: Clicks detected alongside {silence_result['silence_count']} silence gap(s) - likely ASIO buffer transients (dropout entry/exit pops)")

        return {
            'audio_file': audio_file,
            'channel': int(channel),
            'click_count': click_result['click_count'],
            'click_score': click_score,
            'positions': click_result['positions'],
            'threshold_used': click_result['threshold_used'],
            'silence_count': silence_result['silence_count'],
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

    @keyword("ANALYZE AUDIO QUALITY")
    def analyze_audio_quality(self, audio_file: str, channel: int = 1,
                              fundamental_freq: float = TEST_FREQUENCY,
                              apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Combined audio quality analysis of a recorded WAV file.

        Runs all 5 quality measurements (THD, SNR, Glitches, Clicks, Silence)
        on a file. File-based — no OC play/record needed.

        Args:
            audio_file: Path to recorded WAV file.
            channel: Channel to analyze if multi-channel (default: 1).
            fundamental_freq: Expected fundamental frequency in Hz (default: 2000).
            apply_calibration: Apply calibration (default: True).

        Returns:
            Dictionary with all quality metrics and scores.

        Usage:
            ${result}=    ANALYZE AUDIO QUALITY    recorded.wav
            ${result}=    ANALYZE AUDIO QUALITY    recorded.wav    channel=3    apply_calibration=${FALSE}
        """
        apply_calibration = self._parse_bool(apply_calibration)
        sr, data = self._read_audio_file(audio_file, channel)

        if apply_calibration:
            record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
            if record_gain != 0.0:
                data = data * (10.0 ** (record_gain / 20.0))
            cal_latency_ms = self._calibrated_latencies.get(int(channel), 0.0)
            silence_skip_ms = cal_latency_ms + 3.0
        else:
            silence_skip_ms = VALIDATION_THRESHOLDS['buffer_edge_skip_ms']

        # All 5 measurements on the same data
        thd_result = self._calculate_thd(data, fundamental_freq, sr)
        snr_db = self._calculate_snr(data, fundamental_freq, sr)
        glitch_result = self._detect_glitches(data, sr)
        click_result = self._detect_clicks(data, sr, skip_edges_ms=silence_skip_ms)
        silence_result = self._detect_silence(data, sr, skip_edges_ms=silence_skip_ms)
        rms_level = self._calculate_rms_dbfs(data)

        # Scoring
        thd_score = self._score_metric('thd_percent', thd_result['thd_percent'])
        snr_score = self._score_metric('snr_db', snr_db)
        glitch_score = self._score_metric('glitch_count', glitch_result['glitch_count'])
        click_score = self._score_metric('click_count', click_result['click_count'])
        silence_score = self._score_metric('silence_count', silence_result['silence_count'])

        logger.console(f"\n[ANALYZE AUDIO QUALITY] {audio_file} (ch={channel}, apply_calibration={apply_calibration})")
        logger.console(f"  RMS Level: {rms_level:.2f} dBFS")
        logger.console(f"  THD: {thd_result['thd_percent']:.4f}% [{thd_score}]")
        logger.console(f"  SNR: {snr_db:.1f} dB [{snr_score}]")
        logger.console(f"  Glitches: {glitch_result['glitch_count']} [{glitch_score}]")
        logger.console(f"  Clicks: {click_result['click_count']} [{click_score}]")
        if click_result['click_count'] > 0:
            for c in click_result['positions']:
                logger.console(f"    Click at {c['time_ms']:.1f} ms (diff: {c['max_diff_db']:.1f} dB)")
            if silence_result['silence_count'] > 0:
                logger.console(f"    NOTE: Clicks detected alongside {silence_result['silence_count']} silence gap(s) - likely ASIO buffer transients (dropout entry/exit pops)")
        logger.console(f"  Silence gaps: {silence_result['silence_count']} [{silence_score}]")
        logger.console(f"  Silence skip: {silence_skip_ms:.1f} ms")

        return {
            'audio_file': audio_file,
            'channel': int(channel),
            'rms_level_dbfs': round(rms_level, 2),
            'thd_percent': round(thd_result['thd_percent'], 4),
            'thd_score': thd_score,
            'snr_db': round(snr_db, 1),
            'snr_score': snr_score,
            'glitch_count': glitch_result['glitch_count'],
            'glitch_score': glitch_score,
            'click_count': click_result['click_count'],
            'click_score': click_score,
            'silence_count': silence_result['silence_count'],
            'silence_score': silence_score,
            'silence_skip_ms': round(silence_skip_ms, 1),
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

    @keyword("ANALYZE FILE THDN")
    def analyze_file_thdn(self, audio_file: str, channel: int = 1,
                          fundamental_freq: float = TEST_FREQUENCY,
                          apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Analyze THD+N (Total Harmonic Distortion plus Noise) of a recorded WAV file.

        THD+N is the industry-standard single-figure metric that combines
        harmonic distortion and noise into one measurement. It represents the
        ratio of (everything except the fundamental) to the total signal.

        File-based analysis — no OC play/record. Works on any recorded file.

        Args:
            audio_file: Path to recorded WAV file.
            channel: Channel to analyze if multi-channel (default: 1).
            fundamental_freq: Expected fundamental frequency in Hz (default: 2000).
            apply_calibration: Apply record gain to signal before analysis (default: True).

        Returns:
            Dictionary with thdn_percent, thdn_db, thdn_score, and breakdown.

        Usage:
            ${result}=    ANALYZE FILE THDN    recorded.wav
            ${result}=    ANALYZE FILE THDN    recorded.wav    channel=2    apply_calibration=${FALSE}
        """
        apply_calibration = self._parse_bool(apply_calibration)
        sr, data = self._read_audio_file(audio_file, channel)

        if apply_calibration:
            record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
            if record_gain != 0.0:
                data = data * (10.0 ** (record_gain / 20.0))

        thdn_result = self._calculate_thdn(data, fundamental_freq, sr)
        thdn_score = self._score_metric('thdn_percent', thdn_result['thdn_percent'])

        logger.console(f"[ANALYZE FILE THDN] {audio_file} (ch={channel}, apply_calibration={apply_calibration})")
        logger.console(f"  THD+N: {thdn_result['thdn_percent']:.4f}% ({thdn_result['thdn_db']:.1f} dB) [{thdn_score}]")
        logger.console(f"  Breakdown: THD={thdn_result['thd_percent']:.4f}%, SNR={thdn_result['snr_db']:.1f} dB")

        return {
            'audio_file': audio_file,
            'channel': int(channel),
            'thdn_percent': round(thdn_result['thdn_percent'], 4),
            'thdn_db': round(thdn_result['thdn_db'], 1),
            'thdn_score': thdn_score,
            'thd_percent': round(thdn_result['thd_percent'], 4),
            'snr_db': round(thdn_result['snr_db'], 1),
            'fundamental_freq_hz': thdn_result['fundamental_freq_hz'],
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

    @keyword("ANALYZE FILE XCF")
    def analyze_file_xcf(self, audio_file: str, reference_file: Optional[str] = None,
                         channel: int = 1,
                         apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Analyze XCF (cross-correlation) between a recorded file and reference.

        File-based analysis — no OC play/record needed.
        Aligns signals using calibrated latency and measures normalized XCF.

        Args:
            audio_file: Path to recorded WAV file.
            reference_file: Path to reference WAV file. Uses default sine tone if not provided.
            channel: Channel to analyze if multi-channel (default: 1).
            apply_calibration: Apply record gain and use calibrated latency for alignment (default: True).

        Returns:
            Dictionary with xcf, xcf_score, alignment_samples.

        Usage:
            ${result}=    ANALYZE FILE XCF    recorded.wav    reference.wav
            ${result}=    ANALYZE FILE XCF    recorded.wav    channel=2
        """
        apply_calibration = self._parse_bool(apply_calibration)

        # Read recorded file
        rec_sr, rec_data = self._read_audio_file(audio_file, channel)

        # Read reference file
        if reference_file:
            ref_sr, ref_data = self._read_audio_file(reference_file, channel)
        else:
            ref_sr, ref_float = self._read_tone_file()
            ref_data = self._get_mono_channel(ref_float, int(channel))

        if apply_calibration:
            # Apply record gain to recorded signal
            record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
            if record_gain != 0.0:
                rec_data = rec_data * (10.0 ** (record_gain / 20.0))
            # Apply play gain to reference (to match what was actually played)
            play_gain = self._calibrated_play_gains.get(int(channel), 0.0)
            if play_gain != 0.0:
                ref_data = np.clip(ref_data * (10.0 ** (play_gain / 20.0)), -1.0, 1.0)

        # Align using calibrated latency
        latency_samples = self._calibrated_latency_samples.get(int(channel), 0) if apply_calibration else 0
        search_range = 50
        skip_samples = int(0.5 * rec_sr)

        best_xcf = 0.0
        best_offset = latency_samples
        for offset in range(max(0, latency_samples - search_range),
                           latency_samples + search_range + 1):
            xcf_val = self._compute_xcf_at_offset(ref_data, rec_data, offset, skip_samples)
            if abs(xcf_val) > abs(best_xcf):
                best_xcf = xcf_val
                best_offset = offset

        xcf = abs(best_xcf)
        xcf_score = self._score_metric('xcf', xcf)

        logger.console(f"[ANALYZE FILE XCF] {audio_file} (ch={channel}, apply_calibration={apply_calibration})")
        logger.console(f"  XCF: {xcf:.4f} [{xcf_score}]")
        logger.console(f"  Alignment: {best_offset} samples")

        return {
            'audio_file': audio_file,
            'channel': int(channel),
            'xcf': round(xcf, 4),
            'xcf_score': xcf_score,
            'alignment_samples': best_offset,
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

    @keyword("COMPARE AUDIO FILES")
    def compare_audio_files(self, recorded_file: str, reference_file: str,
                            channel: int = 1,
                            apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Compare a recorded audio file against a reference (input) file.

        Computes file-agnostic quality metrics that work with ANY audio
        content (music, speech, noise, sine tones). No OC hardware needed.

        Metrics computed:
        - Latency (cross-correlation peak)
        - XCF (normalized cross-correlation)
        - Gain difference (RMS level comparison)
        - SDR (Signal-to-Distortion Ratio)
        - Spectral difference (magnitude spectrum comparison)
        - Artifacts (clicks, glitches, silence in recorded file)

        Args:
            recorded_file: Path to recorded (output) WAV file.
            reference_file: Path to reference (input) WAV file.
            channel: Channel to analyze if multi-channel (default: 1).
            apply_calibration: Apply calibration gains (default: True).

        Returns:
            Dictionary with all quality metrics, scores, and status.

        Usage:
            ${result}=    COMPARE AUDIO FILES    output.wav    input.wav
            ${result}=    COMPARE AUDIO FILES    recorded.wav    original.wav    channel=2
        """
        apply_calibration = self._parse_bool(apply_calibration)

        # Read both files
        rec_sr, rec_data = self._read_audio_file(recorded_file, channel)
        ref_sr, ref_data = self._read_audio_file(reference_file, channel)

        if rec_sr != ref_sr:
            raise ValueError(f"Sample rate mismatch: recorded={rec_sr}, reference={ref_sr}")

        sr = rec_sr

        # Apply calibration gains if available
        if apply_calibration:
            play_gain = self._calibrated_play_gains.get(int(channel), 0.0)
            record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
            if play_gain != 0.0:
                ref_data = ref_data * (10.0 ** (play_gain / 20.0))
            if record_gain != 0.0:
                rec_data = rec_data * (10.0 ** (record_gain / 20.0))

        logger.console(f"\n[COMPARE AUDIO FILES] {recorded_file} vs {reference_file}")
        logger.console(f"  Channel: {channel}, apply_calibration: {apply_calibration}")

        # Measure latency via cross-correlation
        latency_result = self._measure_latency_raw(ref_data, rec_data, sr)
        latency_samples = latency_result['lag_samples']
        latency_ms = latency_result['latency_ms']
        phase_inverted = latency_result['phase_inverted']

        # Gain difference (RMS-based)
        ref_rms_dbfs = self._calculate_rms_dbfs(ref_data)
        rec_rms_dbfs = self._calculate_rms_dbfs(rec_data)
        gain_diff_db = rec_rms_dbfs - ref_rms_dbfs

        # XCF with refinement search around measured latency
        search_range = 50
        best_xcf = 0.0
        best_offset = latency_samples
        skip_samples = int(0.5 * sr)
        for offset in range(latency_samples - search_range, latency_samples + search_range + 1):
            xcf_val = self._compute_xcf_at_offset(ref_data, rec_data, offset, skip_samples)
            if abs(xcf_val) > abs(best_xcf):
                best_xcf = xcf_val
                best_offset = offset
        xcf = abs(best_xcf)

        # SDR (with gain compensation so level diff doesn't inflate distortion)
        sdr_result = self._calculate_sdr(ref_data, rec_data, sr,
                                          latency_samples=best_offset,
                                          gain_compensation_db=gain_diff_db)

        # Spectral difference
        spectral_result = self._calculate_spectral_difference(ref_data, rec_data, sr,
                                                               latency_samples=best_offset,
                                                               gain_compensation_db=gain_diff_db)

        # Artifacts on recorded signal
        cal_latency_ms = self._calibrated_latencies.get(int(channel), 0.0) if apply_calibration else 0.0
        silence_skip_ms = cal_latency_ms + 3.0 if cal_latency_ms > 0 else VALIDATION_THRESHOLDS['buffer_edge_skip_ms']

        click_result = self._detect_clicks(rec_data, sr, skip_edges_ms=silence_skip_ms)
        glitch_result = self._detect_glitches(rec_data, sr)
        silence_result = self._detect_silence(rec_data, sr, skip_edges_ms=silence_skip_ms)

        # Score all metrics
        latency_score = self._score_metric('latency_ms', abs(latency_ms))
        xcf_score = self._score_metric('xcf', xcf)
        sdr_score = self._score_metric('sdr_db', sdr_result['sdr_db'])
        spectral_diff_score = self._score_metric('spectral_diff_db', spectral_result['mean_diff_db'])
        click_score = self._score_metric('click_count', click_result['click_count'])
        glitch_score = self._score_metric('glitch_count', glitch_result['glitch_count'])
        silence_score = self._score_metric('silence_count', silence_result['silence_count'])

        result = {
            'recorded_file': recorded_file,
            'reference_file': reference_file,
            'channel': int(channel),
            'latency_ms': round(latency_ms, 3),
            'latency_samples': latency_samples,
            'latency_score': latency_score,
            'phase_inverted': phase_inverted,
            'xcf': round(xcf, 6),
            'xcf_score': xcf_score,
            'alignment_samples': best_offset,
            'gain_diff_db': round(gain_diff_db, 2),
            'reference_rms_dbfs': round(ref_rms_dbfs, 1),
            'recorded_rms_dbfs': round(rec_rms_dbfs, 1),
            'sdr_db': round(sdr_result['sdr_db'], 1),
            'sdr_score': sdr_score,
            'distortion_rms_dbfs': round(sdr_result['distortion_rms_dbfs'], 1),
            'spectral_diff_mean_db': round(spectral_result['mean_diff_db'], 2),
            'spectral_diff_max_db': round(spectral_result['max_diff_db'], 2),
            'spectral_diff_max_freq_hz': round(spectral_result['max_diff_freq_hz'], 1),
            'spectral_diff_score': spectral_diff_score,
            'spectral_correlation': round(spectral_result['spectral_correlation'], 4),
            'click_count': click_result['click_count'],
            'click_score': click_score,
            'glitch_count': glitch_result['glitch_count'],
            'glitch_score': glitch_score,
            'silence_count': silence_result['silence_count'],
            'silence_score': silence_score,
            'apply_calibration': apply_calibration,
            'sample_rate': sr,
            'status': 'success'
        }

        logger.console(f"  Latency:      {latency_ms:.3f} ms ({latency_samples} samples) [{latency_score}]")
        logger.console(f"  XCF:          {xcf:.6f} [{xcf_score}]")
        logger.console(f"  Gain:         {gain_diff_db:+.2f} dB")
        logger.console(f"  SDR:          {sdr_result['sdr_db']:.1f} dB [{sdr_score}]")
        logger.console(f"  Spectral:     mean={spectral_result['mean_diff_db']:.2f} dB, "
                       f"max={spectral_result['max_diff_db']:.2f} dB @ "
                       f"{spectral_result['max_diff_freq_hz']:.0f} Hz [{spectral_diff_score}]")
        logger.console(f"  Spec Corr:    {spectral_result['spectral_correlation']:.4f}")
        logger.console(f"  Clicks: {click_result['click_count']} [{click_score}] | "
                       f"Glitches: {glitch_result['glitch_count']} [{glitch_score}] | "
                       f"Silence: {silence_result['silence_count']} [{silence_score}]")

        return result

    # -------------------------------------------------------------------------
    # OC Baseline Quality (play+record through OC, then analyze)
    # -------------------------------------------------------------------------

    @keyword("MEASURE OC BASELINE QUALITY")
    def measure_baseline_quality(self, channel: int = 1,
                                 sine_tone_file: Optional[str] = None,
                                 iterations: int = 1,
                                 apply_calibration: bool = True,
                                 save_recordings: bool = True,
                                 output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Step 5: Measure OC quality baseline via play+record, then analyze.

        Plays sine tone through OC, records, and runs all 4 quality measurements.
        Multiple iterations with outlier rejection for stable results.

        When apply_calibration=True (default):
        - Play/record gains applied
        - Silence detection skips calibrated baseline latency + 3ms

        Args:
            channel: Channel to measure (1-8).
            sine_tone_file: Optional path to sine tone file.
            iterations: Number of play-record iterations (default: 1).
            apply_calibration: Apply baseline calibration (default: True).
            save_recordings: Save raw recordings to output dir (default: True).
            output_dir: Output directory for recordings. Uses Robot outputdir if not set.

        Returns:
            Dictionary with thd_percent, snr_db, glitch_count, silence_count, saved_files, scores.

        Usage:
            ${result}=    MEASURE OC BASELINE QUALITY    channel=1    iterations=5
        """
        driver = self._get_driver()
        try:
            iterations = int(iterations)
            apply_calibration = self._parse_bool(apply_calibration)
            save_recordings = self._parse_bool(save_recordings)

            tone_sr, tone_float = self._read_tone_file(sine_tone_file)
            reference = self._get_mono_channel(tone_float, channel)

            # Apply play gain if calibration enabled
            play_gain = self._calibrated_play_gains.get(channel, 0.0) if apply_calibration else 0.0
            if play_gain != 0.0:
                play_gain_linear = 10.0 ** (play_gain / 20.0)
                reference_with_gain = np.clip(reference * play_gain_linear, -1.0, 1.0)
            else:
                reference_with_gain = reference

            # Silence detection edge skip
            if apply_calibration:
                cal_latency_ms = self._calibrated_latencies.get(channel, 0.0)
                silence_skip_ms = cal_latency_ms + 3.0
            else:
                silence_skip_ms = VALIDATION_THRESHOLDS['buffer_edge_skip_ms']

            logger.console(f"\n[MEASURE OC BASELINE QUALITY] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
            logger.console(f"  apply_calibration: {apply_calibration}")
            if apply_calibration:
                logger.console(f"  Silence edge skip: {silence_skip_ms:.1f} ms (baseline latency: {self._calibrated_latencies.get(channel, 0.0):.1f} ms)")

            thd_values = []
            snr_values = []
            total_glitches = 0
            total_silence = 0
            total_clicks = 0
            saved_files = []

            for i in range(iterations):
                recorded = driver.raw_play_record(reference_with_gain, channel=channel, sample_rate=tone_sr)
                if save_recordings:
                    fpath = self._save_recording(recorded, tone_sr, 'quality', channel, i + 1, output_dir)
                    saved_files.append(fpath)

                record_gain = self._calibrated_record_gains.get(channel, 0.0) if apply_calibration else 0.0
                if record_gain != 0.0:
                    recorded = recorded * (10.0 ** (record_gain / 20.0))

                thd_result = self._calculate_thd(recorded, TEST_FREQUENCY, tone_sr)
                snr_db = self._calculate_snr(recorded, TEST_FREQUENCY, tone_sr)
                glitch_result = self._detect_glitches(recorded, tone_sr)
                silence_result = self._detect_silence(recorded, tone_sr, skip_edges_ms=silence_skip_ms)
                click_result = self._detect_clicks(recorded, tone_sr, skip_edges_ms=silence_skip_ms)

                thd_values.append(thd_result['thd_percent'])
                snr_values.append(snr_db)
                total_glitches += glitch_result['glitch_count']
                total_silence += silence_result['silence_count']
                total_clicks += click_result['click_count']

                if iterations > 1:
                    click_str = f", Clicks: {click_result['click_count']}" if click_result['click_count'] > 0 else ""
                    logger.console(f"  [{i+1}] THD: {thd_result['thd_percent']:.4f}%, SNR: {snr_db:.1f} dB, Silence: {silence_result['silence_count']}, Clicks: {click_result['click_count']}")
                    if click_result['click_count'] > 0:
                        for c in click_result['positions']:
                            logger.console(f"       Click at {c['time_ms']:.1f} ms (diff: {c['max_diff_db']:.1f} dB)")

            # Outlier rejection
            thd_clean, thd_rejected = self._reject_outliers(thd_values)
            snr_clean, snr_rejected = self._reject_outliers(snr_values)
            rejected_count = len(thd_rejected) + len(snr_rejected)
            if thd_rejected:
                logger.console(f"  THD outliers rejected: iterations {[i+1 for i in thd_rejected]}")
            if snr_rejected:
                logger.console(f"  SNR outliers rejected: iterations {[i+1 for i in snr_rejected]}")

            thd_percent = float(np.mean(thd_clean))
            thd_std = float(np.std(thd_clean)) if len(thd_clean) > 1 else 0.0
            snr_mean = float(np.mean(snr_clean))
            snr_std = float(np.std(snr_clean)) if len(snr_clean) > 1 else 0.0

            # Calculate THD+N (combined THD and Noise metric for EE baseline comparison)
            # THD+N = sqrt(THD^2 + Noise^2), where Noise = 1/SNR_linear
            snr_linear = 10.0 ** (snr_mean / 20.0) if snr_mean > 0 else 1.0
            noise_ratio = 1.0 / snr_linear
            thd_ratio = thd_percent / 100.0
            thdn_percent = float(np.sqrt(thd_ratio**2 + noise_ratio**2) * 100.0)

            # Quality scoring
            thd_score = self._score_metric('thd_percent', thd_percent)
            snr_score = self._score_metric('snr_db', snr_mean)
            thdn_score = self._score_metric('thdn_percent', thdn_percent)
            glitch_score = self._score_metric('glitch_count', total_glitches)
            silence_score = self._score_metric('silence_count', total_silence)
            click_score = self._score_metric('click_count', total_clicks)

            self._calibrated_quality[channel] = {
                'thd_percent': thd_percent, 'snr_db': snr_mean,
                'thdn_percent': thdn_percent,
                'glitch_count': total_glitches, 'silence_count': total_silence,
                'click_count': total_clicks
            }

            result = {
                'channel': channel,
                'thd_percent': round(thd_percent, 4), 'thd_std': round(thd_std, 4), 'thd_score': thd_score,
                'snr_db': round(snr_mean, 1), 'snr_std': round(snr_std, 1), 'snr_score': snr_score,
                'thdn_percent': round(thdn_percent, 4), 'thdn_score': thdn_score,
                'glitch_count': total_glitches, 'glitch_score': glitch_score,
                'silence_count': total_silence, 'silence_score': silence_score,
                'click_count': total_clicks, 'click_score': click_score,
                'apply_calibration': apply_calibration,
                'silence_skip_ms': round(silence_skip_ms, 1),
                'baseline_latency_ms': round(self._calibrated_latencies.get(channel, 0.0), 3),
                'iterations': iterations, 'outliers_rejected': rejected_count,
                'saved_files': saved_files,
                'status': 'success'
            }

            logger.console(f"  THD: {thd_percent:.4f}% ± {thd_std:.4f}% [{thd_score}]")
            logger.console(f"  SNR: {snr_mean:.1f} dB ± {snr_std:.1f} dB [{snr_score}]")
            logger.console(f"  THD+N: {thdn_percent:.4f}% [{thdn_score}]")
            logger.console(f"  Glitches: {total_glitches} [{glitch_score}]")
            logger.console(f"  Clicks: {total_clicks} [{click_score}]")
            if total_clicks > 0 and total_silence > 0:
                logger.console(f"    NOTE: Clicks detected alongside silence gaps - likely ASIO buffer transients (dropout entry/exit pops)")
            logger.console(f"  Silence gaps: {total_silence} [{silence_score}]")
            logger.console(f"  Silence skip: {silence_skip_ms:.1f} ms (apply_calibration={apply_calibration})")
            if saved_files:
                logger.console(f"  Recordings saved: {len(saved_files)} files")

            return result
        finally:
            self._ensure_oc_released()

    @keyword("SAVE OC CALIBRATION")
    def save_calibration(self) -> Dict[str, Any]:
        """
        Step 6: Save all calibration data to JSON file.

        Saves the complete calibration results including play gain, record gain,
        latency, XCF, and quality metrics for all calibrated channels.

        Returns:
            Dictionary with:
            - file_path: Path to saved calibration file
            - channels_saved: Number of channels saved
            - timestamp: Calibration timestamp

        Usage:
            ${result}=    SAVE CALIBRATION
            Log    Saved to: ${result}[file_path]
        """
        timestamp = datetime.now().isoformat()

        calibration_data = {
            'device': 'OCTA-CAPTURE',
            'calibration_timestamp': timestamp,
            'sample_rate': self._sample_rate,
            'blocksize': self._blocksize,
            'reference_signal': {
                'peak_dbfs': PEAK_LEVEL_DBFS,
                'rms_dbfs': RMS_LEVEL_DBFS,
                'frequency_hz': TEST_FREQUENCY,
                'crest_factor_db': SINE_CREST_FACTOR_DB
            },
            'channels': {}
        }

        # Collect data for all calibrated channels
        all_channels = set(self._calibrated_play_gains.keys()) | \
                      set(self._calibrated_record_gains.keys()) | \
                      set(self._calibrated_latency_samples.keys())

        for ch in sorted(all_channels):
            play_gain = self._calibrated_play_gains.get(ch, 0.0)
            record_gain = self._calibrated_record_gains.get(ch, 0.0)
            total_gain = play_gain + record_gain
            latency_samples = self._calibrated_latency_samples.get(ch, 0)
            latency_ms = self._calibrated_latencies.get(ch, 0.0)
            xcf = self._calibrated_xcf.get(ch, 0.0)
            quality = self._calibrated_quality.get(ch, {})

            calibration_data['channels'][f'channel_{ch}'] = {
                'play_gain_db': round(play_gain, 2),
                'record_gain_db': round(record_gain, 2),
                'total_gain_db': round(total_gain, 2),
                'latency_samples': latency_samples,
                'latency_ms': round(latency_ms, 3),
                'xcf': round(xcf, 4),
                'thd_percent': round(quality.get('thd_percent', 0.0), 4),
                'thdn_percent': round(quality.get('thdn_percent', 0.0), 4),
                'snr_db': round(quality.get('snr_db', 0.0), 1),
                'glitch_count': quality.get('glitch_count', 0),
                'silence_count': quality.get('silence_count', 0),
                'click_count': quality.get('click_count', 0)
            }

            # Update legacy storage for backward compatibility
            self._calibrated_gains[ch] = total_gain

        # Save to file
        cal_file = get_calibration_file_path()
        with open(cal_file, 'w') as f:
            json.dump(calibration_data, f, indent=2)

        self._is_calibrated = True

        logger.console(f"\n[SAVE CALIBRATION]")
        logger.console(f"  File: {cal_file}")
        logger.console(f"  Channels: {len(all_channels)}")
        logger.console(f"  Timestamp: {timestamp}")

        return {
            'file_path': str(cal_file),
            'channels_saved': len(all_channels),
            'timestamp': timestamp,
            'status': 'success'
        }

    @keyword("IS CALIBRATED")
    def is_calibrated(self) -> bool:
        """
        Check if audio device is calibrated.

        Returns:
            True if calibration data is available.

        Usage:
            ${is_cal}=    IS CALIBRATED
        """
        return self._is_calibrated and len(self._calibrated_gains) == NUM_CHANNELS

    @keyword("GET CALIBRATION")
    def get_calibration(self) -> Dict[str, Any]:
        """
        Get current calibration data.

        Returns:
            Dictionary with gains and latencies for all channels.

        Usage:
            ${cal}=    GET CALIBRATION
            Log    Channel 1 gain: ${cal['gains'][1]}
        """
        return {
            'is_calibrated': self._is_calibrated,
            'gains': dict(self._calibrated_gains),
            'latencies': dict(self._calibrated_latencies),
            'calibration_file': str(get_calibration_file_path())
        }

    @keyword("UPDATE OC CALIBRATION FIELD")
    def update_oc_calibration_field(self, channel: int, field: str, value: Any) -> Dict[str, Any]:
        """
        Update a single field for a specific channel in the calibration JSON.

        This method loads the existing calibration, updates only the specified
        field for the specified channel, and saves it back. All other data
        remains unchanged.

        Args:
            channel: Channel number (1-8)
            field: Field name to update (e.g., 'xcf', 'thd_percent', 'snr_db')
            value: New value for the field

        Returns:
            Dictionary with update status and details.

        Usage:
            ${result}=    UPDATE OC CALIBRATION FIELD    channel=1    field=xcf    value=0.9876
        """
        cal_file = get_calibration_file_path()

        if not cal_file.exists():
            raise FileNotFoundError(f"Calibration file not found: {cal_file}")

        # Load existing calibration
        with open(cal_file, 'r') as f:
            cal_data = json.load(f)

        channel_key = f"channel_{channel}"
        if channel_key not in cal_data.get('channels', {}):
            raise ValueError(f"Channel {channel} not found in calibration data")

        # Get old value for logging
        old_value = cal_data['channels'][channel_key].get(field, None)

        # Update the field
        cal_data['channels'][channel_key][field] = value

        # Update timestamp
        cal_data['calibration_timestamp'] = datetime.now().isoformat()

        # Save back
        with open(cal_file, 'w') as f:
            json.dump(cal_data, f, indent=2)

        logger.console(f"Updated channel {channel} {field}: {old_value} -> {value}")

        return {
            'channel': channel,
            'field': field,
            'old_value': old_value,
            'new_value': value,
            'file_path': str(cal_file)
        }

    @keyword("GET AUDIO CONFIG")
    def get_audio_config(self) -> Dict[str, Any]:
        """
        Get current audio API configuration.

        Returns:
            Dictionary with sample rate, blocksize, and driver config.

        Usage:
            ${config}=    GET AUDIO CONFIG
            Log    Sample rate: ${config['sample_rate']}
        """
        driver_config = {}
        if self._driver is not None and self._device_detected:
            try:
                driver_config = self._driver.get_config()
            except Exception:
                pass

        return {
            'sample_rate': self._sample_rate,
            'blocksize': self._blocksize,
            'num_channels': NUM_CHANNELS,
            'is_calibrated': self._is_calibrated,
            'device_detected': self._device_detected,
            'driver_config': driver_config
        }

    @keyword("CALIBRATE CHANNELS")
    def calibrate_channels(self) -> Dict[str, Any]:
        """
        Calibrate all 8 channels using default settings.

        Always calibrates 8 channels in ASIO mode using 2kHz -26dBFS sine tone.
        No parameters required - all settings are hardcoded.

        Returns:
            Dictionary with calibration results for all 8 channels.

        Usage:
            ${result}=    CALIBRATE CHANNELS
        """
        return self.calibrate()

    # -------------------------------------------------------------------------
    # Play/Record
    # -------------------------------------------------------------------------

    @keyword("RECORD ONLY")
    def record_only(self, output_file: str,
                    record_channel: Union[int, str, List[int]] = 1,
                    duration_sec: float = 30.0,
                    apply_play_gain: bool = True) -> Dict[str, Any]:
        """
        Record from OC input only (no playback). Plays digital silence
        while capturing whatever signal is present at the input.

        Supports single or multi-channel simultaneous recording.
        Optionally applies calibrated play gain digitally to each recorded
        channel in post-processing to bring levels to expected dBFS.

        For multi-channel: saves one multi-channel WAV file plus individual
        mono WAV files per channel (appended with _ch{N}).

        Args:
            output_file: Path to save recorded WAV file.
            record_channel: Input channel(s) to record from.
                Accepts: int (1), str ("1,2"), list ([1,2]).
            duration_sec: Recording duration in seconds (default: 30).
            apply_play_gain: Apply calibrated play gain to recorded data
                digitally before saving (default: True).

        Returns:
            Dictionary with output_file, channel_results (per-channel RMS),
            mono_files, duration, etc.

        Usage:
            # Single channel
            ${result}=    RECORD ONLY    output.wav    record_channel=1
            # Two channels (stereo)
            ${result}=    RECORD ONLY    output.wav    record_channel=1,2
            # All 8 channels
            ${result}=    RECORD ONLY    output.wav    record_channel=12345678
            # Specific channels with list
            ${result}=    RECORD ONLY    output.wav    record_channel=[1,3,5,7]    duration_sec=10
        """
        driver = self._get_driver()
        duration_sec = float(duration_sec)
        apply_play_gain = self._parse_bool(apply_play_gain)
        record_channels = self._parse_channels(record_channel)
        is_multi = len(record_channels) > 1

        num_samples = int(duration_sec * self._sample_rate)

        logger.console(f"\n[RECORD ONLY] Channel(s) {record_channels}, {duration_sec:.1f} sec")

        if is_multi:
            # Multi-channel: play silence on all channels, record requested channels
            max_ch = max(record_channels)
            silence = np.zeros((num_samples, max_ch), dtype=np.float32)
            recorded = driver.raw_play_record(silence, channel=record_channels, sample_rate=self._sample_rate)
        else:
            silence = np.zeros(num_samples, dtype=np.float32)
            recorded = driver.raw_play_record(silence, channel=record_channels[0], sample_rate=self._sample_rate)

        # Process each channel
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        base, ext = os.path.splitext(output_file)
        channel_results = {}
        mono_files = []

        for i, ch in enumerate(record_channels):
            if is_multi and len(recorded.shape) > 1:
                ch_data = recorded[:, i]
            else:
                ch_data = recorded

            # Apply play gain digitally
            play_gain = self._calibrated_play_gains.get(ch, 0.0)
            if apply_play_gain and play_gain != 0.0:
                gain_linear = 10.0 ** (play_gain / 20.0)
                ch_data = np.clip(ch_data * gain_linear, -1.0, 1.0)
                logger.console(f"  CH{ch}: Play gain applied: {play_gain:.2f} dB")

            rms = self._calculate_rms_dbfs(ch_data)

            # Save mono file
            mono_path = f"{base}_ch{ch}{ext}"
            rec_16bit = np.int16(np.clip(ch_data, -1.0, 1.0) * 32767)
            wavfile.write(mono_path, self._sample_rate, rec_16bit)
            mono_files.append(mono_path)

            channel_results[ch] = {
                'rms_dbfs': round(rms, 2),
                'play_gain_db': round(play_gain, 2),
                'mono_file': mono_path
            }
            logger.console(f"  CH{ch}: RMS={rms:.2f} dBFS -> {mono_path}")

        # Also save the combined multi-channel file
        if is_multi and len(recorded.shape) > 1:
            rec_16bit = np.int16(np.clip(recorded, -1.0, 1.0) * 32767)
            wavfile.write(output_file, self._sample_rate, rec_16bit)
            logger.console(f"  Combined: {output_file}")

        return {
            'output_file': output_file,
            'record_channels': record_channels,
            'channel_results': channel_results,
            'mono_files': mono_files,
            'duration_sec': duration_sec,
            'apply_play_gain': apply_play_gain,
            'status': 'success'
        }

    @keyword("PLAY ONLY")
    def play_only(self, input_file: str,
                  play_channel: Union[int, str, List[int]] = 1,
                  apply_play_gain: bool = True) -> Dict[str, Any]:
        """
        Play audio file on specified OC output channel(s) only (no recording).

        Supports single or multi-channel simultaneous playback.
        Optionally applies calibrated play gain to bring output levels
        to expected dBFS.

        For multi-channel: if the input file is mono, the same signal is
        played on all requested channels. If multi-channel, each file
        channel maps to the corresponding play channel.

        Args:
            input_file: Path to input WAV file.
            play_channel: Output channel(s) to play on.
                Accepts: int (1), str ("1,2"), str ("12345678"),
                list ([1,2]), str ("[1,2,3,4]").
            apply_play_gain: Apply calibrated play gain to output signal
                (default: True).

        Returns:
            Dictionary with input_file, play_channels, per-channel gain info.

        Usage:
            ${result}=    PLAY ONLY    tone.wav    play_channel=1
            ${result}=    PLAY ONLY    tone.wav    play_channel=1,2
            ${result}=    PLAY ONLY    tone.wav    play_channel=12345678
        """
        driver = self._get_driver()
        apply_play_gain = self._parse_bool(apply_play_gain)
        play_channels = self._parse_channels(play_channel)

        # Read input file
        tone_sr, tone_float = self._read_tone_file(input_file)

        logger.console(f"\n[PLAY ONLY] Channel(s) {play_channels}")
        logger.console(f"  File: {input_file}")

        num_samples = tone_float.shape[0]
        is_mono_file = len(tone_float.shape) == 1
        file_channels = 1 if is_mono_file else tone_float.shape[1]

        channel_info = {}

        if len(play_channels) == 1:
            # Single channel
            ch = play_channels[0]
            if is_mono_file:
                play_data = tone_float.copy()
            else:
                ch_idx = (ch - 1) % file_channels
                play_data = tone_float[:, ch_idx].copy()

            play_gain = self._calibrated_play_gains.get(ch, 0.0)
            if apply_play_gain and play_gain != 0.0:
                gain_linear = 10.0 ** (play_gain / 20.0)
                play_data = np.clip(play_data * gain_linear, -1.0, 1.0)

            rms = self._calculate_rms_dbfs(play_data)
            channel_info[ch] = {'play_gain_db': round(play_gain, 2), 'rms_dbfs': round(rms, 2)}
            logger.console(f"  CH{ch}: gain={play_gain:.2f} dB, RMS={rms:.2f} dBFS")

            # Play with recording discarded
            driver.raw_play_record(play_data, channel=ch, sample_rate=tone_sr)
        else:
            # Multi-channel
            max_ch = max(play_channels)
            play_data = np.zeros((num_samples, max_ch), dtype=np.float32)

            for ch in play_channels:
                if is_mono_file:
                    ch_signal = tone_float.copy()
                else:
                    ch_idx = (ch - 1) % file_channels
                    ch_signal = tone_float[:, ch_idx].copy()

                play_gain = self._calibrated_play_gains.get(ch, 0.0)
                if apply_play_gain and play_gain != 0.0:
                    gain_linear = 10.0 ** (play_gain / 20.0)
                    ch_signal = np.clip(ch_signal * gain_linear, -1.0, 1.0)

                play_data[:, ch - 1] = ch_signal
                rms = self._calculate_rms_dbfs(ch_signal)
                channel_info[ch] = {'play_gain_db': round(play_gain, 2), 'rms_dbfs': round(rms, 2)}
                logger.console(f"  CH{ch}: gain={play_gain:.2f} dB, RMS={rms:.2f} dBFS")

            # Play with recording discarded
            driver.raw_play_record(play_data, channel=play_channels, sample_rate=tone_sr)

        logger.console(f"  Playback complete.")

        return {
            'input_file': input_file,
            'play_channels': play_channels,
            'channel_info': channel_info,
            'apply_play_gain': apply_play_gain,
            'sample_rate': tone_sr,
            'duration_sec': round(num_samples / tone_sr, 1),
            'status': 'success'
        }

    @keyword("PLAY RECORD")
    def play_record(self,
                    input_file: str,
                    output_file: str,
                    play_channel: Union[int, List[int]] = 1,
                    record_channel: Union[int, List[int]] = 1,
                    iterations: int = 1,
                    detect_artifacts: bool = True,
                    save_raw: bool = True) -> Dict[str, Any]:
        """
        Play audio file and record with calibration gain applied.

        Uses ASIO mode. Calibration gains are automatically applied.
        Supports single channel or multi-channel simultaneous play/record.

        Args:
            input_file: Path to input WAV file.
            output_file: Path to save recorded WAV file.
            play_channel: Channel(s) to play on. Accepts multiple formats:
                - int: 1
                - str digits: "1234" (each digit is a channel)
                - str comma-separated: "1,2,3,4"
                - str list: "[1,2,3,4]"
                - list: [1, 2, 3, 4]
            record_channel: Channel(s) to record from. Same formats as play_channel.
            iterations: Number of iterations for multi-iteration testing (default=1).
            detect_artifacts: Whether to run glitch/silence detection (default=True).
            save_raw: Whether to save raw (uncompensated) recording (default=True).

        Returns:
            Dictionary with latency, correlation, levels, quality metrics, and file paths.
            For multi-channel, returns results per channel in 'channel_results' dict.

        Usage:
            # Single channel
            ${result}=    PLAY RECORD    input.wav    output.wav    play_channel=1    record_channel=1

            # Multi-channel with different formats
            ${result}=    PLAY RECORD    input.wav    output.wav    play_channel=12345678    record_channel=1357
            ${result}=    PLAY RECORD    input.wav    output.wav    play_channel=1,2,3,4    record_channel=1,3,5,7
        """
        driver = self._get_driver()
        try:
            # Auto-calibrate if needed
            if not self._is_calibrated:
                logger.console("No calibration found. Running auto-calibration...")
                self.calibrate()

            # Normalize channels to lists - supports multiple input formats
            play_channels = self._parse_channels(play_channel)
            record_channels = self._parse_channels(record_channel)
            is_multi_channel = len(play_channels) > 1 or len(record_channels) > 1

            logger.console("=" * 60)
            logger.console("PLAY RECORD")
            logger.console("=" * 60)
            logger.console(f"Input: {input_file}")
            logger.console(f"Output: {output_file}")
            logger.console(f"Play Channel(s): {play_channels}")
            logger.console(f"Record Channel(s): {record_channels}")
            logger.console(f"Iterations: {iterations}")

            # Read input file
            input_sr, input_data = wavfile.read(input_file)

            # Get file channel count
            if len(input_data.shape) > 1:
                file_channels = input_data.shape[1]
            else:
                file_channels = 1

            logger.console(f"Input file: {file_channels} channel(s), {input_sr} Hz")

            # Convert to float32
            if input_data.dtype == np.int16:
                input_float = input_data.astype(np.float32) / 32768.0
            elif input_data.dtype == np.int32:
                input_float = input_data.astype(np.float32) / 2147483648.0
            else:
                input_float = input_data.astype(np.float32)

            # Prepare play data for all play channels
            num_samples = input_float.shape[0] if len(input_float.shape) == 1 else input_float.shape[0]

            if is_multi_channel:
                # Multi-channel: prepare data for all play channels
                max_play_ch = max(play_channels)
                play_data = np.zeros((num_samples, max_play_ch), dtype=np.float32)

                if len(input_float.shape) == 1:
                    # Mono input - copy to all play channels
                    for ch in play_channels:
                        play_data[:, ch - 1] = input_float
                else:
                    # Multi-channel input - map channels
                    for ch in play_channels:
                        src_idx = (ch - 1) % file_channels
                        play_data[:, ch - 1] = input_float[:, src_idx]

                reference = play_data  # For multi-channel, reference is the full play data
            else:
                # Single channel mode (original behavior)
                if len(input_float.shape) > 1:
                    ch_idx = (play_channels[0] - 1) % file_channels
                    reference = input_float[:, ch_idx]
                else:
                    reference = input_float
                play_data = reference

            # Get calibration gains for record channels
            gains_db = {ch: self._calibrated_gains.get(ch, 0.0) for ch in record_channels}
            logger.console(f"Calibration gains: {gains_db}")

            # Play and record
            logger.console("-" * 60)
            logger.console("Playing and recording...")

            if is_multi_channel:
                recorded = driver.raw_play_record(play_data, channel=record_channels, sample_rate=input_sr)
            else:
                recorded = driver.raw_play_record(reference, channel=play_channels[0], sample_rate=input_sr)

            # Multi-channel handling
            if is_multi_channel:
                # Analyze each recorded channel
                channel_results = {}

                for i, rec_ch in enumerate(record_channels):
                    # Get recorded data for this channel
                    if len(recorded.shape) == 1:
                        rec_data = recorded
                    else:
                        rec_data = recorded[:, i]

                    # Get reference for this channel (from input file)
                    if len(input_float.shape) > 1:
                        ref_idx = (rec_ch - 1) % file_channels
                        ref_data = input_float[:, ref_idx]
                    else:
                        ref_data = input_float

                    # Measure metrics for this channel
                    lat_result = self._measure_latency_raw(ref_data, rec_data, input_sr)
                    output_level = self._calculate_rms_dbfs(rec_data)
                    input_level = self._calculate_rms_dbfs(ref_data)

                    # THD and SNR
                    thd_result = self._calculate_thd(rec_data, TEST_FREQUENCY, input_sr)
                    snr_db = self._calculate_snr(rec_data, TEST_FREQUENCY, input_sr)

                    # Apply calibration gain
                    gain_db = gains_db.get(rec_ch, 0.0)
                    if gain_db != 0.0:
                        gain_linear = 10.0 ** (gain_db / 20.0)
                        rec_data_cal = rec_data * gain_linear
                        output_level_cal = self._calculate_rms_dbfs(rec_data_cal)
                    else:
                        output_level_cal = output_level

                    channel_results[rec_ch] = {
                        'latency_ms': lat_result['latency_ms'],
                        'correlation': lat_result['correlation'],
                        'input_level_dbfs': input_level,
                        'output_level_raw_dbfs': output_level,
                        'output_level_calibrated_dbfs': output_level_cal,
                        'gain_applied_db': gain_db,
                        'thd_percent': thd_result['thd_percent'],
                        'snr_db': snr_db,
                        'phase_inverted': lat_result['phase_inverted']
                    }

                    logger.console(f"\nChannel {rec_ch}:")
                    logger.console(f"  Latency: {lat_result['latency_ms']:.3f} ms")
                    logger.console(f"  Correlation: {lat_result['correlation']:.4f}")
                    logger.console(f"  Output (RAW): {output_level:.2f} dBFS")
                    logger.console(f"  THD: {thd_result['thd_percent']:.4f} %")
                    logger.console(f"  SNR: {snr_db:.1f} dB")

                # Save multi-channel recording
                os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
                rec_16bit = np.int16(np.clip(recorded, -1.0, 1.0) * 32767)
                wavfile.write(output_file, input_sr, rec_16bit)
                logger.console(f"\nSaved: {output_file}")
                logger.console("=" * 60)

                return {
                    'input_file': input_file,
                    'output_file': output_file,
                    'play_channels': play_channels,
                    'record_channels': record_channels,
                    'sample_rate': input_sr,
                    'channel_results': channel_results
                }

            # Single-channel logic (original behavior)
            gain_db = gains_db.get(record_channels[0], 0.0)

            # Measure latency
            latency_result = self._measure_latency_raw(reference, recorded, input_sr)
            latencies_ms = [latency_result['latency_ms']]
            latencies_samples = [latency_result['lag_samples']]
            correlations = [latency_result['correlation']]

            # Calculate output level
            output_level = self._calculate_rms_dbfs(recorded)
            output_levels_raw = [output_level]

            # Artifact detection
            glitch_counts = []
            silence_counts = []
            thd_values = []
            snr_values = []

            if detect_artifacts:
                glitch_result = self._detect_glitches(recorded, input_sr)
                silence_result = self._detect_silence(recorded, input_sr)
                glitch_counts.append(glitch_result['glitch_count'])
                silence_counts.append(silence_result['silence_count'])

                thd_result = self._calculate_thd(recorded, TEST_FREQUENCY, input_sr)
                snr_db = self._calculate_snr(recorded, TEST_FREQUENCY, input_sr)
                thd_values.append(thd_result['thd_percent'])
                snr_values.append(snr_db)

            all_recordings = [recorded]

            # Calculate statistics
            input_level = self._calculate_rms_dbfs(reference)

            if iterations > 1:
                latency_ms_mean = float(np.mean(latencies_ms))
                latency_ms_std = float(np.std(latencies_ms))
                latency_samples_mean = int(np.mean(latencies_samples))
                correlation_mean = float(np.mean(correlations))
                correlation_std = float(np.std(correlations))
                output_level_raw_mean = float(np.mean(output_levels_raw))
            else:
                latency_ms_mean = latencies_ms[0]
                latency_ms_std = 0.0
                latency_samples_mean = latencies_samples[0]
                correlation_mean = correlations[0]
                correlation_std = 0.0
                output_level_raw_mean = output_levels_raw[0]

            logger.console(f"\nLatency: {latency_ms_mean:.3f} ms" +
                          (f" ± {latency_ms_std:.3f}" if iterations > 1 else "") +
                          f" ({latency_samples_mean} samples)")
            logger.console(f"Correlation: {correlation_mean:.4f}" +
                          (f" ± {correlation_std:.4f}" if iterations > 1 else ""))

            # Apply calibration gain compensation (negate to compensate for path loss)
            if gain_db != 0.0:
                gain_linear = 10.0 ** (-gain_db / 20.0)
                recorded_with_gain = recorded * gain_linear
                output_level_with_gain = self._calculate_rms_dbfs(recorded_with_gain)
            else:
                recorded_with_gain = recorded
                output_level_with_gain = output_level_raw_mean

            logger.console(f"Input level: {input_level:.2f} dBFS")
            logger.console(f"Output level (raw): {output_level_raw_mean:.2f} dBFS")
            logger.console(f"Output level (with gain): {output_level_with_gain:.2f} dBFS")

            # Save recordings
            os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)

            # Save compensated recording
            rec_16bit = np.int16(np.clip(recorded_with_gain, -1.0, 1.0) * 32767)
            wavfile.write(output_file, input_sr, rec_16bit)
            logger.console(f"Saved (compensated): {output_file}")

            # Save raw recording if requested
            raw_output_file = None
            if save_raw:
                base, ext = os.path.splitext(output_file)
                raw_output_file = f"{base}_raw{ext}"
                raw_16bit = np.int16(np.clip(recorded, -1.0, 1.0) * 32767)
                wavfile.write(raw_output_file, input_sr, raw_16bit)
                logger.console(f"Saved (raw): {raw_output_file}")

            logger.console("=" * 60)

            # Build result dictionary
            result = {
                'input_file': input_file,
                'output_file': output_file,
                'output_file_raw': raw_output_file,
                'record_file': output_file,
                'play_file': input_file,
                'play_channel': play_channel,
                'record_channel': record_channel,
                'iterations': iterations,
                'latency_samples': latency_samples_mean,
                'latency_ms': latency_ms_mean,
                'latency_ms_mean': latency_ms_mean,
                'latency_ms_std': latency_ms_std,
                'correlation': correlation_mean,
                'correlation_mean': correlation_mean,
                'correlation_std': correlation_std,
                'phase_inverted': latency_result['phase_inverted'],
                'phase_degrees': latency_result['phase_degrees'],
                'input_level_dbfs': input_level,
                'output_level_raw_dbfs': output_level_raw_mean,
                'output_level_with_gain_dbfs': output_level_with_gain,
                'gain_applied_db': gain_db,
                'sample_rate': input_sr
            }

            # Add artifact detection results
            if detect_artifacts:
                result['glitch_count'] = int(np.sum(glitch_counts))
                result['silence_count'] = int(np.sum(silence_counts))
                result['thd_percent'] = float(np.mean(thd_values)) if thd_values else 0.0
                result['snr_db'] = float(np.mean(snr_values)) if snr_values else 0.0

                if detect_artifacts and (result['glitch_count'] > 0 or result['silence_count'] > 0):
                    logger.console(f"WARNING: Detected {result['glitch_count']} glitches, {result['silence_count']} silence gaps")

            return result
        finally:
            self._ensure_oc_released()

    @keyword("PLAY RECORD WITH CALIBRATION")
    def play_record_with_calibration(self,
                                     play_file: str,
                                     record_file: str,
                                     play_channel: int = 1,
                                     record_channel: int = 1,
                                     apply_gain: bool = True) -> Dict[str, Any]:
        """
        Play audio file and record with calibration gain applied.

        This is an alias for PLAY RECORD for Robot Framework compatibility.
        Always applies calibration gain (apply_gain is ignored).

        Args:
            play_file: Path to input WAV file.
            record_file: Path to save recorded WAV file.
            play_channel: Channel to play on (1-8).
            record_channel: Channel to record from (1-8).
            apply_gain: Whether to apply calibration gain (ignored, always True).

        Returns:
            Dictionary with latency, correlation, levels, and file paths.

        Usage:
            ${result}=    PLAY RECORD WITH CALIBRATION
            ...           play_file=input.wav    record_file=output.wav
            ...           play_channel=1    record_channel=1    apply_gain=${TRUE}
        """
        # apply_gain is ignored - always apply calibration
        return self.play_record(
            input_file=play_file,
            output_file=record_file,
            play_channel=play_channel,
            record_channel=record_channel
        )

    # -------------------------------------------------------------------------
    # Test Signal Resources
    # -------------------------------------------------------------------------

    @keyword("GET SINE TONE FILE")
    def get_sine_tone_file(self, channels: str = "mono") -> str:
        """
        Get path to sine tone test file from ASTRA resources.

        The sine tone files are 2kHz @ -26dBFS, 30 seconds duration.
        Always use these pre-generated files instead of generating new ones.

        Args:
            channels: "mono", "stereo", or "8ch" (default: "mono")

        Returns:
            Path to the sine tone WAV file.

        Usage:
            ${tone_file}=    GET SINE TONE FILE
            ${tone_file}=    GET SINE TONE FILE    channels=8ch
        """
        resources = get_resources_path()

        if channels == "stereo":
            filename = "sine_2kHz_-26dBFS_30sec_stereo.wav"
        elif channels == "8ch":
            filename = "sine_2kHz_-26dBFS_30sec_8ch.wav"
        else:
            filename = "sine_2kHz_-26dBFS_30sec_mono.wav"

        tone_path = resources / 'test_signals' / filename

        if not tone_path.exists():
            _write_default_sine_tone(
                tone_path, channels={"stereo": 2, "8ch": 8}.get(channels, 1))

        logger.console(f"Sine tone file: {tone_path}")
        return str(tone_path)

    @keyword("GENERATE TONE BURST FILE")
    def generate_tone_burst_file(self,
                                 frequency: float = 1000.0,
                                 burst_duration_ms: float = 50.0,
                                 silence_duration_ms: float = 200.0,
                                 num_bursts: int = 40,
                                 level_dbfs: float = -26.0,
                                 output_path: Optional[str] = None) -> str:
        """
        Generate tone burst signal file for precise latency measurement.

        Creates short tone bursts separated by silence. The edges of each burst
        provide clear timing references for latency measurement, more accurate
        than continuous sine waves.

        Default configuration generates ~10 second signal (40 bursts x 250ms each).

        Args:
            frequency: Tone frequency in Hz (default: 1000).
            burst_duration_ms: Duration of each tone burst in ms (default: 50).
            silence_duration_ms: Duration of silence between bursts in ms (default: 200).
            num_bursts: Number of tone bursts to generate (default: 40, ~10 sec total).
            level_dbfs: Level of tone in dBFS (default: -26).
            output_path: Optional output path. If not specified, saves to resources.

        Returns:
            Path to the generated tone burst WAV file.

        Usage:
            ${burst_file}=    GENERATE TONE BURST FILE
            ${burst_file}=    GENERATE TONE BURST FILE    frequency=1000    num_bursts=40
        """
        # Generate tone burst
        tone_burst = self._generate_tone_burst(
            sample_rate=self._sample_rate,
            frequency=frequency,
            burst_duration_ms=burst_duration_ms,
            silence_duration_ms=silence_duration_ms,
            num_bursts=num_bursts,
            level_dbfs=level_dbfs
        )

        # Determine output path
        if output_path:
            out_path = Path(output_path)
        else:
            resources = get_resources_path()
            filename = f"tone_burst_{int(frequency)}Hz_{int(burst_duration_ms)}ms_{int(silence_duration_ms)}ms_{num_bursts}bursts.wav"
            out_path = resources / 'test_signals' / filename

        # Ensure directory exists
        out_path.parent.mkdir(parents=True, exist_ok=True)

        # Save as 16-bit WAV
        burst_16bit = np.int16(np.clip(tone_burst, -1.0, 1.0) * 32767)
        wavfile.write(str(out_path), self._sample_rate, burst_16bit)

        duration_sec = len(tone_burst) / self._sample_rate
        logger.console(f"Generated tone burst file: {out_path}")
        logger.console(f"  Frequency: {frequency} Hz")
        logger.console(f"  Bursts: {num_bursts} x {burst_duration_ms}ms")
        logger.console(f"  Silence: {silence_duration_ms}ms between bursts")
        logger.console(f"  Duration: {duration_sec:.2f} seconds")

        return str(out_path)

    @keyword("GENERATE SINE TONE FILE")
    def generate_sine_tone_file(self,
                                frequency: float = 2000.0,
                                duration_sec: float = 30.0,
                                level_dbfs: float = -26.0,
                                channels: int = 1,
                                output_path: Optional[str] = None) -> str:
        """
        Generate continuous sine tone file at the configured sample rate.

        Creates a sine tone at the current sample rate (48kHz, 96kHz, etc.).
        Use this instead of pre-generated files when sample rate varies.

        Args:
            frequency: Tone frequency in Hz (default: 2000).
            duration_sec: Duration in seconds (default: 30).
            level_dbfs: Level of tone in dBFS (default: -26).
            channels: Number of channels (default: 1 for mono).
            output_path: Optional output path. If not specified, saves to resources.

        Returns:
            Path to the generated sine tone WAV file.

        Usage:
            ${sine_file}=    GENERATE SINE TONE FILE
            ${sine_file}=    GENERATE SINE TONE FILE    frequency=1000    duration_sec=10
        """
        # Generate sine tone
        num_samples = int(self._sample_rate * duration_sec)
        t = np.arange(num_samples) / self._sample_rate
        amplitude = 10 ** (level_dbfs / 20)
        sine_tone = amplitude * np.sin(2 * np.pi * frequency * t)

        # Handle multi-channel
        if channels > 1:
            sine_tone = np.tile(sine_tone.reshape(-1, 1), (1, channels))

        # Determine output path
        if output_path:
            out_path = Path(output_path)
        else:
            resources = get_resources_path()
            ch_str = "mono" if channels == 1 else f"{channels}ch"
            filename = f"sine_{int(frequency)}Hz_{int(level_dbfs)}dBFS_{int(duration_sec)}sec_{ch_str}_{self._sample_rate}Hz.wav"
            out_path = resources / 'test_signals' / filename

        # Ensure directory exists
        out_path.parent.mkdir(parents=True, exist_ok=True)

        # Save as 16-bit WAV
        sine_16bit = np.int16(np.clip(sine_tone, -1.0, 1.0) * 32767)
        wavfile.write(str(out_path), self._sample_rate, sine_16bit)

        logger.console(f"Generated sine tone file: {out_path}")
        logger.console(f"  Frequency: {frequency} Hz")
        logger.console(f"  Duration: {duration_sec} seconds")
        logger.console(f"  Level: {level_dbfs} dBFS")
        logger.console(f"  Sample Rate: {self._sample_rate} Hz")

        return str(out_path)

    @keyword("GET AUDIO QUALITY")
    def get_audio_quality(self, audio_file: str,
                          fundamental_freq: float = TEST_FREQUENCY) -> Dict[str, Any]:
        """
        Analyze audio file for quality metrics (glitches, silence, THD, SNR).

        Args:
            audio_file: Path to WAV file to analyze.
            fundamental_freq: Expected fundamental frequency for THD/SNR (default: 2000 Hz).

        Returns:
            Dictionary with glitch_count, silence_count, thd_percent, snr_db.

        Usage:
            ${quality}=    GET AUDIO QUALITY    recorded.wav
            Log    Glitches: ${quality['glitch_count']}
            Log    THD: ${quality['thd_percent']}%
        """
        # Read audio file
        sr, data = wavfile.read(audio_file)

        # Convert to float
        if data.dtype == np.int16:
            data_float = data.astype(np.float32) / 32768.0
        elif data.dtype == np.int32:
            data_float = data.astype(np.float32) / 2147483648.0
        else:
            data_float = data.astype(np.float32)

        # Handle multi-channel (use first channel)
        if len(data_float.shape) > 1:
            data_float = data_float[:, 0]

        # Run quality analysis
        glitch_result = self._detect_glitches(data_float, sr)
        silence_result = self._detect_silence(data_float, sr)
        thd_result = self._calculate_thd(data_float, fundamental_freq, sr)
        snr_db = self._calculate_snr(data_float, fundamental_freq, sr)
        rms_level = self._calculate_rms_dbfs(data_float)

        logger.console(f"Audio Quality Analysis: {audio_file}")
        logger.console(f"  RMS Level: {rms_level:.2f} dBFS")
        logger.console(f"  Glitches: {glitch_result['glitch_count']}")
        logger.console(f"  Silence Gaps: {silence_result['silence_count']}")
        logger.console(f"  THD: {thd_result['thd_percent']:.4f}%")
        logger.console(f"  SNR: {snr_db:.1f} dB")

        return {
            'audio_file': audio_file,
            'sample_rate': sr,
            'duration_sec': len(data_float) / sr,
            'rms_level_dbfs': rms_level,
            'glitch_count': glitch_result['glitch_count'],
            'glitch_positions': glitch_result['positions'],
            'silence_count': silence_result['silence_count'],
            'silence_positions': silence_result['positions'],
            'total_silence_ms': silence_result['total_silence_ms'],
            'thd_percent': thd_result['thd_percent'],
            'thd_harmonics': thd_result['harmonics'],
            'snr_db': snr_db,
            'fundamental_freq_hz': thd_result['fundamental_freq_hz']
        }

    @keyword("CALIBRATE OCTACAPTURE BASELINE")
    def calibrate_octacapture_baseline(self,
                                       iterations: int = 5,
                                       channels: Optional[List[int]] = None,
                                       output_file: Optional[str] = None) -> Dict[str, Any]:
        """
        Perform full baseline calibration of OctaCapture for external equipment validation.

        Uses two-signal methodology:
        1. Tone burst (10 sec) → Precise latency measurement (unambiguous edges)
        2. Continuous sine (30 sec) → Gain, THD, SNR, phase measurement (stable FFT)

        Runs loopback test on all specified channels with multiple iterations to
        establish statistical baseline (mean ± std) for all measurements.

        Args:
            iterations: Number of iterations per channel (default: 5).
            channels: List of channels to calibrate (default: all 8).
            output_file: Path to save the baseline JSON (default: resources/calibration/).

        Returns:
            Dictionary with baseline calibration for all channels.

        Usage:
            ${baseline}=    CALIBRATE OCTACAPTURE BASELINE    iterations=5
            Log    Channel 1 Latency: ${baseline['channels']['1']['latency_ms_mean']} ms
        """
        driver = self._get_driver()

        if channels is None:
            channels = list(range(1, NUM_CHANNELS + 1))

        logger.console("=" * 60)
        logger.console("OCTACAPTURE BASELINE CALIBRATION")
        logger.console("=" * 60)
        logger.console(f"Channels: {channels}")
        logger.console(f"Iterations per channel: {iterations}")
        logger.console(f"Method: Two-signal validation")
        logger.console(f"  - Tone burst (10 sec) → Latency")
        logger.console(f"  - Continuous sine (30 sec) → Gain, THD, SNR, Phase")

        # Generate/get both test signals
        logger.console("\nPreparing test signals...")

        # Signal 1: Tone burst for latency
        burst_file = self.generate_tone_burst_file(
            frequency=1000.0,
            burst_duration_ms=50.0,
            silence_duration_ms=200.0,
            num_bursts=40,  # ~10 seconds
            level_dbfs=-26.0
        )
        burst_sr, burst_data = wavfile.read(burst_file)
        if burst_data.dtype == np.int16:
            burst_ref = burst_data.astype(np.float32) / 32768.0
        elif burst_data.dtype == np.int32:
            burst_ref = burst_data.astype(np.float32) / 2147483648.0
        else:
            burst_ref = burst_data.astype(np.float32)
        if len(burst_ref.shape) > 1:
            burst_ref = burst_ref[:, 0]

        # Signal 2: Continuous sine for quality measurements (at configured sample rate)
        sine_file = self.generate_sine_tone_file(frequency=TEST_FREQUENCY, duration_sec=30.0)
        sine_sr, sine_data = wavfile.read(sine_file)
        if sine_data.dtype == np.int16:
            sine_ref = sine_data.astype(np.float32) / 32768.0
        elif sine_data.dtype == np.int32:
            sine_ref = sine_data.astype(np.float32) / 2147483648.0
        else:
            sine_ref = sine_data.astype(np.float32)
        if len(sine_ref.shape) > 1:
            sine_ref = sine_ref[:, 0]

        logger.console(f"  Tone burst: {len(burst_ref)/burst_sr:.1f} sec @ {burst_sr} Hz")
        logger.console(f"  Continuous sine: {len(sine_ref)/sine_sr:.1f} sec @ {sine_sr} Hz")

        calibration_data = {
            'device': 'OCTA-CAPTURE',
            'calibration_date': datetime.now().strftime('%Y-%m-%d'),
            'calibration_timestamp': datetime.now().isoformat(),
            'sample_rate': self._sample_rate,
            'blocksize': self._blocksize,
            'mode': 'loopback',
            'iterations': iterations,
            'method': 'two_signal',
            'test_signals': {
                'latency': {
                    'file': burst_file,
                    'type': 'tone_burst',
                    'frequency_hz': 1000.0,
                    'level_dbfs': -26.0,
                    'duration_sec': len(burst_ref) / burst_sr
                },
                'quality': {
                    'file': sine_file,
                    'type': 'continuous_sine',
                    'frequency_hz': TEST_FREQUENCY,
                    'level_dbfs': TEST_LEVEL_DBFS,
                    'duration_sec': len(sine_ref) / sine_sr
                }
            },
            'channels': {}
        }

        self._calibrated_gains = {}
        self._calibrated_latencies = {}

        for ch in channels:
            logger.console(f"\n{'='*60}")
            logger.console(f"Channel {ch}")
            logger.console("=" * 60)

            # ─────────────────────────────────────────────────────────
            # PHASE 1: Latency measurement with tone burst
            # ─────────────────────────────────────────────────────────
            logger.console(f"\n[Phase 1] Latency measurement (tone burst)...")

            latencies_ms = []
            latencies_samples = []
            burst_correlations = []
            burst_glitch_counts = []
            burst_silence_counts = []

            for iteration in range(iterations):
                logger.console(f"  Iteration {iteration + 1}/{iterations}...", newline=False)

                try:
                    recorded = driver.raw_play_record(burst_ref, channel=ch, sample_rate=burst_sr)

                    latency_result = self._measure_latency_raw(burst_ref, recorded, burst_sr)
                    latencies_ms.append(latency_result['latency_ms'])
                    latencies_samples.append(latency_result['lag_samples'])
                    burst_correlations.append(latency_result['correlation'])

                    # Artifact detection on burst signal
                    glitch_result = self._detect_glitches(recorded, burst_sr)
                    silence_result = self._detect_silence(recorded, burst_sr, min_duration_ms=5)
                    burst_glitch_counts.append(glitch_result['glitch_count'])
                    # Don't count expected silence gaps, only unexpected ones
                    burst_silence_counts.append(max(0, silence_result['silence_count'] - 41))  # 41 expected gaps

                    logger.console(f" {latency_result['latency_ms']:.3f} ms")

                except Exception as e:
                    logger.console(f" FAILED: {e}")

            # ─────────────────────────────────────────────────────────
            # PHASE 2: Quality measurement with continuous sine
            # ─────────────────────────────────────────────────────────
            logger.console(f"\n[Phase 2] Quality measurement (continuous sine)...")

            output_levels = []
            thd_values = []
            snr_values = []
            sine_correlations = []
            sine_glitch_counts = []
            sine_silence_counts = []
            phase_results = []

            for iteration in range(iterations):
                logger.console(f"  Iteration {iteration + 1}/{iterations}...", newline=False)

                try:
                    recorded = driver.raw_play_record(sine_ref, channel=ch, sample_rate=sine_sr)

                    # Level measurement
                    output_level = self._calculate_rms_dbfs(recorded)
                    output_levels.append(output_level)

                    # Phase detection via correlation sign
                    phase_result = self._measure_latency_raw(sine_ref, recorded, sine_sr)
                    sine_correlations.append(phase_result['correlation'])
                    phase_results.append(phase_result['phase_degrees'])

                    # THD and SNR (need continuous signal for accurate FFT)
                    thd_result = self._calculate_thd(recorded, TEST_FREQUENCY, sine_sr)
                    snr_db = self._calculate_snr(recorded, TEST_FREQUENCY, sine_sr)
                    thd_values.append(thd_result['thd_percent'])
                    snr_values.append(snr_db)

                    # Artifact detection
                    glitch_result = self._detect_glitches(recorded, sine_sr)
                    silence_result = self._detect_silence(recorded, sine_sr)
                    sine_glitch_counts.append(glitch_result['glitch_count'])
                    sine_silence_counts.append(silence_result['silence_count'])

                    logger.console(f" THD: {thd_result['thd_percent']:.4f}%, SNR: {snr_db:.1f} dB")

                except Exception as e:
                    logger.console(f" FAILED: {e}")

            # ─────────────────────────────────────────────────────────
            # Combine results
            # ─────────────────────────────────────────────────────────
            if latencies_ms and output_levels:
                input_level = self._calculate_rms_dbfs(sine_ref)
                expected_rms = TEST_LEVEL_DBFS - SINE_CREST_FACTOR_DB
                path_loss = expected_rms - np.mean(output_levels)
                gain_db = path_loss + ASIO_OFFSET_DB

                # Determine phase (majority vote)
                phase_deg = 180.0 if np.mean(phase_results) > 90 else 0.0

                channel_result = {
                    # Latency (from tone burst)
                    'latency_ms_mean': round(float(np.mean(latencies_ms)), 3),
                    'latency_ms_std': round(float(np.std(latencies_ms)), 3),
                    'latency_samples': int(np.mean(latencies_samples)),
                    'latency_correlation': round(float(np.mean(burst_correlations)), 4),

                    # Gain (from continuous sine)
                    'gain_db': round(float(gain_db), 2),
                    'path_loss_db': round(float(path_loss), 2),
                    'input_level_dbfs': round(input_level, 2),
                    'output_level_dbfs': round(float(np.mean(output_levels)), 2),

                    # Quality (from continuous sine)
                    'thd_percent': round(float(np.mean(thd_values)), 4),
                    'thd_std': round(float(np.std(thd_values)), 4),
                    'snr_db': round(float(np.mean(snr_values)), 1),
                    'snr_std': round(float(np.std(snr_values)), 1),

                    # Phase (from continuous sine correlation sign)
                    'phase_degrees': phase_deg,
                    'phase_correlation': round(float(np.mean(sine_correlations)), 4),

                    # Artifacts (combined from both signals)
                    'glitch_count': int(np.sum(burst_glitch_counts) + np.sum(sine_glitch_counts)),
                    'silence_count': int(np.sum(burst_silence_counts) + np.sum(sine_silence_counts)),

                    'status': 'success'
                }

                self._calibrated_gains[ch] = gain_db
                self._calibrated_latencies[ch] = np.mean(latencies_ms)

                logger.console(f"\n  Channel {ch} Summary:")
                logger.console(f"    Latency: {channel_result['latency_ms_mean']:.3f} ± {channel_result['latency_ms_std']:.3f} ms (from burst)")
                logger.console(f"    Gain: {channel_result['gain_db']:.2f} dB (from sine)")
                logger.console(f"    THD: {channel_result['thd_percent']:.4f}% (from sine)")
                logger.console(f"    SNR: {channel_result['snr_db']:.1f} dB (from sine)")
                logger.console(f"    Phase: {channel_result['phase_degrees']:.0f}° (from sine)")

                if channel_result['glitch_count'] > 0 or channel_result['silence_count'] > 0:
                    logger.console(f"    WARNING: {channel_result['glitch_count']} glitches, {channel_result['silence_count']} unexpected gaps")

            else:
                channel_result = {
                    'gain_db': 0.0,
                    'latency_ms_mean': 0.0,
                    'latency_ms_std': 0.0,
                    'latency_samples': 0,
                    'status': 'failed'
                }
                self._calibrated_gains[ch] = 0.0
                self._calibrated_latencies[ch] = 0.0

            calibration_data['channels'][str(ch)] = channel_result

        # Save calibration
        if output_file:
            cal_path = Path(output_file)
        else:
            resources = get_resources_path()
            cal_path = resources / 'calibration' / 'octacapture_calibration.json'

        cal_path.parent.mkdir(parents=True, exist_ok=True)
        with open(cal_path, 'w') as f:
            json.dump(calibration_data, f, indent=4)

        # Also save to AppData for runtime use
        self._save_calibration({
            'timestamp': calibration_data['calibration_timestamp'],
            'channels': [
                {
                    'channel': int(ch),
                    'gain_db': data.get('gain_db', 0.0),
                    'latency_ms': data.get('latency_ms_mean', 0.0),
                    'latency_samples': data.get('latency_samples', 0),
                    'correlation': data.get('latency_correlation', 0.0),
                    'path_loss_db': data.get('path_loss_db', 0.0)
                }
                for ch, data in calibration_data['channels'].items()
            ]
        })

        self._is_calibrated = True

        logger.console("\n" + "=" * 60)
        logger.console("BASELINE CALIBRATION COMPLETE")
        logger.console(f"Saved: {cal_path}")
        logger.console("=" * 60)

        return calibration_data

    @keyword("VALIDATE EXTERNAL EQUIPMENT")
    def validate_external_equipment(self,
                                    channel: int = 2,
                                    iterations: int = 5,
                                    equipment_name: str = "External Equipment",
                                    baseline_file: Optional[str] = None) -> Dict[str, Any]:
        """
        Validate external equipment by comparing against OctaCapture baseline.

        Signal path: OctaCapture Output → External Input → External Output → OctaCapture Input

        Uses two-signal methodology:
        1. Tone burst → Latency measurement
        2. Continuous sine → Gain, THD, SNR, phase measurement

        Subtracts OctaCapture's own characteristics from measurements to report
        the external equipment's actual performance.

        Args:
            channel: Channel to use for testing (default: 2).
            iterations: Number of test iterations (default: 5).
            equipment_name: Name of equipment being tested (for reporting).
            baseline_file: Path to baseline calibration JSON (default: auto-detect).

        Returns:
            Dictionary with external equipment performance metrics.

        Usage:
            ${result}=    VALIDATE EXTERNAL EQUIPMENT    channel=2    iterations=5
            ...           equipment_name=Mixer Channel 1
            Log    Equipment Gain: ${result['equipment_gain_db']} dB
            Log    Equipment Latency: ${result['equipment_latency_ms']} ms
        """
        driver = self._get_driver()

        # Load baseline calibration
        if baseline_file:
            baseline_path = Path(baseline_file)
        else:
            resources = get_resources_path()
            baseline_path = resources / 'calibration' / 'octacapture_calibration.json'

        if not baseline_path.exists():
            logger.console("No baseline calibration found. Running baseline calibration first...")
            self.calibrate_octacapture_baseline(iterations=iterations, channels=[channel])

        with open(baseline_path, 'r') as f:
            baseline = json.load(f)

        ch_key = str(channel)
        if ch_key not in baseline.get('channels', {}):
            raise ValueError(f"Channel {channel} not found in baseline calibration")

        baseline_ch = baseline['channels'][ch_key]

        logger.console("=" * 60)
        logger.console(f"EXTERNAL EQUIPMENT VALIDATION: {equipment_name}")
        logger.console("=" * 60)
        logger.console(f"Channel: {channel}")
        logger.console(f"Iterations: {iterations}")
        logger.console(f"Method: Two-signal validation")
        logger.console(f"Baseline file: {baseline_path}")
        logger.console(f"\nBaseline (OctaCapture loopback):")
        logger.console(f"  Latency: {baseline_ch.get('latency_ms_mean', 0):.3f} ms")
        logger.console(f"  Gain: {baseline_ch.get('gain_db', 0):.2f} dB")
        logger.console(f"  THD: {baseline_ch.get('thd_percent', 0):.4f}%")

        # Prepare both test signals
        logger.console("\nPreparing test signals...")

        # Signal 1: Tone burst for latency
        burst_file = self.generate_tone_burst_file(
            frequency=1000.0,
            burst_duration_ms=50.0,
            silence_duration_ms=200.0,
            num_bursts=40,
            level_dbfs=-26.0
        )
        burst_sr, burst_data = wavfile.read(burst_file)
        if burst_data.dtype == np.int16:
            burst_ref = burst_data.astype(np.float32) / 32768.0
        elif burst_data.dtype == np.int32:
            burst_ref = burst_data.astype(np.float32) / 2147483648.0
        else:
            burst_ref = burst_data.astype(np.float32)
        if len(burst_ref.shape) > 1:
            burst_ref = burst_ref[:, 0]

        # Signal 2: Continuous sine for quality (at configured sample rate)
        sine_file = self.generate_sine_tone_file(frequency=TEST_FREQUENCY, duration_sec=30.0)
        sine_sr, sine_data = wavfile.read(sine_file)
        if sine_data.dtype == np.int16:
            sine_ref = sine_data.astype(np.float32) / 32768.0
        elif sine_data.dtype == np.int32:
            sine_ref = sine_data.astype(np.float32) / 2147483648.0
        else:
            sine_ref = sine_data.astype(np.float32)
        if len(sine_ref.shape) > 1:
            sine_ref = sine_ref[:, 0]

        # ─────────────────────────────────────────────────────────
        # PHASE 1: Latency measurement with tone burst
        # ─────────────────────────────────────────────────────────
        logger.console(f"\n[Phase 1] Latency measurement (tone burst, {iterations} iterations)...")

        latencies_ms = []
        burst_correlations = []
        burst_glitch_counts = []

        for iteration in range(iterations):
            logger.console(f"  Iteration {iteration + 1}/{iterations}...", newline=False)

            recorded = driver.raw_play_record(burst_ref, channel=channel, sample_rate=burst_sr)

            latency_result = self._measure_latency_raw(burst_ref, recorded, burst_sr)
            latencies_ms.append(latency_result['latency_ms'])
            burst_correlations.append(latency_result['correlation'])

            glitch_result = self._detect_glitches(recorded, burst_sr)
            burst_glitch_counts.append(glitch_result['glitch_count'])

            logger.console(f" {latency_result['latency_ms']:.3f} ms")

        # ─────────────────────────────────────────────────────────
        # PHASE 2: Quality measurement with continuous sine
        # ─────────────────────────────────────────────────────────
        logger.console(f"\n[Phase 2] Quality measurement (continuous sine, {iterations} iterations)...")

        output_levels = []
        thd_values = []
        snr_values = []
        phase_results = []
        sine_glitch_counts = []
        sine_silence_counts = []

        for iteration in range(iterations):
            logger.console(f"  Iteration {iteration + 1}/{iterations}...", newline=False)

            recorded = driver.raw_play_record(sine_ref, channel=channel, sample_rate=sine_sr)

            output_level = self._calculate_rms_dbfs(recorded)
            output_levels.append(output_level)

            # Phase from correlation sign
            phase_result = self._measure_latency_raw(sine_ref, recorded, sine_sr)
            phase_results.append(phase_result['phase_degrees'])

            thd_result = self._calculate_thd(recorded, TEST_FREQUENCY, sine_sr)
            snr_db = self._calculate_snr(recorded, TEST_FREQUENCY, sine_sr)
            thd_values.append(thd_result['thd_percent'])
            snr_values.append(snr_db)

            glitch_result = self._detect_glitches(recorded, sine_sr)
            silence_result = self._detect_silence(recorded, sine_sr)
            sine_glitch_counts.append(glitch_result['glitch_count'])
            sine_silence_counts.append(silence_result['silence_count'])

            logger.console(f" THD: {thd_result['thd_percent']:.4f}%, SNR: {snr_db:.1f} dB")

        # ─────────────────────────────────────────────────────────
        # Calculate results
        # ─────────────────────────────────────────────────────────
        total_latency_mean = float(np.mean(latencies_ms))
        total_latency_std = float(np.std(latencies_ms))
        total_burst_correlation = float(np.mean(burst_correlations))

        expected_rms = TEST_LEVEL_DBFS - SINE_CREST_FACTOR_DB
        total_path_loss = expected_rms - np.mean(output_levels)
        total_gain_db = float(total_path_loss + ASIO_OFFSET_DB)

        total_thd = float(np.mean(thd_values))
        total_thd_std = float(np.std(thd_values))
        total_snr = float(np.mean(snr_values))
        total_phase = 180.0 if np.mean(phase_results) > 90 else 0.0

        total_glitches = int(np.sum(burst_glitch_counts) + np.sum(sine_glitch_counts))
        total_silence = int(np.sum(sine_silence_counts))

        # Subtract baseline to get external equipment contribution
        baseline_latency = baseline_ch.get('latency_ms_mean', 0.0)
        baseline_gain = baseline_ch.get('gain_db', 0.0)
        baseline_thd = baseline_ch.get('thd_percent', 0.0)
        baseline_phase = baseline_ch.get('phase_degrees', 0.0)

        equipment_latency = total_latency_mean - baseline_latency
        equipment_gain = total_gain_db - baseline_gain
        equipment_thd_delta = total_thd - baseline_thd
        equipment_phase_shift = (total_phase - baseline_phase) % 360

        logger.console(f"\n" + "=" * 60)
        logger.console("RESULTS")
        logger.console("=" * 60)

        logger.console(f"\nTotal Path (OctaCapture + {equipment_name}):")
        logger.console(f"  Latency: {total_latency_mean:.3f} ± {total_latency_std:.3f} ms (from burst)")
        logger.console(f"  Gain: {total_gain_db:.2f} dB (from sine)")
        logger.console(f"  THD: {total_thd:.4f} ± {total_thd_std:.4f}% (from sine)")
        logger.console(f"  SNR: {total_snr:.1f} dB (from sine)")
        logger.console(f"  Phase: {total_phase:.0f}° (from sine)")
        logger.console(f"  Correlation: {total_burst_correlation:.4f} (from burst)")

        logger.console(f"\n{equipment_name} (after subtracting baseline):")
        logger.console(f"  Additional Latency: {equipment_latency:.3f} ms")
        logger.console(f"  Additional Gain: {equipment_gain:.2f} dB")
        logger.console(f"  THD Increase: {equipment_thd_delta:+.4f}%")
        logger.console(f"  Phase Shift: {equipment_phase_shift:.0f}°")

        if total_glitches > 0 or total_silence > 0:
            logger.console(f"\nWARNING: Artifacts detected!")
            logger.console(f"  Glitches: {total_glitches}")
            logger.console(f"  Silence gaps: {total_silence}")

        logger.console("=" * 60)

        return {
            'equipment_name': equipment_name,
            'channel': channel,
            'iterations': iterations,
            'method': 'two_signal',
            'baseline_file': str(baseline_path),

            # Total path measurements (from appropriate signal)
            'total_latency_ms_mean': round(total_latency_mean, 3),
            'total_latency_ms_std': round(total_latency_std, 3),
            'total_latency_correlation': round(total_burst_correlation, 4),
            'total_gain_db': round(total_gain_db, 2),
            'total_thd_percent': round(total_thd, 4),
            'total_thd_std': round(total_thd_std, 4),
            'total_snr_db': round(total_snr, 1),
            'total_phase_degrees': total_phase,
            'total_glitch_count': total_glitches,
            'total_silence_count': total_silence,

            # Baseline (OctaCapture only)
            'baseline_latency_ms': baseline_latency,
            'baseline_gain_db': baseline_gain,
            'baseline_thd_percent': baseline_thd,
            'baseline_phase_degrees': baseline_phase,

            # External equipment contribution (total - baseline)
            'equipment_latency_ms': round(equipment_latency, 3),
            'equipment_gain_db': round(equipment_gain, 2),
            'equipment_thd_delta_percent': round(equipment_thd_delta, 4),
            'equipment_phase_shift_degrees': equipment_phase_shift,

            # Pass/Fail indicators
            'artifacts_detected': total_glitches > 0 or total_silence > 0,
            'correlation_good': total_burst_correlation > 0.99,

            # Raw data
            'latency_measurements': latencies_ms,
            'thd_measurements': thd_values,
            'snr_measurements': snr_values
        }

    @keyword("GET VALIDATION THRESHOLDS")
    def get_validation_thresholds(self) -> Dict[str, Any]:
        """
        Get current validation thresholds for pass/fail criteria.

        Returns:
            Dictionary with all validation thresholds.

        Usage:
            ${thresholds}=    GET VALIDATION THRESHOLDS
            Log    Max THD: ${thresholds['thd_max_percent']}%
        """
        return dict(VALIDATION_THRESHOLDS)

    @keyword("SET VALIDATION THRESHOLD")
    def set_validation_threshold(self, parameter: str, value: float) -> Dict[str, Any]:
        """
        Set a validation threshold parameter.

        Args:
            parameter: Threshold parameter name (e.g., 'thd_max_percent').
            value: New threshold value.

        Returns:
            Updated thresholds dictionary.

        Usage:
            SET VALIDATION THRESHOLD    thd_max_percent    0.05
        """
        global VALIDATION_THRESHOLDS
        if parameter not in VALIDATION_THRESHOLDS:
            raise ValueError(f"Unknown threshold parameter: {parameter}. "
                           f"Valid parameters: {list(VALIDATION_THRESHOLDS.keys())}")
        VALIDATION_THRESHOLDS[parameter] = float(value)
        logger.console(f"Set {parameter} = {value}")
        return dict(VALIDATION_THRESHOLDS)


# =============================================================================
# Simple Measurement Keywords (User-Facing)
# =============================================================================

    # -------------------------------------------------------------------------
    # EE (End Equipment) Validation Keywords
    # Play+record through EE path, compare with OC baseline from JSON
    # -------------------------------------------------------------------------

    def _get_oc_baseline(self, channel: int) -> Dict[str, Any]:
        """Load OC baseline values for a channel from calibration JSON."""
        cal_file = get_calibration_file_path()
        baseline = {
            'play_gain_db': 0.0, 'record_gain_db': 0.0, 'total_gain_db': 0.0,
            'latency_ms': 0.0, 'latency_samples': 0, 'xcf': 0.0,
            'thd_percent': 0.0, 'snr_db': 0.0, 'glitch_count': 0, 'silence_count': 0,
            'is_calibrated': False
        }
        if cal_file.exists():
            try:
                with open(cal_file, 'r') as f:
                    data = json.load(f)
                ch_data = data.get('channels', {}).get(f'channel_{channel}', {})
                if ch_data:
                    baseline.update(ch_data)
                    baseline['is_calibrated'] = True
            except Exception:
                pass
        return baseline

    def _apply_oc_play_gain(self, signal: np.ndarray, channel: int) -> np.ndarray:
        """Apply OC play gain to signal for EE playback."""
        play_gain = self._calibrated_play_gains.get(channel, 0.0)
        if play_gain != 0.0:
            return np.clip(signal * (10.0 ** (play_gain / 20.0)), -1.0, 1.0)
        return signal

    # -------------------------------------------------------------------------
    # Multi-channel helpers (used by all MEASURE EE * keywords)
    # -------------------------------------------------------------------------

    def _build_multichannel_play(self, signal_mono: np.ndarray,
                                  channels: List[int]) -> np.ndarray:
        """Build (samples, len(channels)) play array with per-channel OC play gain.
        Column i corresponds to channels[i] — matches driver's indexed column layout."""
        num_samples = len(signal_mono)
        play_multi = np.zeros((num_samples, len(channels)), dtype=np.float32)
        for i, ch in enumerate(channels):
            play_multi[:, i] = self._apply_oc_play_gain(signal_mono, ch)
        return play_multi

    def _extract_ch_rec(self, recorded_multi: np.ndarray, ch: int,
                         ch_list: List[int]) -> np.ndarray:
        """Extract channel from (samples, len(ch_list)) recording.
        Driver returns columns in ch_list order: column i = ch_list[i]."""
        arr = np.asarray(recorded_multi)
        if arr.ndim > 1:
            idx = list(ch_list).index(ch)
            return arr[:, idx]
        return arr

    # -------------------------------------------------------------------------
    # EE Measurement Keywords
    # -------------------------------------------------------------------------

    @keyword("MEASURE EE LATENCY")
    def measure_ee_latency(self, channel = 2,
                           burst_file: Optional[str] = None,
                           iterations: int = 1,
                           apply_calibration: bool = True,
                           save_recordings: bool = True,
                           output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Measure End Equipment latency via play+record with burst tone.

        Plays burst tone through OC→EE→OC path, detects burst edge,
        and compares with OC baseline latency from calibration JSON.

        Args:
            channel: Channel to play/record on (default: 2).
            burst_file: Optional burst tone file. Generates one if not provided.
            iterations: Number of iterations (default: 1).
            apply_calibration: Subtract OC baseline latency to show EE delta (default: True).

        Returns:
            Dictionary with total_latency_ms, baseline_latency_ms, ee_latency_ms,
            latency_score, etc.

        Usage:
            ${result}=    MEASURE EE LATENCY    channel=2    iterations=5
            Log    EE Latency: ${result}[ee_latency_ms] ms
        """
        # Multi-channel dispatcher
        ch_list = self._parse_channels(channel)
        iterations = int(iterations)
        apply_calibration = self._parse_bool(apply_calibration)
        save_recordings = self._parse_bool(save_recordings)
        if len(ch_list) > 1:
            return self._measure_ee_latency_multi(
                ch_list, burst_file, iterations, apply_calibration, save_recordings, output_dir)
        channel = ch_list[0]

        driver = self._get_driver()
        baseline = self._get_oc_baseline(channel)
        saved_files = []

        # Get or generate burst tone
        if burst_file:
            burst_path = Path(burst_file)
            if not burst_path.exists():
                raise FileNotFoundError(f"Burst file not found: {burst_file}")
        else:
            burst_path = Path(self.generate_tone_burst_file(
                frequency=1000.0, burst_duration_ms=50.0,
                silence_duration_ms=200.0, num_bursts=40
            ))

        burst_sr, burst_float = self._read_tone_file(str(burst_path))
        if len(burst_float.shape) > 1:
            burst_float = burst_float[:, 0]

        # Apply OC play gain for proper signal level through EE
        burst_with_gain = self._apply_oc_play_gain(burst_float, channel)

        logger.console(f"\n[MEASURE EE LATENCY] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration}")
        logger.console(f"  OC baseline latency: {baseline.get('latency_ms', 0.0):.3f} ms")

        # Detect reference edge
        ref_edge = self._detect_burst_edge(burst_with_gain)
        expected_sample = ref_edge['detected_sample'] if ref_edge['success'] else 0

        latency_ms_list = []
        for i in range(iterations):
            recorded = driver.raw_play_record(burst_with_gain, channel=channel, sample_rate=burst_sr)
            if save_recordings:
                saved_files.append(self._save_recording(burst_with_gain, burst_sr, 'ee_latency_play', channel, i+1, output_dir))
                saved_files.append(self._save_recording(recorded, burst_sr, 'ee_latency_rec', channel, i+1, output_dir))
            rec_edge = self._detect_burst_edge(recorded, expected_start_sample=expected_sample)
            if rec_edge['success']:
                latency_ms_list.append(rec_edge['latency_ms'])
                if iterations > 1:
                    logger.console(f"  [{i+1}] Latency: {rec_edge['latency_ms']:.3f} ms")
            else:
                logger.console(f"  [{i+1}] FAILED: burst not detected")

        if not latency_ms_list:
            return {'channel': channel, 'total_latency_ms': 0.0, 'status': 'failed',
                    'error': 'No burst detected'}

        lat_clean, rejected = self._reject_outliers(latency_ms_list)
        if rejected:
            logger.console(f"  Outliers rejected: {[i+1 for i in rejected]}")

        total_latency_ms = float(np.mean(lat_clean))
        latency_std = float(np.std(lat_clean)) if len(lat_clean) > 1 else 0.0
        total_latency_samples = int(round(total_latency_ms * self._sample_rate / 1000.0))

        baseline_latency_ms = baseline.get('latency_ms', 0.0)
        ee_latency_ms = total_latency_ms - baseline_latency_ms if apply_calibration else 0.0
        ee_latency_samples = total_latency_samples - baseline.get('latency_samples', 0) if apply_calibration else 0

        score_val = ee_latency_ms if apply_calibration else total_latency_ms
        score_key = 'ee_latency_delta_ms' if apply_calibration else 'latency_ms'
        latency_score = self._score_metric(score_key, abs(score_val))

        result = {
            'channel': channel,
            'total_latency_ms': round(total_latency_ms, 3),
            'total_latency_samples': total_latency_samples,
            'baseline_latency_ms': round(baseline_latency_ms, 3),
            'baseline_latency_samples': baseline.get('latency_samples', 0),
            'ee_latency_ms': round(ee_latency_ms, 3),
            'ee_latency_samples': ee_latency_samples,
            'latency_std': round(latency_std, 3),
            'latency_score': latency_score,
            'apply_calibration': apply_calibration,
            'iterations': iterations,
            'outliers_rejected': len(rejected),
            # Backward compatible
            'latency_ms': round(total_latency_ms, 3),
            'latency_samples': total_latency_samples,
            'saved_files': saved_files,
            'status': 'success'
        }

        logger.console(f"  Total Latency: {total_latency_ms:.3f} ms +/- {latency_std:.3f} ms")
        logger.console(f"  OC Baseline:   {baseline_latency_ms:.3f} ms")
        logger.console(f"  EE Latency:    {ee_latency_ms:.3f} ms [{latency_score}]")

        return result

    def _measure_ee_latency_multi(self, ch_list, burst_file, iterations,
                                   apply_calibration, save_recordings, output_dir):
        """Multi-channel simultaneous EE latency — one ASIO pass per iteration."""
        driver = self._get_driver()
        if burst_file:
            burst_path = Path(burst_file)
        else:
            burst_path = Path(self.generate_tone_burst_file(
                frequency=1000.0, burst_duration_ms=50.0,
                silence_duration_ms=200.0, num_bursts=40))
        burst_sr, burst_float = self._read_tone_file(str(burst_path))
        if len(burst_float.shape) > 1:
            burst_float = burst_float[:, 0]

        play_multi = self._build_multichannel_play(burst_float, ch_list)
        ref_edge = self._detect_burst_edge(self._apply_oc_play_gain(burst_float, ch_list[0]))
        expected_sample = ref_edge['detected_sample'] if ref_edge['success'] else 0

        logger.console(f"\n[MEASURE EE LATENCY] Channels {ch_list} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration} | simultaneous multi-channel")

        ch_lat_lists = {ch: [] for ch in ch_list}
        for i in range(iterations):
            rec_multi = driver.raw_play_record(play_multi, channel=ch_list, sample_rate=burst_sr)
            for ch in ch_list:
                rec_ch = self._extract_ch_rec(rec_multi, ch, ch_list)
                if save_recordings:
                    self._save_recording(play_multi[:, list(ch_list).index(ch)], burst_sr, 'ee_latency_play', ch, i + 1, output_dir)
                    self._save_recording(rec_ch, burst_sr, 'ee_latency_rec', ch, i + 1, output_dir)
                edge = self._detect_burst_edge(rec_ch, expected_start_sample=expected_sample)
                if edge['success']:
                    ch_lat_lists[ch].append(edge['latency_ms'])
                    if iterations > 1:
                        logger.console(f"  [{i+1}] CH{ch} Latency: {edge['latency_ms']:.3f} ms")
                else:
                    logger.console(f"  [{i+1}] CH{ch} FAILED: burst not detected")

        channel_results = {}
        for ch in ch_list:
            lat_list = ch_lat_lists[ch]
            baseline = self._get_oc_baseline(ch)
            if not lat_list:
                channel_results[ch] = {'channel': ch, 'total_latency_ms': 0.0,
                                       'status': 'failed', 'error': 'No burst detected'}
                continue
            lat_clean, rejected = self._reject_outliers(lat_list)
            total_ms = float(np.mean(lat_clean))
            lat_std = float(np.std(lat_clean)) if len(lat_clean) > 1 else 0.0
            total_samp = int(round(total_ms * self._sample_rate / 1000.0))
            base_ms = baseline.get('latency_ms', 0.0)
            ee_ms = total_ms - base_ms if apply_calibration else 0.0
            ee_samp = total_samp - baseline.get('latency_samples', 0) if apply_calibration else 0
            score = self._score_metric(
                'ee_latency_delta_ms' if apply_calibration else 'latency_ms',
                abs(ee_ms if apply_calibration else total_ms))
            channel_results[ch] = {
                'channel': ch, 'total_latency_ms': round(total_ms, 3),
                'total_latency_samples': total_samp,
                'baseline_latency_ms': round(base_ms, 3),
                'baseline_latency_samples': baseline.get('latency_samples', 0),
                'ee_latency_ms': round(ee_ms, 3), 'ee_latency_samples': ee_samp,
                'latency_std': round(lat_std, 3), 'latency_score': score,
                'apply_calibration': apply_calibration, 'iterations': iterations,
                'outliers_rejected': len(rejected),
                'latency_ms': round(total_ms, 3), 'latency_samples': total_samp,
                'status': 'success'
            }
            logger.console(f"  CH{ch}: total={total_ms:.3f}ms baseline={base_ms:.3f}ms "
                           f"ee={ee_ms:.3f}ms [{score}]")
        return {'channels': ch_list, 'channel_results': channel_results, 'status': 'success'}

    @keyword("MEASURE EE THD")
    def measure_ee_thd(self, channel = 2,
                       sine_tone_file: Optional[str] = None,
                       fundamental_freq: float = TEST_FREQUENCY,
                       iterations: int = 1,
                       apply_calibration: bool = True,
                       save_recordings: bool = True,
                       output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Measure THD through End Equipment via play+record.

        Plays sine tone through OC→EE→OC path and measures THD.
        Compares with OC baseline THD from calibration JSON.

        Args:
            channel: Channel to play/record on (default: 2).
            sine_tone_file: Optional sine tone file.
            fundamental_freq: Fundamental frequency in Hz (default: 2000).
            iterations: Number of iterations (default: 1).
            apply_calibration: Apply OC gains and show baseline comparison (default: True).

        Usage:
            ${result}=    MEASURE EE THD    channel=2    iterations=5
        """
        # Multi-channel dispatcher
        ch_list = self._parse_channels(channel)
        iterations = int(iterations)
        apply_calibration = self._parse_bool(apply_calibration)
        save_recordings = self._parse_bool(save_recordings)
        if len(ch_list) > 1:
            return self._measure_ee_thd_multi(
                ch_list, sine_tone_file, fundamental_freq, iterations, apply_calibration, save_recordings, output_dir)
        channel = ch_list[0]

        driver = self._get_driver()
        baseline = self._get_oc_baseline(channel)

        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        reference = self._get_mono_channel(tone_float, channel)

        if apply_calibration:
            reference = self._apply_oc_play_gain(reference, channel)

        saved_files = []
        logger.console(f"\n[MEASURE EE THD] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration}")
        logger.console(f"  OC baseline THD: {baseline.get('thd_percent', 0.0):.4f}%")

        thd_values = []
        for i in range(iterations):
            recorded = driver.raw_play_record(reference, channel=channel, sample_rate=tone_sr)
            if save_recordings:
                saved_files.append(self._save_recording(reference, tone_sr, 'ee_thd_play', channel, i+1, output_dir))
                saved_files.append(self._save_recording(recorded, tone_sr, 'ee_thd_rec', channel, i+1, output_dir))
            thd_result = self._calculate_thd(recorded, fundamental_freq, tone_sr)
            thd_values.append(thd_result['thd_percent'])
            if iterations > 1:
                logger.console(f"  [{i+1}] THD: {thd_result['thd_percent']:.4f}%")

        thd_clean, rejected = self._reject_outliers(thd_values)
        thd_mean = float(np.mean(thd_clean))
        thd_std = float(np.std(thd_clean)) if len(thd_clean) > 1 else 0.0
        baseline_thd = baseline.get('thd_percent', 0.0)
        ee_thd_delta = thd_mean - baseline_thd if apply_calibration else 0.0
        thd_score = self._score_metric('thd_percent', thd_mean)

        result = {
            'channel': channel,
            'thd_percent': round(thd_mean, 4), 'thd_std': round(thd_std, 4),
            'baseline_thd_percent': round(baseline_thd, 4),
            'ee_thd_delta_percent': round(ee_thd_delta, 4),
            'thd_score': thd_score,
            'apply_calibration': apply_calibration,
            'iterations': iterations, 'outliers_rejected': len(rejected),
            'saved_files': saved_files,
            'status': 'success'
        }

        logger.console(f"  Total THD:  {thd_mean:.4f}% +/- {thd_std:.4f}% [{thd_score}]")
        logger.console(f"  OC Baseline: {baseline_thd:.4f}%")
        logger.console(f"  EE Delta:    {ee_thd_delta:.4f}%")

        return result

    def _measure_ee_thd_multi(self, ch_list, sine_tone_file, fundamental_freq,
                               iterations, apply_calibration, save_recordings, output_dir):
        """Multi-channel simultaneous EE THD — one ASIO pass per iteration."""
        driver = self._get_driver()
        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        if len(tone_float.shape) > 1:
            tone_mono = tone_float[:, 0]
        else:
            tone_mono = tone_float
        play_multi = self._build_multichannel_play(tone_mono, ch_list)
        logger.console(f"\n[MEASURE EE THD] Channels {ch_list} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration} | simultaneous multi-channel")
        ch_thd_lists = {ch: [] for ch in ch_list}
        for i in range(iterations):
            rec_multi = driver.raw_play_record(play_multi, channel=ch_list, sample_rate=tone_sr)
            for ch in ch_list:
                rec_ch = self._extract_ch_rec(rec_multi, ch, ch_list)
                if save_recordings:
                    self._save_recording(play_multi[:, list(ch_list).index(ch)], tone_sr, 'ee_thd_play', ch, i + 1, output_dir)
                    self._save_recording(rec_ch, tone_sr, 'ee_thd_rec', ch, i + 1, output_dir)
                thd_result = self._calculate_thd(rec_ch, fundamental_freq, tone_sr)
                ch_thd_lists[ch].append(thd_result['thd_percent'])
                if iterations > 1:
                    logger.console(f"  [{i+1}] CH{ch} THD: {thd_result['thd_percent']:.4f}%")
        channel_results = {}
        for ch in ch_list:
            baseline = self._get_oc_baseline(ch)
            thd_clean, rejected = self._reject_outliers(ch_thd_lists[ch])
            thd_mean = float(np.mean(thd_clean))
            thd_std = float(np.std(thd_clean)) if len(thd_clean) > 1 else 0.0
            base_thd = baseline.get('thd_percent', 0.0)
            ee_delta = thd_mean - base_thd if apply_calibration else 0.0
            score = self._score_metric('thd_percent', thd_mean)
            channel_results[ch] = {
                'channel': ch, 'thd_percent': round(thd_mean, 4), 'thd_std': round(thd_std, 4),
                'baseline_thd_percent': round(base_thd, 4), 'ee_thd_delta_percent': round(ee_delta, 4),
                'thd_score': score, 'apply_calibration': apply_calibration,
                'iterations': iterations, 'outliers_rejected': len(rejected),
                'status': 'success'
            }
            logger.console(f"  CH{ch}: thd={thd_mean:.4f}% baseline={base_thd:.4f}% [{score}]")
        return {'channels': ch_list, 'channel_results': channel_results, 'status': 'success'}

    @keyword("MEASURE EE SNR")
    def measure_ee_snr(self, channel = 2,
                       sine_tone_file: Optional[str] = None,
                       fundamental_freq: float = TEST_FREQUENCY,
                       iterations: int = 1,
                       apply_calibration: bool = True,
                       save_recordings: bool = True,
                       output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Measure SNR through End Equipment via play+record.

        Plays sine tone through OC→EE→OC path and measures SNR.
        Compares with OC baseline SNR from calibration JSON.

        Args:
            channel: Channel to play/record on (default: 2).
            sine_tone_file: Optional sine tone file.
            fundamental_freq: Fundamental frequency in Hz (default: 2000).
            iterations: Number of iterations (default: 1).
            apply_calibration: Apply OC gains and show baseline comparison (default: True).

        Usage:
            ${result}=    MEASURE EE SNR    channel=2    iterations=5
        """
        # Multi-channel dispatcher
        ch_list = self._parse_channels(channel)
        iterations = int(iterations)
        apply_calibration = self._parse_bool(apply_calibration)
        save_recordings = self._parse_bool(save_recordings)
        if len(ch_list) > 1:
            return self._measure_ee_snr_multi(
                ch_list, sine_tone_file, fundamental_freq, iterations, apply_calibration, save_recordings, output_dir)
        channel = ch_list[0]

        driver = self._get_driver()
        baseline = self._get_oc_baseline(channel)

        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        reference = self._get_mono_channel(tone_float, channel)

        if apply_calibration:
            reference = self._apply_oc_play_gain(reference, channel)

        saved_files = []
        logger.console(f"\n[MEASURE EE SNR] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration}")
        logger.console(f"  OC baseline SNR: {baseline.get('snr_db', 0.0):.1f} dB")

        snr_values = []
        for i in range(iterations):
            recorded = driver.raw_play_record(reference, channel=channel, sample_rate=tone_sr)
            if save_recordings:
                saved_files.append(self._save_recording(reference, tone_sr, 'ee_snr_play', channel, i+1, output_dir))
                saved_files.append(self._save_recording(recorded, tone_sr, 'ee_snr_rec', channel, i+1, output_dir))
            snr_db = self._calculate_snr(recorded, fundamental_freq, tone_sr)
            snr_values.append(snr_db)
            if iterations > 1:
                logger.console(f"  [{i+1}] SNR: {snr_db:.1f} dB")

        snr_clean, rejected = self._reject_outliers(snr_values)
        snr_mean = float(np.mean(snr_clean))
        snr_std = float(np.std(snr_clean)) if len(snr_clean) > 1 else 0.0
        baseline_snr = baseline.get('snr_db', 0.0)
        ee_snr_delta = snr_mean - baseline_snr if apply_calibration else 0.0
        snr_score = self._score_metric('snr_db', snr_mean)

        result = {
            'channel': channel,
            'snr_db': round(snr_mean, 1), 'snr_std': round(snr_std, 1),
            'baseline_snr_db': round(baseline_snr, 1),
            'ee_snr_delta_db': round(ee_snr_delta, 1),
            'snr_score': snr_score,
            'apply_calibration': apply_calibration,
            'iterations': iterations, 'outliers_rejected': len(rejected),
            'saved_files': saved_files,
            'status': 'success'
        }

        logger.console(f"  Total SNR:  {snr_mean:.1f} dB +/- {snr_std:.1f} dB [{snr_score}]")
        logger.console(f"  OC Baseline: {baseline_snr:.1f} dB")
        logger.console(f"  EE Delta:    {ee_snr_delta:.1f} dB")

        return result

    def _measure_ee_snr_multi(self, ch_list, sine_tone_file, fundamental_freq,
                               iterations, apply_calibration, save_recordings, output_dir):
        """Multi-channel simultaneous EE SNR — one ASIO pass per iteration."""
        driver = self._get_driver()
        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        tone_mono = tone_float[:, 0] if len(tone_float.shape) > 1 else tone_float
        play_multi = self._build_multichannel_play(tone_mono, ch_list)
        logger.console(f"\n[MEASURE EE SNR] Channels {ch_list} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration} | simultaneous multi-channel")
        ch_snr_lists = {ch: [] for ch in ch_list}
        for i in range(iterations):
            rec_multi = driver.raw_play_record(play_multi, channel=ch_list, sample_rate=tone_sr)
            for ch in ch_list:
                rec_ch = self._extract_ch_rec(rec_multi, ch, ch_list)
                if save_recordings:
                    self._save_recording(play_multi[:, list(ch_list).index(ch)], tone_sr, 'ee_snr_play', ch, i + 1, output_dir)
                    self._save_recording(rec_ch, tone_sr, 'ee_snr_rec', ch, i + 1, output_dir)
                # TASK-2: apply ADC path gain correction (mirrors play_gain on DAC path)
                if apply_calibration:
                    record_gain = self._calibrated_record_gains.get(int(ch), 0.0)
                    if record_gain != 0.0:
                        rec_ch = rec_ch * (10.0 ** (record_gain / 20.0))
                snr_db = self._calculate_snr(rec_ch, fundamental_freq, tone_sr)
                ch_snr_lists[ch].append(snr_db)
                if iterations > 1:
                    logger.console(f"  [{i+1}] CH{ch} SNR: {snr_db:.1f} dB")
        channel_results = {}
        for ch in ch_list:
            baseline = self._get_oc_baseline(ch)
            snr_clean, rejected = self._reject_outliers(ch_snr_lists[ch])
            snr_mean = float(np.mean(snr_clean))
            snr_std = float(np.std(snr_clean)) if len(snr_clean) > 1 else 0.0
            base_snr = baseline.get('snr_db', 0.0)
            # TASK-3: power-domain EE SNR isolation.
            # Noise powers add: noise_EE = noise_measured - noise_OC
            # SNR_EE = 1 / (1/SNR_measured - 1/SNR_OC)  [all linear]
            # When EE noise <= OC floor (transparent codec), clamp delta to 0.
            if apply_calibration and base_snr > 0.0:
                inv_meas = 10.0 ** (-snr_mean / 10.0)
                inv_base = 10.0 ** (-base_snr / 10.0)
                diff = inv_meas - inv_base
                if diff > 1e-15:
                    ee_snr = -10.0 * np.log10(diff)
                    ee_delta = float(round(ee_snr - base_snr, 1))
                else:
                    ee_delta = 0.0  # EE noise floor at or below OC baseline
            else:
                ee_delta = 0.0
            score = self._score_metric('snr_db', snr_mean)
            channel_results[ch] = {
                'channel': ch, 'snr_db': round(snr_mean, 1), 'snr_std': round(snr_std, 1),
                'baseline_snr_db': round(base_snr, 1), 'ee_snr_delta_db': ee_delta,
                'snr_score': score, 'apply_calibration': apply_calibration,
                'iterations': iterations, 'outliers_rejected': len(rejected),
                'status': 'success'
            }
            logger.console(f"  CH{ch}: snr={snr_mean:.1f}dB baseline={base_snr:.1f}dB delta={ee_delta:+.1f}dB [{score}]")
        return {'channels': ch_list, 'channel_results': channel_results, 'status': 'success'}

    @keyword("MEASURE EE GAIN")
    def measure_ee_gain(self, channel = 2,
                        sine_tone_file: Optional[str] = None,
                        iterations: int = 1,
                        apply_calibration: bool = True,
                        save_recordings: bool = True,
                        output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Measure gain through End Equipment via play+record.

        Plays sine tone through OC→EE→OC path and measures gain.
        Compares with OC baseline gain from calibration JSON.

        Args:
            channel: Channel to play/record on (default: 2).
            sine_tone_file: Optional sine tone file.
            iterations: Number of iterations (default: 1).
            apply_calibration: Apply OC play gain and show baseline comparison (default: True).

        Usage:
            ${result}=    MEASURE EE GAIN    channel=2    iterations=5
        """
        # Multi-channel dispatcher
        ch_list = self._parse_channels(channel)
        iterations = int(iterations)
        apply_calibration = self._parse_bool(apply_calibration)
        save_recordings = self._parse_bool(save_recordings)
        if len(ch_list) > 1:
            return self._measure_ee_gain_multi(
                ch_list, sine_tone_file, iterations, apply_calibration, save_recordings, output_dir)
        channel = ch_list[0]

        driver = self._get_driver()
        baseline = self._get_oc_baseline(channel)

        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        reference = self._get_mono_channel(tone_float, channel)
        input_level = self._calculate_rms_dbfs(reference)

        if apply_calibration:
            reference = self._apply_oc_play_gain(reference, channel)

        saved_files = []
        logger.console(f"\n[MEASURE EE GAIN] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration}")
        logger.console(f"  OC baseline gain: {baseline.get('total_gain_db', 0.0):.2f} dB")

        gain_values = []
        for i in range(iterations):
            recorded = driver.raw_play_record(reference, channel=channel, sample_rate=tone_sr)
            if save_recordings:
                saved_files.append(self._save_recording(reference, tone_sr, 'ee_gain_play', channel, i+1, output_dir))
                saved_files.append(self._save_recording(recorded, tone_sr, 'ee_gain_rec', channel, i+1, output_dir))
            output_level = self._calculate_rms_dbfs(recorded)
            gain_db = output_level - input_level
            gain_values.append(gain_db)
            if iterations > 1:
                logger.console(f"  [{i+1}] Gain: {gain_db:.2f} dB (output: {output_level:.2f} dBFS)")

        gain_clean, rejected = self._reject_outliers(gain_values)
        gain_mean = float(np.mean(gain_clean))
        gain_std = float(np.std(gain_clean)) if len(gain_clean) > 1 else 0.0
        baseline_gain = baseline.get('total_gain_db', 0.0)
        ee_gain_delta = gain_mean - baseline_gain if apply_calibration else 0.0

        result = {
            'channel': channel,
            'gain_db': round(gain_mean, 2), 'gain_std': round(gain_std, 2),
            'input_level_dbfs': round(input_level, 2),
            'baseline_gain_db': round(baseline_gain, 2),
            'ee_gain_delta_db': round(ee_gain_delta, 2),
            'apply_calibration': apply_calibration,
            'iterations': iterations, 'outliers_rejected': len(rejected),
            'saved_files': saved_files,
            'status': 'success'
        }

        logger.console(f"  Total Gain:  {gain_mean:.2f} dB +/- {gain_std:.2f} dB")
        logger.console(f"  OC Baseline:  {baseline_gain:.2f} dB")
        logger.console(f"  EE Delta:     {ee_gain_delta:.2f} dB")

        return result

    def _measure_ee_gain_multi(self, ch_list, sine_tone_file, iterations,
                                apply_calibration, save_recordings, output_dir):
        """Multi-channel simultaneous EE Gain — one ASIO pass per iteration."""
        driver = self._get_driver()
        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        tone_mono = tone_float[:, 0] if len(tone_float.shape) > 1 else tone_float
        input_level = self._calculate_rms_dbfs(tone_mono)
        play_multi = self._build_multichannel_play(tone_mono, ch_list)
        logger.console(f"\n[MEASURE EE GAIN] Channels {ch_list} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration} | simultaneous multi-channel")
        ch_gain_lists = {ch: [] for ch in ch_list}
        for i in range(iterations):
            rec_multi = driver.raw_play_record(play_multi, channel=ch_list, sample_rate=tone_sr)
            for ch in ch_list:
                rec_ch = self._extract_ch_rec(rec_multi, ch, ch_list)
                if save_recordings:
                    self._save_recording(play_multi[:, list(ch_list).index(ch)], tone_sr, 'ee_gain_play', ch, i + 1, output_dir)
                    self._save_recording(rec_ch, tone_sr, 'ee_gain_rec', ch, i + 1, output_dir)
                out_level = self._calculate_rms_dbfs(rec_ch)
                gain_val = out_level - input_level
                ch_gain_lists[ch].append(gain_val)
                if iterations > 1:
                    logger.console(f"  [{i+1}] CH{ch} Gain: {gain_val:.2f} dB")
        channel_results = {}
        for ch in ch_list:
            baseline = self._get_oc_baseline(ch)
            gain_clean, rejected = self._reject_outliers(ch_gain_lists[ch])
            gain_mean = float(np.mean(gain_clean))
            gain_std = float(np.std(gain_clean)) if len(gain_clean) > 1 else 0.0
            base_gain = baseline.get('total_gain_db', 0.0)
            ee_delta = gain_mean - base_gain if apply_calibration else 0.0
            channel_results[ch] = {
                'channel': ch, 'gain_db': round(gain_mean, 2), 'gain_std': round(gain_std, 2),
                'input_level_dbfs': round(input_level, 2),
                'baseline_gain_db': round(base_gain, 2), 'ee_gain_delta_db': round(ee_delta, 2),
                'apply_calibration': apply_calibration,
                'iterations': iterations, 'outliers_rejected': len(rejected),
                'status': 'success'
            }
            logger.console(f"  CH{ch}: gain={gain_mean:.2f}dB baseline={base_gain:.2f}dB delta={ee_delta:.2f}dB")
        return {'channels': ch_list, 'channel_results': channel_results, 'status': 'success'}

    @keyword("MEASURE EE XCF")
    def measure_ee_xcf(self, channel = 2,
                       sine_tone_file: Optional[str] = None,
                       iterations: int = 1,
                       apply_calibration: bool = True,
                       save_recordings: bool = True,
                       output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Measure XCF (cross-correlation) through End Equipment via play+record.

        Plays sine tone through OC->EE->OC path, aligns using calibrated latency,
        and measures normalized cross-correlation. Compares with OC baseline XCF.

        Args:
            channel: Channel to play/record on (default: 2).
            sine_tone_file: Optional sine tone file.
            iterations: Number of iterations (default: 1).
            apply_calibration: Apply OC gains and show baseline comparison (default: True).

        Usage:
            ${result}=    MEASURE EE XCF    channel=2    iterations=5
            Log    EE XCF: ${result}[xcf] [${result}[xcf_score]]
        """
        # Multi-channel dispatcher
        ch_list = self._parse_channels(channel)
        iterations = int(iterations)
        apply_calibration = self._parse_bool(apply_calibration)
        save_recordings = self._parse_bool(save_recordings)
        if len(ch_list) > 1:
            return self._measure_ee_xcf_multi(
                ch_list, sine_tone_file, iterations, apply_calibration, save_recordings, output_dir)
        channel = ch_list[0]

        driver = self._get_driver()
        baseline = self._get_oc_baseline(channel)

        latency_samples = self._calibrated_latency_samples.get(channel, 0)
        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        reference = self._get_mono_channel(tone_float, channel)

        if apply_calibration:
            reference_with_gain = self._apply_oc_play_gain(reference, channel)
        else:
            reference_with_gain = reference

        logger.console(f"\n[MEASURE EE XCF] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration}")
        logger.console(f"  OC baseline XCF: {baseline.get('xcf', 0.0):.4f}")

        save_recordings = self._parse_bool(save_recordings)
        saved_files = []
        search_range = 50
        skip_samples = int(0.5 * tone_sr)
        xcf_values = []
        alignment_offsets = []

        for i in range(iterations):
            recorded = driver.raw_play_record(reference_with_gain, channel=channel, sample_rate=tone_sr)
            if save_recordings:
                saved_files.append(self._save_recording(reference_with_gain, tone_sr, 'ee_xcf_play', channel, i+1, output_dir))
                saved_files.append(self._save_recording(recorded, tone_sr, 'ee_xcf_rec', channel, i+1, output_dir))

            if apply_calibration:
                record_gain = self._calibrated_record_gains.get(channel, 0.0)
                if record_gain != 0.0:
                    recorded = recorded * (10.0 ** (record_gain / 20.0))

            best_xcf = 0.0
            best_offset = latency_samples
            for offset in range(max(0, latency_samples - search_range),
                               latency_samples + search_range + 1):
                xcf_val = self._compute_xcf_at_offset(
                    reference_with_gain, recorded, offset, skip_samples)
                if abs(xcf_val) > abs(best_xcf):
                    best_xcf = xcf_val
                    best_offset = offset

            xcf_values.append(abs(best_xcf))
            alignment_offsets.append(best_offset)
            if iterations > 1:
                logger.console(f"  [{i+1}] XCF: {abs(best_xcf):.4f} (offset: {best_offset})")

        xcf_clean, rejected = self._reject_outliers(xcf_values)
        if rejected:
            logger.console(f"  Outliers rejected: {[i+1 for i in rejected]}")

        xcf_mean = float(np.mean(xcf_clean))
        xcf_std = float(np.std(xcf_clean)) if len(xcf_clean) > 1 else 0.0
        best_alignment = int(np.median(alignment_offsets))
        baseline_xcf = baseline.get('xcf', 0.0)
        ee_xcf_delta = xcf_mean - baseline_xcf if apply_calibration else 0.0
        xcf_score = self._score_metric('xcf', xcf_mean)

        result = {
            'channel': channel,
            'xcf': round(xcf_mean, 4), 'xcf_std': round(xcf_std, 4),
            'baseline_xcf': round(baseline_xcf, 4),
            'ee_xcf_delta': round(ee_xcf_delta, 4),
            'xcf_score': xcf_score,
            'alignment_samples': best_alignment,
            'apply_calibration': apply_calibration,
            'iterations': iterations, 'outliers_rejected': len(rejected),
            'saved_files': saved_files,
            'status': 'success'
        }

        logger.console(f"  Total XCF:  {xcf_mean:.4f} +/- {xcf_std:.4f} [{xcf_score}]")
        logger.console(f"  OC Baseline: {baseline_xcf:.4f}")
        logger.console(f"  EE Delta:    {ee_xcf_delta:.4f}")

        return result

    def _measure_ee_xcf_multi(self, ch_list, sine_tone_file, iterations,
                               apply_calibration, save_recordings, output_dir):
        """Multi-channel simultaneous EE XCF — one ASIO pass per iteration."""
        driver = self._get_driver()
        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        tone_mono = tone_float[:, 0] if len(tone_float.shape) > 1 else tone_float
        play_multi = self._build_multichannel_play(tone_mono, ch_list)
        search_range = 50
        skip_samples = int(0.5 * tone_sr)
        logger.console(f"\n[MEASURE EE XCF] Channels {ch_list} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration} | simultaneous multi-channel")
        ch_xcf_lists = {ch: [] for ch in ch_list}
        ch_offset_lists = {ch: [] for ch in ch_list}
        for i in range(iterations):
            rec_multi = driver.raw_play_record(play_multi, channel=ch_list, sample_rate=tone_sr)
            for ch in ch_list:
                rec_ch = self._extract_ch_rec(rec_multi, ch, ch_list)
                if save_recordings:
                    self._save_recording(play_multi[:, list(ch_list).index(ch)], tone_sr, 'ee_xcf_play', ch, i + 1, output_dir)
                    self._save_recording(rec_ch, tone_sr, 'ee_xcf_rec', ch, i + 1, output_dir)
                if apply_calibration:
                    record_gain = self._calibrated_record_gains.get(ch, 0.0)
                    if record_gain != 0.0:
                        rec_ch = rec_ch * (10.0 ** (record_gain / 20.0))
                lat_samp = self._calibrated_latency_samples.get(ch, 0)
                ref_ch = self._apply_oc_play_gain(tone_mono, ch) if apply_calibration else tone_mono
                best_xcf, best_offset = 0.0, lat_samp
                for offset in range(max(0, lat_samp - search_range), lat_samp + search_range + 1):
                    xcf_val = self._compute_xcf_at_offset(ref_ch, rec_ch, offset, skip_samples)
                    if abs(xcf_val) > abs(best_xcf):
                        best_xcf = xcf_val
                        best_offset = offset
                ch_xcf_lists[ch].append(abs(best_xcf))
                ch_offset_lists[ch].append(best_offset)
                if iterations > 1:
                    logger.console(f"  [{i+1}] CH{ch} XCF: {abs(best_xcf):.4f} (offset: {best_offset})")
        channel_results = {}
        for ch in ch_list:
            baseline = self._get_oc_baseline(ch)
            xcf_clean, rejected = self._reject_outliers(ch_xcf_lists[ch])
            xcf_mean = float(np.mean(xcf_clean))
            xcf_std = float(np.std(xcf_clean)) if len(xcf_clean) > 1 else 0.0
            best_align = int(np.median(ch_offset_lists[ch]))
            base_xcf = baseline.get('xcf', 0.0)
            ee_delta = xcf_mean - base_xcf if apply_calibration else 0.0
            score = self._score_metric('xcf', xcf_mean)
            channel_results[ch] = {
                'channel': ch, 'xcf': round(xcf_mean, 4), 'xcf_std': round(xcf_std, 4),
                'baseline_xcf': round(base_xcf, 4), 'ee_xcf_delta': round(ee_delta, 4),
                'xcf_score': score, 'alignment_samples': best_align,
                'apply_calibration': apply_calibration,
                'iterations': iterations, 'outliers_rejected': len(rejected),
                'status': 'success'
            }
            logger.console(f"  CH{ch}: xcf={xcf_mean:.4f} baseline={base_xcf:.4f} [{score}]")
        return {'channels': ch_list, 'channel_results': channel_results, 'status': 'success'}

    @keyword("MEASURE EE ARTIFACTS")
    def measure_ee_artifacts(self, channel = 2,
                             sine_tone_file: Optional[str] = None,
                             iterations: int = 1,
                             apply_calibration: bool = True,
                             save_recordings: bool = True,
                             output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Measure audio artifacts (clicks, glitches, silence) through End Equipment.

        Plays sine tone through OC->EE->OC path and analyzes the recording
        for clicks, glitches, and silence gaps. Compares with OC baseline
        artifact counts from calibration JSON.

        Completes the MEASURE EE keyword family alongside LATENCY, THD, SNR,
        GAIN, and XCF.

        Args:
            channel: Channel to play/record on (default: 2).
            sine_tone_file: Optional sine tone file.
            iterations: Number of iterations (default: 1).
            apply_calibration: Apply OC gains and show baseline comparison (default: True).
            save_recordings: Save raw recordings to disk (default: True).
            output_dir: Optional output directory for recordings.

        Returns:
            Dictionary with click_count, glitch_count, silence_count, scores,
            baseline comparison, and artifact positions.

        Usage:
            ${result}=    MEASURE EE ARTIFACTS    channel=2    iterations=3
        """
        # Multi-channel dispatcher
        ch_list = self._parse_channels(channel)
        iterations = int(iterations)
        apply_calibration = self._parse_bool(apply_calibration)
        save_recordings = self._parse_bool(save_recordings)
        if len(ch_list) > 1:
            return self._measure_ee_artifacts_multi(
                ch_list, sine_tone_file, iterations, apply_calibration, save_recordings, output_dir)
        channel = ch_list[0]

        driver = self._get_driver()
        baseline = self._get_oc_baseline(channel)

        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        reference = self._get_mono_channel(tone_float, channel)

        if apply_calibration:
            reference = self._apply_oc_play_gain(reference, channel)

        # Calculate silence skip from calibrated latency
        cal_latency_ms = baseline.get('latency_ms', 0.0)
        if apply_calibration and cal_latency_ms > 0:
            silence_skip_ms = cal_latency_ms + 3.0
        else:
            silence_skip_ms = VALIDATION_THRESHOLDS['buffer_edge_skip_ms']

        logger.console(f"\n[MEASURE EE ARTIFACTS] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration}")

        click_counts = []
        glitch_counts = []
        silence_counts = []
        last_click_positions = []
        last_glitch_positions = []
        last_silence_positions = []

        for i in range(iterations):
            recorded = driver.raw_play_record(reference, channel=channel, sample_rate=tone_sr)

            if apply_calibration:
                record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
                if record_gain != 0.0:
                    recorded = recorded * (10.0 ** (record_gain / 20.0))

            if save_recordings:
                self._save_recording(reference, tone_sr, 'ee_artifacts_play', channel, i + 1, output_dir)
                self._save_recording(recorded, tone_sr, 'ee_artifacts_rec', channel, i + 1, output_dir)

            click_result = self._detect_clicks(recorded, tone_sr, skip_edges_ms=silence_skip_ms)
            glitch_result = self._detect_glitches(recorded, tone_sr)
            silence_result = self._detect_silence(recorded, tone_sr, skip_edges_ms=silence_skip_ms)

            click_counts.append(click_result['click_count'])
            glitch_counts.append(glitch_result['glitch_count'])
            silence_counts.append(silence_result['silence_count'])
            last_click_positions = click_result.get('positions', [])
            last_glitch_positions = glitch_result.get('positions', [])
            last_silence_positions = silence_result.get('positions', [])

            if iterations > 1:
                logger.console(f"  [{i+1}] Clicks: {click_result['click_count']}, "
                              f"Glitches: {glitch_result['glitch_count']}, "
                              f"Silence: {silence_result['silence_count']}")

        # Use max across iterations for artifact counts (worst case)
        max_clicks = int(max(click_counts))
        max_glitches = int(max(glitch_counts))
        max_silence = int(max(silence_counts))

        baseline_clicks = baseline.get('click_count', 0)
        baseline_glitches = baseline.get('glitch_count', 0)
        baseline_silence = baseline.get('silence_count', 0)

        click_score = self._score_metric('click_count', max_clicks)
        glitch_score = self._score_metric('glitch_count', max_glitches)
        silence_score = self._score_metric('silence_count', max_silence)

        result = {
            'channel': channel,
            'click_count': max_clicks,
            'glitch_count': max_glitches,
            'silence_count': max_silence,
            'click_score': click_score,
            'glitch_score': glitch_score,
            'silence_score': silence_score,
            'baseline_click_count': baseline_clicks,
            'baseline_glitch_count': baseline_glitches,
            'baseline_silence_count': baseline_silence,
            'click_positions': last_click_positions,
            'glitch_positions': last_glitch_positions,
            'silence_positions': last_silence_positions,
            'apply_calibration': apply_calibration,
            'iterations': iterations,
            'status': 'success'
        }

        logger.console(f"  Clicks:   {max_clicks} [{click_score}] (baseline: {baseline_clicks})")
        logger.console(f"  Glitches: {max_glitches} [{glitch_score}] (baseline: {baseline_glitches})")
        logger.console(f"  Silence:  {max_silence} [{silence_score}] (baseline: {baseline_silence})")

        return result

    def _measure_ee_artifacts_multi(self, ch_list, sine_tone_file, iterations,
                                     apply_calibration, save_recordings, output_dir):
        """Multi-channel simultaneous EE Artifacts — one ASIO pass per iteration."""
        driver = self._get_driver()
        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        tone_mono = tone_float[:, 0] if len(tone_float.shape) > 1 else tone_float
        play_multi = self._build_multichannel_play(tone_mono, ch_list)
        logger.console(f"\n[MEASURE EE ARTIFACTS] Channels {ch_list} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration} | simultaneous multi-channel")
        ch_clicks = {ch: [] for ch in ch_list}
        ch_glitches = {ch: [] for ch in ch_list}
        ch_silence = {ch: [] for ch in ch_list}
        for i in range(iterations):
            rec_multi = driver.raw_play_record(play_multi, channel=ch_list, sample_rate=tone_sr)
            for ch in ch_list:
                rec_ch = self._extract_ch_rec(rec_multi, ch, ch_list)
                if apply_calibration:
                    record_gain = self._calibrated_record_gains.get(int(ch), 0.0)
                    if record_gain != 0.0:
                        rec_ch = rec_ch * (10.0 ** (record_gain / 20.0))
                if save_recordings:
                    self._save_recording(play_multi[:, list(ch_list).index(ch)], tone_sr, 'ee_artifacts_play', ch, i + 1, output_dir)
                    self._save_recording(rec_ch, tone_sr, 'ee_artifacts_rec', ch, i + 1, output_dir)
                baseline_ch = self._get_oc_baseline(ch)
                cal_latency_ms = baseline_ch.get('latency_ms', 0.0)
                silence_skip_ms = cal_latency_ms + 15.0 if apply_calibration and cal_latency_ms > 0 else VALIDATION_THRESHOLDS['buffer_edge_skip_ms']
                click_r = self._detect_clicks(rec_ch, tone_sr, skip_edges_ms=silence_skip_ms)
                glitch_r = self._detect_glitches(rec_ch, tone_sr)
                silence_r = self._detect_silence(rec_ch, tone_sr, skip_edges_ms=silence_skip_ms)
                ch_clicks[ch].append(click_r['click_count'])
                ch_glitches[ch].append(glitch_r['glitch_count'])
                ch_silence[ch].append(silence_r['silence_count'])
                if iterations > 1:
                    logger.console(f"  [{i+1}] CH{ch} Clicks: {click_r['click_count']} Glitches: {glitch_r['glitch_count']} Silence: {silence_r['silence_count']}")
        channel_results = {}
        for ch in ch_list:
            baseline = self._get_oc_baseline(ch)
            max_clicks = int(max(ch_clicks[ch]))
            max_glitches = int(max(ch_glitches[ch]))
            max_silence = int(max(ch_silence[ch]))
            channel_results[ch] = {
                'channel': ch, 'click_count': max_clicks, 'glitch_count': max_glitches,
                'silence_count': max_silence,
                'click_score': self._score_metric('click_count', max_clicks),
                'glitch_score': self._score_metric('glitch_count', max_glitches),
                'silence_score': self._score_metric('silence_count', max_silence),
                'baseline_click_count': baseline.get('click_count', 0),
                'baseline_glitch_count': baseline.get('glitch_count', 0),
                'baseline_silence_count': baseline.get('silence_count', 0),
                'apply_calibration': apply_calibration,
                'iterations': iterations, 'status': 'success'
            }
            logger.console(f"  CH{ch}: clicks={max_clicks} glitches={max_glitches} silence={max_silence}")
        return {'channels': ch_list, 'channel_results': channel_results, 'status': 'success'}

    @keyword("MEASURE EE THDN")
    def measure_ee_thdn(self, channel = 2,
                        sine_tone_file: Optional[str] = None,
                        fundamental_freq: float = TEST_FREQUENCY,
                        iterations: int = 1,
                        apply_calibration: bool = True,
                        save_recordings: bool = True,
                        output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Measure THD+N through End Equipment via play+record.

        Plays sine tone through OC->EE->OC path and measures THD+N.
        THD+N combines harmonic distortion and noise into a single
        industry-standard figure.

        Args:
            channel: Channel to play/record on (default: 2).
            sine_tone_file: Optional sine tone file.
            fundamental_freq: Fundamental frequency in Hz (default: 2000).
            iterations: Number of iterations (default: 1).
            apply_calibration: Apply OC gains and show baseline comparison (default: True).

        Returns:
            Dictionary with thdn_percent, thdn_db, thdn_score, and baseline comparison.

        Usage:
            ${result}=    MEASURE EE THDN    channel=2    iterations=5
        """
        # Multi-channel dispatcher
        ch_list = self._parse_channels(channel)
        iterations = int(iterations)
        apply_calibration = self._parse_bool(apply_calibration)
        save_recordings = self._parse_bool(save_recordings)
        if len(ch_list) > 1:
            return self._measure_ee_thdn_multi(
                ch_list, sine_tone_file, fundamental_freq, iterations, apply_calibration, save_recordings, output_dir)
        channel = ch_list[0]

        driver = self._get_driver()
        baseline = self._get_oc_baseline(channel)

        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        reference = self._get_mono_channel(tone_float, channel)

        if apply_calibration:
            reference = self._apply_oc_play_gain(reference, channel)

        saved_files = []
        logger.console(f"\n[MEASURE EE THDN] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration}")

        thdn_values = []
        for i in range(iterations):
            recorded = driver.raw_play_record(reference, channel=channel, sample_rate=tone_sr)
            if save_recordings:
                saved_files.append(self._save_recording(reference, tone_sr, 'ee_thdn_play', channel, i+1, output_dir))
                saved_files.append(self._save_recording(recorded, tone_sr, 'ee_thdn_rec', channel, i+1, output_dir))

            if apply_calibration:
                record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
                if record_gain != 0.0:
                    recorded = recorded * (10.0 ** (record_gain / 20.0))

            thdn_result = self._calculate_thdn(recorded, fundamental_freq, tone_sr)
            thdn_values.append(thdn_result['thdn_percent'])
            if iterations > 1:
                logger.console(f"  [{i+1}] THD+N: {thdn_result['thdn_percent']:.4f}%")

        thdn_clean, rejected = self._reject_outliers(thdn_values)
        thdn_mean = float(np.mean(thdn_clean))
        thdn_std = float(np.std(thdn_clean)) if len(thdn_clean) > 1 else 0.0
        thdn_db = float(20.0 * np.log10(thdn_mean / 100.0)) if thdn_mean > 0 else -120.0

        # Baseline THDN not stored in calibration, estimate from THD + SNR
        baseline_thd = baseline.get('thd_percent', 0.0)
        baseline_snr = baseline.get('snr_db', 100.0)
        # Approximate baseline THDN from components
        baseline_noise_ratio = 10.0 ** (-baseline_snr / 20.0) if baseline_snr < 100 else 0.0
        baseline_thd_ratio = baseline_thd / 100.0
        baseline_thdn = float(np.sqrt(baseline_thd_ratio**2 + baseline_noise_ratio**2) * 100.0)

        ee_thdn_delta = thdn_mean - baseline_thdn if apply_calibration else 0.0
        thdn_score = self._score_metric('thdn_percent', thdn_mean)

        result = {
            'channel': channel,
            'thdn_percent': round(thdn_mean, 4),
            'thdn_db': round(thdn_db, 1),
            'thdn_std': round(thdn_std, 4),
            'baseline_thdn_percent': round(baseline_thdn, 4),
            'ee_thdn_delta_percent': round(ee_thdn_delta, 4),
            'thdn_score': thdn_score,
            'apply_calibration': apply_calibration,
            'iterations': iterations, 'outliers_rejected': len(rejected),
            'saved_files': saved_files,
            'status': 'success'
        }

        logger.console(f"  Total THD+N: {thdn_mean:.4f}% ({thdn_db:.1f} dB) +/- {thdn_std:.4f}% [{thdn_score}]")
        logger.console(f"  OC Baseline: {baseline_thdn:.4f}% (estimated)")
        logger.console(f"  EE Delta:    {ee_thdn_delta:.4f}%")

        return result

    def _measure_ee_thdn_multi(self, ch_list, sine_tone_file, fundamental_freq,
                                iterations, apply_calibration, save_recordings, output_dir):
        """Multi-channel simultaneous EE THD+N — one ASIO pass per iteration."""
        driver = self._get_driver()
        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        tone_mono = tone_float[:, 0] if len(tone_float.shape) > 1 else tone_float
        play_multi = self._build_multichannel_play(tone_mono, ch_list)
        logger.console(f"\n[MEASURE EE THDN] Channels {ch_list} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  apply_calibration: {apply_calibration} | simultaneous multi-channel")
        ch_thdn_lists = {ch: [] for ch in ch_list}
        for i in range(iterations):
            rec_multi = driver.raw_play_record(play_multi, channel=ch_list, sample_rate=tone_sr)
            for ch in ch_list:
                rec_ch = self._extract_ch_rec(rec_multi, ch, ch_list)
                if save_recordings:
                    self._save_recording(play_multi[:, list(ch_list).index(ch)], tone_sr, 'ee_thdn_play', ch, i + 1, output_dir)
                    self._save_recording(rec_ch, tone_sr, 'ee_thdn_rec', ch, i + 1, output_dir)
                if apply_calibration:
                    record_gain = self._calibrated_record_gains.get(int(ch), 0.0)
                    if record_gain != 0.0:
                        rec_ch = rec_ch * (10.0 ** (record_gain / 20.0))
                thdn_r = self._calculate_thdn(rec_ch, fundamental_freq, tone_sr)
                ch_thdn_lists[ch].append(thdn_r['thdn_percent'])
                if iterations > 1:
                    logger.console(f"  [{i+1}] CH{ch} THD+N: {thdn_r['thdn_percent']:.4f}%")
        channel_results = {}
        for ch in ch_list:
            baseline = self._get_oc_baseline(ch)
            thdn_clean, rejected = self._reject_outliers(ch_thdn_lists[ch])
            thdn_mean = float(np.mean(thdn_clean))
            thdn_std = float(np.std(thdn_clean)) if len(thdn_clean) > 1 else 0.0
            thdn_db = float(20.0 * np.log10(thdn_mean / 100.0)) if thdn_mean > 0 else -120.0
            base_thd = baseline.get('thd_percent', 0.0)
            base_snr = baseline.get('snr_db', 100.0)
            base_noise_ratio = 10.0 ** (-base_snr / 20.0) if base_snr < 100 else 0.0
            base_thdn = float(np.sqrt((base_thd / 100.0) ** 2 + base_noise_ratio ** 2) * 100.0)
            ee_delta = thdn_mean - base_thdn if apply_calibration else 0.0
            score = self._score_metric('thdn_percent', thdn_mean)
            channel_results[ch] = {
                'channel': ch, 'thdn_percent': round(thdn_mean, 4), 'thdn_db': round(thdn_db, 1),
                'thdn_std': round(thdn_std, 4), 'baseline_thdn_percent': round(base_thdn, 4),
                'ee_thdn_delta_percent': round(ee_delta, 4), 'thdn_score': score,
                'apply_calibration': apply_calibration,
                'iterations': iterations, 'outliers_rejected': len(rejected),
                'status': 'success'
            }
            logger.console(f"  CH{ch}: thdn={thdn_mean:.4f}% ({thdn_db:.1f}dB) [{score}]")
        return {'channels': ch_list, 'channel_results': channel_results, 'status': 'success'}

    @keyword("MEASURE EE CROSSTALK")
    def measure_ee_crosstalk(self, play_channel: int = 1,
                              record_channel: int = 2,
                              sine_tone_file: Optional[str] = None,
                              iterations: int = 1,
                              apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Measure inter-channel crosstalk through End Equipment.

        Plays sine tone on one channel and records on a different channel
        to measure signal leakage between channels. Reports both RMS-based
        (broadband) and FFT-based (at fundamental only) crosstalk.

        Args:
            play_channel: Channel to play the signal on (default: 1).
            record_channel: Channel to record from (default: 2).
            sine_tone_file: Optional sine tone file.
            iterations: Number of iterations (default: 1).
            apply_calibration: Apply OC gains (default: True).

        Returns:
            Dictionary with crosstalk_db, crosstalk_at_fundamental_db, and score.

        Usage:
            ${result}=    MEASURE EE CROSSTALK    play_channel=1    record_channel=2
        """
        driver = self._get_driver()
        iterations = int(iterations)
        apply_calibration = self._parse_bool(apply_calibration)

        tone_sr, tone_float = self._read_tone_file(sine_tone_file)
        reference = self._get_mono_channel(tone_float, play_channel)

        # Measure reference level before gain
        ref_level_dbfs = self._calculate_rms_dbfs(reference)

        if apply_calibration:
            reference = self._apply_oc_play_gain(reference, play_channel)

        logger.console(f"\n[MEASURE EE CROSSTALK] Play CH{play_channel} -> Record CH{record_channel} "
                       f"({iterations} iteration{'s' if iterations > 1 else ''})")

        crosstalk_rms_values = []
        crosstalk_fft_values = []

        for i in range(iterations):
            # Play on play_channel but record on record_channel
            # Use multi-channel raw operation: play on one, record on other
            play_data = np.zeros((len(reference), NUM_CHANNELS), dtype=np.float32)
            play_data[:, play_channel - 1] = reference

            recorded_all = driver.raw_play_record(
                play_data, channel=list(range(1, NUM_CHANNELS + 1)),
                sample_rate=tone_sr
            )

            # Extract the recorded channel
            if len(recorded_all.shape) > 1:
                recorded = recorded_all[:, record_channel - 1]
            else:
                recorded = recorded_all

            if apply_calibration:
                record_gain = self._calibrated_record_gains.get(int(record_channel), 0.0)
                if record_gain != 0.0:
                    recorded = recorded * (10.0 ** (record_gain / 20.0))

            # RMS-based crosstalk (broadband)
            rec_level_dbfs = self._calculate_rms_dbfs(recorded)
            crosstalk_rms = rec_level_dbfs - ref_level_dbfs
            crosstalk_rms_values.append(crosstalk_rms)

            # FFT-based crosstalk (at fundamental frequency only)
            freq_resolution = tone_sr / len(recorded)
            fund_bin = int(round(TEST_FREQUENCY / freq_resolution))
            fund_width = max(int(fund_bin * 0.01), 5)

            if len(recorded) > tone_sr:
                skip = int(0.5 * tone_sr)
                rec_trimmed = recorded[skip:-skip]
            else:
                rec_trimmed = recorded

            window = np.hanning(len(rec_trimmed))
            fft_rec = np.abs(np.fft.rfft(rec_trimmed * window))

            fund_start = max(0, fund_bin - fund_width)
            fund_end = min(len(fft_rec), fund_bin + fund_width + 1)
            rec_fund_power = np.sum(fft_rec[fund_start:fund_end] ** 2)

            # Compare with reference fundamental power
            if len(reference) > tone_sr:
                ref_trimmed = reference[int(0.5 * tone_sr):-int(0.5 * tone_sr)]
            else:
                ref_trimmed = reference
            ref_window = np.hanning(len(ref_trimmed))
            fft_ref = np.abs(np.fft.rfft(ref_trimmed * ref_window))
            ref_fund_power = np.sum(fft_ref[fund_start:min(len(fft_ref), fund_end)] ** 2)

            if ref_fund_power > 0 and rec_fund_power > 0:
                crosstalk_fft = 10.0 * np.log10(rec_fund_power / ref_fund_power)
            else:
                crosstalk_fft = -120.0
            crosstalk_fft_values.append(crosstalk_fft)

            if iterations > 1:
                logger.console(f"  [{i+1}] RMS: {crosstalk_rms:.1f} dB, FFT: {crosstalk_fft:.1f} dB")

        rms_clean, rms_rejected = self._reject_outliers(crosstalk_rms_values)
        fft_clean, fft_rejected = self._reject_outliers(crosstalk_fft_values)

        crosstalk_rms_mean = float(np.mean(rms_clean))
        crosstalk_fft_mean = float(np.mean(fft_clean))

        # Noise floor: RMS of recorded signal on the leakage channel
        noise_floor_dbfs = float(np.mean([self._calculate_rms_dbfs(np.zeros(1000))])) if max(crosstalk_rms_values) < -100 else rec_level_dbfs

        crosstalk_score = self._score_metric('crosstalk_db', crosstalk_fft_mean)

        result = {
            'play_channel': play_channel,
            'record_channel': record_channel,
            'crosstalk_db': round(crosstalk_rms_mean, 1),
            'crosstalk_at_fundamental_db': round(crosstalk_fft_mean, 1),
            'crosstalk_score': crosstalk_score,
            'play_level_dbfs': round(ref_level_dbfs, 1),
            'record_level_dbfs': round(rec_level_dbfs, 1),
            'noise_floor_dbfs': round(noise_floor_dbfs, 1),
            'iterations': iterations,
            'outliers_rejected': len(rms_rejected) + len(fft_rejected),
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

        logger.console(f"  Crosstalk (RMS):  {crosstalk_rms_mean:.1f} dB")
        logger.console(f"  Crosstalk (Fund): {crosstalk_fft_mean:.1f} dB [{crosstalk_score}]")
        logger.console(f"  Play level:  {ref_level_dbfs:.1f} dBFS")
        logger.console(f"  Record level: {rec_level_dbfs:.1f} dBFS")

        return result

    @keyword("MEASURE EE FREQUENCY RESPONSE")
    def measure_ee_frequency_response(self, channel: int = 2,
                                       frequencies: str = "100,500,1000,2000,5000,10000,15000",
                                       level_dbfs: float = TEST_LEVEL_DBFS,
                                       duration_sec: float = 5.0,
                                       apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Measure frequency response through End Equipment.

        Generates sine tones at multiple frequencies, plays each through
        OC->EE->OC path, and measures the gain at each frequency.
        Reports flatness, -3dB bandwidth, and per-frequency THD.

        Args:
            channel: Channel to play/record on (default: 2).
            frequencies: Comma-separated list of frequencies in Hz
                        (default: "100,500,1000,2000,5000,10000,15000").
            level_dbfs: Signal level in dBFS (default: -26.0).
            duration_sec: Tone duration in seconds per frequency (default: 5.0).
            apply_calibration: Apply OC gains (default: True).

        Returns:
            Dictionary with frequency_response list, flatness metrics, bandwidth.

        Usage:
            ${result}=    MEASURE EE FREQUENCY RESPONSE    channel=2
            ${result}=    MEASURE EE FREQUENCY RESPONSE    channel=1    frequencies=20,100,1000,10000,20000
        """
        driver = self._get_driver()
        apply_calibration = self._parse_bool(apply_calibration)
        baseline = self._get_oc_baseline(channel)

        # Parse frequencies
        freq_list = [float(f.strip()) for f in str(frequencies).split(',')]

        logger.console(f"\n[MEASURE EE FREQUENCY RESPONSE] Channel {channel}")
        logger.console(f"  Frequencies: {freq_list}")
        logger.console(f"  Level: {level_dbfs} dBFS, Duration: {duration_sec}s per frequency")

        frequency_response = []
        gains = []

        for freq in freq_list:
            # Generate sine tone at this frequency
            num_samples = int(duration_sec * self._sample_rate)
            t = np.arange(num_samples, dtype=np.float32) / self._sample_rate
            amplitude = 10.0 ** (level_dbfs / 20.0)
            tone = (amplitude * np.sin(2.0 * np.pi * freq * t)).astype(np.float32)

            # Measure input level
            input_rms = self._calculate_rms_dbfs(tone)

            if apply_calibration:
                tone = self._apply_oc_play_gain(tone, channel)

            # Play and record
            recorded = driver.raw_play_record(tone, channel=channel, sample_rate=self._sample_rate)

            if apply_calibration:
                record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
                if record_gain != 0.0:
                    recorded = recorded * (10.0 ** (record_gain / 20.0))

            # Measure output level and gain
            output_rms = self._calculate_rms_dbfs(recorded)
            gain_db = output_rms - input_rms

            # Measure THD at this frequency
            thd_result = self._calculate_thd(recorded, freq, self._sample_rate)

            freq_entry = {
                'frequency_hz': freq,
                'gain_db': round(gain_db, 2),
                'thd_percent': round(thd_result['thd_percent'], 4),
                'output_rms_dbfs': round(output_rms, 1),
            }
            frequency_response.append(freq_entry)
            gains.append(gain_db)

            logger.console(f"  {freq:>8.0f} Hz: gain={gain_db:+.2f} dB, THD={thd_result['thd_percent']:.4f}%")

        # Calculate relative gains (reference = 1kHz or closest frequency)
        ref_freq = min(freq_list, key=lambda f: abs(f - 1000.0))
        ref_idx = freq_list.index(ref_freq)
        ref_gain = gains[ref_idx]

        for entry in frequency_response:
            entry['relative_gain_db'] = round(entry['gain_db'] - ref_gain, 2)

        # Flatness metric
        relative_gains = [g - ref_gain for g in gains]
        max_deviation_db = max(relative_gains) - min(relative_gains) if relative_gains else 0.0

        # Calculate -3dB bandwidth
        bandwidth_3db_low = freq_list[0]  # Default to first/last
        bandwidth_3db_high = freq_list[-1]
        for i, rg in enumerate(relative_gains):
            if rg >= -3.0:
                bandwidth_3db_low = freq_list[i]
                break
        for i in range(len(relative_gains) - 1, -1, -1):
            if relative_gains[i] >= -3.0:
                bandwidth_3db_high = freq_list[i]
                break

        flatness_score = self._score_metric('freq_response_deviation_db', max_deviation_db)

        result = {
            'channel': channel,
            'frequency_response': frequency_response,
            'reference_frequency_hz': ref_freq,
            'reference_gain_db': round(ref_gain, 2),
            'max_deviation_db': round(max_deviation_db, 2),
            'bandwidth_3db_low_hz': bandwidth_3db_low,
            'bandwidth_3db_high_hz': bandwidth_3db_high,
            'flatness_score': flatness_score,
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

        logger.console(f"\n  Reference: {ref_freq:.0f} Hz @ {ref_gain:+.2f} dB")
        logger.console(f"  Max deviation: {max_deviation_db:.2f} dB [{flatness_score}]")
        logger.console(f"  -3dB bandwidth: {bandwidth_3db_low:.0f} - {bandwidth_3db_high:.0f} Hz")

        return result

    @keyword("MEASURE EE AUDIO PATH")
    def measure_ee_audio_path(self, input_file: str,
                               channel: int = 2,
                               iterations: int = 1,
                               apply_calibration: bool = True,
                               save_recordings: bool = True,
                               output_dir: Optional[str] = None) -> Dict[str, Any]:
        """
        Play arbitrary audio through EE, record output, and compare quality.

        Unlike MEASURE EE THD/SNR which require sine tones, this keyword
        works with ANY audio content (music, speech, noise). It plays the
        input file through OC->EE->OC and measures quality using
        content-agnostic metrics: SDR, spectral difference, XCF, and artifacts.

        Args:
            input_file: Path to ANY WAV file to play through EE.
            channel: Channel to play/record on (default: 2).
            iterations: Number of iterations (default: 1).
            apply_calibration: Apply OC gains and baseline comparison (default: True).
            save_recordings: Save raw recordings to disk (default: True).
            output_dir: Optional output directory for recordings.

        Returns:
            Dictionary with SDR, spectral diff, XCF, gain, latency, artifacts,
            and EE delta values.

        Usage:
            ${result}=    MEASURE EE AUDIO PATH    music.wav    channel=2    iterations=3
            ${result}=    MEASURE EE AUDIO PATH    speech.wav    channel=1
        """
        driver = self._get_driver()
        iterations = int(iterations)
        apply_calibration = self._parse_bool(apply_calibration)
        save_recordings = self._parse_bool(save_recordings)
        baseline = self._get_oc_baseline(channel)

        # Read input file
        tone_sr, tone_float = self._read_tone_file(str(input_file))
        reference = self._get_mono_channel(tone_float, channel)

        # Measure reference level before gain
        ref_rms_dbfs = self._calculate_rms_dbfs(reference)

        if apply_calibration:
            reference = self._apply_oc_play_gain(reference, channel)

        logger.console(f"\n[MEASURE EE AUDIO PATH] Channel {channel} ({iterations} iteration{'s' if iterations > 1 else ''})")
        logger.console(f"  Input: {input_file}")
        logger.console(f"  apply_calibration: {apply_calibration}")
        logger.console(f"  OC baseline latency: {baseline.get('latency_ms', 0.0):.3f} ms")

        sdr_values = []
        xcf_values = []
        latency_values = []
        gain_values = []
        spectral_mean_values = []
        click_counts = []
        glitch_counts = []
        silence_counts = []
        saved_files = []

        last_spectral_result = {}
        last_sdr_result = {}

        for i in range(iterations):
            recorded = driver.raw_play_record(reference, channel=channel, sample_rate=tone_sr)

            if apply_calibration:
                record_gain = self._calibrated_record_gains.get(int(channel), 0.0)
                if record_gain != 0.0:
                    recorded = recorded * (10.0 ** (record_gain / 20.0))

            if save_recordings:
                saved = self._save_recording(recorded, tone_sr, 'ee_audio_path', channel, i + 1, output_dir)
                saved_files.append(saved)

            # Measure latency
            lat_result = self._measure_latency_raw(reference, recorded, tone_sr)
            latency_samples = lat_result['lag_samples']
            latency_ms = lat_result['latency_ms']
            latency_values.append(latency_ms)

            # Gain difference
            rec_rms_dbfs = self._calculate_rms_dbfs(recorded)
            gain_diff = rec_rms_dbfs - ref_rms_dbfs
            gain_values.append(gain_diff)

            # XCF with refinement search
            search_range = 50
            skip_samples = int(0.5 * tone_sr)
            best_xcf = 0.0
            best_offset = latency_samples
            for offset in range(latency_samples - search_range, latency_samples + search_range + 1):
                xcf_val = self._compute_xcf_at_offset(reference, recorded, offset, skip_samples)
                if abs(xcf_val) > abs(best_xcf):
                    best_xcf = xcf_val
                    best_offset = offset
            xcf_values.append(abs(best_xcf))

            # SDR
            sdr_result = self._calculate_sdr(reference, recorded, tone_sr,
                                              latency_samples=best_offset,
                                              gain_compensation_db=gain_diff)
            sdr_values.append(sdr_result['sdr_db'])
            last_sdr_result = sdr_result

            # Spectral difference
            spectral_result = self._calculate_spectral_difference(reference, recorded, tone_sr,
                                                                    latency_samples=best_offset,
                                                                    gain_compensation_db=gain_diff)
            spectral_mean_values.append(spectral_result['mean_diff_db'])
            last_spectral_result = spectral_result

            # Artifacts
            cal_latency_ms = baseline.get('latency_ms', 0.0)
            skip_ms = cal_latency_ms + 3.0 if cal_latency_ms > 0 else VALIDATION_THRESHOLDS['buffer_edge_skip_ms']

            click_result = self._detect_clicks(recorded, tone_sr, skip_edges_ms=skip_ms)
            glitch_result = self._detect_glitches(recorded, tone_sr)
            silence_result = self._detect_silence(recorded, tone_sr, skip_edges_ms=skip_ms)

            click_counts.append(click_result['click_count'])
            glitch_counts.append(glitch_result['glitch_count'])
            silence_counts.append(silence_result['silence_count'])

            if iterations > 1:
                logger.console(f"  [{i+1}] SDR: {sdr_result['sdr_db']:.1f} dB, "
                              f"XCF: {abs(best_xcf):.4f}, "
                              f"Latency: {latency_ms:.3f} ms")

        # Outlier rejection on continuous metrics
        sdr_clean, sdr_rej = self._reject_outliers(sdr_values)
        xcf_clean, xcf_rej = self._reject_outliers(xcf_values)
        lat_clean, lat_rej = self._reject_outliers(latency_values)

        sdr_mean = float(np.mean(sdr_clean))
        sdr_std = float(np.std(sdr_clean)) if len(sdr_clean) > 1 else 0.0
        xcf_mean = float(np.mean(xcf_clean))
        xcf_std = float(np.std(xcf_clean)) if len(xcf_clean) > 1 else 0.0
        lat_mean = float(np.mean(lat_clean))
        gain_mean = float(np.mean(gain_values))
        spectral_mean = float(np.mean(spectral_mean_values))

        # EE latency delta
        baseline_latency_ms = baseline.get('latency_ms', 0.0)
        ee_latency_ms = lat_mean - baseline_latency_ms if apply_calibration else 0.0

        total_rejected = len(sdr_rej) + len(xcf_rej) + len(lat_rej)

        # Scores
        latency_score = self._score_metric('ee_latency_delta_ms', abs(ee_latency_ms)) if apply_calibration \
            else self._score_metric('latency_ms', abs(lat_mean))
        xcf_score = self._score_metric('xcf', xcf_mean)
        sdr_score = self._score_metric('sdr_db', sdr_mean)
        spectral_diff_score = self._score_metric('spectral_diff_db', spectral_mean)
        click_score = self._score_metric('click_count', max(click_counts))
        glitch_score = self._score_metric('glitch_count', max(glitch_counts))
        silence_score = self._score_metric('silence_count', max(silence_counts))

        result = {
            'input_file': str(input_file),
            'channel': channel,
            'total_latency_ms': round(lat_mean, 3),
            'baseline_latency_ms': round(baseline_latency_ms, 3),
            'ee_latency_ms': round(ee_latency_ms, 3),
            'latency_score': latency_score,
            'xcf': round(xcf_mean, 6),
            'xcf_std': round(xcf_std, 6),
            'xcf_score': xcf_score,
            'gain_diff_db': round(gain_mean, 2),
            'sdr_db': round(sdr_mean, 1),
            'sdr_std': round(sdr_std, 1),
            'sdr_score': sdr_score,
            'distortion_rms_dbfs': round(last_sdr_result.get('distortion_rms_dbfs', -100), 1),
            'spectral_diff_mean_db': round(spectral_mean, 2),
            'spectral_diff_max_db': round(last_spectral_result.get('max_diff_db', 0), 2),
            'spectral_diff_max_freq_hz': round(last_spectral_result.get('max_diff_freq_hz', 0), 1),
            'spectral_diff_score': spectral_diff_score,
            'spectral_correlation': round(last_spectral_result.get('spectral_correlation', 0), 4),
            'click_count': int(max(click_counts)),
            'click_score': click_score,
            'glitch_count': int(max(glitch_counts)),
            'glitch_score': glitch_score,
            'silence_count': int(max(silence_counts)),
            'silence_score': silence_score,
            'apply_calibration': apply_calibration,
            'iterations': iterations,
            'outliers_rejected': total_rejected,
            'saved_files': saved_files,
            'status': 'success'
        }

        logger.console(f"\n  --- Results ---")
        logger.console(f"  EE Latency:     {ee_latency_ms:.3f} ms (total: {lat_mean:.3f} ms) [{latency_score}]")
        logger.console(f"  XCF:            {xcf_mean:.4f} +/- {xcf_std:.4f} [{xcf_score}]")
        logger.console(f"  SDR:            {sdr_mean:.1f} dB +/- {sdr_std:.1f} [{sdr_score}]")
        logger.console(f"  Gain:           {gain_mean:+.2f} dB")
        logger.console(f"  Spectral Diff:  {spectral_mean:.2f} dB mean [{spectral_diff_score}]")
        logger.console(f"  Clicks: {max(click_counts)} [{click_score}] | "
                       f"Glitches: {max(glitch_counts)} [{glitch_score}] | "
                       f"Silence: {max(silence_counts)} [{silence_score}]")

        return result

    @keyword("CHARACTERIZE EE")
    def characterize_ee(self, channels: str = "1,2",
                        iterations: int = 3,
                        equipment_name: str = "External Equipment",
                        apply_calibration: bool = True,
                        save_recordings: bool = True,
                        output_dir: Optional[str] = None,
                        mode: str = "sine",
                        audio_file: Optional[str] = None) -> Dict[str, Any]:
        """
        Complete EE characterization across specified channels.

        Supports two measurement modes:
        - "sine" (default): Uses standard sine/burst tones for THD, SNR, THDN,
          Gain, XCF, Latency, and Artifact measurements.
        - "audio": Uses any arbitrary WAV file (music, speech, noise) and
          measures SDR, spectral difference, XCF, Latency, and Artifacts.
        - "auto": Auto-detects whether the audio_file is a sine tone and
          selects the appropriate mode.

        Args:
            channels: Comma-separated channel numbers or "all" for 1-8.
            iterations: Number of iterations per measurement (default: 3).
            equipment_name: Descriptive name for the EE.
            apply_calibration: Apply OC gains and baseline comparison.
            save_recordings: Save raw recordings (default: True).
            output_dir: Optional output directory for recordings.
            mode: "sine" (default), "audio", or "auto".
            audio_file: Path to WAV file for mode="audio" or "auto".
                       Required when mode="audio". Ignored when mode="sine".

        Returns:
            Dictionary with channel_results, stereo_coherency, and summary.

        Usage:
            # Sine-based (default):
            ${result}=    CHARACTERIZE EE    channels=1,2    iterations=3

            # Arbitrary audio:
            ${result}=    CHARACTERIZE EE    channels=1,2    mode=audio    audio_file=music.wav

            # Auto-detect:
            ${result}=    CHARACTERIZE EE    channels=1,2    mode=auto    audio_file=speech.wav
        """
        iterations = int(iterations)
        apply_calibration = self._parse_bool(apply_calibration)
        save_recordings = self._parse_bool(save_recordings)
        mode = str(mode).strip().lower()

        # Parse channels
        channels_str = str(channels).strip().lower()
        if channels_str == 'all':
            channel_list = list(range(1, NUM_CHANNELS + 1))
        else:
            channel_list = [int(c.strip()) for c in channels_str.split(',')]

        # Resolve mode
        effective_mode = mode
        if mode == 'auto':
            if audio_file:
                tone_sr, tone_data = self._read_tone_file(str(audio_file))
                mono = self._get_mono_channel(tone_data, 1)
                detect = self._detect_sine_tone(mono, tone_sr)
                effective_mode = 'sine' if detect['is_sine'] else 'audio'
                logger.console(f"  Auto-detect: {'sine tone' if detect['is_sine'] else 'arbitrary audio'} "
                              f"(freq={detect['detected_frequency_hz']:.0f} Hz, "
                              f"confidence={detect['confidence']:.2f})")
            else:
                effective_mode = 'sine'  # No file provided, default to sine

        if effective_mode == 'audio' and not audio_file:
            raise ValueError("audio_file is required when mode='audio'. "
                           "Provide a WAV file path.")

        logger.console(f"\n{'='*60}")
        logger.console(f"EE CHARACTERIZATION: {equipment_name}")
        logger.console(f"Channels: {channel_list} | Iterations: {iterations} | Mode: {effective_mode}")
        if effective_mode == 'audio':
            logger.console(f"Audio file: {audio_file}")
        logger.console(f"{'='*60}")

        # Verify calibration
        baseline_check = self._get_oc_baseline(channel_list[0])
        if apply_calibration and not baseline_check.get('is_calibrated', False):
            logger.console("  WARNING: OC not calibrated. Results may be inaccurate.")

        channel_results = {}
        issues = []

        # Per-channel measurements
        for ch in channel_list:
            logger.console(f"\n--- Channel {ch} ({effective_mode} mode) ---")

            try:
                if effective_mode == 'sine':
                    # Standard sine-based measurements
                    lat = self.measure_ee_latency(channel=ch, iterations=iterations,
                                                   apply_calibration=apply_calibration)
                    thd = self.measure_ee_thd(channel=ch, iterations=iterations,
                                               apply_calibration=apply_calibration)
                    snr = self.measure_ee_snr(channel=ch, iterations=iterations,
                                               apply_calibration=apply_calibration)
                    thdn = self.measure_ee_thdn(channel=ch, iterations=iterations,
                                                 apply_calibration=apply_calibration)
                    gain = self.measure_ee_gain(channel=ch, iterations=iterations,
                                                 apply_calibration=apply_calibration)
                    xcf = self.measure_ee_xcf(channel=ch, iterations=iterations,
                                               apply_calibration=apply_calibration)
                    artifacts = self.measure_ee_artifacts(channel=ch, iterations=iterations,
                                                          apply_calibration=apply_calibration,
                                                          save_recordings=save_recordings,
                                                          output_dir=output_dir)

                    ch_result = {
                        'mode': 'sine',
                        'ee_latency_ms': lat.get('ee_latency_ms', lat.get('total_latency_ms', 0)),
                        'total_latency_ms': lat.get('total_latency_ms', 0),
                        'latency_score': lat.get('latency_score', 'N/A'),
                        'thd_percent': thd.get('thd_percent', 0),
                        'thd_score': thd.get('thd_score', 'N/A'),
                        'ee_thd_delta_percent': thd.get('ee_thd_delta_percent', 0),
                        'snr_db': snr.get('snr_db', 0),
                        'snr_score': snr.get('snr_score', 'N/A'),
                        'ee_snr_delta_db': snr.get('ee_snr_delta_db', 0),
                        'thdn_percent': thdn.get('thdn_percent', 0),
                        'thdn_db': thdn.get('thdn_db', -120),
                        'thdn_score': thdn.get('thdn_score', 'N/A'),
                        'gain_db': gain.get('gain_db', 0),
                        'ee_gain_delta_db': gain.get('ee_gain_delta_db', 0),
                        'xcf': xcf.get('xcf', 0),
                        'xcf_score': xcf.get('xcf_score', 'N/A'),
                        'click_count': artifacts.get('click_count', 0),
                        'glitch_count': artifacts.get('glitch_count', 0),
                        'silence_count': artifacts.get('silence_count', 0),
                        'click_score': artifacts.get('click_score', 'N/A'),
                        'glitch_score': artifacts.get('glitch_score', 'N/A'),
                        'silence_score': artifacts.get('silence_score', 'N/A'),
                    }

                    # Check for issues (sine mode)
                    for metric, score_key in [('THD', 'thd_score'), ('SNR', 'snr_score'),
                                               ('XCF', 'xcf_score'), ('THDN', 'thdn_score'),
                                               ('Clicks', 'click_score'), ('Glitches', 'glitch_score'),
                                               ('Silence', 'silence_score')]:
                        if ch_result.get(score_key) == 'Bad':
                            val_key = score_key.replace('_score', '_percent') if 'thd' in score_key or 'thdn' in score_key \
                                else score_key.replace('_score', '_db') if 'snr' in score_key \
                                else score_key.replace('_score', '') if 'xcf' in score_key \
                                else score_key.replace('_score', '_count')
                            val = ch_result.get(val_key, '?')
                            issues.append(f"CH{ch}: {metric} Bad ({val})")

                else:  # audio mode
                    # Arbitrary audio measurements
                    audio_path = self.measure_ee_audio_path(
                        input_file=str(audio_file), channel=ch,
                        iterations=iterations, apply_calibration=apply_calibration,
                        save_recordings=save_recordings, output_dir=output_dir)

                    ch_result = {
                        'mode': 'audio',
                        'ee_latency_ms': audio_path.get('ee_latency_ms', 0),
                        'total_latency_ms': audio_path.get('total_latency_ms', 0),
                        'latency_score': audio_path.get('latency_score', 'N/A'),
                        'sdr_db': audio_path.get('sdr_db', 0),
                        'sdr_score': audio_path.get('sdr_score', 'N/A'),
                        'spectral_diff_mean_db': audio_path.get('spectral_diff_mean_db', 0),
                        'spectral_diff_score': audio_path.get('spectral_diff_score', 'N/A'),
                        'spectral_correlation': audio_path.get('spectral_correlation', 0),
                        'gain_db': audio_path.get('gain_diff_db', 0),
                        'xcf': audio_path.get('xcf', 0),
                        'xcf_score': audio_path.get('xcf_score', 'N/A'),
                        'click_count': audio_path.get('click_count', 0),
                        'glitch_count': audio_path.get('glitch_count', 0),
                        'silence_count': audio_path.get('silence_count', 0),
                        'click_score': audio_path.get('click_score', 'N/A'),
                        'glitch_score': audio_path.get('glitch_score', 'N/A'),
                        'silence_score': audio_path.get('silence_score', 'N/A'),
                    }

                    # Check for issues (audio mode)
                    for metric, score_key in [('SDR', 'sdr_score'), ('Spectral', 'spectral_diff_score'),
                                               ('XCF', 'xcf_score'),
                                               ('Clicks', 'click_score'), ('Glitches', 'glitch_score'),
                                               ('Silence', 'silence_score')]:
                        if ch_result.get(score_key) == 'Bad':
                            val_key = score_key.replace('_score', '_db') if 'sdr' in score_key or 'spectral' in score_key \
                                else score_key.replace('_score', '') if 'xcf' in score_key \
                                else score_key.replace('_score', '_count')
                            val = ch_result.get(val_key, '?')
                            issues.append(f"CH{ch}: {metric} Bad ({val})")

                channel_results[ch] = ch_result

            except Exception as e:
                logger.console(f"  ERROR on channel {ch}: {e}")
                channel_results[ch] = {'error': str(e)}
                issues.append(f"CH{ch}: Error - {e}")

        # Stereo coherency for adjacent pairs
        stereo_coherency = {}
        pair_channels = [(channel_list[i], channel_list[i+1])
                         for i in range(0, len(channel_list) - 1, 2)]

        for left, right in pair_channels:
            logger.console(f"\n--- Stereo Coherency: CH{left}-CH{right} ---")
            try:
                # Use audio_file for coherency in audio mode, sine tone in sine mode
                coh_file = str(audio_file) if effective_mode == 'audio' and audio_file \
                    else self.get_sine_tone_file("mono")
                coh = self.measure_stereo_coherency(
                    coh_file, channel_left=left, channel_right=right
                )
                stereo_coherency[f'{left}_{right}'] = {
                    'coherent': coh.get('coherent', False),
                    'delay_ms': coh.get('delay_ms', 0),
                    'correlation': coh.get('correlation', 0),
                    'level_diff_db': coh.get('level_diff_db', 0),
                    'phase_match': coh.get('phase_match', False),
                    'issues': coh.get('issues', []),
                }
                if not coh.get('coherent', False):
                    issues.append(f"Stereo pair {left}-{right}: Not coherent")
            except Exception as e:
                logger.console(f"  Coherency error: {e}")
                stereo_coherency[f'{left}_{right}'] = {'error': str(e)}

        # Build summary — score keys depend on mode
        if effective_mode == 'sine':
            pass_score_keys = ['thd_score', 'snr_score', 'xcf_score',
                               'click_score', 'glitch_score', 'silence_score']
        else:
            pass_score_keys = ['sdr_score', 'spectral_diff_score', 'xcf_score',
                               'click_score', 'glitch_score', 'silence_score']

        channels_passed = sum(1 for ch, r in channel_results.items()
                              if 'error' not in r and
                              all(r.get(s) != 'Bad' for s in pass_score_keys))
        all_passed = len(issues) == 0

        summary = {
            'all_passed': all_passed,
            'total_channels': len(channel_list),
            'channels_passed': channels_passed,
            'channels_failed': len(channel_list) - channels_passed,
            'issues': issues,
        }

        logger.console(f"\n{'='*60}")
        logger.console(f"SUMMARY: {channels_passed}/{len(channel_list)} channels PASSED | "
                       f"{len(issues)} issue{'s' if len(issues) != 1 else ''}")
        if issues:
            for issue in issues:
                logger.console(f"  - {issue}")
        logger.console(f"{'='*60}")

        return {
            'equipment_name': equipment_name,
            'channels': channel_list,
            'iterations': iterations,
            'mode': effective_mode,
            'audio_file': str(audio_file) if audio_file else None,
            'channel_results': channel_results,
            'stereo_coherency': stereo_coherency,
            'summary': summary,
            'apply_calibration': apply_calibration,
            'status': 'success'
        }

    @keyword("GENERATE EE REPORT")
    def generate_ee_report(self, characterization_result: Dict[str, Any],
                            output_file: Optional[str] = None) -> Dict[str, Any]:
        """
        Generate a formatted EE characterization report.

        Takes the result dictionary from CHARACTERIZE EE and produces a
        structured text report with a table of per-channel results,
        stereo coherency status, and pass/fail summary.

        Args:
            characterization_result: Dictionary returned by CHARACTERIZE EE.
            output_file: Optional file path to save the report text.

        Returns:
            Dictionary with report_text, output_file path, and all_passed flag.

        Usage:
            ${char}=     CHARACTERIZE EE    channels=1,2    iterations=3
            ${report}=   GENERATE EE REPORT    ${char}
            ${report}=   GENERATE EE REPORT    ${char}    output_file=report.txt
        """
        import datetime

        cr = characterization_result
        equipment_name = cr.get('equipment_name', 'Unknown')
        channels = cr.get('channels', [])
        iterations = cr.get('iterations', 0)
        report_mode = cr.get('mode', 'sine')
        audio_file = cr.get('audio_file', None)
        channel_results = cr.get('channel_results', {})
        stereo_coherency = cr.get('stereo_coherency', {})
        summary = cr.get('summary', {})

        timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        lines = []
        lines.append("=" * 72)
        lines.append(f"EE CHARACTERIZATION REPORT: {equipment_name}")
        lines.append(f"Date: {timestamp}    Channels: {channels}    Iterations: {iterations}")
        lines.append(f"Mode: {report_mode}" + (f"    Audio: {audio_file}" if audio_file else ""))
        lines.append("=" * 72)
        lines.append("")

        # Channel results table — format depends on mode
        lines.append("CHANNEL RESULTS:")

        if report_mode == 'audio':
            header = (f"{'CH':>4} | {'Lat(ms)':>8} | {'SDR(dB)':>8} | {'SpecD(dB)':>9} | "
                      f"{'Gain(dB)':>8} | {'XCF':>7} | {'SpCorr':>7} | "
                      f"{'Clicks':>6} | {'Glitch':>6} | {'Silnce':>6}")
        else:
            header = (f"{'CH':>4} | {'Lat(ms)':>8} | {'THD(%)':>8} | {'SNR(dB)':>8} | "
                      f"{'Gain(dB)':>8} | {'XCF':>7} | {'THDN(%)':>8} | "
                      f"{'Clicks':>6} | {'Glitch':>6} | {'Silnce':>6}")

        sep = "-" * len(header)
        lines.append(sep)
        lines.append(header)
        lines.append(sep)

        for ch in channels:
            r = channel_results.get(ch, channel_results.get(str(ch), {}))
            if 'error' in r:
                lines.append(f"{ch:>4} | {'ERROR':^{len(header)-7}}")
                continue

            if report_mode == 'audio':
                line = (f"{ch:>4} | "
                        f"{r.get('ee_latency_ms', 0):>8.2f} | "
                        f"{r.get('sdr_db', 0):>8.1f} | "
                        f"{r.get('spectral_diff_mean_db', 0):>9.2f} | "
                        f"{r.get('gain_db', 0):>+8.2f} | "
                        f"{r.get('xcf', 0):>7.4f} | "
                        f"{r.get('spectral_correlation', 0):>7.4f} | "
                        f"{r.get('click_count', 0):>6} | "
                        f"{r.get('glitch_count', 0):>6} | "
                        f"{r.get('silence_count', 0):>6}")
            else:
                line = (f"{ch:>4} | "
                        f"{r.get('ee_latency_ms', 0):>8.2f} | "
                        f"{r.get('thd_percent', 0):>8.4f} | "
                        f"{r.get('snr_db', 0):>8.1f} | "
                        f"{r.get('gain_db', 0):>+8.2f} | "
                        f"{r.get('xcf', 0):>7.4f} | "
                        f"{r.get('thdn_percent', 0):>8.4f} | "
                        f"{r.get('click_count', 0):>6} | "
                        f"{r.get('glitch_count', 0):>6} | "
                        f"{r.get('silence_count', 0):>6}")
            lines.append(line)

        lines.append(sep)
        lines.append("")

        # Score summary per channel
        lines.append("QUALITY SCORES:")

        if report_mode == 'audio':
            score_header = (f"{'CH':>4} | {'Latency':>10} | {'SDR':>10} | {'Spectral':>10} | "
                            f"{'XCF':>10} | {'Clicks':>10} | "
                            f"{'Glitches':>10} | {'Silence':>10}")
        else:
            score_header = (f"{'CH':>4} | {'Latency':>10} | {'THD':>10} | {'SNR':>10} | "
                            f"{'XCF':>10} | {'THDN':>10} | {'Clicks':>10} | "
                            f"{'Glitches':>10} | {'Silence':>10}")

        score_sep = "-" * len(score_header)
        lines.append(score_sep)
        lines.append(score_header)
        lines.append(score_sep)

        for ch in channels:
            r = channel_results.get(ch, channel_results.get(str(ch), {}))
            if 'error' in r:
                continue

            if report_mode == 'audio':
                line = (f"{ch:>4} | "
                        f"{r.get('latency_score', 'N/A'):>10} | "
                        f"{r.get('sdr_score', 'N/A'):>10} | "
                        f"{r.get('spectral_diff_score', 'N/A'):>10} | "
                        f"{r.get('xcf_score', 'N/A'):>10} | "
                        f"{r.get('click_score', 'N/A'):>10} | "
                        f"{r.get('glitch_score', 'N/A'):>10} | "
                        f"{r.get('silence_score', 'N/A'):>10}")
            else:
                line = (f"{ch:>4} | "
                        f"{r.get('latency_score', 'N/A'):>10} | "
                        f"{r.get('thd_score', 'N/A'):>10} | "
                        f"{r.get('snr_score', 'N/A'):>10} | "
                        f"{r.get('xcf_score', 'N/A'):>10} | "
                        f"{r.get('thdn_score', 'N/A'):>10} | "
                        f"{r.get('click_score', 'N/A'):>10} | "
                        f"{r.get('glitch_score', 'N/A'):>10} | "
                        f"{r.get('silence_score', 'N/A'):>10}")
            lines.append(line)

        lines.append(score_sep)
        lines.append("")

        # Stereo coherency
        if stereo_coherency:
            lines.append("STEREO COHERENCY:")
            for pair_key, coh in stereo_coherency.items():
                if 'error' in coh:
                    lines.append(f"  Pair {pair_key}: ERROR - {coh['error']}")
                else:
                    status = "Coherent" if coh.get('coherent', False) else "NOT Coherent"
                    lines.append(f"  Pair {pair_key}: {status} "
                                f"(delay={coh.get('delay_ms', 0):.2f}ms, "
                                f"corr={coh.get('correlation', 0):.4f}, "
                                f"level_diff={coh.get('level_diff_db', 0):.1f}dB)")
            lines.append("")

        # Summary
        lines.append("=" * 72)
        passed = summary.get('channels_passed', 0)
        total = summary.get('total_channels', 0)
        num_issues = len(summary.get('issues', []))
        result_str = "PASSED" if summary.get('all_passed', False) else "FAILED"
        lines.append(f"RESULT: {result_str} | {passed}/{total} channels passed | {num_issues} issues")

        if summary.get('issues', []):
            lines.append("")
            lines.append("ISSUES:")
            for issue in summary['issues']:
                lines.append(f"  - {issue}")

        lines.append("=" * 72)

        report_text = "\n".join(lines)

        # Log to console
        logger.console(f"\n{report_text}")

        # Save to file if requested
        saved_path = None
        if output_file:
            output_path = Path(str(output_file))
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(report_text, encoding='utf-8')
            saved_path = str(output_path)
            logger.console(f"\nReport saved to: {saved_path}")

        return {
            'report_text': report_text,
            'output_file': saved_path,
            'all_passed': summary.get('all_passed', False),
            'status': 'success'
        }

    @keyword("GET BASELINE VALUES")
    def get_baseline_values(self, channel: int = 2) -> Dict[str, Any]:
        """
        Get stored OctaCapture baseline values for a channel.

        Baseline values are established by CALIBRATE OCTACAPTURE BASELINE
        and represent the OctaCapture's own contribution to the signal path.

        Args:
            channel: Channel number (default: 2).

        Returns:
            Dictionary with:
            - latency_ms: Baseline latency in milliseconds
            - gain_db: Baseline gain in decibels
            - thd_percent: Baseline THD percentage
            - snr_db: Baseline SNR in decibels
            - correlation: Baseline correlation

        Usage:
            ${baseline}=    GET BASELINE VALUES    channel=2
            Log    OctaCapture Latency: ${baseline}[latency_ms] ms
        """
        # Try to load from calibration file
        resources = get_resources_path()
        baseline_path = resources / 'calibration' / 'octacapture_calibration.json'

        if not baseline_path.exists():
            return {
                'latency_ms': 0.0,
                'gain_db': 0.0,
                'thd_percent': 0.0,
                'snr_db': 0.0,
                'correlation': 0.0,
                'is_calibrated': False
            }

        with open(baseline_path, 'r') as f:
            baseline = json.load(f)

        ch_key = str(channel)
        if ch_key not in baseline.get('channels', {}):
            return {
                'latency_ms': 0.0,
                'gain_db': 0.0,
                'thd_percent': 0.0,
                'snr_db': 0.0,
                'correlation': 0.0,
                'is_calibrated': False
            }

        ch_data = baseline['channels'][ch_key]
        return {
            'latency_ms': ch_data.get('latency_ms_mean', 0.0),
            'gain_db': ch_data.get('gain_db', 0.0),
            'thd_percent': ch_data.get('thd_percent', 0.0),
            'snr_db': ch_data.get('snr_db', 0.0),
            'correlation': ch_data.get('latency_correlation', 0.0),
            'is_calibrated': True,
            'sample_rate': baseline.get('sample_rate', 48000)
        }

    @keyword("SET BASELINE VALUES")
    def set_baseline_values(self, channel: int, latency_ms: float, gain_db: float,
                            thd_percent: float = 0.0, snr_db: float = 60.0,
                            correlation: float = 1.0) -> Dict[str, Any]:
        """
        Store OctaCapture baseline values for a channel.

        These values represent the OctaCapture's own contribution and are
        subtracted when measuring external equipment.

        Args:
            channel: Channel number.
            latency_ms: Baseline latency in milliseconds.
            gain_db: Baseline gain in decibels.
            thd_percent: Baseline THD percentage (default: 0.0).
            snr_db: Baseline SNR in decibels (default: 60.0).
            correlation: Baseline correlation (default: 1.0).

        Returns:
            Dictionary confirming saved values.

        Usage:
            SET BASELINE VALUES    channel=2    latency_ms=24.44    gain_db=14.66
        """
        resources = get_resources_path()
        baseline_path = resources / 'calibration' / 'octacapture_calibration.json'

        # Load existing or create new
        if baseline_path.exists():
            with open(baseline_path, 'r') as f:
                baseline = json.load(f)
        else:
            baseline = {
                'device': 'OCTA-CAPTURE',
                'sample_rate': self._sample_rate,
                'blocksize': self._blocksize,
                'channels': {}
            }

        # Update channel data
        baseline['channels'][str(channel)] = {
            'latency_ms_mean': latency_ms,
            'gain_db': gain_db,
            'thd_percent': thd_percent,
            'snr_db': snr_db,
            'latency_correlation': correlation
        }

        # Save
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        with open(baseline_path, 'w') as f:
            json.dump(baseline, f, indent=4)

        logger.console(f"Baseline saved for channel {channel}: latency={latency_ms}ms, gain={gain_db}dB")

        return {
            'channel': channel,
            'latency_ms': latency_ms,
            'gain_db': gain_db,
            'thd_percent': thd_percent,
            'snr_db': snr_db
        }

    # =========================================================================
    # Wave Merge/Split and Channel Coherency Keywords
    # =========================================================================

    @keyword("WAVE MERGE")
    def wave_merge(self, output_file: str, *input_files: str,
                   channels: Optional[List[int]] = None) -> Dict[str, Any]:
        """
        Merge multiple mono WAV files into a multi-channel WAV file.

        Combines separate mono recordings into a stereo or multi-channel file.
        Useful when OctaCapture records mono channels separately but you need
        stereo output for analysis.

        Args:
            output_file: Path to output multi-channel WAV file.
            *input_files: Paths to mono WAV files to merge.
            channels: Optional list specifying channel order (e.g., [1, 2] for L, R).

        Returns:
            Dictionary with:
            - output_file: Path to created file
            - num_channels: Number of channels in output
            - sample_rate: Sample rate of output
            - duration_sec: Duration in seconds
            - input_files: List of merged input files

        Usage:
            ${result}=    WAVE MERGE    stereo_out.wav    left.wav    right.wav
            Log    Created ${result}[num_channels]-channel file
        """
        if len(input_files) < 2:
            raise ValueError("At least 2 input files required for merge")

        # Read all input files
        signals = []
        sample_rates = []

        for i, input_file in enumerate(input_files):
            sr, data = wavfile.read(input_file)
            sample_rates.append(sr)

            # Convert to float
            if data.dtype == np.int16:
                data_float = data.astype(np.float32) / 32768.0
            elif data.dtype == np.int32:
                data_float = data.astype(np.float32) / 2147483648.0
            else:
                data_float = data.astype(np.float32)

            # Ensure mono
            if len(data_float.shape) > 1:
                data_float = data_float[:, 0]

            signals.append(data_float)
            logger.console(f"  Input {i+1}: {input_file} ({len(data_float)/sr:.2f} sec)")

        # Verify all sample rates match
        if len(set(sample_rates)) > 1:
            raise ValueError(f"Sample rates don't match: {sample_rates}")

        sr = sample_rates[0]

        # Find minimum length and truncate all to match
        min_length = min(len(s) for s in signals)
        signals = [s[:min_length] for s in signals]

        # Stack signals into multi-channel array
        multichannel = np.column_stack(signals)

        # Reorder channels if specified
        if channels:
            if len(channels) != len(signals):
                raise ValueError(f"channels list length ({len(channels)}) must match input count ({len(signals)})")
            # Create reordering
            reorder = [channels.index(i+1) for i in range(len(channels))]
            multichannel = multichannel[:, reorder]

        # Save as 16-bit WAV
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        out_16bit = np.int16(np.clip(multichannel, -1.0, 1.0) * 32767)
        wavfile.write(output_file, sr, out_16bit)

        logger.console(f"WAVE MERGE: Created {output_file}")
        logger.console(f"  Channels: {len(signals)}")
        logger.console(f"  Sample Rate: {sr} Hz")
        logger.console(f"  Duration: {min_length/sr:.2f} sec")

        return {
            'output_file': output_file,
            'num_channels': len(signals),
            'sample_rate': sr,
            'duration_sec': min_length / sr,
            'input_files': list(input_files)
        }

    @keyword("WAVE SPLIT")
    def wave_split(self, input_file: str, output_dir: Optional[str] = None,
                   prefix: str = "channel") -> Dict[str, Any]:
        """
        Split a multi-channel WAV file into separate mono WAV files.

        Extracts each channel from a stereo or multi-channel file into
        individual mono files. Useful for analyzing channels separately.

        Args:
            input_file: Path to multi-channel WAV file.
            output_dir: Directory for output files (default: same as input).
            prefix: Filename prefix (default: "channel").

        Returns:
            Dictionary with:
            - input_file: Original file path
            - num_channels: Number of channels extracted
            - sample_rate: Sample rate
            - output_files: List of created mono file paths

        Usage:
            ${result}=    WAVE SPLIT    stereo_recording.wav
            Log    Created files: ${result}[output_files]
        """
        # Read input file
        sr, data = wavfile.read(input_file)

        # Convert to float
        if data.dtype == np.int16:
            data_float = data.astype(np.float32) / 32768.0
        elif data.dtype == np.int32:
            data_float = data.astype(np.float32) / 2147483648.0
        else:
            data_float = data.astype(np.float32)

        # Check if multi-channel
        if len(data_float.shape) == 1:
            logger.console(f"WAVE SPLIT: Input is mono, nothing to split")
            return {
                'input_file': input_file,
                'num_channels': 1,
                'sample_rate': sr,
                'output_files': [input_file]
            }

        num_channels = data_float.shape[1]

        # Determine output directory
        if output_dir:
            out_dir = Path(output_dir)
        else:
            out_dir = Path(input_file).parent

        out_dir.mkdir(parents=True, exist_ok=True)

        # Extract and save each channel
        output_files = []
        base_name = Path(input_file).stem

        for ch in range(num_channels):
            channel_data = data_float[:, ch]

            # Create filename
            ch_name = f"{prefix}_{ch+1}" if prefix else f"{base_name}_ch{ch+1}"
            out_path = out_dir / f"{ch_name}.wav"

            # Save as 16-bit WAV
            out_16bit = np.int16(np.clip(channel_data, -1.0, 1.0) * 32767)
            wavfile.write(str(out_path), sr, out_16bit)

            output_files.append(str(out_path))
            logger.console(f"  Channel {ch+1}: {out_path}")

        logger.console(f"WAVE SPLIT: Split {input_file} into {num_channels} mono files")

        return {
            'input_file': input_file,
            'num_channels': num_channels,
            'sample_rate': sr,
            'duration_sec': len(data_float) / sr,
            'output_files': output_files
        }

    @keyword("CHECK CHANNEL COHERENCY")
    def check_channel_coherency(self, file_left: str, file_right: str,
                                max_delay_ms: float = 1.0,
                                min_correlation: float = 0.95) -> Dict[str, Any]:
        """
        Verify coherency between two mono channels (typically Left and Right).

        Checks that two channels are time-aligned and have high correlation,
        which indicates they originated from the same stereo source.
        Important when end equipment outputs stereo but OctaCapture records
        mono channels separately.

        Args:
            file_left: Path to first (left) mono WAV file.
            file_right: Path to second (right) mono WAV file.
            max_delay_ms: Maximum acceptable time difference in ms (default: 1.0).
            min_correlation: Minimum acceptable correlation (default: 0.95).

        Returns:
            Dictionary with:
            - coherent: Boolean - True if channels are coherent
            - delay_ms: Time delay between channels (+ = right leads)
            - correlation: Cross-correlation coefficient
            - level_diff_db: Level difference (right - left) in dB
            - phase_match: Boolean - True if same polarity
            - issues: List of detected issues

        Usage:
            ${result}=    CHECK CHANNEL COHERENCY    left.wav    right.wav
            Should Be True    ${result}[coherent]    Channels are not coherent
        """
        # Read both files
        sr_l, data_l = wavfile.read(file_left)
        sr_r, data_r = wavfile.read(file_right)

        # Verify sample rates match
        if sr_l != sr_r:
            raise ValueError(f"Sample rates don't match: {sr_l} vs {sr_r}")

        sr = sr_l

        # Convert to float
        if data_l.dtype == np.int16:
            left = data_l.astype(np.float32) / 32768.0
        else:
            left = data_l.astype(np.float32)

        if data_r.dtype == np.int16:
            right = data_r.astype(np.float32) / 32768.0
        else:
            right = data_r.astype(np.float32)

        # Ensure mono
        if len(left.shape) > 1:
            left = left[:, 0]
        if len(right.shape) > 1:
            right = right[:, 0]

        # Trim to same length
        min_len = min(len(left), len(right))
        left = left[:min_len]
        right = right[:min_len]

        # Calculate RMS levels
        left_rms = self._calculate_rms_dbfs(left)
        right_rms = self._calculate_rms_dbfs(right)
        level_diff_db = right_rms - left_rms

        # Cross-correlation to find delay and correlation
        # Use RMS normalization (not peak) to preserve relative amplitude info
        left_norm = left / (np.sqrt(np.mean(left**2)) + 1e-10)
        right_norm = right / (np.sqrt(np.mean(right**2)) + 1e-10)

        # Compute cross-correlation
        correlation_full = signal.correlate(right_norm, left_norm, mode='full')
        lags = signal.correlation_lags(len(right_norm), len(left_norm), mode='full')

        # Search within ±max_delay window
        max_search_samples = int(max_delay_ms * sr / 1000) * 10  # Search wider than threshold
        center_idx = len(lags) // 2
        search_start = max(0, center_idx - max_search_samples)
        search_end = min(len(lags), center_idx + max_search_samples)

        # Find peak correlation (both positive and negative for phase detection)
        search_corr = correlation_full[search_start:search_end]
        search_lags = lags[search_start:search_end]

        # Check both max and min correlation (for phase inversion)
        max_idx = np.argmax(search_corr)
        min_idx = np.argmin(search_corr)

        if abs(search_corr[max_idx]) > abs(search_corr[min_idx]):
            peak_idx = max_idx
            peak_corr = search_corr[max_idx]
            phase_inverted = False
        else:
            peak_idx = min_idx
            peak_corr = abs(search_corr[min_idx])
            phase_inverted = True

        peak_lag = search_lags[peak_idx]
        delay_ms = peak_lag / sr * 1000  # Positive = right leads

        # Normalize correlation to 0-1 range
        norm_factor = len(left_norm)
        correlation = abs(peak_corr) / norm_factor

        # Check for issues
        issues = []

        if abs(delay_ms) > max_delay_ms:
            issues.append(f"Delay {delay_ms:.3f}ms exceeds threshold {max_delay_ms}ms")

        if correlation < min_correlation:
            issues.append(f"Correlation {correlation:.4f} below threshold {min_correlation}")

        if phase_inverted:
            issues.append("Phase inverted between channels")

        if abs(level_diff_db) > 3.0:
            issues.append(f"Level difference {level_diff_db:.1f}dB exceeds 3dB")

        coherent = len(issues) == 0

        logger.console(f"CHANNEL COHERENCY CHECK")
        logger.console(f"  Left:  {file_left}")
        logger.console(f"  Right: {file_right}")
        logger.console(f"  Delay: {delay_ms:.3f} ms ({'right leads' if delay_ms > 0 else 'left leads'})")
        logger.console(f"  Correlation: {correlation:.4f}")
        logger.console(f"  Level Diff: {level_diff_db:+.2f} dB (R-L)")
        logger.console(f"  Phase Match: {'No (inverted)' if phase_inverted else 'Yes'}")
        logger.console(f"  COHERENT: {'YES' if coherent else 'NO'}")

        if issues:
            logger.console(f"  Issues:")
            for issue in issues:
                logger.console(f"    - {issue}")

        return {
            'coherent': coherent,
            'delay_ms': round(delay_ms, 3),
            'delay_samples': int(peak_lag),
            'correlation': round(correlation, 4),
            'level_left_dbfs': round(left_rms, 2),
            'level_right_dbfs': round(right_rms, 2),
            'level_diff_db': round(level_diff_db, 2),
            'phase_match': not phase_inverted,
            'phase_inverted': phase_inverted,
            'sample_rate': sr,
            'duration_sec': min_len / sr,
            'issues': issues,
            'max_delay_threshold_ms': max_delay_ms,
            'min_correlation_threshold': min_correlation
        }

    @keyword("MEASURE STEREO COHERENCY")
    def measure_stereo_coherency(self, input_file: str, channel_left: int = 1,
                                  channel_right: int = 2,
                                  max_delay_ms: float = 1.0,
                                  min_correlation: float = 0.95) -> Dict[str, Any]:
        """
        Measure coherency between two channels recorded from stereo output.

        Plays the same signal to two OctaCapture channels and records from
        two channels, then verifies the recorded signals are coherent.
        Used to validate that end equipment stereo output is properly aligned.

        Args:
            input_file: Path to input WAV file (will be played to both channels).
            channel_left: OctaCapture channel for left (default: 1).
            channel_right: OctaCapture channel for right (default: 2).
            max_delay_ms: Maximum acceptable delay between channels (default: 1.0).
            min_correlation: Minimum acceptable correlation (default: 0.95).

        Returns:
            Dictionary with coherency measurements (same as CHECK CHANNEL COHERENCY).

        Usage:
            ${result}=    MEASURE STEREO COHERENCY    test_tone.wav
            ...           channel_left=1    channel_right=2
            Should Be True    ${result}[coherent]
        """
        driver = self._get_driver()

        # Read input file
        sr, data = wavfile.read(input_file)
        if data.dtype == np.int16:
            reference = data.astype(np.float32) / 32768.0
        else:
            reference = data.astype(np.float32)
        if len(reference.shape) > 1:
            reference = reference[:, 0]

        logger.console(f"MEASURE STEREO COHERENCY")
        logger.console(f"  Input: {input_file}")
        logger.console(f"  Left Channel: {channel_left}")
        logger.console(f"  Right Channel: {channel_right}")

        # Record from left channel
        logger.console(f"\n  Recording left channel...")
        recorded_left = driver.raw_play_record(reference, channel=channel_left, sample_rate=sr)

        # Record from right channel
        logger.console(f"  Recording right channel...")
        recorded_right = driver.raw_play_record(reference, channel=channel_right, sample_rate=sr)

        # Save temporary files for coherency check
        temp_dir = Path(os.environ.get('TEMP', '/tmp'))
        temp_left = temp_dir / 'coherency_left_temp.wav'
        temp_right = temp_dir / 'coherency_right_temp.wav'

        wavfile.write(str(temp_left), sr, np.int16(np.clip(recorded_left, -1.0, 1.0) * 32767))
        wavfile.write(str(temp_right), sr, np.int16(np.clip(recorded_right, -1.0, 1.0) * 32767))

        # Run coherency check
        result = self.check_channel_coherency(
            str(temp_left), str(temp_right),
            max_delay_ms=max_delay_ms,
            min_correlation=min_correlation
        )

        # Add recording info
        result['channel_left'] = channel_left
        result['channel_right'] = channel_right
        result['input_file'] = input_file

        # Cleanup temp files
        try:
            temp_left.unlink()
            temp_right.unlink()
        except Exception:
            pass

        return result

    # -------------------------------------------------------------------------
    # Multi-Channel Play/Record Operations
    # -------------------------------------------------------------------------

    @keyword("PLAY RECORD SIMULTANEOUS")
    def play_record_simultaneous(self,
                                   input_file: str,
                                   output_file: str,
                                   play_channels: Optional[List[int]] = None,
                                   record_channels: Optional[List[int]] = None,
                                   apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Play on multiple channels and record from specific channels simultaneously.

        Uses ASIO mode for true simultaneous multi-channel play/record.
        Applies calibration gains from calibration JSON file.

        Args:
            input_file: Path to multi-channel input WAV file.
            output_file: Path to save recorded multi-channel WAV file.
            play_channels: Channels to play on (default: all 8).
            record_channels: Channels to record from (default: same as play).
            apply_calibration: Whether to apply calibration gains (default: True).

        Returns:
            Dictionary with recorded file path and channel info.

        Usage:
            ${result}=    PLAY RECORD SIMULTANEOUS    ${input_8ch}    ${output}
            ...           play_channels=${None}    record_channels=[1,3,5,7]
        """
        from astra.external_devices.octacapture import OctaCaptureDriver

        # Parse channels - supports multiple formats (1234, "1,2,3,4", [1,2,3,4])
        if play_channels is None:
            play_channels = [1, 2, 3, 4, 5, 6, 7, 8]
        else:
            play_channels = self._parse_channels(play_channels)

        if record_channels is None:
            record_channels = play_channels
        else:
            record_channels = self._parse_channels(record_channels)

        # Read input file
        input_sr, input_data = wavfile.read(input_file)

        # Convert to float32
        if input_data.dtype == np.int16:
            input_data = input_data.astype(np.float32) / 32768.0
        elif input_data.dtype == np.int32:
            input_data = input_data.astype(np.float32) / 2147483648.0
        elif input_data.dtype != np.float32:
            input_data = input_data.astype(np.float32)

        # Get channel count
        if len(input_data.shape) == 1:
            input_channels = 1
            input_data = input_data.reshape(-1, 1)
        else:
            input_channels = input_data.shape[1]

        num_samples = input_data.shape[0]
        duration_sec = num_samples / input_sr

        logger.console("=" * 60)
        logger.console("PLAY RECORD SIMULTANEOUS")
        logger.console("=" * 60)
        logger.console(f"Input File: {input_file}")
        logger.console(f"Input Channels: {input_channels}")
        logger.console(f"Duration: {duration_sec:.2f} seconds")
        logger.console(f"Sample Rate: {input_sr} Hz")
        logger.console(f"Play Channels: {play_channels}")
        logger.console(f"Record Channels: {record_channels}")

        # Get OctaCapture driver
        driver = OctaCaptureDriver()
        driver.configure(sample_rate=input_sr, blocksize=self._blocksize)

        # Load calibration gains
        record_gains = {}
        if apply_calibration:
            cal_file = get_calibration_file_path()
            if cal_file.exists():
                with open(cal_file, 'r') as f:
                    cal_data = json.load(f)
                    for ch_key, ch_val in cal_data.get('channels', {}).items():
                        ch_num = int(ch_key.replace('channel_', ''))
                        record_gains[ch_num] = ch_val.get('gain_db', 0.0)
                logger.console(f"Calibration loaded from: {cal_file}")

        logger.console("-" * 60)
        logger.console("Playing and recording...")

        # Prepare play data for all play channels
        max_play_ch = max(play_channels)
        play_data = np.zeros((num_samples, max_play_ch), dtype=np.float32)
        for i, ch in enumerate(play_channels):
            src_ch = i % input_channels
            play_data[:, ch - 1] = input_data[:, src_ch]

        # Play and record
        recorded = driver.raw_play_record(play_data, channel=record_channels, sample_rate=input_sr)

        # Apply calibration gains to recorded data
        if apply_calibration and recorded is not None:
            if len(recorded.shape) == 1:
                ch = record_channels[0]
                gain_db = record_gains.get(ch, 0.0)
                gain_linear = 10 ** (gain_db / 20.0)
                recorded = recorded * gain_linear
            else:
                for i, ch in enumerate(record_channels):
                    gain_db = record_gains.get(ch, 0.0)
                    gain_linear = 10 ** (gain_db / 20.0)
                    recorded[:, i] = recorded[:, i] * gain_linear

        # Save recorded file
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Convert to int16 for saving
        recorded_int16 = np.clip(recorded * 32768.0, -32768, 32767).astype(np.int16)
        wavfile.write(str(output_path), input_sr, recorded_int16)

        logger.console(f"Recorded file saved: {output_file}")
        logger.console(f"Recorded channels: {record_channels}")
        logger.console("=" * 60)

        return {
            'input_file': input_file,
            'output_file': output_file,
            'play_channels': play_channels,
            'record_channels': record_channels,
            'sample_rate': input_sr,
            'duration_sec': duration_sec,
            'num_samples': num_samples,
            'calibration_applied': apply_calibration
        }

    @keyword("PLAY RECORD ALL CHANNELS")
    def play_record_all_channels(self,
                                  input_file: str,
                                  output_file: str,
                                  channels: Optional[List[int]] = None,
                                  apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Play multi-channel audio file and record all channels simultaneously.

        Uses ASIO mode for simultaneous play/record on all specified channels.
        Applies calibration gains from the calibration JSON file.

        Args:
            input_file: Path to multi-channel input WAV file (e.g., 8-channel).
            output_file: Path to save recorded multi-channel WAV file.
            channels: List of channels to use (default: [1,2,3,4,5,6,7,8]).
            apply_calibration: Whether to apply calibration gains (default: True).

        Returns:
            Dictionary with file paths and basic info.

        Usage:
            ${result}=    PLAY RECORD ALL CHANNELS    ${input_8ch}    ${output_8ch}
        """
        from astra.external_devices.octacapture import OctaCaptureDriver

        if channels is None:
            channels = [1, 2, 3, 4, 5, 6, 7, 8]

        # Read input file
        input_sr, input_data = wavfile.read(input_file)

        # Convert to float32
        if input_data.dtype == np.int16:
            input_data = input_data.astype(np.float32) / 32768.0
        elif input_data.dtype == np.int32:
            input_data = input_data.astype(np.float32) / 2147483648.0
        elif input_data.dtype != np.float32:
            input_data = input_data.astype(np.float32)

        # Get channel count
        if len(input_data.shape) == 1:
            input_channels = 1
            input_data = input_data.reshape(-1, 1)
        else:
            input_channels = input_data.shape[1]

        num_samples = input_data.shape[0]
        duration_sec = num_samples / input_sr

        logger.console("=" * 60)
        logger.console("PLAY RECORD ALL CHANNELS")
        logger.console("=" * 60)
        logger.console(f"Input File: {input_file}")
        logger.console(f"Input Channels: {input_channels}")
        logger.console(f"Duration: {duration_sec:.2f} seconds")
        logger.console(f"Sample Rate: {input_sr} Hz")
        logger.console(f"Channels to Play/Record: {channels}")

        # Get OctaCapture driver
        driver = OctaCaptureDriver(
            sample_rate=input_sr,
            blocksize=self._blocksize
        )

        # Load calibration gains if requested
        record_gains = [0.0] * 8
        if apply_calibration:
            cal_file = self._get_calibration_path()
            if cal_file.exists():
                with open(cal_file, 'r') as f:
                    cal_data = json.load(f)
                    record_gains = cal_data.get('record_gains', [0.0] * 8)[:8]
                logger.console(f"Calibration gains loaded from: {cal_file}")
            else:
                logger.console("No calibration file found - using 0 dB gains")

        logger.console("-" * 60)
        logger.console("Playing and recording...")

        # Prepare play data for all channels
        play_data = np.zeros((num_samples, max(channels)), dtype=np.float32)
        for i, ch in enumerate(channels):
            if i < input_channels:
                play_data[:, ch - 1] = input_data[:, i]
            else:
                play_data[:, ch - 1] = input_data[:, 0]  # Repeat first channel

        # Play and record all channels
        recorded = driver.raw_play_record(play_data, channel=channels, sample_rate=input_sr)

        # Apply calibration gains to recorded data
        if apply_calibration and recorded is not None:
            recorded_with_gain = np.zeros_like(recorded)
            for i, ch in enumerate(channels):
                if ch <= len(record_gains):
                    gain_linear = 10 ** (record_gains[ch - 1] / 20.0)
                    if len(recorded.shape) == 1:
                        recorded_with_gain = recorded * gain_linear
                    else:
                        recorded_with_gain[:, i] = recorded[:, i] * gain_linear
            recorded = recorded_with_gain

        # Save recorded file
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Convert to int16 for saving
        recorded_int16 = np.clip(recorded * 32768.0, -32768, 32767).astype(np.int16)
        wavfile.write(str(output_path), input_sr, recorded_int16)

        logger.console(f"Recorded file saved: {output_file}")
        logger.console("=" * 60)

        return {
            'input_file': input_file,
            'output_file': output_file,
            'channels': channels,
            'sample_rate': input_sr,
            'duration_sec': duration_sec,
            'num_samples': num_samples,
            'calibration_applied': apply_calibration
        }

    @keyword("ANALYZE RECORDED CHANNEL")
    def analyze_recorded_channel(self,
                                  recorded_file: str,
                                  channel: int = 1,
                                  reference_file: Optional[str] = None,
                                  reference_channel: Optional[int] = None) -> Dict[str, Any]:
        """
        Analyze a specific channel from a multi-channel recorded WAV file.

        Measures RMS level, peak level, and optionally correlates with reference.

        Args:
            recorded_file: Path to the recorded multi-channel WAV file.
            channel: Channel number to analyze (1-8).
            reference_file: Optional reference file for correlation.
            reference_channel: Channel in reference file to use (default: same as channel).

        Returns:
            Dictionary with analysis results.

        Usage:
            ${result}=    ANALYZE RECORDED CHANNEL    ${recorded_8ch}    channel=1
            ...           reference_file=${input_8ch}
        """
        # Read recorded file
        rec_sr, rec_data = wavfile.read(recorded_file)

        # Convert to float32
        if rec_data.dtype == np.int16:
            rec_data = rec_data.astype(np.float32) / 32768.0
        elif rec_data.dtype == np.int32:
            rec_data = rec_data.astype(np.float32) / 2147483648.0
        elif rec_data.dtype != np.float32:
            rec_data = rec_data.astype(np.float32)

        # Extract channel
        if len(rec_data.shape) == 1:
            if channel != 1:
                raise ValueError(f"Recorded file is mono, cannot extract channel {channel}")
            channel_data = rec_data
        else:
            if channel > rec_data.shape[1]:
                raise ValueError(f"Channel {channel} not in recorded file (max: {rec_data.shape[1]})")
            channel_data = rec_data[:, channel - 1]

        # Calculate RMS and peak levels
        rms = np.sqrt(np.mean(channel_data ** 2))
        peak = np.max(np.abs(channel_data))

        rms_dbfs = 20 * np.log10(rms + 1e-10)
        peak_dbfs = 20 * np.log10(peak + 1e-10)

        # Determine if signal is present (above noise floor)
        noise_floor_dbfs = -70.0
        signal_present = rms_dbfs > noise_floor_dbfs

        result = {
            'channel': channel,
            'rms_dbfs': round(rms_dbfs, 2),
            'peak_dbfs': round(peak_dbfs, 2),
            'signal_present': signal_present,
            'sample_rate': rec_sr,
            'num_samples': len(channel_data)
        }

        # Correlation and latency analysis if reference provided
        if reference_file:
            ref_sr, ref_data = wavfile.read(reference_file)

            # Convert reference to float32
            if ref_data.dtype == np.int16:
                ref_data = ref_data.astype(np.float32) / 32768.0
            elif ref_data.dtype == np.int32:
                ref_data = ref_data.astype(np.float32) / 2147483648.0
            elif ref_data.dtype != np.float32:
                ref_data = ref_data.astype(np.float32)

            # Get reference channel
            ref_ch = reference_channel if reference_channel else channel
            if len(ref_data.shape) == 1:
                ref_channel_data = ref_data
            else:
                if ref_ch > ref_data.shape[1]:
                    ref_channel_data = ref_data[:, 0]
                else:
                    ref_channel_data = ref_data[:, ref_ch - 1]

            # Trim to same length
            min_len = min(len(channel_data), len(ref_channel_data))
            rec_trimmed = channel_data[:min_len]
            ref_trimmed = ref_channel_data[:min_len]

            # Skip edges for more reliable measurement
            skip_samples = int(0.5 * rec_sr)  # Skip 0.5 seconds at start/end
            if min_len > 2 * skip_samples:
                rec_trimmed = rec_trimmed[skip_samples:-skip_samples]
                ref_trimmed = ref_trimmed[skip_samples:-skip_samples]

            # Normalize for correlation
            rec_norm = rec_trimmed / (np.max(np.abs(rec_trimmed)) + 1e-10)
            ref_norm = ref_trimmed / (np.max(np.abs(ref_trimmed)) + 1e-10)

            # Cross-correlation for latency
            search_window = int(0.5 * rec_sr)  # ±0.5 second search window
            correlation = signal.correlate(rec_norm, ref_norm, mode='full')
            mid = len(correlation) // 2

            # Search in window around zero lag
            start_idx = max(0, mid - search_window)
            end_idx = min(len(correlation), mid + search_window)
            search_region = correlation[start_idx:end_idx]

            # Find best match
            best_idx = np.argmax(np.abs(search_region))
            best_lag = best_idx - (mid - start_idx)
            best_corr = search_region[best_idx]

            # Normalize correlation
            norm_factor = np.sqrt(np.sum(rec_norm ** 2) * np.sum(ref_norm ** 2))
            correlation_value = best_corr / (norm_factor + 1e-10)

            latency_ms = (best_lag / rec_sr) * 1000.0

            result['correlation'] = round(abs(correlation_value), 4)
            result['latency_ms'] = round(latency_ms, 3)
            result['latency_samples'] = int(best_lag)
            result['phase_inverted'] = correlation_value < 0

        else:
            result['correlation'] = 0.0
            result['latency_ms'] = 0.0
            result['latency_samples'] = 0
            result['phase_inverted'] = False

        return result


# =============================================================================
# Command Line Interface
    @keyword("MEASURE BASELINE QUALITY")
    def measure_baseline_quality_alias(self, channel: int = 1,
                                       sine_tone_file=None,
                                       iterations: int = 3,
                                       apply_calibration=True):
        """Alias for MEASURE OC BASELINE QUALITY."""
        return self.measure_baseline_quality(
            channel=channel, sine_tone_file=sine_tone_file,
            iterations=iterations, apply_calibration=apply_calibration)


    @keyword("VALIDATE AUDIO PATH")
    def validate_audio_path(self,
                           channel: int = 2,
                           iterations: int = 6,
                           reject_outliers: bool = True,
                           expected_latency_ms: Optional[float] = None,
                           expected_gain_db: Optional[float] = None) -> Dict[str, Any]:
        """
        Comprehensive audio path validation with pass/fail result.

        Performs full two-signal validation with outlier rejection and
        compares results against validation thresholds.

        Args:
            channel: Channel to validate (default: 2).
            iterations: Number of test iterations (default: 6).
            reject_outliers: Whether to reject statistical outliers (default: True).
            expected_latency_ms: Expected latency for comparison (optional).
            expected_gain_db: Expected gain for comparison (optional).

        Returns:
            Dictionary with measurements, pass/fail status, and detailed results.

        Usage:
            ${result}=    VALIDATE AUDIO PATH    channel=2    iterations=6
            Should Be True    ${result['passed']}    Audio validation failed
        """
        driver = self._get_driver()

        logger.console("=" * 70)
        logger.console("COMPREHENSIVE AUDIO PATH VALIDATION")
        logger.console("=" * 70)
        logger.console(f"Channel: {channel}")
        logger.console(f"Iterations: {iterations}")
        logger.console(f"Outlier rejection: {reject_outliers}")

        # Prepare test signals
        burst_file = self.generate_tone_burst_file(
            frequency=1000.0, burst_duration_ms=50.0,
            silence_duration_ms=200.0, num_bursts=40, level_dbfs=-26.0
        )
        sine_file = self.generate_sine_tone_file(frequency=TEST_FREQUENCY, duration_sec=30.0)

        # Read signals
        burst_sr, burst_data = wavfile.read(burst_file)
        burst_ref = burst_data.astype(np.float32) / 32768.0 if burst_data.dtype == np.int16 else burst_data.astype(np.float32)
        if len(burst_ref.shape) > 1:
            burst_ref = burst_ref[:, 0]

        sine_sr, sine_data = wavfile.read(sine_file)
        sine_ref = sine_data.astype(np.float32) / 32768.0 if sine_data.dtype == np.int16 else sine_data.astype(np.float32)
        if len(sine_ref.shape) > 1:
            sine_ref = sine_ref[:, 0]

        # Collect measurements
        latencies = []
        correlations = []
        thd_values = []
        snr_values = []
        output_levels = []
        glitch_counts = []
        silence_counts = []

        # Phase 1: Latency (tone burst)
        logger.console(f"\n[Phase 1] Latency measurement ({iterations} iterations)...")
        for i in range(iterations):
            recorded = driver.raw_play_record(burst_ref, channel=channel, sample_rate=burst_sr)
            result = self._measure_latency_raw(burst_ref, recorded, burst_sr)
            latencies.append(result['latency_ms'])
            correlations.append(result['correlation'])
            glitch_result = self._detect_glitches(recorded, burst_sr)
            glitch_counts.append(glitch_result['glitch_count'])
            logger.console(f"  [{i+1}] Latency: {result['latency_ms']:.3f} ms, Corr: {result['correlation']:.4f}")

        # Phase 2: Quality (continuous sine)
        logger.console(f"\n[Phase 2] Quality measurement ({iterations} iterations)...")
        for i in range(iterations):
            recorded = driver.raw_play_record(sine_ref, channel=channel, sample_rate=sine_sr)
            level = self._calculate_rms_dbfs(recorded)
            output_levels.append(level)
            thd_result = self._calculate_thd(recorded, TEST_FREQUENCY, sine_sr)
            snr = self._calculate_snr(recorded, TEST_FREQUENCY, sine_sr)
            thd_values.append(thd_result['thd_percent'])
            snr_values.append(snr)
            silence_result = self._detect_silence(recorded, sine_sr)
            silence_counts.append(silence_result['silence_count'])
            logger.console(f"  [{i+1}] THD: {thd_result['thd_percent']:.4f}%, SNR: {snr:.1f} dB")

        # Outlier rejection
        rejected = {}
        if reject_outliers:
            logger.console("\n[Outlier Analysis]")
            latencies_clean, lat_rejected = self._reject_outliers(latencies)
            thd_clean, thd_rejected = self._reject_outliers(thd_values)
            snr_clean, snr_rejected = self._reject_outliers(snr_values)

            if lat_rejected:
                logger.console(f"  Latency outliers rejected: iterations {[i+1 for i in lat_rejected]}")
                rejected['latency'] = lat_rejected
            if thd_rejected:
                logger.console(f"  THD outliers rejected: iterations {[i+1 for i in thd_rejected]}")
                rejected['thd'] = thd_rejected
            if snr_rejected:
                logger.console(f"  SNR outliers rejected: iterations {[i+1 for i in snr_rejected]}")
                rejected['snr'] = snr_rejected

            if not rejected:
                logger.console("  No outliers detected")
        else:
            latencies_clean = latencies
            thd_clean = thd_values
            snr_clean = snr_values

        # Calculate final statistics
        latency_mean = float(np.mean(latencies_clean))
        latency_std = float(np.std(latencies_clean))
        correlation_mean = float(np.mean(correlations))
        thd_mean = float(np.mean(thd_clean))
        thd_std = float(np.std(thd_clean))
        snr_mean = float(np.mean(snr_clean))
        snr_std = float(np.std(snr_clean))

        # Calculate gain
        input_level = self._calculate_rms_dbfs(sine_ref)
        expected_rms = TEST_LEVEL_DBFS - SINE_CREST_FACTOR_DB
        path_loss = expected_rms - np.mean(output_levels)
        gain_db = float(path_loss + ASIO_OFFSET_DB)

        total_glitches = int(np.sum(glitch_counts))
        total_silence = int(np.sum(silence_counts))

        # Validation against thresholds
        logger.console("\n" + "=" * 70)
        logger.console("VALIDATION RESULTS")
        logger.console("=" * 70)

        issues = []
        warnings = []

        # Latency consistency check
        if latency_std > VALIDATION_THRESHOLDS['latency_std_max_ms']:
            issues.append(f"Latency jitter too high: {latency_std:.3f} ms > {VALIDATION_THRESHOLDS['latency_std_max_ms']} ms")
        logger.console(f"\n[Latency]")
        logger.console(f"  Mean: {latency_mean:.3f} ms")
        logger.console(f"  Std:  {latency_std:.3f} ms {'PASS' if latency_std <= VALIDATION_THRESHOLDS['latency_std_max_ms'] else 'FAIL'}")

        # Expected latency comparison
        if expected_latency_ms is not None:
            latency_diff = abs(latency_mean - expected_latency_ms)
            if latency_diff > 1.0:
                warnings.append(f"Latency differs from expected: {latency_mean:.3f} vs {expected_latency_ms:.3f} ms")
            logger.console(f"  Expected: {expected_latency_ms:.3f} ms (diff: {latency_diff:.3f} ms)")

        # Correlation check
        if correlation_mean < VALIDATION_THRESHOLDS['correlation_min']:
            issues.append(f"Correlation too low: {correlation_mean:.4f} < {VALIDATION_THRESHOLDS['correlation_min']}")
        logger.console(f"  Correlation: {correlation_mean:.4f} {'PASS' if correlation_mean >= VALIDATION_THRESHOLDS['correlation_min'] else 'FAIL'}")

        # THD check
        logger.console(f"\n[Distortion]")
        if thd_mean > VALIDATION_THRESHOLDS['thd_max_percent']:
            issues.append(f"THD too high: {thd_mean:.4f}% > {VALIDATION_THRESHOLDS['thd_max_percent']}%")
        logger.console(f"  THD: {thd_mean:.4f}% ± {thd_std:.4f}% {'PASS' if thd_mean <= VALIDATION_THRESHOLDS['thd_max_percent'] else 'FAIL'}")

        # SNR check
        if snr_mean < VALIDATION_THRESHOLDS['snr_min_db']:
            issues.append(f"SNR too low: {snr_mean:.1f} dB < {VALIDATION_THRESHOLDS['snr_min_db']} dB")
        logger.console(f"  SNR: {snr_mean:.1f} dB ± {snr_std:.1f} dB {'PASS' if snr_mean >= VALIDATION_THRESHOLDS['snr_min_db'] else 'FAIL'}")

        # Gain check
        logger.console(f"\n[Gain]")
        logger.console(f"  Measured: {gain_db:.2f} dB")
        if expected_gain_db is not None:
            gain_diff = abs(gain_db - expected_gain_db)
            if gain_diff > VALIDATION_THRESHOLDS['level_tolerance_db']:
                issues.append(f"Gain differs from expected: {gain_db:.2f} vs {expected_gain_db:.2f} dB")
            logger.console(f"  Expected: {expected_gain_db:.2f} dB (diff: {gain_diff:.2f} dB)")

        # Artifact check
        logger.console(f"\n[Artifacts]")
        logger.console(f"  Glitches: {total_glitches}")
        logger.console(f"  Silence gaps: {total_silence}")
        if total_glitches > 0:
            issues.append(f"Glitches detected: {total_glitches}")

        # Final verdict
        passed = len(issues) == 0
        logger.console("\n" + "=" * 70)
        if passed:
            logger.console("VALIDATION: PASSED")
        else:
            logger.console("VALIDATION: FAILED")
            for issue in issues:
                logger.console(f"  - {issue}")
        if warnings:
            logger.console("WARNINGS:")
            for warning in warnings:
                logger.console(f"  - {warning}")
        logger.console("=" * 70)

        return {
            'passed': passed,
            'channel': channel,
            'iterations': iterations,
            'outliers_rejected': rejected,

            # Latency
            'latency_ms_mean': round(latency_mean, 3),
            'latency_ms_std': round(latency_std, 3),
            'latency_samples': int(latency_mean * self._sample_rate / 1000),
            'correlation': round(correlation_mean, 4),

            # Quality
            'thd_percent': round(thd_mean, 4),
            'thd_std': round(thd_std, 4),
            'snr_db': round(snr_mean, 1),
            'snr_std': round(snr_std, 1),

            # Gain
            'gain_db': round(gain_db, 2),

            # Artifacts
            'glitch_count': total_glitches,
            'silence_count': total_silence,

            # Issues
            'issues': issues,
            'warnings': warnings,

            # Raw data
            'latency_measurements': latencies,
            'thd_measurements': thd_values,
            'snr_measurements': snr_values,

            # Thresholds used
            'thresholds': dict(VALIDATION_THRESHOLDS)
        }


# =============================================================================
# Simple Measurement Keywords (User-Facing)
# =============================================================================

    @keyword("MEASURE LATENCY")
    def measure_latency(self, input_file: str, channel: int = 2) -> Dict[str, Any]:
        """
        Measure audio path latency using cross-correlation.

        Plays the input file and records, then measures the time delay
        between played and recorded signals using cross-correlation.

        Args:
            input_file: Path to input WAV file (tone burst recommended).
            channel: Channel to play/record on (default: 2).

        Returns:
            Dictionary with:
            - latency_ms: Latency in milliseconds
            - latency_samples: Latency in samples
            - sample_rate: Sample rate used

        Usage:
            ${result}=    MEASURE LATENCY    tone_burst.wav    channel=2
            Log    Latency: ${result}[latency_ms] ms
        """
        driver = self._get_driver()

        # Read input file
        sr, data = wavfile.read(input_file)
        if data.dtype == np.int16:
            reference = data.astype(np.float32) / 32768.0
        else:
            reference = data.astype(np.float32)
        if len(reference.shape) > 1:
            reference = reference[:, 0]

        # Play and record
        recorded = driver.raw_play_record(reference, channel=channel, sample_rate=sr)

        # Measure latency
        result = self._measure_latency_raw(reference, recorded, sr)

        return {
            'latency_ms': round(result['latency_ms'], 3),
            'latency_samples': result['lag_samples'],
            'sample_rate': sr
        }

    @keyword("MEASURE CROSS CORRELATION")
    def measure_cross_correlation(self, input_file: str, channel: int = 2) -> Dict[str, Any]:
        """
        Measure cross-correlation between played and recorded signals.

        Cross-correlation indicates signal similarity and phase alignment.
        Value of 1.0 means perfect match, 0.0 means no correlation.

        Args:
            input_file: Path to input WAV file.
            channel: Channel to play/record on (default: 2).

        Returns:
            Dictionary with:
            - correlation: Cross-correlation value (0.0 to 1.0)
            - phase_degrees: Phase shift (0 or 180 degrees)

        Usage:
            ${result}=    MEASURE CROSS CORRELATION    sine_tone.wav    channel=2
            Log    Correlation: ${result}[correlation]
        """
        driver = self._get_driver()

        # Read input file
        sr, data = wavfile.read(input_file)
        if data.dtype == np.int16:
            reference = data.astype(np.float32) / 32768.0
        else:
            reference = data.astype(np.float32)
        if len(reference.shape) > 1:
            reference = reference[:, 0]

        # Play and record
        recorded = driver.raw_play_record(reference, channel=channel, sample_rate=sr)

        # Measure correlation
        result = self._measure_latency_raw(reference, recorded, sr)

        return {
            'correlation': round(result['correlation'], 4),
            'phase_degrees': result['phase_degrees']
        }

    @keyword("MEASURE GAIN")
    def measure_gain(self, input_file: str, channel: int = 2,
                     apply_calibration: bool = True) -> Dict[str, Any]:
        """
        Measure gain (level difference) between input and recorded signals.

        Compares RMS levels of input and recorded signals.
        Optionally applies calibration gain correction.

        Args:
            input_file: Path to input WAV file.
            channel: Channel to play/record on (default: 2).
            apply_calibration: Whether to apply calibration gain (default: True).

        Returns:
            Dictionary with:
            - input_level_dbfs: Input signal level in dBFS
            - output_level_dbfs: Recorded signal level in dBFS (raw)
            - gain_db: Measured gain (output - input)
            - calibration_gain_db: Calibration gain (if applied)

        Usage:
            ${result}=    MEASURE GAIN    sine_tone.wav    channel=2
            Log    Gain: ${result}[gain_db] dB
        """
        driver = self._get_driver()

        # Read input file
        sr, data = wavfile.read(input_file)
        if data.dtype == np.int16:
            reference = data.astype(np.float32) / 32768.0
        else:
            reference = data.astype(np.float32)
        if len(reference.shape) > 1:
            reference = reference[:, 0]

        # Play and record
        recorded = driver.raw_play_record(reference, channel=channel, sample_rate=sr)

        # Calculate levels
        input_level = self._calculate_rms_dbfs(reference)
        output_level = self._calculate_rms_dbfs(recorded)
        measured_gain = output_level - input_level

        # Get calibration gain
        cal_gain = self._calibrated_gains.get(channel, 0.0) if apply_calibration else 0.0

        return {
            'input_level_dbfs': round(input_level, 2),
            'output_level_dbfs': round(output_level, 2),
            'gain_db': round(measured_gain, 2),
            'calibration_gain_db': round(cal_gain, 2)
        }

    @keyword("MEASURE THD")
    def measure_thd(self, input_file: str, channel: int = 2,
                    fundamental_freq: float = 2000.0) -> Dict[str, Any]:
        """
        Measure Total Harmonic Distortion (THD) of recorded signal.

        Plays input file and analyzes recorded signal for harmonic distortion.

        Args:
            input_file: Path to input WAV file (sine tone recommended).
            channel: Channel to play/record on (default: 2).
            fundamental_freq: Expected fundamental frequency in Hz (default: 2000).

        Returns:
            Dictionary with:
            - thd_percent: THD as percentage
            - fundamental_db: Fundamental frequency level in dB
            - harmonics: Dictionary of harmonic levels

        Usage:
            ${result}=    MEASURE THD    sine_2kHz.wav    channel=2
            Log    THD: ${result}[thd_percent]%
        """
        driver = self._get_driver()

        # Read input file
        sr, data = wavfile.read(input_file)
        if data.dtype == np.int16:
            reference = data.astype(np.float32) / 32768.0
        else:
            reference = data.astype(np.float32)
        if len(reference.shape) > 1:
            reference = reference[:, 0]

        # Play and record
        recorded = driver.raw_play_record(reference, channel=channel, sample_rate=sr)

        # Calculate THD
        thd_result = self._calculate_thd(recorded, fundamental_freq, sr)

        return {
            'thd_percent': round(thd_result['thd_percent'], 4),
            'fundamental_db': round(thd_result.get('fundamental_db', 0), 2),
            'harmonics': thd_result.get('harmonics', {})
        }

    @keyword("MEASURE SNR")
    def measure_snr(self, input_file: str, channel: int = 2,
                    fundamental_freq: float = 2000.0) -> Dict[str, Any]:
        """
        Measure Signal-to-Noise Ratio (SNR) of recorded signal.

        Plays input file and analyzes recorded signal for noise level.

        Args:
            input_file: Path to input WAV file (sine tone recommended).
            channel: Channel to play/record on (default: 2).
            fundamental_freq: Expected fundamental frequency in Hz (default: 2000).

        Returns:
            Dictionary with:
            - snr_db: SNR in decibels
            - signal_level_db: Signal level in dB
            - noise_level_db: Noise floor level in dB

        Usage:
            ${result}=    MEASURE SNR    sine_2kHz.wav    channel=2
            Log    SNR: ${result}[snr_db] dB
        """
        driver = self._get_driver()

        # Read input file
        sr, data = wavfile.read(input_file)
        if data.dtype == np.int16:
            reference = data.astype(np.float32) / 32768.0
        else:
            reference = data.astype(np.float32)
        if len(reference.shape) > 1:
            reference = reference[:, 0]

        # Play and record
        recorded = driver.raw_play_record(reference, channel=channel, sample_rate=sr)

        # Calculate SNR
        snr_db = self._calculate_snr(recorded, fundamental_freq, sr)

        return {
            'snr_db': round(snr_db, 1)
        }

    @keyword("MEASURE XCF ALIGNED")
    def measure_xcf_aligned(self, reference_file: Optional[str] = None,
                            recorded_file: Optional[str] = None,
                            channel: int = 1, apply_calibration: bool = True,
                            sine_tone_file: Optional[str] = None) -> Dict[str, Any]:
        """Measure XCF with calibration-based latency alignment.
        If reference_file/recorded_file are not given, does a live play/record.
        Returns dict with xcf, xcf_score, alignment_samples."""
        channel = int(channel)
        apply_calibration = self._parse_bool(apply_calibration)
        if reference_file and recorded_file:
            ref_sr, ref_data = self._read_tone_file(reference_file)
            _, rec_data = self._read_tone_file(recorded_file)
            ref = self._get_mono_channel(ref_data, channel)
            rec = self._get_mono_channel(rec_data, channel)
        else:
            # Live play/record
            driver = self._get_driver()
            tone_sr, tone_float = self._read_tone_file(sine_tone_file)
            ref = self._get_mono_channel(tone_float, channel)
            play_gain = self._calibrated_play_gains.get(channel, 0.0) if apply_calibration else 0.0
            ref_play = np.clip(ref * (10.0 ** (play_gain / 20.0)), -1.0, 1.0) if play_gain != 0.0 else ref
            recorded = driver.raw_play_record(ref_play, channel=channel, sample_rate=tone_sr)
            rg = self._calibrated_record_gains.get(channel, 0.0) if apply_calibration else 0.0
            rec = recorded * (10.0 ** (rg / 20.0)) if rg != 0.0 else recorded
            ref_sr = tone_sr
        if apply_calibration:
            rg = self._calibrated_record_gains.get(int(channel), 0.0)
            if rg != 0.0:
                rec = rec * (10.0 ** (rg / 20.0))
        latency_samples = self._calibrated_latency_samples.get(int(channel), 0) if apply_calibration else 0
        xcf = self._calculate_xcf(ref, rec, ref_sr, latency_samples)
        xcf_score = self._score_metric('xcf', xcf)
        logger.console(f"[MEASURE XCF ALIGNED] CH{channel}: {xcf:.4f} [{xcf_score}] aligned_by={latency_samples}samp")
        return {'reference_file': reference_file, 'recorded_file': recorded_file,
                'channel': int(channel), 'xcf': round(xcf, 4), 'xcf_score': xcf_score,
                'alignment_samples': latency_samples, 'apply_calibration': apply_calibration,
                'status': 'success'}

    @keyword("CALIBRATE LATENCY")
    def calibrate_latency_simple(self, channel: int = 1,
                                 burst_file: Optional[str] = None,
                                 iterations: int = 5) -> Dict[str, Any]:
        """Simplified latency calibration. Delegates to CALIBRATE OC LATENCY."""
        return self.calibrate_oc_latency(channel=channel, burst_file=burst_file,
            iterations=iterations, apply_calibration=False)

    @keyword("PLAY RECORD MULTI CHANNEL")
    def play_record_multi_channel(self, input_file: str, channels: str = '1,2',
                                  play_channels: str = None,
                                  record_channels: str = None,
                                  output_file: Optional[str] = None,
                                  iterations: int = 1, apply_calibration: bool = True,
                                  output_dir: Optional[str] = None) -> Dict[str, Any]:
        """Play and record on specified channels (comma-separated list).
        Accepts channels=, play_channels=, or record_channels= parameter names.
        Returns dict with channel_results, play_channels, record_channels."""
        channel_str = play_channels or record_channels or channels
        channel_list = [int(c.strip()) for c in str(channel_str).split(',')]
        channel_results = []
        for ch in channel_list:
            result = self.play_record(
                input_file=input_file,
                channel=ch,
                apply_calibration=apply_calibration,
                output_dir=output_dir
            )
            channel_results.append(result)
        logger.console(f"[PLAY RECORD MULTI CHANNEL] Completed channels: {channel_list}")
        return {'channel_results': channel_results, 'channels': channel_list,
                'play_channels': channel_list, 'record_channels': channel_list,
                'apply_calibration': apply_calibration, 'status': 'success'}



# =============================================================================

if __name__ == "__main__":
    import sys
    if len(sys.argv) == 1:
        # No arguments: self-check on synthetic data. Arguments: the command line tool below.
        import tempfile, pathlib
        from scipy.io import wavfile
        # keep the check away from the real calibration folder
        _tmp = tempfile.mkdtemp()
        get_calibration_file_path = lambda: pathlib.Path(_tmp) / "runtime_calibration.json"
        api = AudioApi()
        sr = 48000
        t = np.arange(sr * 5) / sr
        amp = 10 ** (-26 / 20)
        rng = np.random.default_rng(1)
        pure = amp * np.sin(2 * np.pi * 2000 * t)
        def save(name, x):
            p = os.path.join(_tmp, name)
            wavfile.write(p, sr, np.int16(np.clip(x, -1, 1) * 32767))
            return p
        def check(name, ok):
            print(f"  {'ok  ' if ok else 'FAIL'} {name}")
            assert ok, name
        pure_f = save("pure.wav", pure)
        dist_f = save("dist.wav", pure + 0.01 * amp * np.sin(2 * np.pi * 4000 * t))
        noisy_f = save("noisy.wav", pure + rng.normal(0, (amp / np.sqrt(2)) / 100, t.size))
        click = pure.copy(); click[sr * 2] += 0.5
        click_f = save("click.wav", click)
        gap = pure.copy(); gap[sr * 2: sr * 2 + 2400] = 0
        gap_f = save("gap.wav", gap)
        broad = rng.normal(0, 0.05, t.size)   # a pure tone repeats every 24 samples, so use broadband noise
        broad_f = save("broad.wav", broad)
        d7_f = save("d7.wav", np.roll(broad, 7))
        c = dict(apply_calibration=False)
        check("ANALYZE FILE THD: pure tone ~0 %", api.analyze_file_thd(pure_f, **c)["thd_percent"] < 0.1)
        check("ANALYZE FILE THD: 1 % harmonic reads ~1 %", 0.7 < api.analyze_file_thd(dist_f, **c)["thd_percent"] < 1.3)
        check("ANALYZE FILE SNR: 40 dB noise reads ~40 dB", 37 < api.analyze_file_snr(noisy_f, **c)["snr_db"] < 43)
        check("ANALYZE FILE CLICKS: click found, pure clean", api.analyze_file_clicks(click_f, **c)["click_count"] >= 1 and api.analyze_file_clicks(pure_f, **c)["click_count"] == 0)
        check("ANALYZE FILE SILENCE: gap found, pure clean", api.analyze_file_silence(gap_f, **c)["silence_count"] >= 1 and api.analyze_file_silence(pure_f, **c)["silence_count"] == 0)
        r = api.analyze_file_xcf(d7_f, reference_file=broad_f, **c)
        check(f"ANALYZE FILE XCF: 7 sample delay found ({r['alignment_samples']})", r["xcf"] > 0.99 and abs(r["alignment_samples"]) == 7)
        tone = api.get_sine_tone_file()
        check("GET SINE TONE FILE creates the tone when missing", os.path.isfile(tone))
        cal = api.get_calibration()
        check("GET CALIBRATION returns a gains table", "gains" in cal and "is_calibrated" in cal)
        print("SELF-CHECK PASSED")
        sys.exit(0)

    import argparse

    parser = argparse.ArgumentParser(description="ASTRA Audio Processing API")
    parser.add_argument('--calibrate', action='store_true', help='Run calibration')
    parser.add_argument('--sine-tone', type=str, help='Custom sine tone file')
    parser.add_argument('--play-record', nargs=2, metavar=('IN', 'OUT'), help='Play and record')
    parser.add_argument('--channel', type=int, default=1, help='Channel (1-8)')
    parser.add_argument('--info', action='store_true', help='Show calibration info')

    args = parser.parse_args()

    api = AudioApi()

    if args.calibrate:
        api.calibrate(sine_tone_file=args.sine_tone)

    elif args.play_record:
        result = api.play_record(
            args.play_record[0],
            args.play_record[1],
            play_channel=args.channel,
            record_channel=args.channel
        )
        print(f"\nLatency: {result['latency_ms']:.3f} ms")
        print(f"Correlation: {result['correlation']:.4f}")

    elif args.info:
        cal = api.get_calibration()
        print(f"\nCalibrated: {cal['is_calibrated']}")
        print(f"File: {cal['calibration_file']}")
        if cal['is_calibrated']:
            print("\nChannel Gains:")
            for ch, gain in sorted(cal['gains'].items()):
                print(f"  Channel {ch}: {gain:.2f} dB")

    else:
        parser.print_help()
