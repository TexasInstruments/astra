"""
OctaCapture Device Driver for ASTRA Framework.

Provides low-level hardware interface for Roland Octa-Capture (UA-1010)
audio interface device detection and configuration.

Author: Prudhvi raj Veeramachaneni <VeeruPrudhvi>
Created: 2026-02-27
"""

from .octacapture_drv import OctaCaptureDriver

__all__ = ['OctaCaptureDriver']
