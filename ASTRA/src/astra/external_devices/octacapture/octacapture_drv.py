#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
OctaCapture Device Driver for ASTRA Framework (ASIO Mode)
==========================================================

Low-level hardware interface for Roland Octa-Capture (UA-1010) audio interface.
Uses ASIO mode for low-latency, high-quality audio I/O with all 8 channels
accessible through a single device.

This module handles:
- ASIO device detection (single device with 10-12 channels)
- Software-side configuration (sample rate, buffer size for ASIO operations)
- Raw play/record operations via sounddevice with ASIO backend

ASIO Mode Benefits:
- Low latency (~5-6ms)
- All 8 channels accessible simultaneously
- High audio quality
- No sample rate conversion

IMPORTANT - Hardware Settings:
    Hardware settings (sample rate, SENS/gain, LINK mode, patch bay routing)
    MUST be configured using the Roland OCTA-CAPTURE Control Panel software
    or the device's front panel buttons. This driver CANNOT change hardware
    settings programmatically.

    The GET functions in this driver return CACHED values that may not reflect
    the actual hardware state. Always verify settings in the Control Panel.

IMPORTANT - ASIO Exclusive Access:
    ASIO mode requires exclusive access to the audio device. Before running,
    please CLOSE all other applications using the OCTA-CAPTURE, including:
    - Roland OCTA-CAPTURE Control Panel
    - Roland USB Driver Software
    - Adobe Audition
    - Audacity (if using ASIO)
    - Any DAW software (Cubase, Pro Tools, Ableton, etc.)
    - Windows Sound settings (if device is set as default)

    If ASIO detection fails, this is usually because another application
    has exclusive access to the device.

Usage:
    from astra.external_devices.octacapture import OctaCaptureDriver

    driver = OctaCaptureDriver()
    driver.detect_devices()
    driver.configure(sample_rate=48000)  # Software-side only
    recorded = driver.raw_play_record(audio_data, channel=1)

Robot Framework Usage:
    Library    astra.external_devices.octacapture.octacapture_drv

    ${result}=    DETECT OCTACAPTURE
    CONFIGURE OCTACAPTURE    sample_rate=48000
    ${recorded}=  RAW PLAY RECORD    ${audio_data}    channel=1

Author: Prudhvi raj Veeramachaneni <VeeruPrudhvi>
Created: 2026-02-27
Version: 3.0.0
"""

import os

# CRITICAL: Must set ASIO environment variable BEFORE importing sounddevice
os.environ["SD_ENABLE_ASIO"] = "1"

import sys
from dataclasses import dataclass
from typing import List, Optional, Dict, Any, Tuple, Union

import numpy as np

# Robot Framework imports
from robot.api.deco import keyword, library
from robot.api import logger

# Import sounddevice AFTER setting ASIO environment
try:
    import sounddevice as sd
    SOUNDDEVICE_AVAILABLE = True
except (ImportError, OSError):  # OSError: the PortAudio library is not installed
    sd = None
    SOUNDDEVICE_AVAILABLE = False


# =============================================================================
# Constants
# =============================================================================

ASIO_HOST_API_NAME = "ASIO"
OCTACAPTURE_DEVICE_NAME = "OCTA-CAPTURE"
DEFAULT_SAMPLE_RATE = 48000
DEFAULT_CHANNELS = 8

# Valid sample rates for OCTA-CAPTURE
VALID_SAMPLE_RATES = [44100, 48000, 88200, 96000, 176400, 192000]

# Valid ASIO buffer sizes (blocksizes) for OCTA-CAPTURE
# Buffer size affects latency vs stability trade-off:
#   32-64:    Very low latency (~1ms), may have dropouts
#   128-256:  Low latency (~3-5ms), good balance
#   512:      Medium latency (~10ms), very stable (DEFAULT)
#   1024-2048: High latency (~20-40ms), maximum stability
VALID_BLOCKSIZES = [32, 64, 128, 256, 512, 1024, 2048]
DEFAULT_BLOCKSIZE = 512


# =============================================================================
# Configuration
# =============================================================================

@dataclass
class OctaCaptureConfig:
    """Configuration for OctaCapture ASIO device."""
    sample_rate: int = DEFAULT_SAMPLE_RATE
    channels: int = DEFAULT_CHANNELS
    blocksize: int = 512  # ASIO buffer size
    device_index: Optional[int] = None
    max_input_channels: int = 0
    max_output_channels: int = 0


# =============================================================================
# OctaCapture Device Driver (ASIO Mode)
# =============================================================================

@library(scope='GLOBAL', version='3.0.0', auto_keywords=False)
class OctaCaptureDriver:
    """
    ASTRA Framework OctaCapture Device Driver (ASIO Mode).

    Provides low-level hardware interface for Roland Octa-Capture (UA-1010)
    using ASIO for low-latency, high-quality audio with all channels
    accessible through a single device.

    IMPORTANT: This driver handles ASIO audio I/O only. Hardware settings
    (sample rate, SENS, LINK, patch bay) must be configured using the
    Roland Control Panel software or device buttons.

    Example:
        driver = OctaCaptureDriver()
        result = driver.detect_devices()
        driver.configure(sample_rate=48000)
        recorded = driver.raw_play_record(audio_data, channel=1)
    """

    ROBOT_AUTO_KEYWORDS = False
    ROBOT_LIBRARY_SCOPE = 'GLOBAL'
    ROBOT_LIBRARY_VERSION = '3.0.0'

    def __init__(self):
        """Initialize OctaCapture ASIO driver."""
        self.config = OctaCaptureConfig()
        self._is_detected = False
        self._asio_host_api_index: Optional[int] = None

        logger.info("OctaCaptureDriver initialized (ASIO mode)")
        logger.info("NOTE: Hardware settings must be configured via Control Panel")

    # -------------------------------------------------------------------------
    # Properties
    # -------------------------------------------------------------------------

    @property
    def num_channels(self) -> int:
        """Number of available channels (minimum of input/output)."""
        return min(self.config.max_input_channels, self.config.max_output_channels, DEFAULT_CHANNELS)

    @property
    def is_available(self) -> bool:
        """Check if OctaCapture ASIO device is detected and available."""
        return self._is_detected and self.config.device_index is not None

    @property
    def asio_enabled(self) -> bool:
        """Check if ASIO mode is enabled for audio I/O."""
        return (
            os.environ.get("SD_ENABLE_ASIO", "0") == "1" and
            SOUNDDEVICE_AVAILABLE and
            self._asio_host_api_index is not None
        )

    # -------------------------------------------------------------------------
    # Device Detection
    # -------------------------------------------------------------------------

    def _find_asio_host_api(self) -> Optional[int]:
        """Find ASIO host API index."""
        try:
            apis = sd.query_hostapis()
            for i, api in enumerate(apis):
                if ASIO_HOST_API_NAME in api['name']:
                    return i
        except Exception as e:
            logger.warn(f"Error finding ASIO host API: {e}")
        return None

    @keyword("DETECT OCTACAPTURE")
    def detect_devices(self) -> Dict[str, Any]:
        """
        Detect OctaCapture ASIO device.

        Searches for ASIO host API and OctaCapture device with 8+ channels.

        Returns:
            Dictionary with detection results including device index,
            channel counts, and sample rate.

        Raises:
            RuntimeError: If sounddevice not available or ASIO not found.

        Usage:
            ${result}=    DETECT OCTACAPTURE
            Should Be True    ${result['is_available']}
            Log    Device: ${result['device_name']} with ${result['max_input_channels']} inputs
        """
        if not SOUNDDEVICE_AVAILABLE:
            raise RuntimeError(
                "sounddevice not available. Install with: pip install sounddevice"
            )

        # Find ASIO host API
        self._asio_host_api_index = self._find_asio_host_api()
        if self._asio_host_api_index is None:
            raise RuntimeError(
                "ASIO host API not found. Ensure SD_ENABLE_ASIO=1 is set "
                "and ASIO-enabled PortAudio DLL is installed."
            )

        # Search for OctaCapture in ASIO devices
        devices = sd.query_devices()
        octa_device = None
        octa_index = None

        for i, dev in enumerate(devices):
            # Check if device is on ASIO host API
            if dev['hostapi'] == self._asio_host_api_index:
                if OCTACAPTURE_DEVICE_NAME.upper() in dev['name'].upper():
                    octa_device = dev
                    octa_index = i
                    break

        if octa_device is None:
            self._is_detected = False
            logger.warn("OctaCapture ASIO device not found!")
            logger.warn("")
            logger.warn("ASIO requires EXCLUSIVE access to the audio device.")
            logger.warn("Please CLOSE all applications using OCTA-CAPTURE:")
            logger.warn("  - Roland OCTA-CAPTURE Control Panel")
            logger.warn("  - Roland USB Driver Software")
            logger.warn("  - Adobe Audition")
            logger.warn("  - Audacity (if using ASIO)")
            logger.warn("  - Any DAW software (Cubase, Pro Tools, Ableton, etc.)")
            logger.warn("  - Windows Sound settings (if device is set as default)")
            logger.warn("")
            logger.warn("After closing these applications, try again.")
            return {
                'is_available': False,
                'device_index': None,
                'device_name': None,
                'max_input_channels': 0,
                'max_output_channels': 0,
                'default_samplerate': 0,
                'asio_host_api_index': self._asio_host_api_index
            }

        # Store configuration
        self.config.device_index = octa_index
        self.config.max_input_channels = octa_device['max_input_channels']
        self.config.max_output_channels = octa_device['max_output_channels']
        # Don't override sample_rate from driver default - use configured value
        # self.config.sample_rate is set by CONFIGURE OCTACAPTURE
        self._is_detected = True

        result = {
            'is_available': True,
            'device_index': octa_index,
            'device_name': octa_device['name'],
            'max_input_channels': octa_device['max_input_channels'],
            'max_output_channels': octa_device['max_output_channels'],
            'default_samplerate': octa_device['default_samplerate'],
            'default_low_input_latency': octa_device['default_low_input_latency'],
            'default_low_output_latency': octa_device['default_low_output_latency'],
            'asio_host_api_index': self._asio_host_api_index
        }

        logger.console(f"OctaCapture ASIO detected: {octa_device['name']}")
        logger.console(f"  Inputs: {octa_device['max_input_channels']}, Outputs: {octa_device['max_output_channels']}")
        logger.console(f"  Configured sample rate: {self.config.sample_rate} Hz")
        logger.console(f"  Latency: {octa_device['default_low_input_latency']*1000:.2f} ms")

        return result

    @keyword("LIST AUDIO DEVICES")
    def list_devices(self) -> Dict[str, Any]:
        """
        List all audio devices with ASIO devices highlighted.

        Returns:
            Dictionary with all devices and ASIO-specific info.

        Usage:
            ${devices}=    LIST AUDIO DEVICES
            Log    ASIO devices: ${devices['asio_devices']}
        """
        if not SOUNDDEVICE_AVAILABLE:
            raise RuntimeError("sounddevice not available")

        devices = sd.query_devices()
        all_devices = []
        asio_devices = []

        asio_api = self._find_asio_host_api()

        for i, dev in enumerate(devices):
            dev_info = {
                'index': i,
                'name': dev['name'],
                'max_input_channels': dev['max_input_channels'],
                'max_output_channels': dev['max_output_channels'],
                'default_samplerate': dev['default_samplerate'],
                'hostapi': dev['hostapi']
            }
            all_devices.append(dev_info)

            if asio_api is not None and dev['hostapi'] == asio_api:
                asio_devices.append(dev_info)

        return {
            'all_devices': all_devices,
            'asio_devices': asio_devices,
            'asio_host_api_index': asio_api,
            'total_devices': len(all_devices)
        }

    # -------------------------------------------------------------------------
    # Configuration
    # -------------------------------------------------------------------------

    @keyword("CONFIGURE OCTACAPTURE")
    def configure(self,
                  sample_rate: int = DEFAULT_SAMPLE_RATE,
                  blocksize: int = DEFAULT_BLOCKSIZE) -> Dict[str, Any]:
        """
        Configure software-side ASIO parameters.

        IMPORTANT: This configures the SOFTWARE side only (what sample rate
        to use for ASIO operations). It does NOT change the hardware settings.

        The hardware sample rate MUST be set using the Roland Control Panel
        or device buttons BEFORE calling this function. The software sample
        rate should MATCH the hardware sample rate.

        Args:
            sample_rate: Sample rate in Hz for ASIO operations (default: 48000).
                        This should MATCH the hardware sample rate set in Control Panel.
                        Valid values: 44100, 48000, 88200, 96000, 176400, 192000

            blocksize: ASIO buffer size in samples (default: 512).
                      Valid values: 32, 64, 128, 256, 512, 1024, 2048

                      Buffer size affects latency vs stability:
                        - 32-64:     Very low latency (~1ms), may have dropouts
                        - 128-256:   Low latency (~3-5ms), good balance
                        - 512:       Medium latency (~10ms), very stable (DEFAULT)
                        - 1024-2048: High latency (~20-40ms), maximum stability

                      For loopback testing, 512 or 1024 is recommended.

        Returns:
            Dictionary with configuration status including:
            - sample_rate: Configured sample rate
            - blocksize: Configured buffer size
            - latency_ms: Approximate latency based on buffer size

        Usage:
            # Default configuration (48kHz, 512 buffer)
            CONFIGURE OCTACAPTURE

            # Custom sample rate (must match hardware)
            CONFIGURE OCTACAPTURE    sample_rate=96000

            # Higher buffer for stability
            CONFIGURE OCTACAPTURE    sample_rate=48000    blocksize=1024
        """
        # Validate sample rate
        if sample_rate not in VALID_SAMPLE_RATES:
            logger.warn(f"Invalid sample rate: {sample_rate}. Valid: {VALID_SAMPLE_RATES}")
            logger.warn(f"Using default: {DEFAULT_SAMPLE_RATE} Hz")
            sample_rate = DEFAULT_SAMPLE_RATE

        # Validate blocksize
        if blocksize not in VALID_BLOCKSIZES:
            logger.warn(f"Invalid blocksize: {blocksize}. Valid: {VALID_BLOCKSIZES}")
            logger.warn(f"Using default: {DEFAULT_BLOCKSIZE}")
            blocksize = DEFAULT_BLOCKSIZE

        self.config.sample_rate = sample_rate
        self.config.blocksize = blocksize

        # Calculate approximate latency
        latency_ms = (blocksize / sample_rate) * 1000

        result = {
            'sample_rate': sample_rate,
            'blocksize': blocksize,
            'latency_ms': round(latency_ms, 2),
            'note': 'Software-side config only. Hardware must be set via Control Panel.'
        }

        logger.console(f"OctaCapture configured (software-side): {sample_rate}Hz, buffer={blocksize}")
        logger.console(f"  Approximate latency: {latency_ms:.2f} ms")
        logger.console(f"  NOTE: Ensure hardware is set to {sample_rate}Hz in Control Panel")

        return result

    @keyword("GET OCTACAPTURE CONFIG")
    def get_config(self) -> Dict[str, Any]:
        """
        Get the current OctaCapture configuration including blocksize.

        Returns the current software-side configuration values that will
        be used for ASIO operations.

        Returns:
            Dictionary with current configuration:
            - sample_rate: Current configured sample rate (Hz)
            - blocksize: Current configured buffer size (samples)
            - latency_ms: Approximate latency based on blocksize
            - device_index: ASIO device index
            - device_name: Device name (if detected)
            - is_detected: Whether device has been detected

        Usage:
            ${config}=    GET OCTACAPTURE CONFIG
            Log    Current blocksize: ${config['blocksize']}
            Log    Current sample rate: ${config['sample_rate']}
        """
        latency_ms = (self.config.blocksize / self.config.sample_rate) * 1000

        result = {
            'sample_rate': self.config.sample_rate,
            'blocksize': self.config.blocksize,
            'latency_ms': round(latency_ms, 2),
            'device_index': self.config.device_index,
            'is_detected': self._is_detected,
            'max_input_channels': self.config.max_input_channels,
            'max_output_channels': self.config.max_output_channels
        }

        logger.console(f"OctaCapture Config: {self.config.sample_rate}Hz, blocksize={self.config.blocksize}")
        logger.console(f"  Latency: {latency_ms:.2f} ms")

        return result

    @keyword("CHECK ASIO MODE")
    def check_asio_mode(self) -> Dict[str, Any]:
        """
        Check if ASIO mode is enabled and properly configured.

        Verifies:
        - SD_ENABLE_ASIO environment variable is set
        - sounddevice is available
        - ASIO host API is detected
        - OctaCapture device is on ASIO host API

        WARNING: ASIO requires exclusive access to the audio device.
        If ASIO detection fails, please CLOSE all other applications using
        the OCTA-CAPTURE before running:
        - Roland OCTA-CAPTURE Control Panel
        - Roland USB Driver Software
        - Adobe Audition, Audacity, or any DAW software
        - Windows Sound settings (if device is set as default)

        Returns:
            Dictionary with ASIO status details.

        Usage:
            ${asio}=    CHECK ASIO MODE
            Should Be True    ${asio['asio_enabled']}    ASIO mode not enabled!
        """
        sd_enable_asio = os.environ.get("SD_ENABLE_ASIO", "0")

        # Log warning if ASIO is not enabled
        if not self.asio_enabled:
            logger.warn("ASIO mode is not fully enabled!")
            logger.warn("Please ensure:")
            logger.warn("  1. SD_ENABLE_ASIO=1 is set before importing sounddevice")
            logger.warn("  2. Close all applications using OCTA-CAPTURE:")
            logger.warn("     - Roland OCTA-CAPTURE Control Panel")
            logger.warn("     - Roland USB Driver Software")
            logger.warn("     - Adobe Audition, Audacity, or any DAW")
            logger.warn("     - Windows Sound settings")

        return {
            'asio_enabled': self.asio_enabled,
            'sd_enable_asio_env': sd_enable_asio,
            'sounddevice_available': SOUNDDEVICE_AVAILABLE,
            'asio_host_api_index': self._asio_host_api_index,
            'device_on_asio': self._is_detected and self._asio_host_api_index is not None,
            'details': {
                'env_set': sd_enable_asio == "1",
                'sounddevice_ok': SOUNDDEVICE_AVAILABLE,
                'asio_api_found': self._asio_host_api_index is not None,
                'device_detected': self._is_detected
            }
        }

    # -------------------------------------------------------------------------
    # Raw Audio I/O (ASIO - All Channels Accessible)
    # -------------------------------------------------------------------------

    def _handle_audio_error(self, error: Exception, sample_rate: int, operation: str):
        """
        Handle ASIO audio errors with helpful messages.

        Args:
            error: The exception that occurred
            sample_rate: The sample rate that was requested
            operation: Description of the operation (e.g., "playback", "recording", "play/record")

        Raises:
            RuntimeError: With helpful error message
        """
        error_msg = str(error)

        # Check for sample rate mismatch errors
        if "bad mode" in error_msg.lower() or "-9999" in error_msg or "-997" in error_msg:
            # Query current device sample rate
            try:
                device_info = sd.query_devices(self.config.device_index)
                device_sr = device_info.get('default_samplerate', 'unknown')
            except:
                device_sr = 'unknown'

            raise RuntimeError(
                f"Sample rate mismatch during {operation}. "
                f"Requested: {sample_rate} Hz, Device reports: {device_sr} Hz. "
                f"The software sample rate must MATCH the hardware sample rate. "
                f"Set the hardware to {sample_rate} Hz using the Control Panel, "
                f"or change software config to match hardware. "
                f"Original error: {error_msg}"
            ) from error

        elif "unavailable" in error_msg.lower() or "-9985" in error_msg:
            raise RuntimeError(
                f"Device unavailable during {operation}. "
                f"The ASIO device may be in use by another application "
                f"or the driver needs to be restarted. "
                f"Try: 1) Close other audio applications, "
                f"2) Restart this application, "
                f"3) Check OctaCapture Control Panel is closed. "
                f"Original error: {error_msg}"
            ) from error

        elif "invalid sample rate" in error_msg.lower() or "-9997" in error_msg:
            raise RuntimeError(
                f"Invalid sample rate during {operation}: {sample_rate} Hz is not supported. "
                f"Valid rates: {VALID_SAMPLE_RATES}. "
                f"Original error: {error_msg}"
            ) from error

        else:
            raise RuntimeError(
                f"ASIO {operation} error: {error_msg}. "
                f"Ensure OctaCapture is connected and no other application is using it."
            ) from error

    def _ensure_asio_detected(self):
        """
        Ensure OctaCapture is detected in ASIO mode before each audio operation.

        This method is called before every RAW PLAY, RAW RECORD, and RAW PLAY RECORD
        operation to ensure the device is available and ASIO mode is active.

        Unlike cached detection, this always performs a fresh detection to ensure
        the device state is current.

        Raises:
            RuntimeError: If device not available or ASIO not enabled.
        """
        # Always perform fresh detection before audio operations
        self.detect_devices()

        if not self.is_available:
            raise RuntimeError(
                "OctaCapture ASIO device not available. "
                "Check device connection and ASIO driver. "
                "IMPORTANT: Close all applications using OCTA-CAPTURE "
                "(Roland Control Panel, USB Driver Software, Adobe Audition, DAWs) "
                "as ASIO requires exclusive access."
            )

        # Verify ASIO mode is enabled
        if not self.asio_enabled:
            raise RuntimeError(
                "ASIO mode is not enabled. "
                "Ensure SD_ENABLE_ASIO=1 is set before importing sounddevice. "
                "Also close all applications using OCTA-CAPTURE for exclusive ASIO access."
            )

        logger.info(f"ASIO device verified: {self.config.device_index}, ASIO enabled: {self.asio_enabled}")

    @keyword("RAW PLAY RECORD")
    def raw_play_record(self,
                        play_data: np.ndarray,
                        channel: Union[int, List[int]] = 1,
                        sample_rate: Optional[int] = None) -> np.ndarray:
        """
        Play and record audio on specified channel(s) using ASIO.

        With ASIO, all channels are accessible through a single device.
        Supports single channel or multiple channels.

        IMPORTANT: The sample_rate must match the hardware sample rate
        set in the Control Panel. If they don't match, you'll get an error.

        Args:
            play_data: Audio data to play. Shape can be:
                      - (samples,) for mono - played on specified channel
                      - (samples, n_channels) for multi-channel
            channel: Channel number (1-8) or list of channels [1,2,3...]
                    If int: play mono data on that channel, record from that channel
                    If list: play/record on multiple channels
            sample_rate: Sample rate (uses configured rate if not specified).
                        Must match hardware sample rate.

        Returns:
            Recorded audio data:
            - (samples,) if single channel
            - (samples, n_channels) if multiple channels

        Usage:
            # Single channel
            ${recorded}=    RAW PLAY RECORD    ${audio_data}    channel=1

            # Multiple channels
            ${recorded}=    RAW PLAY RECORD    ${audio_8ch}    channel=${channels_list}
        """
        self._ensure_asio_detected()

        if sample_rate is None:
            sample_rate = self.config.sample_rate

        # Normalize channel to list
        if isinstance(channel, int):
            channels = [channel]
            single_channel = True
        else:
            channels = list(channel)
            single_channel = len(channels) == 1

        # Validate channels
        for ch in channels:
            if ch < 1 or ch > min(self.config.max_input_channels, self.config.max_output_channels):
                raise ValueError(
                    f"Channel {ch} out of range. Valid: 1-{min(self.config.max_input_channels, self.config.max_output_channels)}"
                )

        num_channels = len(channels)

        # Prepare play data - ensure it matches channel count
        if len(play_data.shape) == 1:
            # Mono input - replicate to all requested channels
            num_samples = len(play_data)
            play_multi = np.zeros((num_samples, max(channels)), dtype=np.float32)
            for ch in channels:
                play_multi[:, ch - 1] = play_data
        else:
            num_samples = play_data.shape[0]
            input_channels = play_data.shape[1]
            play_multi = np.zeros((num_samples, max(channels)), dtype=np.float32)
            for i, ch in enumerate(channels):
                if i < input_channels:
                    play_multi[:, ch - 1] = play_data[:, i]
                else:
                    play_multi[:, ch - 1] = play_data[:, 0]  # Repeat first channel

        play_multi = play_multi.astype(np.float32)

        # Log ASIO status
        if self.asio_enabled:
            logger.info(f"ASIO Play/Record: channels={channels}, samples={num_samples}, rate={sample_rate}, device={self.config.device_index}")
        else:
            logger.warn(f"Play/Record (ASIO may not be active): channels={channels}, samples={num_samples}, rate={sample_rate}")

        # Play and record using ASIO device with error handling
        try:
            recorded = sd.playrec(
                play_multi,
                samplerate=sample_rate,
                channels=max(channels),
                device=self.config.device_index,
                dtype=np.float32,
                blocksize=self.config.blocksize
            )
            sd.wait()
        except Exception as e:
            self._handle_audio_error(e, sample_rate, "play/record")

        # Extract requested channels
        if single_channel:
            return recorded[:, channels[0] - 1]
        else:
            result = np.zeros((num_samples, num_channels), dtype=np.float32)
            for i, ch in enumerate(channels):
                result[:, i] = recorded[:, ch - 1]
            return result

    @keyword("RAW PLAY")
    def raw_play(self,
                 play_data: np.ndarray,
                 channel: Union[int, List[int]] = 1,
                 sample_rate: Optional[int] = None,
                 blocking: bool = True) -> int:
        """
        Play audio on specified channel(s) using ASIO.

        Args:
            play_data: Audio data to play
            channel: Channel number (1-8) or list of channels
            sample_rate: Sample rate (must match hardware)
            blocking: Wait for completion (default: True)

        Returns:
            0 on success

        Usage:
            RAW PLAY    ${audio_data}    channel=1
        """
        self._ensure_asio_detected()

        if sample_rate is None:
            sample_rate = self.config.sample_rate

        # Normalize channel to list
        if isinstance(channel, int):
            channels = [channel]
        else:
            channels = list(channel)

        # Prepare play data
        if len(play_data.shape) == 1:
            num_samples = len(play_data)
            play_multi = np.zeros((num_samples, max(channels)), dtype=np.float32)
            for ch in channels:
                play_multi[:, ch - 1] = play_data
        else:
            num_samples = play_data.shape[0]
            play_multi = np.zeros((num_samples, max(channels)), dtype=np.float32)
            for i, ch in enumerate(channels):
                if i < play_data.shape[1]:
                    play_multi[:, ch - 1] = play_data[:, i]

        play_multi = play_multi.astype(np.float32)

        try:
            sd.play(
                play_multi,
                samplerate=sample_rate,
                device=self.config.device_index,
                blocksize=self.config.blocksize
            )

            if blocking:
                sd.wait()
        except Exception as e:
            self._handle_audio_error(e, sample_rate, "playback")

        return 0

    @keyword("RAW RECORD")
    def raw_record(self,
                   duration_seconds: float,
                   channel: Union[int, List[int]] = 1,
                   sample_rate: Optional[int] = None) -> np.ndarray:
        """
        Record audio from specified channel(s) using ASIO.

        Args:
            duration_seconds: Duration to record in seconds
            channel: Channel number (1-8) or list of channels
            sample_rate: Sample rate (must match hardware)

        Returns:
            Recorded audio data:
            - (samples,) if single channel
            - (samples, n_channels) if multiple channels

        Usage:
            ${recorded}=    RAW RECORD    duration_seconds=3.0    channel=1
        """
        self._ensure_asio_detected()

        if sample_rate is None:
            sample_rate = self.config.sample_rate

        # Normalize channel to list
        if isinstance(channel, int):
            channels = [channel]
            single_channel = True
        else:
            channels = list(channel)
            single_channel = len(channels) == 1

        num_samples = int(duration_seconds * sample_rate)

        try:
            recorded = sd.rec(
                num_samples,
                samplerate=sample_rate,
                channels=max(channels),
                device=self.config.device_index,
                dtype=np.float32,
                blocksize=self.config.blocksize
            )
            sd.wait()
        except Exception as e:
            self._handle_audio_error(e, sample_rate, "recording")

        # Extract requested channels
        if single_channel:
            return recorded[:, channels[0] - 1]
        else:
            result = np.zeros((num_samples, len(channels)), dtype=np.float32)
            for i, ch in enumerate(channels):
                result[:, i] = recorded[:, ch - 1]
            return result

    @keyword("STOP OCTACAPTURE")
    def stop(self) -> int:
        """
        Stop any active audio operations.

        Returns:
            0 on success

        Usage:
            STOP OCTACAPTURE
        """
        if SOUNDDEVICE_AVAILABLE:
            sd.stop()
        logger.console("OctaCapture stopped")
        return 0


# Note: the hardware settings (sample rate, input sensitivity, patchbay) cannot be
# changed from software. The device does not accept MIDI SysEx for them and its
# control panel uses proprietary USB commands, so set them in the vendor's control
# panel before running (see CHECK ASIO MODE).


# =============================================================================
# Command Line Interface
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
        sd = fake; SOUNDDEVICE_AVAILABLE = True
        driver = OctaCaptureDriver()
        def check(name, ok):
            print(f"  {'ok  ' if ok else 'FAIL'} {name}")
            assert ok, name
        info = driver.detect_devices()
        check("DETECT DEVICES finds the ASIO device", info["is_available"] and info["max_input_channels"] == 8)
        driver.configure(sample_rate=48000, blocksize=512)
        tone = (0.1 * np.sin(2 * np.pi * 1000 * np.arange(4800) / 48000)).astype(np.float32)
        one = driver.raw_play_record(tone, channel=2)
        check("RAW PLAY RECORD: tone comes back delayed by 100 samples", np.allclose(one[DELAY:], tone[:-DELAY]) and not one[:DELAY].any())
        many = driver.raw_play_record(tone, channel=[1, 3, 5])
        check("RAW PLAY RECORD: 3 channels all carry the tone", many.shape[1] == 3 and all(np.allclose(many[DELAY:, i], tone[:-DELAY]) for i in range(3)))
        for bad in (0, 9):
            try:
                driver.raw_play_record(tone, channel=bad)
                check(f"channel {bad} rejected", False)
            except ValueError:
                check(f"channel {bad} rejected", True)
        print("SELF-CHECK PASSED")
        sys.exit(0)

    import argparse

    parser = argparse.ArgumentParser(description="OctaCapture ASIO Device Driver")
    parser.add_argument('--list-devices', action='store_true', help='List all audio devices')
    parser.add_argument('--detect', action='store_true', help='Detect OctaCapture ASIO')
    parser.add_argument('--test', action='store_true', help='Run basic ASIO test')
    parser.add_argument('--channel', type=int, default=1, help='Channel to test (1-8)')
    parser.add_argument('--sample-rate', type=int, default=48000, help='Sample rate for test')

    args = parser.parse_args()

    driver = OctaCaptureDriver()

    if args.list_devices:
        devices = driver.list_devices()
        print("\n=== All Audio Devices ===")
        for dev in devices['all_devices']:
            print(f"  [{dev['index']}] {dev['name']} (In:{dev['max_input_channels']}, Out:{dev['max_output_channels']})")
        print(f"\n=== ASIO Devices ===")
        for dev in devices['asio_devices']:
            print(f"  [{dev['index']}] {dev['name']} (In:{dev['max_input_channels']}, Out:{dev['max_output_channels']})")

    elif args.detect:
        result = driver.detect_devices()
        print(f"\nOctaCapture ASIO Available: {result['is_available']}")
        if result['is_available']:
            print(f"Device: {result['device_name']}")
            print(f"Inputs: {result['max_input_channels']}")
            print(f"Outputs: {result['max_output_channels']}")
            print(f"Sample Rate: {result['default_samplerate']}")
            print(f"Latency: {result['default_low_input_latency']*1000:.2f} ms")
            print("\nNOTE: Hardware settings must be configured via Control Panel")

    elif args.test:
        print(f"\nASIO Test - Channel {args.channel} at {args.sample_rate}Hz")
        print("NOTE: Ensure hardware is set to matching sample rate in Control Panel")

        driver.detect_devices()
        driver.configure(sample_rate=args.sample_rate)

        # Generate 2kHz test tone
        duration = 1.0
        sample_rate = args.sample_rate
        t = np.linspace(0, duration, int(duration * sample_rate), endpoint=False)
        tone = (0.1 * np.sin(2 * np.pi * 2000 * t)).astype(np.float32)
        print(f"Generated 2kHz tone: {len(tone)} samples at {sample_rate}Hz")

        # Play and record
        recorded = driver.raw_play_record(tone, channel=args.channel)
        print(f"Recorded: {len(recorded)} samples")

        # Check level
        rms = np.sqrt(np.mean(recorded ** 2))
        rms_dbfs = 20.0 * np.log10(rms) if rms > 0 else -100.0
        print(f"Recorded RMS: {rms_dbfs:.2f} dBFS")

        print("\nASIO test completed!")

    else:
        parser.print_help()
