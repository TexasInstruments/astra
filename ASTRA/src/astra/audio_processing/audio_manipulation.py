#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Audio Manipulation Library for ASTRA Framework
===============================================

Post-processing library for WAV file manipulation operations including:
- Gain adjustment (per-channel or global)
- Resampling to different sample rates
- File trimming (time-based)
- File concatenation (append multiple files)
- File splitting (multi-channel to mono)
- File merging (mono files to multi-channel)
- Silence addition/removal
- Header parsing and modification

This module provides pure file manipulation functions that do not require
hardware. For real-time audio I/O, see audio_api.py.

Robot Framework Usage:
    Library    astra.audio_processing.audio_manipulation

Author: Prudhvi raj Veeramachaneni <VeeruPrudhvi>
Created: 2026-02-27
Version: 1.0.0
"""

import os
import struct
import math
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple, Union
from dataclasses import dataclass

import base64
import io
import re as _re

import numpy as np
try:
    from scipy import signal as scipy_signal
    from scipy.io import wavfile
    SCIPY_AVAILABLE = True
except ImportError:  # the audio keywords raise a clear error; the library still loads
    scipy_signal = wavfile = None  # type: ignore
    SCIPY_AVAILABLE = False

# Matplotlib for spectrogram generation (optional — graceful fallback if absent)
try:
    import matplotlib
    matplotlib.use('Agg')   # Non-interactive backend — no GUI window
    import matplotlib.pyplot as plt
    MATPLOTLIB_AVAILABLE = True
except ImportError:
    MATPLOTLIB_AVAILABLE = False

# Robot Framework imports
try:
    from robot.api.deco import keyword
    from robot.api import logger
    ROBOT_AVAILABLE = True
except ImportError:
    ROBOT_AVAILABLE = False
    def keyword(name=None, tags=None, types=None):
        def decorator(func):
            return func
        return decorator if name is None else decorator
    class logger:
        @staticmethod
        def console(msg, newline=True):
            print(msg, end='\n' if newline else '')
        @staticmethod
        def info(msg):
            print(f"INFO: {msg}")
        @staticmethod
        def warn(msg):
            print(f"WARN: {msg}")
        @staticmethod
        def error(msg):
            print(f"ERROR: {msg}")


# =============================================================================
# Error Codes
# =============================================================================

class AudioManipError(Exception):
    """Audio manipulation error with code and description."""
    pass


ERROR_CODES = {
    -1: "Output file cannot be the same as input file",
    -2: "Output file would exceed 4GB limit",
    -3: "Cannot open/create file",
    -4: "Cannot read file",
    -5: "Cannot write file",
    -6: "Number of gains must match number of channels",
    -7: "Gain must be between -90dB and 90dB",
    -8: "Invalid channel value",
    -9: "Invalid time values",
    -10: "Sample rate mismatch between files",
    -11: "Bits per sample mismatch between files",
    -12: "Empty channel list",
    -13: "Channel not within valid range",
    -14: "Invalid WAV header: missing RIFF chunk",
    -15: "Invalid WAV header: missing WAVE chunk",
    -16: "Invalid WAV header: missing fmt chunk",
    -17: "Invalid WAV header: missing data chunk",
    -18: "Invalid number of channels",
    -19: "Invalid sample rate",
    -20: "Header size does not match file size",
    -21: "Number of channels mismatch",
    -22: "Output files are the same",
    -23: "Invalid bits per sample",
    -24: "Invalid subchunk1 size",
    -25: "Same sample rate for input and output",
}


# =============================================================================
# Data Classes
# =============================================================================

@dataclass
class WavHeader:
    """WAV file header information."""
    num_channels: int
    sample_rate: int
    bits_per_sample: int
    data_length: int
    data_start: int
    duration_sec: float = 0.0

    def __post_init__(self):
        bytes_per_sample = self.bits_per_sample // 8
        total_samples = self.data_length // (self.num_channels * bytes_per_sample)
        self.duration_sec = total_samples / self.sample_rate if self.sample_rate > 0 else 0.0


# =============================================================================
# AudioManipulation Class
# =============================================================================

class AudioManipulation:
    """
    Audio file manipulation library for post-processing WAV files.

    Provides Robot Framework keywords for common audio file operations
    without requiring hardware connections.

    Robot Framework Usage:
        Library    astra.audio_processing.audio_manipulation.AudioManipulation

        ${header}=    PARSE WAV HEADER    input.wav
        ADJUST GAIN    input.wav    output.wav    ${-6.0}
        TRIM FILE    input.wav    output.wav    ${1000}    ${5000}
    """

    ROBOT_LIBRARY_SCOPE = 'GLOBAL'
    ROBOT_LIBRARY_DOC_FORMAT = 'TEXT'

    # Valid sample rates for common audio interfaces
    VALID_SAMPLE_RATES = [8000, 11025, 16000, 22050, 44100, 48000, 88200, 96000, 176400, 192000]

    def __init__(self):
        """Initialize AudioManipulation library."""
        pass

    # =========================================================================
    # Header Parsing
    # =========================================================================

    @keyword("PARSE WAV HEADER")
    def parse_wav_header(self, filename: str) -> Dict[str, Any]:
        """
        Parse WAV file header and return metadata.

        Args:
            filename: Path to WAV file.

        Returns:
            Dictionary with:
            - num_channels: Number of audio channels
            - sample_rate: Sample rate in Hz
            - bits_per_sample: Bit depth (8, 16, 24, 32)
            - data_length: Length of audio data in bytes
            - data_start: Byte offset where audio data begins
            - duration_sec: Duration in seconds

        Usage:
            ${header}=    PARSE WAV HEADER    recording.wav
            Log    Channels: ${header}[num_channels]
            Log    Sample Rate: ${header}[sample_rate] Hz
        """
        header = self._parse_wav_header_internal(filename)
        return {
            'num_channels': header.num_channels,
            'sample_rate': header.sample_rate,
            'bits_per_sample': header.bits_per_sample,
            'data_length': header.data_length,
            'data_start': header.data_start,
            'duration_sec': header.duration_sec
        }

    def _parse_wav_header_internal(self, filename: str) -> WavHeader:
        """Internal method to parse WAV header."""
        try:
            with open(filename, 'rb') as f:
                # RIFF chunk
                riff = f.read(4)
                if riff != b'RIFF':
                    raise AudioManipError(ERROR_CODES[-14])

                chunk_size = struct.unpack('<I', f.read(4))[0]

                wave = f.read(4)
                if wave != b'WAVE':
                    raise AudioManipError(ERROR_CODES[-15])

                # fmt chunk
                fmt = f.read(4)
                if fmt != b'fmt ':
                    raise AudioManipError(ERROR_CODES[-16])

                subchunk1_size = struct.unpack('<I', f.read(4))[0]
                audio_format = struct.unpack('<H', f.read(2))[0]
                num_channels = struct.unpack('<H', f.read(2))[0]
                sample_rate = struct.unpack('<I', f.read(4))[0]
                byte_rate = struct.unpack('<I', f.read(4))[0]
                block_align = struct.unpack('<H', f.read(2))[0]
                bits_per_sample = struct.unpack('<H', f.read(2))[0]

                # Skip extra format bytes if present
                if subchunk1_size > 16:
                    f.read(subchunk1_size - 16)

                # Find data chunk (skip any other chunks like LIST, INFO, etc.)
                extra_bytes = 0
                for _ in range(20):  # Max 20 chunks to search
                    chunk_id = f.read(4)
                    if chunk_id == b'data':
                        break
                    # Skip this chunk
                    chunk_len = struct.unpack('<I', f.read(4))[0]
                    f.read(chunk_len)
                    extra_bytes += 8 + chunk_len
                else:
                    raise AudioManipError(ERROR_CODES[-17])

                data_length = struct.unpack('<I', f.read(4))[0]
                data_start = 44 + extra_bytes + (subchunk1_size - 16 if subchunk1_size > 16 else 0)

                return WavHeader(
                    num_channels=num_channels,
                    sample_rate=sample_rate,
                    bits_per_sample=bits_per_sample,
                    data_length=data_length,
                    data_start=data_start
                )

        except IOError as e:
            raise AudioManipError(f"{ERROR_CODES[-4]}: {filename} - {e}")

    @keyword("GET NUM CHANNELS")
    def get_num_channels(self, filename: str) -> int:
        """
        Get number of channels in WAV file.

        Args:
            filename: Path to WAV file.

        Returns:
            Number of channels (1=mono, 2=stereo, etc.)
        """
        return self._parse_wav_header_internal(filename).num_channels

    @keyword("GET SAMPLE RATE")
    def get_sample_rate(self, filename: str) -> int:
        """
        Get sample rate of WAV file.

        Args:
            filename: Path to WAV file.

        Returns:
            Sample rate in Hz.
        """
        return self._parse_wav_header_internal(filename).sample_rate

    @keyword("GET BITS PER SAMPLE")
    def get_bits_per_sample(self, filename: str) -> int:
        """
        Get bit depth of WAV file.

        Args:
            filename: Path to WAV file.

        Returns:
            Bits per sample (8, 16, 24, or 32).
        """
        return self._parse_wav_header_internal(filename).bits_per_sample

    @keyword("GET WAV DURATION")
    def get_wav_duration(self, filename: str) -> float:
        """
        Get duration of WAV file in seconds.

        Args:
            filename: Path to WAV file.

        Returns:
            Duration in seconds.
        """
        return self._parse_wav_header_internal(filename).duration_sec

    @keyword("GET WAV SIZE")
    def get_wav_size(self, filename: str) -> int:
        """
        Get size of WAV data (excluding header) in bytes.

        Args:
            filename: Path to WAV file.

        Returns:
            Data size in bytes.
        """
        return self._parse_wav_header_internal(filename).data_length

    # =========================================================================
    # Gain Adjustment
    # =========================================================================

    @keyword("ADJUST GAIN")
    def adjust_gain(self, input_file: str, output_file: str,
                    gain_db: Union[float, List[float]],
                    channel: Optional[int] = None) -> Dict[str, Any]:
        """
        Adjust gain of WAV file.

        Can apply gain to all channels, a single channel, or different
        gains to each channel.

        Args:
            input_file: Path to input WAV file.
            output_file: Path to output WAV file.
            gain_db: Gain in dB (-90 to +90). Can be:
                     - Single value for all channels
                     - List of gains, one per channel
            channel: Apply gain to specific channel only (1-indexed).
                    Ignored if gain_db is a list.

        Returns:
            Dictionary with operation details.

        Usage:
            # Apply -6dB to all channels
            ADJUST GAIN    input.wav    output.wav    ${-6.0}

            # Apply -6dB to channel 1 only
            ADJUST GAIN    input.wav    output.wav    ${-6.0}    channel=1

            # Apply different gains to each channel
            ADJUST GAIN    input.wav    output.wav    ${[-6.0, 0.0, -12.0, 0.0]}
        """
        if input_file == output_file:
            raise AudioManipError(ERROR_CODES[-1])

        # Read input file
        sr, data = wavfile.read(input_file)

        # Convert to float for processing
        if data.dtype == np.int16:
            data_float = data.astype(np.float64) / 32768.0
            bit_depth = 16
        elif data.dtype == np.int32:
            data_float = data.astype(np.float64) / 2147483648.0
            bit_depth = 32
        elif data.dtype == np.uint8:
            data_float = (data.astype(np.float64) - 128) / 128.0
            bit_depth = 8
        else:
            data_float = data.astype(np.float64)
            bit_depth = 16

        # Get channel count
        if len(data_float.shape) == 1:
            num_channels = 1
            data_float = data_float.reshape(-1, 1)
        else:
            num_channels = data_float.shape[1]

        # Validate and convert gain
        gains_linear = []
        if isinstance(gain_db, (list, tuple)):
            if len(gain_db) < num_channels:
                raise AudioManipError(ERROR_CODES[-6])
            for g in gain_db:
                if g < -90 or g > 90:
                    raise AudioManipError(ERROR_CODES[-7])
                gains_linear.append(10 ** (g / 20.0))
        else:
            if gain_db < -90 or gain_db > 90:
                raise AudioManipError(ERROR_CODES[-7])
            gain_linear = 10 ** (gain_db / 20.0)

            if channel is not None:
                if channel < 1 or channel > num_channels:
                    raise AudioManipError(ERROR_CODES[-8])
                # Apply to specific channel only
                gains_linear = [1.0] * num_channels
                gains_linear[channel - 1] = gain_linear
            else:
                gains_linear = [gain_linear] * num_channels

        # Apply gain
        for ch in range(num_channels):
            data_float[:, ch] *= gains_linear[ch]

        # Clip to prevent overflow
        data_float = np.clip(data_float, -1.0, 1.0)

        # Convert back to original format
        if bit_depth == 16:
            data_out = np.int16(data_float * 32767)
        elif bit_depth == 32:
            data_out = np.int32(data_float * 2147483647)
        elif bit_depth == 8:
            data_out = np.uint8((data_float * 128) + 128)
        else:
            data_out = np.int16(data_float * 32767)

        # Squeeze back to mono if needed
        if num_channels == 1:
            data_out = data_out.squeeze()

        # Save output
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        wavfile.write(output_file, sr, data_out)

        logger.console(f"ADJUST GAIN: {input_file} -> {output_file}")
        logger.console(f"  Gain applied: {gain_db} dB")

        return {
            'input_file': input_file,
            'output_file': output_file,
            'gain_db': gain_db,
            'num_channels': num_channels,
            'sample_rate': sr
        }

    @keyword("NORMALIZE AUDIO")
    def normalize_audio(self, input_file: str, output_file: str,
                        target_level_dbfs: float = -1.0,
                        channel: Optional[int] = None) -> Dict[str, Any]:
        """
        Normalize audio file to target peak level.

        Args:
            input_file: Path to input WAV file.
            output_file: Path to output WAV file.
            target_level_dbfs: Target peak level in dBFS (default: -1.0).
            channel: Normalize specific channel only, or None for all.

        Returns:
            Dictionary with normalization details including gain applied.

        Usage:
            ${result}=    NORMALIZE AUDIO    input.wav    output.wav    ${-3.0}
            Log    Applied gain: ${result}[gain_applied_db] dB
        """
        if input_file == output_file:
            raise AudioManipError(ERROR_CODES[-1])

        # Read input file
        sr, data = wavfile.read(input_file)

        # Convert to float
        if data.dtype == np.int16:
            data_float = data.astype(np.float64) / 32768.0
        elif data.dtype == np.int32:
            data_float = data.astype(np.float64) / 2147483648.0
        else:
            data_float = data.astype(np.float64)

        # Find current peak
        if channel is not None:
            if len(data_float.shape) > 1:
                current_peak = np.max(np.abs(data_float[:, channel - 1]))
            else:
                current_peak = np.max(np.abs(data_float))
        else:
            current_peak = np.max(np.abs(data_float))

        if current_peak < 1e-10:
            logger.warn("Audio file is silent, cannot normalize")
            gain_db = 0.0
        else:
            current_level_dbfs = 20 * np.log10(current_peak)
            gain_db = target_level_dbfs - current_level_dbfs

        return self.adjust_gain(input_file, output_file, gain_db, channel)

    # =========================================================================
    # Trimming
    # =========================================================================

    @keyword("TRIM FILE")
    def trim_file(self, input_file: str, output_file: str,
                  start_ms: float, end_ms: float = -1) -> Dict[str, Any]:
        """
        Trim WAV file to specified time range.

        Args:
            input_file: Path to input WAV file.
            output_file: Path to output WAV file.
            start_ms: Start time in milliseconds.
            end_ms: End time in milliseconds (-1 = end of file).

        Returns:
            Dictionary with trim details.

        Usage:
            # Extract from 1 second to 5 seconds
            TRIM FILE    input.wav    output.wav    ${1000}    ${5000}

            # Extract from 2 seconds to end
            TRIM FILE    input.wav    output.wav    ${2000}    ${-1}
        """
        if input_file == output_file:
            raise AudioManipError(ERROR_CODES[-1])

        if start_ms < 0 or (end_ms != -1 and end_ms < start_ms):
            raise AudioManipError(ERROR_CODES[-9])

        # Read input file
        sr, data = wavfile.read(input_file)

        # Calculate sample positions
        start_sample = int(start_ms * sr / 1000)

        if len(data.shape) == 1:
            total_samples = len(data)
        else:
            total_samples = data.shape[0]

        if end_ms < 0:
            end_sample = total_samples
        else:
            end_sample = min(int(end_ms * sr / 1000), total_samples)

        # Extract segment
        if len(data.shape) == 1:
            trimmed = data[start_sample:end_sample]
        else:
            trimmed = data[start_sample:end_sample, :]

        # Save output
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        wavfile.write(output_file, sr, trimmed)

        duration_ms = (end_sample - start_sample) / sr * 1000

        logger.console(f"TRIM FILE: {input_file} -> {output_file}")
        logger.console(f"  Range: {start_ms:.1f}ms to {end_sample/sr*1000:.1f}ms")
        logger.console(f"  Duration: {duration_ms:.1f}ms")

        return {
            'input_file': input_file,
            'output_file': output_file,
            'start_ms': start_ms,
            'end_ms': end_sample / sr * 1000,
            'duration_ms': duration_ms,
            'sample_rate': sr
        }

    # =========================================================================
    # Concatenation
    # =========================================================================

    @keyword("CONCATENATE FILES")
    def concatenate_files(self, output_file: str, *input_files: str) -> Dict[str, Any]:
        """
        Concatenate multiple WAV files into one.

        Files must have matching sample rate, bit depth, and channel count.

        Args:
            output_file: Path to output WAV file.
            *input_files: Paths to input WAV files (in order).

        Returns:
            Dictionary with concatenation details.

        Usage:
            CONCATENATE FILES    combined.wav    part1.wav    part2.wav    part3.wav
        """
        if len(input_files) < 2:
            raise AudioManipError("At least 2 input files required")

        for f in input_files:
            if f == output_file:
                raise AudioManipError(ERROR_CODES[-1])

        # Read first file to get format
        sr, first_data = wavfile.read(input_files[0])
        all_data = [first_data]

        # Read and validate remaining files
        for f in input_files[1:]:
            file_sr, file_data = wavfile.read(f)

            if file_sr != sr:
                raise AudioManipError(f"{ERROR_CODES[-10]}: {f}")

            if first_data.dtype != file_data.dtype:
                raise AudioManipError(f"{ERROR_CODES[-11]}: {f}")

            if len(first_data.shape) != len(file_data.shape):
                raise AudioManipError(f"{ERROR_CODES[-21]}: {f}")

            if len(first_data.shape) > 1 and first_data.shape[1] != file_data.shape[1]:
                raise AudioManipError(f"{ERROR_CODES[-21]}: {f}")

            all_data.append(file_data)

        # Concatenate
        concatenated = np.concatenate(all_data, axis=0)

        # Save output
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        wavfile.write(output_file, sr, concatenated)

        if len(concatenated.shape) == 1:
            duration_sec = len(concatenated) / sr
        else:
            duration_sec = concatenated.shape[0] / sr

        logger.console(f"CONCATENATE FILES: {len(input_files)} files -> {output_file}")
        logger.console(f"  Total duration: {duration_sec:.2f} seconds")

        return {
            'output_file': output_file,
            'input_files': list(input_files),
            'num_files': len(input_files),
            'duration_sec': duration_sec,
            'sample_rate': sr
        }

    # =========================================================================
    # Splitting
    # =========================================================================

    @keyword("SPLIT FILE")
    def split_file(self, input_file: str, output_pattern: Optional[str] = None) -> Dict[str, Any]:
        """
        Split multi-channel WAV file into separate mono files.

        Args:
            input_file: Path to input WAV file.
            output_pattern: Output filename pattern with %d placeholder.
                           Default: input_file with _ch%d suffix.

        Returns:
            Dictionary with list of created files.

        Usage:
            ${result}=    SPLIT FILE    stereo.wav
            # Creates stereo_ch1.wav and stereo_ch2.wav

            ${result}=    SPLIT FILE    stereo.wav    channel_%d.wav
            # Creates channel_1.wav and channel_2.wav
        """
        # Read input file
        sr, data = wavfile.read(input_file)

        if len(data.shape) == 1:
            logger.console("Input file is already mono, nothing to split")
            return {
                'input_file': input_file,
                'output_files': [input_file],
                'num_channels': 1
            }

        num_channels = data.shape[1]

        # Determine output pattern
        if output_pattern is None:
            base, ext = os.path.splitext(input_file)
            output_pattern = f"{base}_ch%d{ext}"
        elif '%d' not in output_pattern:
            base, ext = os.path.splitext(output_pattern)
            output_pattern = f"{base}_%d{ext}"

        # Split and save each channel
        output_files = []
        for ch in range(num_channels):
            out_file = output_pattern % (ch + 1)
            channel_data = data[:, ch]

            os.makedirs(os.path.dirname(out_file) or '.', exist_ok=True)
            wavfile.write(out_file, sr, channel_data)
            output_files.append(out_file)

            logger.console(f"  Channel {ch + 1}: {out_file}")

        logger.console(f"SPLIT FILE: {input_file} -> {num_channels} mono files")

        return {
            'input_file': input_file,
            'output_files': output_files,
            'num_channels': num_channels,
            'sample_rate': sr
        }

    @keyword("SPLIT FILE BY CHANNELS")
    def split_file_by_channels(self, input_file: str,
                                output_file_1: str, output_file_2: str,
                                channels_1: List[int], channels_2: List[int]) -> Dict[str, Any]:
        """
        Split file into two files by specified channels.

        Args:
            input_file: Path to input WAV file.
            output_file_1: Path to first output file.
            output_file_2: Path to second output file.
            channels_1: List of channels (1-indexed) for first file.
            channels_2: List of channels (1-indexed) for second file.

        Returns:
            Dictionary with split details.

        Usage:
            # Split 4-channel file into two stereo files
            SPLIT FILE BY CHANNELS    4ch.wav    left.wav    right.wav    [1, 2]    [3, 4]
        """
        if input_file == output_file_1 or input_file == output_file_2:
            raise AudioManipError(ERROR_CODES[-1])
        if output_file_1 == output_file_2:
            raise AudioManipError(ERROR_CODES[-22])
        if not channels_1 or not channels_2:
            raise AudioManipError(ERROR_CODES[-12])

        # Read input file
        sr, data = wavfile.read(input_file)

        if len(data.shape) == 1:
            raise AudioManipError("Cannot split mono file by channels")

        num_channels = data.shape[1]

        # Validate channels
        for ch in channels_1 + channels_2:
            if ch < 1 or ch > num_channels:
                raise AudioManipError(f"{ERROR_CODES[-13]}: channel {ch}")

        # Extract channels for each output
        data_1 = data[:, [ch - 1 for ch in channels_1]]
        data_2 = data[:, [ch - 1 for ch in channels_2]]

        # Squeeze to mono if single channel
        if len(channels_1) == 1:
            data_1 = data_1.squeeze()
        if len(channels_2) == 1:
            data_2 = data_2.squeeze()

        # Save outputs
        os.makedirs(os.path.dirname(output_file_1) or '.', exist_ok=True)
        os.makedirs(os.path.dirname(output_file_2) or '.', exist_ok=True)
        wavfile.write(output_file_1, sr, data_1)
        wavfile.write(output_file_2, sr, data_2)

        logger.console(f"SPLIT FILE BY CHANNELS: {input_file}")
        logger.console(f"  Channels {channels_1} -> {output_file_1}")
        logger.console(f"  Channels {channels_2} -> {output_file_2}")

        return {
            'input_file': input_file,
            'output_file_1': output_file_1,
            'output_file_2': output_file_2,
            'channels_1': channels_1,
            'channels_2': channels_2,
            'sample_rate': sr
        }

    # =========================================================================
    # Merging
    # =========================================================================

    @keyword("MERGE FILES")
    def merge_files(self, output_file: str, *input_files: str) -> Dict[str, Any]:
        """
        Merge multiple WAV files into one multi-channel file.

        Each input file becomes one or more channels in the output.
        Files must have matching sample rate and bit depth.

        Args:
            output_file: Path to output WAV file.
            *input_files: Paths to input WAV files.

        Returns:
            Dictionary with merge details.

        Usage:
            # Merge two mono files into stereo
            MERGE FILES    stereo.wav    left.wav    right.wav

            # Merge multiple files
            MERGE FILES    8ch.wav    ch1.wav    ch2.wav    ch3.wav    ch4.wav
        """
        if len(input_files) < 2:
            raise AudioManipError("At least 2 input files required")

        for f in input_files:
            if f == output_file:
                raise AudioManipError(ERROR_CODES[-1])

        # Read all files
        all_data = []
        sample_rate = None
        dtype = None
        max_length = 0
        total_channels = 0

        for f in input_files:
            sr, data = wavfile.read(f)

            if sample_rate is None:
                sample_rate = sr
                dtype = data.dtype
            else:
                if sr != sample_rate:
                    raise AudioManipError(f"{ERROR_CODES[-10]}: {f}")
                if data.dtype != dtype:
                    raise AudioManipError(f"{ERROR_CODES[-11]}: {f}")

            # Ensure 2D
            if len(data.shape) == 1:
                data = data.reshape(-1, 1)

            all_data.append(data)
            max_length = max(max_length, data.shape[0])
            total_channels += data.shape[1]

        # Pad shorter files with zeros
        padded_data = []
        for data in all_data:
            if data.shape[0] < max_length:
                padding = np.zeros((max_length - data.shape[0], data.shape[1]), dtype=data.dtype)
                data = np.vstack([data, padding])
            padded_data.append(data)

        # Merge horizontally
        merged = np.hstack(padded_data)

        # Squeeze if single channel result
        if merged.shape[1] == 1:
            merged = merged.squeeze()

        # Save output
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        wavfile.write(output_file, sample_rate, merged)

        duration_sec = max_length / sample_rate

        logger.console(f"MERGE FILES: {len(input_files)} files -> {output_file}")
        logger.console(f"  Total channels: {total_channels}")
        logger.console(f"  Duration: {duration_sec:.2f} seconds")

        return {
            'output_file': output_file,
            'input_files': list(input_files),
            'num_channels': total_channels,
            'duration_sec': duration_sec,
            'sample_rate': sample_rate
        }

    # =========================================================================
    # Resampling
    # =========================================================================

    @keyword("RESAMPLE FILE")
    def resample_file(self, input_file: str, output_file: str,
                      new_sample_rate: int,
                      quality: str = "best") -> Dict[str, Any]:
        """
        Resample WAV file to new sample rate.

        Args:
            input_file: Path to input WAV file.
            output_file: Path to output WAV file.
            new_sample_rate: Target sample rate in Hz.
            quality: Resampling quality ("best", "medium", "fastest").

        Returns:
            Dictionary with resample details.

        Usage:
            # Resample from 96kHz to 48kHz
            RESAMPLE FILE    96k.wav    48k.wav    ${48000}
        """
        if input_file == output_file:
            raise AudioManipError(ERROR_CODES[-1])

        # Read input file
        sr, data = wavfile.read(input_file)

        if sr == new_sample_rate:
            # Just copy the file
            import shutil
            os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
            shutil.copy2(input_file, output_file)
            logger.console(f"RESAMPLE FILE: Same sample rate, file copied")
            return {
                'input_file': input_file,
                'output_file': output_file,
                'old_sample_rate': sr,
                'new_sample_rate': new_sample_rate,
                'ratio': 1.0
            }

        # Convert to float for resampling
        if data.dtype == np.int16:
            data_float = data.astype(np.float64) / 32768.0
        elif data.dtype == np.int32:
            data_float = data.astype(np.float64) / 2147483648.0
        else:
            data_float = data.astype(np.float64)

        # Calculate number of output samples
        ratio = new_sample_rate / sr
        if len(data_float.shape) == 1:
            num_samples = len(data_float)
            new_length = int(num_samples * ratio)
            resampled = scipy_signal.resample(data_float, new_length)
        else:
            num_samples = data_float.shape[0]
            new_length = int(num_samples * ratio)
            # Resample each channel
            resampled = np.zeros((new_length, data_float.shape[1]))
            for ch in range(data_float.shape[1]):
                resampled[:, ch] = scipy_signal.resample(data_float[:, ch], new_length)

        # Clip and convert back to int16
        resampled = np.clip(resampled, -1.0, 1.0)
        resampled_int16 = np.int16(resampled * 32767)

        # Save output
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        wavfile.write(output_file, new_sample_rate, resampled_int16)

        logger.console(f"RESAMPLE FILE: {input_file} -> {output_file}")
        logger.console(f"  {sr} Hz -> {new_sample_rate} Hz (ratio: {ratio:.4f})")

        return {
            'input_file': input_file,
            'output_file': output_file,
            'old_sample_rate': sr,
            'new_sample_rate': new_sample_rate,
            'ratio': ratio,
            'old_length': num_samples,
            'new_length': new_length
        }

    # =========================================================================
    # Silence Operations
    # =========================================================================

    @keyword("ADD SILENCE")
    def add_silence(self, input_file: str, output_file: str,
                    duration_sec: float,
                    position: str = "end") -> Dict[str, Any]:
        """
        Add silence to WAV file.

        Args:
            input_file: Path to input WAV file.
            output_file: Path to output WAV file.
            duration_sec: Duration of silence to add in seconds.
            position: Where to add silence ("start" or "end").

        Returns:
            Dictionary with operation details.

        Usage:
            # Add 2 seconds of silence at the end
            ADD SILENCE    input.wav    output.wav    ${2.0}    end

            # Add 0.5 seconds at the start
            ADD SILENCE    input.wav    output.wav    ${0.5}    start
        """
        # Read input file
        sr, data = wavfile.read(input_file)

        # Calculate silence samples
        silence_samples = int(duration_sec * sr)

        # Create silence array
        if len(data.shape) == 1:
            silence = np.zeros(silence_samples, dtype=data.dtype)
        else:
            silence = np.zeros((silence_samples, data.shape[1]), dtype=data.dtype)

        # Add silence
        if position.lower() == "start":
            result = np.concatenate([silence, data], axis=0)
        else:
            result = np.concatenate([data, silence], axis=0)

        # Save output
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        wavfile.write(output_file, sr, result)

        logger.console(f"ADD SILENCE: {duration_sec} sec at {position}")

        return {
            'input_file': input_file,
            'output_file': output_file,
            'silence_duration_sec': duration_sec,
            'position': position,
            'sample_rate': sr
        }

    @keyword("REMOVE SILENCE")
    def remove_silence(self, input_file: str, output_file: str,
                       threshold_db: float = -60.0,
                       min_silence_ms: float = 100.0,
                       keep_ms: float = 50.0) -> Dict[str, Any]:
        """
        Remove silence from WAV file.

        Args:
            input_file: Path to input WAV file.
            output_file: Path to output WAV file.
            threshold_db: Silence threshold in dBFS (default: -60).
            min_silence_ms: Minimum silence duration to remove (default: 100ms).
            keep_ms: Amount of silence to keep at transitions (default: 50ms).

        Returns:
            Dictionary with operation details including removed duration.
        """
        # Read input file
        sr, data = wavfile.read(input_file)

        # Convert to float
        if data.dtype == np.int16:
            data_float = data.astype(np.float64) / 32768.0
        else:
            data_float = data.astype(np.float64)

        # Get mono version for analysis
        if len(data_float.shape) > 1:
            mono = np.mean(data_float, axis=1)
        else:
            mono = data_float

        # Calculate envelope
        threshold_linear = 10 ** (threshold_db / 20.0)
        is_silent = np.abs(mono) < threshold_linear

        # Find silence regions
        min_samples = int(min_silence_ms * sr / 1000)
        keep_samples = int(keep_ms * sr / 1000)

        # Create mask for keeping audio
        keep_mask = ~is_silent

        # Dilate to keep transitions
        from scipy.ndimage import binary_dilation
        struct = np.ones(keep_samples * 2)
        keep_mask = binary_dilation(keep_mask, struct)

        # Apply mask
        if len(data.shape) == 1:
            result = data[keep_mask]
        else:
            result = data[keep_mask, :]

        original_duration = len(mono) / sr
        new_duration = len(result) / sr if len(result.shape) == 1 else result.shape[0] / sr
        removed_duration = original_duration - new_duration

        # Save output
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        wavfile.write(output_file, sr, result)

        logger.console(f"REMOVE SILENCE: {removed_duration:.2f} sec removed")

        return {
            'input_file': input_file,
            'output_file': output_file,
            'original_duration_sec': original_duration,
            'new_duration_sec': new_duration,
            'removed_duration_sec': removed_duration,
            'threshold_db': threshold_db
        }

    # =========================================================================
    # Format Conversion
    # =========================================================================

    @keyword("CONVERT BIT DEPTH")
    def convert_bit_depth(self, input_file: str, output_file: str,
                          target_bits: int) -> Dict[str, Any]:
        """
        Convert WAV file to different bit depth.

        Args:
            input_file: Path to input WAV file.
            output_file: Path to output WAV file.
            target_bits: Target bit depth (8, 16, 24, or 32).

        Returns:
            Dictionary with conversion details.
        """
        if target_bits not in [8, 16, 24, 32]:
            raise AudioManipError(ERROR_CODES[-23])

        # Read input file
        sr, data = wavfile.read(input_file)

        # Convert to float first
        if data.dtype == np.int16:
            data_float = data.astype(np.float64) / 32768.0
            original_bits = 16
        elif data.dtype == np.int32:
            data_float = data.astype(np.float64) / 2147483648.0
            original_bits = 32
        elif data.dtype == np.uint8:
            data_float = (data.astype(np.float64) - 128) / 128.0
            original_bits = 8
        else:
            data_float = data.astype(np.float64)
            original_bits = 16

        # Convert to target format
        if target_bits == 8:
            data_out = np.uint8((np.clip(data_float, -1.0, 1.0) * 128) + 128)
        elif target_bits == 16:
            data_out = np.int16(np.clip(data_float, -1.0, 1.0) * 32767)
        elif target_bits == 24:
            # scipy.io.wavfile doesn't support 24-bit, use 32-bit
            data_out = np.int32(np.clip(data_float, -1.0, 1.0) * 2147483647)
            target_bits = 32
        else:  # 32-bit
            data_out = np.int32(np.clip(data_float, -1.0, 1.0) * 2147483647)

        # Save output
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        wavfile.write(output_file, sr, data_out)

        logger.console(f"CONVERT BIT DEPTH: {original_bits}-bit -> {target_bits}-bit")

        return {
            'input_file': input_file,
            'output_file': output_file,
            'original_bits': original_bits,
            'target_bits': target_bits,
            'sample_rate': sr
        }

    @keyword("CONVERT TO MONO")
    def convert_to_mono(self, input_file: str, output_file: str,
                        method: str = "average") -> Dict[str, Any]:
        """
        Convert multi-channel WAV file to mono.

        Args:
            input_file: Path to input WAV file.
            output_file: Path to output WAV file.
            method: Conversion method:
                   - "average": Average all channels (default)
                   - "left": Use left/first channel only
                   - "right": Use right/second channel only

        Returns:
            Dictionary with conversion details.
        """
        # Read input file
        sr, data = wavfile.read(input_file)

        if len(data.shape) == 1:
            # Already mono
            import shutil
            os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
            shutil.copy2(input_file, output_file)
            return {
                'input_file': input_file,
                'output_file': output_file,
                'original_channels': 1,
                'method': method
            }

        num_channels = data.shape[1]

        # Convert based on method
        if method.lower() == "average":
            mono = np.mean(data, axis=1)
        elif method.lower() == "left":
            mono = data[:, 0]
        elif method.lower() == "right":
            if num_channels < 2:
                mono = data[:, 0]
            else:
                mono = data[:, 1]
        else:
            mono = np.mean(data, axis=1)

        # Convert back to original dtype
        mono = mono.astype(data.dtype)

        # Save output
        os.makedirs(os.path.dirname(output_file) or '.', exist_ok=True)
        wavfile.write(output_file, sr, mono)

        logger.console(f"CONVERT TO MONO: {num_channels} channels -> mono (method: {method})")

        return {
            'input_file': input_file,
            'output_file': output_file,
            'original_channels': num_channels,
            'method': method,
            'sample_rate': sr
        }


# =============================================================================
# Spectrogram Visualisation
# =============================================================================

    def _wav_to_spectrogram_data(self, wav_file: str):
        """Read WAV and return (t, f_khz, Sxx_db, sr) for spectrogram plotting."""
        sr, data = wavfile.read(wav_file)
        if data.dtype == np.int16:
            data = data.astype(np.float32) / 32768.0
        elif data.dtype == np.int32:
            data = data.astype(np.float32) / 2147483648.0
        else:
            data = data.astype(np.float32)
        mono = data[:, 0] if data.ndim > 1 else data
        f, t, Sxx = scipy_signal.spectrogram(mono, fs=sr, nperseg=512, noverlap=384)
        return t, f / 1000.0, 10 * np.log10(Sxx + 1e-10), sr

    def _save_fig_as_jpeg(self, fig) -> Tuple[bytes, str]:
        """Save figure to JPEG bytes and return (bytes, base64_str)."""
        buf = io.BytesIO()
        fig.savefig(buf, format='jpeg', dpi=80, bbox_inches='tight',
                    pil_kwargs={'quality': 85})
        buf.seek(0)
        jpg_bytes = buf.read()
        plt.close(fig)
        return jpg_bytes, base64.b64encode(jpg_bytes).decode('utf-8')

    @keyword("PLOT EE SPECTROGRAM")
    def plot_ee_spectrogram(self, wav_file: str,
                             title: str = "Spectrogram",
                             output_dir: Optional[str] = None) -> str:
        """
        Generate a JPEG spectrogram image of a single WAV file and return its path.
        Use Robot Framework's Log keyword with html=True to embed it in log.html.

        Args:
            wav_file:   Path to WAV file (original, play, or rec).
            title:      Label shown above the spectrogram.
            output_dir: Directory to save the JPEG. Uses wav_file dir if None.

        Returns:
            Absolute path to the saved JPEG file.

        Usage (Robot):
            ${jpg}=    AUDIO_MANIP.PLOT EE SPECTROGRAM    ${wav_file}    title=SNR Play CH1 iter1
            Log    <img src="${jpg}" width="100%">    html=True
        """
        if not MATPLOTLIB_AVAILABLE:
            logger.warn("matplotlib not available — skipping spectrogram")
            return ""
        if not Path(wav_file).exists():
            logger.warn(f"WAV file not found: {wav_file}")
            return ""
        if output_dir is None:
            output_dir = str(Path(wav_file).parent)

        t, f_khz, Sxx_db, sr = self._wav_to_spectrogram_data(wav_file)
        fig, ax = plt.subplots(figsize=(12, 2.5))
        im = ax.pcolormesh(t, f_khz, Sxx_db, cmap='inferno', shading='gouraud')
        ax.set_xlabel('Time (s)')
        ax.set_ylabel('Freq (kHz)')
        ax.set_title(title, fontsize=10)
        plt.colorbar(im, ax=ax, label='dB')
        plt.tight_layout()

        jpg_bytes, _ = self._save_fig_as_jpeg(fig)

        safe = _re.sub(r'[^\w\-]', '_', title)
        save_dir = Path(output_dir)
        save_dir.mkdir(parents=True, exist_ok=True)
        out_path = save_dir / f"{safe}.jpg"
        with open(str(out_path), 'wb') as fh:
            fh.write(jpg_bytes)

        return str(out_path)

    @keyword("GENERATE TC SPECTROGRAMS")
    def generate_tc_spectrograms(self, tc_dir: str,
                                  original_signal_file: Optional[str] = None) -> List[str]:
        """
        Scan a TC output directory for all WAV files and embed a spectrogram for
        each one sequentially in Robot log.html.

        Order per channel/iteration:
          1. Original signal (pre-gain) — if original_signal_file provided
          2. Play file (gain-applied reference sent to EE)
          3. Rec file (signal recorded back from EE)

        Args:
            tc_dir:                TC output dir (e.g. .../TC04_snr)
            original_signal_file:  Optional path to the raw test signal WAV
                                   (pre-gain, e.g. sine_2kHz_-26dBFS_30sec_8ch.wav)
            embed_in_log:          Embed images in Robot log.html (default True).

        Returns:
            List of paths to generated JPEG files.

        Usage:
            AUDIO_MANIP.GENERATE TC SPECTROGRAMS    ${EE_RUN_OUTPUT_DIR}/TC04_snr
            ...    original_signal_file=${SINE_TONE_FILE}
        """
        if not MATPLOTLIB_AVAILABLE:
            logger.warn("matplotlib not available — skipping spectrogram generation")
            return []

        tc_path = Path(tc_dir)
        rec_dir = tc_path / 'calibration_recordings'

        if not rec_dir.exists():
            logger.warn(f"calibration_recordings not found in: {tc_dir}")
            return []

        play_files = sorted(rec_dir.glob('*_play_ch*_iter*.wav'))
        if not play_files:
            logger.warn(f"No play WAV files found in: {rec_dir}")
            return []

        generated = []
        logger.console(f"\n  Generating spectrograms in {tc_path.name}...")

        orig_has_file = bool(original_signal_file and Path(str(original_signal_file)).exists())

        for play_file in play_files:
            rec_file = Path(str(play_file).replace('_play_', '_rec_'))
            m = _re.match(r'oc_ee_(\w+)_play_(ch\d+)_(iter\d+)\.wav', play_file.name)
            metric = m.group(1).upper() if m else '?'
            ch     = m.group(2).upper() if m else '?'
            it     = m.group(3) if m else '?'

            # One separate image per WAV file: Original → Play → Recorded
            if orig_has_file:
                out = self.plot_ee_spectrogram(
                    str(original_signal_file),
                    title=f"{metric} {ch} {it} | Original (pre-gain)",
                    output_dir=str(tc_path)
                )
                if out:
                    generated.append(out)

            out = self.plot_ee_spectrogram(
                str(play_file),
                title=f"{metric} {ch} {it} | Play (gain-applied)",
                output_dir=str(tc_path)
            )
            if out:
                generated.append(out)

            if rec_file.exists():
                out = self.plot_ee_spectrogram(
                    str(rec_file),
                    title=f"{metric} {ch} {it} | Recorded (EE output)",
                    output_dir=str(tc_path)
                )
                if out:
                    generated.append(out)

            logger.console(f"  {metric} {ch} {it} — 3 images")

        logger.console(f"  {len(generated)} spectrograms generated.")
        return generated


# =============================================================================
# Module-level convenience functions
# =============================================================================

_default_instance = None

def _get_instance():
    global _default_instance
    if _default_instance is None:
        _default_instance = AudioManipulation()
    return _default_instance


def parse_wav_header(filename: str) -> Dict[str, Any]:
    """Parse WAV file header."""
    return _get_instance().parse_wav_header(filename)


def adjust_gain(input_file: str, output_file: str, gain_db: float,
                channel: Optional[int] = None) -> Dict[str, Any]:
    """Adjust gain of WAV file."""
    return _get_instance().adjust_gain(input_file, output_file, gain_db, channel)


def trim_file(input_file: str, output_file: str,
              start_ms: float, end_ms: float = -1) -> Dict[str, Any]:
    """Trim WAV file."""
    return _get_instance().trim_file(input_file, output_file, start_ms, end_ms)


def concatenate_files(output_file: str, *input_files: str) -> Dict[str, Any]:
    """Concatenate WAV files."""
    return _get_instance().concatenate_files(output_file, *input_files)


def split_file(input_file: str, output_pattern: Optional[str] = None) -> Dict[str, Any]:
    """Split WAV file into mono files."""
    return _get_instance().split_file(input_file, output_pattern)


def merge_files(output_file: str, *input_files: str) -> Dict[str, Any]:
    """Merge WAV files into multi-channel file."""
    return _get_instance().merge_files(output_file, *input_files)


def resample_file(input_file: str, output_file: str,
                  new_sample_rate: int) -> Dict[str, Any]:
    """Resample WAV file."""
    return _get_instance().resample_file(input_file, output_file, new_sample_rate)


# =============================================================================
# CLI Interface
# =============================================================================

if __name__ == "__main__":
    import sys
    if len(sys.argv) == 1:
        # No arguments: self-check on synthetic data. Arguments: the command line tool below.
        import tempfile
        from scipy.io import wavfile
        am = AudioManipulation()
        tmp = tempfile.mkdtemp()
        sr = 48000
        tone = (0.5 * np.sin(2 * np.pi * 1000 * np.arange(sr * 2) / sr) * 32767).astype(np.int16)
        src = os.path.join(tmp, "tone.wav")
        wavfile.write(src, sr, tone)
        def check(name, ok):
            print(f"  {'ok  ' if ok else 'FAIL'} {name}")
            assert ok, name
        h = am.parse_wav_header(src)
        check("PARSE WAV HEADER: 1 ch, 48000 Hz, 2 s", h["num_channels"] == 1 and h["sample_rate"] == sr and abs(h["duration_sec"] - 2.0) < 1e-6)
        out = os.path.join(tmp, "gain.wav")
        am.adjust_gain(src, out, -6.0)
        peak = np.abs(wavfile.read(out)[1]).max() / np.abs(tone).max()
        check(f"ADJUST GAIN -6 dB halves the peak ({peak:.3f})", abs(peak - 10 ** (-6 / 20)) < 0.01)
        out = os.path.join(tmp, "norm.wav")
        am.normalize_audio(src, out, -1.0)
        peak = np.abs(wavfile.read(out)[1]).max() / 32767
        check(f"NORMALIZE AUDIO to -1 dBFS ({peak:.3f})", abs(peak - 10 ** (-1 / 20)) < 0.01)
        out = os.path.join(tmp, "trim.wav")
        am.trim_file(src, out, 500, 1500)
        check("TRIM FILE 500-1500 ms gives 1 s", abs(len(wavfile.read(out)[1]) / sr - 1.0) < 0.01)
        out = os.path.join(tmp, "rs.wav")
        am.resample_file(src, out, 24000)
        rate, data = wavfile.read(out)
        check("RESAMPLE FILE to 24000 Hz keeps 2 s", rate == 24000 and abs(len(data) / rate - 2.0) < 0.01)
        print("SELF-CHECK PASSED")
        sys.exit(0)

    import argparse

    parser = argparse.ArgumentParser(description="ASTRA Audio Manipulation Tool")
    subparsers = parser.add_subparsers(dest='command', help='Commands')

    # Info command
    info_parser = subparsers.add_parser('info', help='Show WAV file info')
    info_parser.add_argument('file', help='WAV file path')

    # Gain command
    gain_parser = subparsers.add_parser('gain', help='Adjust gain')
    gain_parser.add_argument('input', help='Input WAV file')
    gain_parser.add_argument('output', help='Output WAV file')
    gain_parser.add_argument('db', type=float, help='Gain in dB')

    # Trim command
    trim_parser = subparsers.add_parser('trim', help='Trim file')
    trim_parser.add_argument('input', help='Input WAV file')
    trim_parser.add_argument('output', help='Output WAV file')
    trim_parser.add_argument('start', type=float, help='Start time (ms)')
    trim_parser.add_argument('end', type=float, help='End time (ms), -1 for end')

    # Resample command
    resample_parser = subparsers.add_parser('resample', help='Resample file')
    resample_parser.add_argument('input', help='Input WAV file')
    resample_parser.add_argument('output', help='Output WAV file')
    resample_parser.add_argument('rate', type=int, help='New sample rate')

    args = parser.parse_args()
    am = AudioManipulation()

    if args.command == 'info':
        header = am.parse_wav_header(args.file)
        print(f"\nWAV File: {args.file}")
        print(f"  Channels: {header['num_channels']}")
        print(f"  Sample Rate: {header['sample_rate']} Hz")
        print(f"  Bit Depth: {header['bits_per_sample']} bits")
        print(f"  Duration: {header['duration_sec']:.2f} seconds")

    elif args.command == 'gain':
        am.adjust_gain(args.input, args.output, args.db)

    elif args.command == 'trim':
        am.trim_file(args.input, args.output, args.start, args.end)

    elif args.command == 'resample':
        am.resample_file(args.input, args.output, args.rate)

    else:
        parser.print_help()
