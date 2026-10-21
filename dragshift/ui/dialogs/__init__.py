"""Реестр окон инструментов: ключ сектора → класс диалога."""

from __future__ import annotations

from dragshift.ui.dialogs.add_bg import AddBgDialog
from dragshift.ui.dialogs.annotate import AnnotateDialog
from dragshift.ui.dialogs.base import GlassDialog, ToolContext
from dragshift.ui.dialogs.compress import CompressDialog
from dragshift.ui.dialogs.crop import CropDialog
from dragshift.ui.dialogs.edit import EditDialog
from dragshift.ui.dialogs.metadata import MetadataDialog
from dragshift.ui.dialogs.pdf_tools import (
    PdfCompressDialog, PdfMergeDialog, PdfMetadataDialog, PdfProtectDialog, PdfRotateDialog, PdfSplitDialog,
)
from dragshift.ui.dialogs.redact import RedactDialog
from dragshift.ui.dialogs.resize import ResizeDialog

TOOL_DIALOGS: dict[str, type[GlassDialog]] = {
    "compress": CompressDialog,
    "resize": ResizeDialog,
    "crop": CropDialog,
    "edit": EditDialog,
    "annotate": AnnotateDialog,
    "redact": RedactDialog,
    "add_bg": AddBgDialog,
    "metadata": MetadataDialog,
    "pdf_compress": PdfCompressDialog,
    "pdf_split": PdfSplitDialog,
    "pdf_rotate": PdfRotateDialog,
    "pdf_merge": PdfMergeDialog,
    "pdf_protect": PdfProtectDialog,
    "pdf_metadata": PdfMetadataDialog,
}

__all__ = ["TOOL_DIALOGS", "ToolContext", "GlassDialog"]
