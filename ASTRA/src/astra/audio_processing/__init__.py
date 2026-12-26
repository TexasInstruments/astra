"""
Audio Processing Module for ASTRA Framework.
=============================================

Audio measurement and analysis keywords for an audio interface connected to the
device under test. The hardware side (Windows, ASIO) is the OctaCapture driver
in ``astra.external_devices.octacapture``.

Layers
------
1. API LAYER (``audio_api.py``, class ``AudioApi``)
   - Calibration procedures and play/record with gain compensation
   - Measurements: latency, SNR, THD, gain, cross correlation, glitches
   - Test signal generation

2. MANIPULATION LAYER (``audio_manipulation.py``, class ``AudioManipulation``)
   - File post-processing, no hardware required
   - Gain adjustment, normalization, trim, concatenate, split, merge
   - Resample, format conversion, spectrograms

``loopback_test.py`` (class ``LoopbackTest``) is a ready-made loopback and
calibration check built on the API layer.

Requirements
------------
numpy and scipy (and matplotlib for plots) are needed to run the keywords.
Playing and recording needs the sounddevice package, the PortAudio library and
an ASIO audio interface, so it runs on Windows with the interface connected.
Importing the modules works without any of these; a keyword that needs
something that is missing fails with a message saying what to install.

Test signals
------------
No audio files are shipped with ASTRA. Create the signals you need, or use your
own WAV files wherever a keyword takes a file.

Generated files go to the ASTRA signal folder, ``%LOCALAPPDATA%\\ASTRA\\audio_signals``
on Windows and ``~/.astra/audio_signals`` elsewhere, unless ``output_path`` says
otherwise. They are created at the sample rate the library was set up with.

    # a 2 kHz, -26 dBFS, 30 s sine tone (mono, stereo or 8 channels)
    ${tone}=     GET SINE TONE FILE            channels=stereo
    ${tone}=     GENERATE SINE TONE FILE       frequency=1000    duration_sec=10    channels=2
    # tone bursts, for latency measurement
    ${burst}=    GENERATE TONE BURST FILE      num_bursts=20
    # your own file, in any keyword that takes one
    ${result}=   PLAY RECORD    ${CURDIR}/my_signal.wav    channel=1

Usage
-----
Python:
    from astra.audio_processing.audio_api import AudioApi
    api = AudioApi()
    tone = api.get_sine_tone_file()
    latency = api.measure_latency(tone, channel=2)

    from astra.audio_processing.audio_manipulation import AudioManipulation
    am = AudioManipulation()
    am.adjust_gain('input.wav', 'output.wav', -6.0)

Robot Framework:
    Library    astra.audio_processing.audio_api.AudioApi    AS    AUDIO
    ${latency}=    AUDIO.MEASURE LATENCY    ${tone}    channel=2

    Library    astra.audio_processing.audio_manipulation.AudioManipulation    AS    MANIP
    MANIP.ADJUST GAIN    input.wav    output.wav    ${-6.0}

Author: Prudhvi raj Veeramachaneni <VeeruPrudhvi>
Created: 2026-02-27
"""

# The classes are loaded on first use, so importing this package does not
# import scipy, matplotlib or the audio driver.
_LAZY = {
    'AudioApi': 'audio_api',
    'AudioManipulation': 'audio_manipulation',
    'LoopbackTest': 'loopback_test',
}

__all__ = list(_LAZY)


def __getattr__(name):
    if name in _LAZY:
        import importlib
        module = importlib.import_module(f'.{_LAZY[name]}', __name__)
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
